"""
llm_handler.py  —  ArchTech RAG v3 (Fixed)

Fixes applied:
  1. HEADING DUPLICATION — _strip_leading_heading() strips any heading the LLM
     echoes back at the top of its output; fill_section() calls it before
     building the final "heading + body" string.

  2. TABLE GENERATION — Table sections now:
       • Pass the FULL template content (no 900-char snip) so rows are not cut.
       • Use max_tokens=1100 (up from 700) so long tables are not truncated.
       • Have explicit instructions: "Output ONLY the filled markdown table."

  3. MERMAID / DIAGRAM GENERATION — Three improvements:
       • _sanitize_mermaid() removes characters that break the Mermaid parser
         ([<>"{|\\] inside labels, node IDs starting with digits).
       • _fallback_mermaid() generates a safe diagram from keywords when the LLM
         produces unparseable output.
       • generate_mermaid_block() / generate_flowchart_block() both sanitize and
         fall back gracefully.

  4. CHAIN SECTION ORDERING — fill_section() now includes the template_type in
     the system prompt with doc-specific guidance so each document type produces
     content that belongs to it (SyRS ≠ HRS ≠ SRS ≠ SDD).
     prev_doc_context is labelled "REFERENCE ONLY — do not copy".

  5. SECTION BODY ISOLATION — The LLM is told to output only the section body,
     and any echoed heading / preamble is stripped in post-processing.
"""

from llama_cpp import Llama
from pathlib import Path
import os, re, time, json

from config import DOCUMENT_MODEL_PATH, CODE_MODEL_PATH, TEMPLATE_DIR

_document_llm = None
_code_llm     = None


def get_document_llm() -> Llama | None:
    global _document_llm
    if _document_llm is None:
        if not os.path.exists(DOCUMENT_MODEL_PATH):
            print(f"⚠️  Document model not found: {DOCUMENT_MODEL_PATH}")
            return None
        print("⏳ Loading document model (Gemma)…")
        _document_llm = Llama(
            model_path=str(DOCUMENT_MODEL_PATH),
            n_ctx=4096,
            n_threads=4,
            n_batch=256,
            verbose=False,
        )
        print("✅ Document model ready")
    return _document_llm

get_llm = get_document_llm   # backward-compat alias


def get_code_llm() -> Llama | None:
    global _code_llm
    if _code_llm is None:
        if not os.path.exists(CODE_MODEL_PATH):
            print("⚠️  Code model not found, falling back to document model")
            return get_document_llm()
        print("⏳ Loading code model (Qwen)…")
        _code_llm = Llama(
            model_path=str(CODE_MODEL_PATH),
            n_ctx=4096,
            n_threads=4,
            n_gpu_layers=99,
            n_batch=256,
            verbose=False,
            main_gpu=0,
        )
        print("✅ Code model ready")
    return _code_llm


# ─── Template loading & parsing ───────────────────────────────────────────────

def load_template(template_type: str) -> str:
    path = TEMPLATE_DIR / f"{template_type}_Template.md"
    if not path.exists():
        return f"# {template_type} Document\n\n<!-- Add content here -->"
    return path.read_text(encoding="utf-8")


def _needs_filling(content: str) -> bool:
    if not content.strip():
        return False
    if re.search(r"<!--.+?-->", content, re.DOTALL):
        return True
    if re.search(r"\\?<[A-Z][^>]{2,40}>", content):
        return True
    if re.search(r"\|\s{0,6}\|", content):
        return True
    for marker in ("[Content", "Add ", "Insert ", "Describe ", "Specify "):
        if marker in content:
            return True
    return False


