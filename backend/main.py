"""
main.py  —  ArchTech RAG v3 (Fixed)
Changes vs v3 original:
  • /scan — explicitly clears both the JSON requirements folder AND ChromaDB
    (rag.index_requirements() now drop-recreates the collection, so old data
    can never bleed into a new scan).
  • /generate-chain-stream — the final done=True sentinel from
    generate_document_sections() is filtered out before it reaches the client;
    only the explicit chain_phase_done + all_done events signal phase/chain end.
  • /generate-diagram — import 're' moved to module level (was inline before).
  • Minor: HTTPException import used correctly everywhere.
"""

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from pathlib import Path
from typing import Optional
import json, os, re

os.environ["TOKENIZERS_PARALLELISM"] = "false"

from extractor import extract_requirements, save_to_json, scan_folder
from rag import search_requirements, index_requirements
from llm_handler import (
    generate_document,
    generate_document_sections,
    extract_context_for_next,
    generate_mermaid_block,
    get_document_llm,
)
from codegen import process_requirement_to_code

from config import UPLOAD_DIR, REQ_DIR, CODE_DIR, API_HOST, API_PORT

app = FastAPI(
    title="ArchTech RAG",
    version="3.0",
    description="A local-first RAG system for aerospace/defense embedded systems documentation and code generation."
)

# ─── Chain order ──────────────────────────────────────────────────────────────
CHAIN_TYPES = ["SyRS", "HRS", "SRS", "SDD"]

# ─── Pydantic models ──────────────────────────────────────────────────────────

class ScanRequest(BaseModel):
    folder_path: str

class GenerateRequest(BaseModel):
    requirement_ids:  list[str]
    user_query:       str = ""
    template_type:    str = "SyRS"
    prev_doc_context: Optional[str] = ""

class ChainRequest(BaseModel):
    requirement_ids: list[str]
    user_query:      str = ""

class DiagramRequest(BaseModel):
    requirement_ids: list[str]
    diagram_heading: str = "System Block Diagram"

class CodeRequest(BaseModel):
    requirement_ids: list[str]

class TraceabilityRequest(BaseModel):
    requirement_ids: list[str] = []


# ─── Helper ───────────────────────────────────────────────────────────────────

def _load_selected(ids: list[str]) -> list[dict]:
    """
    Load requirement JSON data from disk based on a list of requirement IDs.

    Args:
        ids (list[str]): List of unique requirement IDs (e.g., ['SYR-123', 'HRS-456']).

    Returns:
        list[dict]: List of requirement dictionaries loaded from requirements/ folder.
                    Silently skips IDs that do not exist or are malformed.
    """
    out = []
    for rid in ids:
        f = REQ_DIR / f"{rid}.json"
        if f.exists():
            try:
                with open(f, encoding="utf-8") as fp:
                    out.append(json.load(fp))
            except Exception:
                pass
    return out


# ─── Routes ───────────────────────────────────────────────────────────────────

@app.post("/scan")
async def scan_directory(request: ScanRequest) -> dict:
    """
    Scans a PDF file or a directory containing multiple PDFs to extract requirements.

    Side Effects:
        1. DELETES all existing JSON files in the 'requirements/' directory.
        2. DROPS and RECREATES the 'requirements' collection in ChromaDB (via rag.index_requirements).
        3. Populates 'requirements/' with new JSON files.

    Args:
        request (ScanRequest): Contains 'folder_path' (absolute or relative).

    Returns:
        dict: Summary of extraction status, count of requirements, and list of IDs.
    """
    try:
        if not os.path.exists(request.folder_path):
            raise HTTPException(status_code=404, detail="Path does not exist.")

        # ── Clean old requirements from disk ──────────────────────────────────
        removed = 0
        for f in REQ_DIR.glob("*.json"):
            f.unlink()
            removed += 1
        if removed:
            print(f"🗑️  Removed {removed} old requirement JSON file(s).")

        # ── Extract new requirements ──────────────────────────────────────────
        reqs = scan_folder(request.folder_path)
        ids  = save_to_json(reqs)

        # ── Re-index (also clears ChromaDB via drop-recreate) ─────────────────
        index_requirements()

        return {"status": "success", "extracted_count": len(ids), "ids": ids}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/keywords")
def list_keywords():
    from rag import get_global_keywords
    return get_global_keywords()


@app.get("/requirements")
def list_requirements():
    results = []
    for jf in REQ_DIR.glob("*.json"):
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
            results.append({
                "id":       data["id"],
                "text":     data["text"],
                "type":     data["type"],
                "source":   data.get("source", "Unknown"),
                "page":     data.get("page", 0),
                "keywords": data.get("keywords", []),
                "priority": data.get("priority", "Normal"),
            })
        except Exception:
            pass
    return results


# ─── Single document (sync) ───────────────────────────────────────────────────

@app.post("/generate-document")
async def generate_doc(request: GenerateRequest) -> dict:
    """
    Synchronously generates a complete document (e.g., SyRS, HRS) based on selected requirements.

    Args:
        request (GenerateRequest): Contains requirement IDs, optional query, template type, and context.

    Returns:
        dict: Contains the full markdown content under the key "markdown".
    """
    selected = _load_selected(request.requirement_ids)
    md = generate_document(
        selected,
        request.user_query,
        request.template_type,
        request.prev_doc_context or "",
    )
    return {"markdown": md}


# ─── Single document streaming ────────────────────────────────────────────────

