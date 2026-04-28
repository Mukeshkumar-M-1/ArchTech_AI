# ArchTech Requirement Extraction Engine (v0.3)

A high-performance, asynchronous, agent-based pipeline for extracting structured requirements from technical documents (PDF, DOCX, ODT, TXT). Optimized for technical specifications that use implicit obligation language (embedded systems, defense, data platforms).

## 🚀 Key Features

- **Asynchronous Agent Architecture**: 8 specialized agents (Ingestion, Cleaning, Structuring, Extraction, Output, Validation, Review, Storage) running concurrently via `asyncio`.
- **Domain Intelligence**: Automatically probes document domain (e.g., embedded-systems, auth-web) to adapt filtering rules and confidence thresholds.
- **Implicit Obligation Detection**: Captures requirements that lack standard modal verbs (shall/must) but use technical action verbs or Key:Value patterns.
- **Real-time Observability**: Event-driven architecture with live console streaming and progress tracking.
- **Field Recovery**: Automated LLM-assisted recovery for missing `Actor`, `Action`, and `Component` fields.
- **API Stability**: Built-in rate-limiting, concurrency control, and exponential backoff for NVIDIA NIM / OpenAI providers.

## 🛠️ Architecture

The pipeline consists of 8 stages, each managed by a dedicated agent:

1.  **IngestionAgent**: Multi-format document parsing with parallel page processing.
2.  **CleaningAgent**: Domain-aware noise removal and sentence segmentation.
3.  **StructuringAgent**: Groups sentences into candidates with section context.
4.  **ExtractionAgent**: 3-layer extraction (Rule-based, NLP-based, and LLM-based gating).
5.  **OutputBuilderAgent**: Normalizes raw extraction into structured JSON models.
6.  **ValidationAgent**: Performs duplicate detection and LLM-assisted field recovery.
7.  **ReviewQueueAgent**: Identifies low-confidence requirements for human-in-the-loop review.
8.  **StorageAgent**: High-speed asynchronous persistence to SQLite.

## ⚙️ Setup

### 1. Prerequisites
- Python 3.11+
- NVIDIA NIM API Key (or OpenAI/Gemini)

### 2. Installation
```bash
# Clone the repository
git clone <repo-url>
cd ARCHTECH_REQ_ENGINE

# Install dependencies
pip install -r requirements.txt

# Download Spacy model
python -m spacy download en_core_web_sm
```

### 3. Configuration
Create a `.env` file in the root directory:
```env
LLM_PROVIDER="openai"
MODEL_NAME="meta/llama-3.1-405b-instruct"
OPENAI_BASE_URL="https://integrate.api.nvidia.com/v1"
OPENAI_API_KEY="your_api_key_here"
```

## 📖 Usage

### Ingest a Document
Extract requirements from a file and store them in the database:
```bash
python main.py ingest path/to/document.odt
```

### Dump Database to JSON
Export all extracted requirements to a structured JSON file:
```bash
python main.py db-dump --output results.json
```

### Run Demo
Test the pipeline with built-in sample text:
```bash
python main.py demo
```

## 📊 Domain Adaptation Logic

The system automatically detects three primary domains:
- **Embedded Systems**: Focuses on RTOS, hardware interfaces, and bootloaders.
- **Auth/Web**: Focuses on security, tokens, and sessions.
- **Data Platform**: Focuses on pipelines, latency, and throughput.

For documents with low "shall/must" counts, the engine automatically relaxes the `confidence_high` threshold (e.g., from 0.75 to 0.55) to ensure technical specifications are not rejected.

## 📜 License
Internal ArchTech Proprietary.