def parse_template_sections(template: str) -> list[dict]:
    """
    Parses a Markdown template into logical sections based on ATX-style headings (# to ####).

    Structure of a section dictionary:
        - heading (str): The raw heading line (e.g., "## System Overview").
        - heading_text (str): The text content of the heading (e.g., "System Overview").
        - level (int): Heading level (1-4). 0 for preamble.
        - content (str): The body text of the section.
        - needs_filling (bool): True if the section contains placeholders like <!-- --> or <...>.

    Args:
        template (str): The raw markdown string loaded from a template file.

    Returns:
        list[dict]: Ordered list of section objects.
    """
    lines    = template.split("\n")
    sections: list[dict] = []
    current: dict | None  = None

    # Capture any text that appears BEFORE the first heading
    preamble_buf: list[str] = []
    first_heading_seen = False

    for line in lines:
        m = re.match(r"^(#{1,4})\s+(.+)", line)
        if m:
            if not first_heading_seen:
                # Save preamble if non-trivial
                preamble = "\n".join(preamble_buf).strip()
                if preamble:
                    sections.append({
                        "heading":       "",
                        "heading_text":  "",
                        "level":         0,
                        "content":       preamble,
                        "needs_filling": _needs_filling(preamble),
                    })
                first_heading_seen = True

            if current is not None:
                current["content"]       = "\n".join(current["_buf"]).strip()
                current["needs_filling"] = _needs_filling(current["content"])
                del current["_buf"]
                sections.append(current)
            current = {
                "heading":      line,
                "heading_text": m.group(2).strip(),
                "level":        len(m.group(1)),
                "_buf":         [],
            }
        elif current is not None:
            current["_buf"].append(line)
        else:
            preamble_buf.append(line)

    if current is not None:
        current["content"]       = "\n".join(current["_buf"]).strip()
        current["needs_filling"] = _needs_filling(current["content"])
        del current["_buf"]
        sections.append(current)

    return sections


# ─── Document-type guidance (used to keep chain docs distinct) ────────────────

_DOC_GUIDANCE: dict[str, str] = {
    "SyRS": (
        "system-level requirements: overall system architecture, hardware/software partitioning, "
        "system interfaces, environmental requirements, and high-level performance specifications"
    ),
    "HRS": (
        "hardware requirements: PCB/FPGA/CPLD specs, electrical interfaces, component selection, "
        "power budget, connector pinouts, ADC/DAC channels, mechanical dimensions, and FAT/demo validation"
    ),
    "SRS": (
        "software requirements: functional requirements, non-functional requirements, software interfaces, "
        "driver APIs, RTOS/BSP requirements, communication protocol handling, and software test plans"
    ),
    "SDD": (
        "software design: module decomposition, class/function design, state machines, "
        "data-flow diagrams, test procedures, and design decisions"
    ),
}


# ─── Heading deduplication ────────────────────────────────────────────────────

def _strip_leading_heading(body: str, heading_text: str) -> str:
    """
    Remove a heading line from the START of an LLM response when the model
    echoes back the section heading despite being told not to.
    Checks the first 4 non-blank lines.
    """
    if not heading_text:
        return body
    lines = body.lstrip("\n").split("\n")
    new_lines = []
    heading_lower = heading_text.lower().strip()
    stripped_already = False
    for i, line in enumerate(lines):
        if i < 4 and not stripped_already:
            # Match markdown headings or plain heading echoes
            candidate = line.lstrip("#").strip().lower()
            if candidate == heading_lower:
                stripped_already = True
                continue          # skip this line
        new_lines.append(line)
    return "\n".join(new_lines).lstrip("\n").strip()


# ─── Diagram / flowchart detection ────────────────────────────────────────────

_DIAGRAM_HEADING_KW  = ["block diagram", "system diagram", "architecture", "fpga block",
                         "overview diagram", "block level"]
_FLOWCHART_HEADING_KW = ["test", "validation", "verification", "flow", "flowchart",
                          "process flow", "atp", "fat", "demo"]


def _is_diagram_section(section: dict) -> bool:
    h = section["heading_text"].lower()
    c = section["content"].lower()
    if any(k in h for k in _DIAGRAM_HEADING_KW):
        return True
    if "figure" in c and ("block diagram" in c or "block level" in c):
        return True
    return False


