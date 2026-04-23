# ArchTech RAG v3

ArchTech RAG v3 is a local-first Retrieval-Augmented Generation (RAG) platform specialized for aerospace and defense embedded systems. It automates the generation of technical documentation (SyRS, HRS, SRS, SDD) and C driver code from technical specifications.

## 🚀 Key Features
- **Local RAG Pipeline**: Secure, local indexing of PDFs using ChromaDB and SentenceTransformers.
- **Document Chain Generation**: Automated SyRS → HRS → SRS → SDD workflow with contextual consistency.
- **AI-Powered Code Generation**: Generates production-quality C header/source pairs for detected protocols (PCIe, UART, etc.).
- **Traceability Matrix**: Visualizes and tracks requirement relationships based on shared technical keywords.
- **Mermaid Integration**: Generates system diagrams and flowcharts automatically.

## 🛠️ Tech Stack
- **Backend**: FastAPI, Python 3.10+
- **LLM Engine**: `llama-cpp-python` (Gemma 3.4B for docs, Qwen 2.5 7B for code)
- **Vector DB**: ChromaDB
- **Frontend**: Vanilla HTML/JS/CSS (SPA)

## 📋 Getting Started

### 1. Installation
```bash
pip install -r requirements.txt
```

### 2. Model Setup
Ensure your models are placed in the `models/` directory as specified in `backend/config.py`.

### 3. Run the Application
```bash
python backend/main.py
```
The server will start at `http://127.0.0.1:8015`.

## 🤖 For AI Agents
If you are an AI assistant working on this codebase, please refer to [AGENT_MAP.md](AGENT_MAP.md) for a detailed architectural breakdown and navigation guide.
