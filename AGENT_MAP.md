# ArchTech RAG v3: Agent Understanding Document

This document provides a comprehensive map of the **ArchTech RAG v3** system, designed to help AI agents understand the architecture, data flow, and key components of this RAG-based documentation and code generation platform.

## 🏗️ Project Architecture

ArchTech RAG v3 is a local-first RAG (Retrieval-Augmented Generation) system built for aerospace/defense embedded systems documentation. It follows a decoupled Backend/Frontend architecture.

### 📁 Core Directory Map

- **`backend/`**: Python logic (FastAPI, ChromaDB, LLM integration).
- **`frontend/`**: Single-file SPA (`index.html`) providing the UI.
- **`templates/`**: Markdown templates for standard documents (SyRS, HRS, SRS, SDD).
- **`requirements/`**: JSON storage for extracted technical requirements.
- **`generated_code/`**: C/H files generated from requirements.
- **`models/`**: Local storage for embedding and LLM models (.gguf).
- **`backend/config.py`**: Centralized configuration for paths, models, and API settings.
- **`chroma_db/`**: Persistent vector database storage.

---

## ⚙️ Backend Components

### 0. Configuration: `backend/config.py`
This is the **primary source of truth** for all filesystem paths and model locations. Agents should consult this file before making assumptions about where files are stored.

### 1. API Entry Point: `backend/main.py`
The FastAPI server exposes several key functional areas:
- **Scanning**: `/scan` recursively reads PDFs from a path, extracts requirements via `extractor.py`, saves them to `requirements/`, and triggers indexing in `rag.py`.
- **Retrieval**: `/keywords`, `/requirements`, and `/traceability` provide views into the indexed data.
- **Generation**:
    - `/generate-document-stream`: Streams a single document based on a template.
    - `/generate-chain-stream`: Streams a full chain (SyRS → HRS → SRS → SDD) with automated context handoff.
    - `/generate-diagram`: Generates Mermaid diagrams via LLM.
    - `/generate-code`: Generates C drivers for specific requirement IDs.

### 2. RAG & Indexing: `backend/rag.py`
- **Embedding Model**: `sentence-transformers` (stored in `models/embedding`).
- **Vector Store**: `ChromaDB`.
- **Search Logic**: Hybrid search combining vector similarity and keyword boosting.
- **Traceability**: Builds a matrix of related requirements based on shared keywords and document hierarchy (upstream/downstream/peer).

### 3. LLM Integration: `backend/llm_handler.py`
- **Engine**: `llama-cpp-python`.
- **Models**:
    - **Document Gen**: `Gemma-3-4B-IT` (Q4_K_M).
    - **Code Gen**: `Qwen2.5-7B-Instruct` (Q3_K_M).
- **Logic**:
    - **Template Parsing**: Splits Markdown templates into sections based on headings.
    - **Section Filling**: Fills sections by routing relevant requirements to the prompt.
    - **Deduplication**: Strips echoed headings from LLM output.
    - **Diagrams**: Sanitizes LLM-generated Mermaid syntax and provides keyword-based fallbacks.

### 4. Extraction Logic: `backend/extractor.py`
- **PDF Parsing**: `pdfplumber`.
- **Heuristics**: Identifies "technically significant" segments using technical units, directives (shall, must), and protocol keywords.
- **Keyword Extraction**: Uses `yake` + protocol-aware dictionary.
- **Priority**: Assigns "High" priority to requirements containing "shall" or "must".

### 5. Code Generation: `backend/codegen.py`
- **Detection**: Identifies multiple protocols (PCIe, UART, I2C, etc.) within a requirement.
- **Generation**: Uses the Code LLM to produce production-quality C header and source files.
- **Persistence**: Saves generated files to `generated_code/` with structured naming (`REQID_protocol.c`).

---

## 📡 API Reference

| Endpoint | Method | Payload | Description |
| :--- | :--- | :--- | :--- |
| `/scan` | POST | `{folder_path: str}` | Resets DB and extracts requirements from PDF(s). |
| `/requirements` | GET | - | Returns all extracted requirement metadata. |
| `/keywords` | GET | - | Returns top 50 technical keywords across all requirements. |
| `/generate-document-stream` | POST | `GenerateRequest` | SSE stream for a single document (SyRS, etc.). |
| `/generate-chain-stream` | POST | `ChainRequest` | SSE stream for the full SyRS → SDD chain. |
| `/generate-diagram` | POST | `DiagramRequest` | Returns raw Mermaid syntax for a set of requirements. |
| `/generate-code` | POST | `CodeRequest` | Generates C header/source files for selected IDs. |
| `/traceability` | POST | `TraceabilityRequest` | Returns matrix of upstream/downstream links. |

---

## 📑 Data Flow: The Generation Chain

The system supports a sequential document generation chain:
1.  **SyRS** (System Requirements)
2.  **HRS** (Hardware Requirements)
3.  **SRS** (Software Requirements)
4.  **SDD** (Software Design)

**Context Handoff**: Each document's summary/key specs are extracted and passed as `prev_doc_context` to the next document in the chain to ensure architectural consistency.

---

## 🛠️ Development & Execution
- **Host/Port**: `127.0.0.1:8015`
- **Main Command**: `python backend/main.py`
- **Dependency Notes**: Requires `llama-cpp-python` with appropriate hardware acceleration (CUDA recommended for Qwen).

## 💡 Important Rationale for Agents
- **Local-First**: No external API calls (except during setup if downloading models).
- **Hardened Prompts**: Prompt templates in `llm_handler.py` and `codegen.py` use `<|im_start|>` format and contain strict output rules to prevent hallucinations or prose chatter.
- **Traceability**: Always uses keyword-based linking; vector search is for discovery, but traceability is for auditability.

---

## 🚀 Future Roadmap: Modern Innovation
The project is moving towards a more interactive, agent-driven development experience:
- **Notion-like Editing**: Transitioning from static Markdown previews to interactive block-based editors (Tiptap/Editor.js).
- **Line-Based File Editing**: Implementing a "ReplacementChunk" protocol (using `diff-match-patch`) to allow AI agents to edit specific lines of generated code and documents with zero latency.
- **Smooth Rendering**: Integrating high-end animation libraries (GSAP) and modern UI components (Lucide/Tippy) for a premium dashboard feel.