def _is_flowchart_section(section: dict, template_type: str) -> bool:
    if template_type != "SDD":
        return False
    h = section["heading_text"].lower()
    return any(k in h for k in _FLOWCHART_HEADING_KW)


# ─── Mermaid sanitisation & fallback ─────────────────────────────────────────

_MERMAID_UNSAFE = re.compile(r'[<>"{|\\]')
_STARTS_WITH_DIGIT = re.compile(r'^(\s*)(\d+)(\w*)\s*(-->|---|==>|-.->)')


def _sanitize_mermaid(text: str) -> str:
    """
    Make a Mermaid graph safe to parse by the JS renderer:
      • Strip unsafe characters inside node labels [ ] and ( ).
      • Prefix node IDs that start with a digit with 'N'.
      • Ensure the block starts with a valid graph directive.
    """
    lines = []
    for raw_line in text.split("\n"):
        line = raw_line
        # Sanitize [ label ] content
        line = re.sub(
            r'\[([^\]]+)\]',
            lambda m: "[" + _MERMAID_UNSAFE.sub("", m.group(1))[:60].strip() + "]",
            line,
        )
        # Sanitize ( label ) content
        line = re.sub(
            r'\(([^)]+)\)',
            lambda m: "(" + _MERMAID_UNSAFE.sub("", m.group(1))[:60].strip() + ")",
            line,
        )
        # Fix node IDs that start with digits
        line = _STARTS_WITH_DIGIT.sub(lambda m: f"{m.group(1)}N{m.group(2)}{m.group(3)} {m.group(4)}", line)
        lines.append(line)

    result = "\n".join(lines).strip()
    # Guarantee a valid graph directive
    if not re.match(r"^\s*(graph|flowchart)\s+(TD|LR|TB|BT|RL)", result):
        result = "graph TD\n" + result
    return result


def _fallback_mermaid(reqs: list[dict], heading: str) -> str:
    """
    Generate a minimal but always-valid Mermaid diagram from keyword data
    when the LLM output cannot be sanitised into parseable Mermaid.
    """
    PROTO_KW = {"uart","spi","i2c","can","rs422","rs232","pcie","pci",
                "adc","dac","jtag","ethernet","usart"}
    protocols: list[str] = []
    for r in reqs[:8]:
        for kw in r.get("keywords", []):
            if kw.lower() in PROTO_KW and kw.upper() not in protocols:
                protocols.append(kw.upper())

    lines = ["graph TD", "    CPU[Processor]"]
    for i, p in enumerate(protocols[:6]):
        nid = f"IF{i}"
        lines.append(f"    {nid}[{p} Interface]")
        lines.append(f"    CPU --> {nid}")

    if not protocols:
        lines += [
            "    SYS[System Core]",
            "    HW[Hardware Interface]",
            "    SW[Software Module]",
            "    SYS --> HW",
            "    SYS --> SW",
        ]
    return "\n".join(lines)


# ─── LLM raw call ─────────────────────────────────────────────────────────────

def _call_llm_raw(llm: Llama, prompt: str, max_tokens: int = 500) -> str:
    try:
        resp = llm(
            prompt,
            max_tokens=max_tokens,
            temperature=0.05,
            stop=["<|im_end|>", "<|im_start|>"],
            echo=False,
        )
        return resp["choices"][0]["text"].strip()
    except Exception as exc:
        print(f"  LLM raw call error: {exc}")
        return ""


# ─── Mermaid generation ───────────────────────────────────────────────────────