@app.post("/generate-document-stream")
async def generate_doc_stream(request: GenerateRequest):
    """SSE streaming — single document type."""
    selected = _load_selected(request.requirement_ids)

    def event_stream():
        for evt in generate_document_sections(
            selected,
            request.user_query,
            request.template_type,
            request.prev_doc_context or "",
        ):
            yield f"data: {json.dumps(evt)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control":     "no-cache",
            "X-Accel-Buffering": "no",
            "Connection":        "keep-alive",
        },
    )


# ─── Full document chain streaming ────────────────────────────────────────────

@app.post("/generate-chain-stream")
async def generate_chain_stream(request: ChainRequest) -> StreamingResponse:
    """
    Full document generation chain: SyRS → HRS → SRS → SDD with context handoff.
    Streams back individual sections as SSE events.

    Workflow:
        1. For each document type in CHAIN_TYPES:
           a. Fills sections using LLM and relevant requirements.
           b. Extracts summary context from the result.
           c. Passes context to the next document in the chain.
        2. Emits 'chain_phase_done' event after each document.
        3. Emits 'all_done' event when entire chain is complete.

    Args:
        request (ChainRequest): Selected requirement IDs and optional global user query.

    Returns:
        StreamingResponse: text/event-stream of JSON events.
    """
    selected = _load_selected(request.requirement_ids)

    def chain_stream():
        prev_context = ""

        for doc_type in CHAIN_TYPES:
            doc_md = ""

            for evt in generate_document_sections(
                selected,
                request.user_query,
                doc_type,
                prev_context,
            ):
                # ── Skip the internal sentinel; emit phase_done below instead ──
                if evt.get("done"):
                    continue

                evt["doc_type"] = doc_type
                doc_md += ("\n\n" if doc_md else "") + evt.get("content", "")
                yield f"data: {json.dumps(evt)}\n\n"

            # Context for next document (trim to 800 chars in extract_context_for_next)
            prev_context = extract_context_for_next(doc_md)

            # Signal that this phase is complete
            yield f"data: {json.dumps({'doc_type': doc_type, 'chain_phase_done': True, 'done': False})}\n\n"

        # Signal the entire chain is complete
        yield f"data: {json.dumps({'all_done': True, 'done': True})}\n\n"

    return StreamingResponse(
        chain_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control":     "no-cache",
            "X-Accel-Buffering": "no",
            "Connection":        "keep-alive",
        },
    )


# ─── Diagram endpoint ─────────────────────────────────────────────────────────

@app.post("/generate-diagram")
async def generate_diagram(request: DiagramRequest) -> dict:
    """
    Generates a Mermaid block diagram based on technical requirements.

    Logic:
        1. Loads selected requirement data.
        2. Calls LLM with a specialized Mermaid prompt.
        3. Sanitizes output to ensure compatibility with Mermaid.js.
        4. Provides a fallback diagram if LLM output is unparseable.

    Args:
        request (DiagramRequest): IDs of requirements to visualize and optional heading.

    Returns:
        dict: Contains 'mermaid' key with the raw Mermaid syntax.
    """
    try:
        selected = _load_selected(request.requirement_ids)
        llm      = get_document_llm()
        if not llm:
            return {"mermaid": "graph TD\nA[LLM not loaded] --> B[Check model path]"}

        block   = generate_mermaid_block(llm, request.diagram_heading, selected[:12])
        mermaid = re.sub(r"```mermaid\n?|```", "", block).strip()
        if not mermaid.startswith("graph"):
            mermaid = "graph TD\n" + mermaid
        return {"mermaid": mermaid}
    except Exception as exc:
        return {"mermaid": f"graph TD\nA[Error] --> B[\"{str(exc)[:60]}\"]"}


# ─── Code generation ──────────────────────────────────────────────────────────

@app.post("/generate-code")
async def generate_code(request: CodeRequest) -> dict:
    """
    Generates production-quality C header and source code for selected requirements.

    Logic:
        1. Detects communication protocols (e.g., UART, PCIe) within the requirement text.
        2. Generates a .h and .c file pair for EACH detected protocol using a specialized Code LLM.
        3. Persists generated files to the 'generated_code/' directory.

    Args:
        request (CodeRequest): List of requirement IDs to transform into code.

    Returns:
        dict: List of metadata for all generated files under the 'generated' key.
    """
    all_results = []
    for rid in request.requirement_ids:
        pairs = process_requirement_to_code(rid)
        all_results.extend(pairs)
    return {"generated": all_results}


# ─── Traceability ─────────────────────────────────────────────────────────────

@app.post("/traceability")
async def get_traceability_endpoint(request: TraceabilityRequest) -> dict:
    """
    Builds a traceability matrix showing relationships between requirements.

    Links are established based on shared keywords. The resulting matrix labels
    links as upstream, downstream, or peer based on the document hierarchy.

    Args:
        request (TraceabilityRequest): Optional subset of IDs. Defaults to all if empty.

    Returns:
        dict: The traceability matrix and statistical summary.
    """
    from rag import get_traceability
    return get_traceability(request.requirement_ids or None)


# ─── Local file browser ───────────────────────────────────────────────────────

@app.get("/browse-local")
def browse_local():
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.askopenfilename(
            title="Select TechSpec PDF",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")],
        )
        root.destroy()
        return {"path": path or ""}
    except Exception as exc:
        return {"path": "", "error": str(exc)}


# ─── Static frontend ──────────────────────────────────────────────────────────

app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    print("🚀 ArchTech RAG v3.0 (Fixed) — chained document generation active")
    uvicorn.run("main:app", host="127.0.0.1", port=8015, reload=False)