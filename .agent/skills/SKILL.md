---
name: archtech-rag
description: >
  Full agent skill for ArchTech RAG v3 — a local-first RAG pipeline for aerospace/defense embedded
  systems documentation and code generation. Use this skill whenever the user asks to scan PDFs for
  requirements, generate embedded systems documents (SyRS, HRS, SRS, SDD), run the full document
  chain, generate Mermaid diagrams from requirements, generate C driver code, query traceability
  matrices, or debug/extend any part of the ArchTech backend (FastAPI, ChromaDB, llama-cpp-python).
  Also trigger for any work in backend/main.py, backend/rag.py, backend/llm_handler.py,
  backend/extractor.py, backend/codegen.py, or backend/config.py. If the user mentions "ArchTech",
  "SyRS", "HRS", "SRS chain", "RAG scan", or "requirement extraction", use this skill immediately.
compatibility:
  runtime: Python 3.10+
  dependencies:
    - fastapi
    - uvicorn
    - chromadb
    - llama-cpp-python
    - sentence-transformers
    - pdfplumber
    - yake
  server: http://127.0.0.1:8015
---

# ArchTech RAG v3 — Agent Skill

## Quick Reference

| What the user wants              | Section to jump to                               |
| -------------------------------- | ------------------------------------------------ |
| Scan PDFs / extract requirements | [§ Scanning & Extraction](#scanning--extraction) |
| Generate a single document       | [§ Document Generation](#document-generation)    |
| Generate full SyRS → SDD chain   | [§ Chain Generation](#chain-generation)          |
| Generate Mermaid diagram         | [§ Diagram Generation](#diagram-generation)      |
| Generate C driver code           | [§ Code Generation](#code-generation)            |
| Query traceability matrix        | [§ Traceability](#traceability)                  |
| Modify backend files             | [§ Backend Architecture](#backend-architecture)  |
| Debug LLM / embedding issues     | [§ Debugging Guide](#debugging-guide)            |
| Add a new document type          | [§ Extension Patterns](#extension-patterns)      |

For full API contracts, see `references/api-contracts.md`.
For prompt templates and LLM output rules, see `references/llm-prompts.md`.
For ChromaDB + RAG internals, see `references/rag-internals.md`.

---

## System Overview

ArchTech RAG v3 is a **local-first** document generation platform. No external API calls at runtime.

```
PDF inputs
    │
    ▼
extractor.py  ──── pdfplumber + yake ──→  requirements/*.json
    │
    ▼
rag.py  ──────── ChromaDB + sentence-transformers ──→  chroma_db/
    │
    ▼
llm_handler.py ── llama-cpp-python (Gemma-3-4B) ──→  SSE stream
codegen.py ────── llama-cpp-python (Qwen2.5-7B) ──→  generated_code/*.c / *.h
    │
    ▼
main.py (FastAPI @ :8015)  ──→  frontend/index.html
```

**Two LLMs run locally:**

- `Gemma-3-4B-IT Q4_K_M` — document generation (all four doc types)
- `Qwen2.5-7B-Instruct Q3_K_M` — C code generation only

---

## Scanning & Extraction

**Endpoint:** `POST /scan`  
**Payload:** `{ "folder_path": "/abs/path/to/pdfs" }`

### What happens internally

1. `extractor.py` walks the folder recursively with `pdfplumber`.
2. Each page is segmented into "technically significant" blocks using heuristics:
   - Contains technical units (MHz, V, mA, ms, bytes…)
   - Contains directive words (`shall`, `must`, `will`)
   - Contains protocol keywords (PCIe, UART, I2C, SPI, CAN…)
3. `yake` extracts keywords per block. Protocol-aware dict supplements yake.
4. Each requirement is assigned `priority: "High"` if it contains `shall`/`must`.
5. Results saved to `requirements/<doc_name>.json`.
6. ChromaDB index is reset and rebuilt via `rag.py`.

### Agent guidance

- Always confirm `folder_path` is an **absolute path** before calling `/scan`.
- `/scan` **resets** the entire ChromaDB index. Warn the user if they have unsaved session work.
- After scanning, call `GET /requirements` to verify extraction count is non-zero.
- If extraction count is zero, check `extractor.py` heuristic thresholds — the PDF may be scanned (image-only) and needs OCR preprocessing.

---

## Document Generation

**Endpoint:** `POST /generate-document-stream`  
**Response:** SSE (`text/event-stream`)

### Payload schema

```json
{
  "doc_type": "SyRS | HRS | SRS | SDD",
  "requirement_ids": ["REQ-001", "REQ-002"],
  "project_name": "Project Alpha",
  "prev_doc_context": ""
}
```

### Template system

- Templates live in `templates/<doc_type>.md`.
- `llm_handler.py` splits templates on `##` headings.
- Each section is filled independently. Relevant requirements are routed to each section via keyword overlap.
- LLM output is deduplicated — echoed headings are stripped.
- **Do not** put logic in templates; they are pure Markdown scaffolds.

### Agent guidance

- `requirement_ids` should come from `GET /requirements` — never fabricate IDs.
- For first document in a chain, `prev_doc_context` should be `""`.
- Stream output arrives as `data: <chunk>` SSE events. Concatenate text chunks; `data: [DONE]` signals end.
- Section order in output matches heading order in the template file.

---

## Chain Generation

**Endpoint:** `POST /generate-chain-stream`  
**Response:** SSE

### Payload schema

```json
{
  "requirement_ids": ["REQ-001", "REQ-002"],
  "project_name": "Project Alpha"
}
```

### Chain order (fixed)

```
SyRS → HRS → SRS → SDD
```

### Context handoff mechanism

After each document is generated:

1. Key specs and summaries are extracted from the generated text.
2. Extracted context is injected as `prev_doc_context` into the next document's prompt.
3. This ensures HRS references SyRS constraints, SRS references HRS interfaces, SDD references SRS modules.

### Agent guidance

- Chain generation is the **preferred** workflow for full project documentation.
- The SSE stream emits document-boundary markers: `data: [DOC_START:SyRS]` and `data: [DOC_END:SyRS]`.
- If the chain stalls at a document boundary, check `llm_handler.py` — the context extraction regex may have failed on an unusual LLM output format.
- Individual documents can be regenerated via `/generate-document-stream` if one stage produces poor output.

---

## Diagram Generation

**Endpoint:** `POST /generate-diagram`  
**Response:** `{ "mermaid_syntax": "..." }`

### Payload schema

```json
{
  "requirement_ids": ["REQ-001", "REQ-005"],
  "diagram_type": "flowchart | sequence | class | er"
}
```

### Mermaid sanitization

`llm_handler.py` applies these fixes post-generation:

- Strips prose before the first `graph` / `sequenceDiagram` / `classDiagram` keyword.
- Removes invalid characters from node labels.
- Falls back to a keyword-based template diagram if LLM output is not parseable.

### Agent guidance

- Always validate returned `mermaid_syntax` by checking it starts with a valid Mermaid keyword.
- If the user reports a rendering error, the fallback diagram is always safe to use — trigger it by passing a very short `requirement_ids` list (1–2 IDs).
- The Mermaid renderer is in `frontend/index.html` — check the CDN version if diagrams render incorrectly.

---

## Code Generation

**Endpoint:** `POST /generate-code`  
**Response:** `{ "files": [{ "name": "REQ001_uart.c", "content": "..." }, ...] }`

### Payload schema

```json
{
  "requirement_ids": ["REQ-003"],
  "target_protocols": ["UART", "I2C"]
}
```

### Protocol detection

`codegen.py` detects protocols automatically from requirement text even if `target_protocols` is empty. Supported protocols: **PCIe, UART, I2C, SPI, CAN, Ethernet, USB, RS-485, ARINC 429, MIL-STD-1553**.

### Output files

- Saved to `generated_code/<REQ_ID>_<protocol>.c` and `.h`.
- Naming is deterministic — regenerating the same requirement overwrites previous files.
- Files follow MISRA C:2012 compatible patterns (no dynamic allocation, explicit return checks).

### Agent guidance

- Qwen2.5-7B is used here (not Gemma). It requires more RAM/VRAM. On CPU-only machines expect 3–8 min per file.
- If the user's machine has CUDA, verify `llama-cpp-python` was compiled with `LLAMA_CUBLAS=1`.
- Generated headers always include an `#ifndef` guard and a `@file` doxygen comment.
- Do not modify `codegen.py` prompts without reading `references/llm-prompts.md` first.

---

## Traceability

**Endpoint:** `POST /traceability`  
**Response:** `{ "matrix": { "REQ-001": { "upstream": [], "downstream": ["REQ-003"], "peers": ["REQ-002"] } } }`

### Payload schema

```json
{
  "requirement_ids": ["REQ-001", "REQ-002", "REQ-003"]
}
```

### Linking logic (keyword-based, not vector)

- **Upstream**: Higher-level requirements sharing ≥2 keywords with this requirement.
- **Downstream**: Lower-level requirements sharing ≥2 keywords.
- **Peers**: Same document level, ≥1 shared keyword.
- Document hierarchy: SyRS > HRS > SRS > SDD.

### Agent guidance

- Traceability uses **keyword overlap**, not embedding similarity. This is intentional for auditability.
- To improve link quality, improve keyword extraction in `extractor.py` (yake parameters or the protocol dictionary).
- The matrix is always computed on-demand; it is not persisted between requests.

---

## Backend Architecture

Before editing any backend file, read the relevant reference:

| File                     | Purpose                                          | Reference                     |
| ------------------------ | ------------------------------------------------ | ----------------------------- |
| `backend/config.py`      | All paths & model locations — edit here first    | inline below                  |
| `backend/main.py`        | FastAPI routes — add endpoints here              | `references/api-contracts.md` |
| `backend/rag.py`         | ChromaDB indexing & hybrid search                | `references/rag-internals.md` |
| `backend/llm_handler.py` | Template parsing, section filling, deduplication | `references/llm-prompts.md`   |
| `backend/extractor.py`   | PDF parsing heuristics, keyword extraction       | inline below                  |
| `backend/codegen.py`     | Protocol detection, C/H file generation          | `references/llm-prompts.md`   |

### `config.py` — key constants

```python
CHROMA_DB_PATH      = "chroma_db/"
REQUIREMENTS_PATH   = "requirements/"
GENERATED_CODE_PATH = "generated_code/"
TEMPLATES_PATH      = "templates/"
EMBEDDING_MODEL_DIR = "models/embedding/"
DOC_LLM_PATH        = "models/<gemma-model>.gguf"
CODE_LLM_PATH       = "models/<qwen-model>.gguf"
HOST                = "127.0.0.1"
PORT                = 8015
```

Always update `config.py` when adding new paths or models. Never hardcode paths in other files.

### `extractor.py` — heuristic thresholds

- `MIN_SEGMENT_WORDS = 8` — segments below this are skipped.
- `TECHNICAL_UNIT_PATTERNS` — regex list for units (MHz, V, ms…). Add new units here.
- `PROTOCOL_KEYWORDS` — set of known protocol names. Add new protocols here.
- `DIRECTIVE_WORDS = {"shall", "must", "will", "should"}` — triggers High priority.

---

## Debugging Guide

### LLM produces blank/truncated output

1. Check `llm_handler.py` — `max_tokens` may be too low for the section.
2. Check model path in `config.py` — `.gguf` file may have moved.
3. Run model standalone with `llama-cpp-python` REPL to isolate.

### ChromaDB query returns empty results

1. Verify `/scan` was called after adding new PDFs.
2. Check `chroma_db/` directory is not empty.
3. In `rag.py`, temporarily lower `n_results` to confirm any results exist.

### SSE stream disconnects mid-generation

1. Check uvicorn timeout settings — default is 60s, increase for large documents.
2. Frontend `EventSource` needs an `onerror` handler to reconnect.

### Code generation produces non-C output

1. Qwen model may have responded with prose. `codegen.py` wraps output in a C extractor — check the regex.
2. Add `FORCE_JSON=false` in the code prompt to avoid the model wrapping C in JSON.

### Traceability matrix is empty

1. Requirement keywords may be too sparse. Check `GET /keywords` — top 50 should contain domain terms.
2. Lower the shared-keyword threshold in `rag.py` from 2 to 1 temporarily.

---

## Extension Patterns

### Adding a new document type (e.g., ICD — Interface Control Document)

1. Create `templates/ICD.md` with `##`-prefixed section headings.
2. Add `"ICD"` to the `DocType` enum in `main.py`.
3. Add `ICD` to the chain order in `generate-chain-stream` if it belongs in the sequence.
4. No changes needed in `llm_handler.py` — it reads templates dynamically.

### Adding a new protocol to code generation

1. Add the protocol name string to `PROTOCOL_KEYWORDS` in `extractor.py`.
2. Add a detection pattern to `codegen.py` `detect_protocols()`.
3. Add a prompt variant in `references/llm-prompts.md` under the `## Code Generation Prompts` section.

### Swapping the document LLM

1. Download new `.gguf` to `models/`.
2. Update `DOC_LLM_PATH` in `config.py`.
3. Adjust `n_ctx` and `max_tokens` in `llm_handler.py` to match the new model's context window.
4. Test with `/generate-document-stream` on a small requirement set before running chains.

---

## Output Contracts

| Endpoint                    | Success shape                                                | Error shape                        |
| --------------------------- | ------------------------------------------------------------ | ---------------------------------- |
| `/scan`                     | `{ "status": "ok", "count": N }`                             | `{ "detail": "..." }` HTTP 400/500 |
| `/requirements`             | `[ { "id", "text", "keywords", "priority", "source_doc" } ]` | HTTP 500                           |
| `/keywords`                 | `[ { "keyword": str, "score": float } ]` (top 50)            | HTTP 500                           |
| `/generate-document-stream` | SSE text chunks + `[DONE]`                                   | `data: [ERROR] ...`                |
| `/generate-chain-stream`    | SSE with `[DOC_START:X]` / `[DOC_END:X]` markers             | `data: [ERROR] ...`                |
| `/generate-diagram`         | `{ "mermaid_syntax": str }`                                  | HTTP 500                           |
| `/generate-code`            | `{ "files": [ { "name", "content" } ] }`                     | HTTP 500                           |
| `/traceability`             | `{ "matrix": { REQ_ID: { upstream, downstream, peers } } }`  | HTTP 500                           |