def generate_mermaid_block(llm: Llama, section_heading: str, reqs: list[dict]) -> str:
    """
    Generates a Mermaid 'graph TD' block diagram based on a list of requirements.

    The function handles the full lifecycle of diagram generation:
        1. Formulates a system prompt for the LLM.
        2. Sanitizes the raw LLM output (fixing invalid node IDs and labels).
        3. Validates the output (ensures it contains links).
        4. Falls back to a deterministic keyword-based diagram if the LLM fails.

    Args:
        llm (Llama): The loaded Llama-cpp instance.
        section_heading (str): The heading of the section requesting the diagram.
        reqs (list[dict]): Requirements to summarize in the diagram.

    Returns:
        str: A fenced markdown block containing the Mermaid syntax (```mermaid ... ```).
    """
    req_lines = "\n".join(f"- {r.get('text', '')}" for r in reqs[:10])
    prompt = (
        "<|im_start|>system\n"
        "You are a technical documentation expert generating Mermaid graph TD diagrams.\n"
        "Rules:\n"
        "• Output ONLY raw Mermaid syntax starting with 'graph TD' — no explanation, no fences.\n"
        "• Use alphanumeric node IDs only (A, B, CPU, ADC1 — never start with a digit).\n"
        "• Keep node labels short (≤ 6 words); NO special characters inside [ ] labels.\n"
        "• Show major components and their communication interfaces as edges.\n"
        "• Label edges with interface/protocol names where known.\n"
        "• 6–12 nodes maximum.\n"
        "<|im_end|>\n"
        "<|im_start|>user\n"
        f"Section: {section_heading}\n\n"
        f"Requirements (identify components and interfaces):\n{req_lines}\n"
        "<|im_end|>\n"
        "<|im_start|>assistant\n"
        "graph TD\n"
    )
    raw = _call_llm_raw(llm, prompt, max_tokens=450)
    full = "graph TD\n" + raw if not raw.startswith("graph TD") else raw
    full = re.sub(r"```[a-zA-Z]*\n?", "", full).strip()
    try:
        mermaid = _sanitize_mermaid(full)
    except Exception:
        mermaid = _fallback_mermaid(reqs, section_heading)

    # Validate: must have at least one arrow; otherwise fall back
    if "-->" not in mermaid and "---" not in mermaid:
        mermaid = _fallback_mermaid(reqs, section_heading)

    return f"\n```mermaid\n{mermaid}\n```\n"


def generate_flowchart_block(llm: Llama, section_heading: str, reqs: list[dict]) -> str:
    """
    Generate a Mermaid flowchart TD for test/validation sections (SDD).
    Sanitises and falls back gracefully.
    """
    req_lines = "\n".join(f"- {r.get('text', '')}" for r in reqs[:8])
    prompt = (
        "<|im_start|>system\n"
        "You are a test engineer creating Mermaid flowchart TD diagrams.\n"
        "Rules:\n"
        "• Output ONLY raw Mermaid 'flowchart TD' syntax — no explanation, no fences.\n"
        "• Use alphanumeric node IDs only (never start with a digit).\n"
        "• Keep labels ≤ 8 words; NO special characters inside [ ] or { } labels.\n"
        "• Model: Start → Setup → Execute → Check → Pass/Fail → End.\n"
        "• Diamond shapes for decisions, rectangles for actions. 8–14 nodes max.\n"
        "<|im_end|>\n"
        "<|im_start|>user\n"
        f"Section: {section_heading}\n\n"
        f"Requirements:\n{req_lines}\n"
        "<|im_end|>\n"
        "<|im_start|>assistant\n"
        "flowchart TD\n"
    )
    raw = _call_llm_raw(llm, prompt, max_tokens=500)
    full = "flowchart TD\n" + raw if not raw.startswith("flowchart TD") else raw
    full = re.sub(r"```[a-zA-Z]*\n?", "", full).strip()
    try:
        fc = _sanitize_mermaid(full)
    except Exception:
        fc = "flowchart TD\n    S([Start]) --> T[Setup Test]\n    T --> E[Execute]\n    E --> C{Pass?}\n    C -- Yes --> P([Pass])\n    C -- No --> F([Fail])"
    return f"\n```mermaid\n{fc}\n```\n"


# ─── Requirement routing ──────────────────────────────────────────────────────

_DOMAIN_KW: dict[str, list[str]] = {
    "hardware":      ["processor", "fpga", "cpld", "memory", "flash", "ddr", "pcie", "pci"],
    "interface":     ["uart", "usart", "spi", "i2c", "can", "rs422", "rs232", "connector",
                      "pin", "bus", "port", "jtag"],
    "software":      ["software", "firmware", "driver", "os", "rtos", "bsp", "api",
                      "application", "boot"],
    "mechanical":    ["dimension", "weight", "size", "mounting", "cooling", "material",
                      "mm", "kg", "enclosure"],
    "environmental": ["temperature", "humidity", "vibration", "shock", "mil-std",
                      "operating temp", "storage temp"],
    "power":         ["voltage", "current", "power", "watt", "ampere", "5v", "3.3v", "12v",
                      "power supply", "dissipation"],
    "fpga":          ["fpga", "cpld", "hdl", "vhdl", "verilog", "glue logic", "ip core",
                      "xilinx", "altera", "intel"],
    "adc_dac":       ["adc", "dac", "analog", "digital", "channel", "resolution", "sample rate"],
    "validation":    ["test", "validation", "verification", "atp", "qual", "compliance",
                      "fat", "demo"],
    "communication": ["protocol", "baud", "data rate", "packet", "frame", "checksum",
                      "rs422", "rs232", "ethernet"],
    "traceability":  ["trace", "requirement id", "reference", "section", "mapped"],
}


def route_requirements(reqs: list[dict], heading: str, content: str) -> list[dict]:
    """Return up to 8 requirements most relevant to the section."""
    if not reqs:
        return []
    ctx    = (heading + " " + content).lower()
    active = {d for d, kws in _DOMAIN_KW.items() if any(k in ctx for k in kws)}

    scored: list[tuple[int, dict]] = []
    for r in reqs:
        score = 0
        rtxt  = (r.get("text", "") + " " + " ".join(r.get("keywords", []))).lower()
        for d in active:
            if any(k in rtxt for k in _DOMAIN_KW[d]):
                score += 3
        for kw in r.get("keywords", []):
            if len(kw) > 3 and kw.lower() in ctx:
                score += 1
        if r.get("priority") == "High":
            score += 1
        if score > 0:
            scored.append((score, r))

    scored.sort(key=lambda x: -x[0])
    top = [r for _, r in scored[:8]]
    if not top:
        top = [r for r in reqs if r.get("priority") == "High"][:4] or reqs[:4]
    return top


# ─── Markdown fence stripper ──────────────────────────────────────────────────

def _strip_md_fences(text: str) -> str:
    return re.sub(r"```[a-zA-Z]*\n?", "", text).strip()


# ─── Section filling ──────────────────────────────────────────────────────────

def fill_section(
    llm: Llama,
    section: dict,
    reqs: list[dict],
    user_query: str = "",
    prev_doc_context: str = "",
    template_type: str = "SyRS",
) -> str:
    """
    Fills a single template section using the LLM and relevant requirements.

    Logic:
        1. Skips LLM call if 'needs_filling' is False.
        2. Routes relevant requirements to the section based on keyword overlap.
        3. Adapts the LLM prompt based on whether the section contains a table or prose.
        4. Injects context from the previous document in the chain for consistency.
        5. Strips echoed headings and sanitizes any generated Mermaid diagrams.

    Args:
        llm (Llama): The document generation LLM.
        section (dict): The section object from parse_template_sections.
        reqs (list[dict]): All available requirements for this document.
        user_query (str, optional): Additional user instructions.
        prev_doc_context (str, optional): Reference text from the prior document in the chain.
        template_type (str): The type of document being generated (SyRS, HRS, etc.).

    Returns:
        str: The filled section content, including the original heading.
    """
    heading      = section["heading"]
    heading_text = section["heading_text"]
    content      = section["content"]

    # ── Sections that need no LLM filling ─────────────────────────────────────
    if not section.get("needs_filling"):
        result = f"{heading}\n\n{content}" if content else heading
        if heading and _is_diagram_section(section) and reqs:
            result += generate_mermaid_block(llm, heading_text, reqs)
        return result

    relevant = route_requirements(reqs, heading, content)

    # ── Sections where we have no relevant requirements ────────────────────────
    if not relevant:
        clean  = re.sub(r"<!--.*?-->", "", content, flags=re.DOTALL).strip()
        result = f"{heading}\n\n{clean}" if clean else heading
        if heading and _is_diagram_section(section):
            result += generate_mermaid_block(llm, heading_text, reqs[:8] if reqs else [])
        elif _is_flowchart_section(section, template_type):
            result += generate_flowchart_block(llm, heading_text, reqs[:8] if reqs else [])
        return result

    req_lines = "\n".join(
        f"[{r.get('id','?')}] {r.get('text','')}" for r in relevant[:6]
    )

    # ── Build task instruction & decide token budget ──────────────────────────
    has_table = bool(re.search(r"\|.+\|", content))

    if has_table:
        # For table sections: send FULL content so rows are never truncated
        snippet = content
        task = (
            "Fill ALL empty table cells in the markdown table(s) below using data from the "
            "REQUIREMENTS. Output ONLY the completed markdown table(s) — no prose before or "
            "after, no headings. Use | pipe characters for every cell. Keep ALL existing rows "
            "and columns. Do not add or remove rows."
        )
        max_tok = 1100
    else:
        # For prose/comment sections: safe 900-char snip is fine
        snippet = content[:900] if len(content) > 900 else content
        task = (
            "Replace every HTML comment <!-- ... --> with 2–4 sentences of precise technical "
            "content sourced from the REQUIREMENTS. Replace \\<placeholder\\> tokens with real "
            "values from the requirements. Preserve all markdown headings, bullets, and bold text."
        )
        max_tok = 700

    # ── Build context block from the previous document ────────────────────────
    prev_ctx_block = ""
    if prev_doc_context:
        # Find the most relevant slice for this heading
        best_slice = prev_doc_context[:400]
        for w in re.findall(r'\w+', heading_text.lower()):
            idx = prev_doc_context.lower().find(w)
            if idx >= 0:
                best_slice = prev_doc_context[max(0, idx - 50): idx + 350]
                break
        prev_ctx_block = (
            "\n\nPREVIOUS DOCUMENT CONTEXT — REFERENCE ONLY. "
            "Do NOT copy this text; use it only for consistency:\n"
            f"{best_slice}\n"
        )

    # ── Doc-type guidance for this chain position ─────────────────────────────
    doc_guidance = _DOC_GUIDANCE.get(template_type, "technical embedded-systems specifications")

    prompt = (
        "<|im_start|>system\n"
        f"You are a senior technical writer producing the '{heading_text}' section "
        f"of a {template_type} document for aerospace/defense embedded systems.\n"
        f"This {template_type} document covers: {doc_guidance}.\n"
        f"Task: {task}\n"
        "Rules:\n"
        "• Output ONLY the filled section body — NO heading line, NO preamble, NO explanation.\n"
        "• All content must be grounded in the REQUIREMENTS below.\n"
        "• Keep all Markdown table pipes, bullets, and bold text intact.\n"
        f"• Write content appropriate for a {template_type} — do NOT include content that "
        "belongs to a different document type.\n"
        "<|im_end|>\n"
        "<|im_start|>user\n"
        f"SECTION HEADING: {heading}\n\n"
        f"TEMPLATE CONTENT TO FILL:\n{snippet}\n\n"
        f"REQUIREMENTS:\n{req_lines}"
        + prev_ctx_block
        + (f"\nADDITIONAL INSTRUCTIONS: {user_query}\n" if user_query else "")
        + "<|im_end|>\n"
        "<|im_start|>assistant\n"
    )

    try:
        resp   = llm(
            prompt,
            max_tokens=max_tok,
            temperature=0.06,
            stop=["<|im_end|>", "<|im_start|>"],
            echo=False,
        )
        raw_body = resp["choices"][0]["text"].strip()

        # ── Fix 2: strip echoed heading ───────────────────────────────────────
        body = _strip_leading_heading(raw_body, heading_text)

        result = f"{heading}\n\n{body}" if heading else body

    except Exception as exc:
        print(f"  ⚠️  fill_section error ({heading[:40]}): {exc}")
        clean  = re.sub(r"<!--.*?-->", "", content, flags=re.DOTALL).strip()
        result = f"{heading}\n\n{clean}" if heading else clean

    # ── Fix 4: inject sanitised Mermaid diagram ───────────────────────────────
    if heading and _is_diagram_section(section) and reqs:
        result += generate_mermaid_block(llm, heading_text, relevant)
    elif _is_flowchart_section(section, template_type) and reqs:
        result += generate_flowchart_block(llm, heading_text, relevant)

    return result


# ─── Public API ───────────────────────────────────────────────────────────────

def generate_document(
    reqs: list[dict],
    user_query: str = "",
    template_type: str = "SyRS",
    prev_doc_context: str = "",
) -> str:
    """
    Synchronous full-document generation (section-by-section).
    Returns the complete filled document as a markdown string.
    """
    t0  = time.time()
    llm = get_document_llm()
    if not llm:
        return "**Error:** Document model not loaded. Check model path in llm_handler.py."

    template = load_template(template_type)
    sections = parse_template_sections(template)
    need_fill = sum(1 for s in sections if s["needs_filling"])
    print(f"📄 {template_type}: {len(sections)} sections, {need_fill} to fill, "
          f"{len(reqs)} requirements, prev_ctx={'yes' if prev_doc_context else 'no'}")

    parts: list[str] = []
    for i, sec in enumerate(sections):
        ts     = time.time()
        filled = fill_section(llm, sec, reqs, user_query, prev_doc_context, template_type)
        parts.append(filled)
        if sec["needs_filling"]:
            print(f"  ✓ [{i+1}/{len(sections)}] {sec['heading_text'][:50]} "
                  f"({time.time()-ts:.1f}s)")

    doc = "\n\n".join(parts)
    print(f"✅ {template_type} complete in {time.time()-t0:.1f}s")
    return doc


def generate_document_sections(
    reqs: list[dict],
    user_query: str = "",
    template_type: str = "SyRS",
    prev_doc_context: str = "",
):
    """
    Generator for SSE streaming — one dict per section.
    Yields: {section_num, total, heading, content, done}
    Final item: done=True.
    """
    llm = get_document_llm()
    if not llm:
        yield {"error": "Document model not loaded", "done": True}
        return

    template = load_template(template_type)
    sections = parse_template_sections(template)
    total    = len(sections)

    for i, sec in enumerate(sections):
        filled = fill_section(llm, sec, reqs, user_query, prev_doc_context, template_type)
        yield {
            "section_num": i + 1,
            "total":       total,
            "heading":     sec["heading"],
            "content":     filled,
            "done":        False,
        }

    yield {"section_num": total, "total": total, "heading": "", "content": "", "done": True}


def extract_context_for_next(doc_md: str, max_chars: int = 800) -> str:
    """
    Extract a representative slice from a generated document to inject as
    reference context into the next document in the chain.
    Reduced to 800 chars (from 1200) to limit cross-doc bleeding.
    """
    lines   = doc_md.split("\n")
    keeper  = []
    in_spec = False
    for line in lines:
        low = line.lower()
        if re.match(r"^#{1,3} ", line) and any(
            k in low for k in ["specification", "requirement", "overview",
                                "hardware", "software", "interface",
                                "environmental", "power", "communication"]
        ):
            in_spec = True
        if in_spec:
            keeper.append(line)
        if len("\n".join(keeper)) > max_chars:
            break
    result = "\n".join(keeper)
    return result[:max_chars] if result else doc_md[:max_chars]