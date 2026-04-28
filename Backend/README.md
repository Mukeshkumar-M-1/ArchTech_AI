# Archtech v3 Backend

FastAPI backend for generating `SYRS`, `HRS`, `SRS`, and `SDD` from a new technical specification while reusing approved content from older project documents.

## What it does

- Ingests a new Tech Spec from `pdf`, `odt`, `docx`, `txt`, or `md`
- Imports old project folders as reusable reference material
- Stores templates and office style guides
- Extracts structured requirements from the Tech Spec
- Retrieves similar approved reference sections from past projects
- Generates draft `SYRS`, `HRS`, `SRS`, and `SDD` documents section by section
- Produces a traceability matrix from Tech Spec requirements to generated documents
- Validates coverage, template completeness, and requirement-writing style

## Folder layout

```text
Archtech_v3_backend/
  app/
  templates/
  style_guides/
  data/
  README.md
  requirements.txt
```

## Run

```bash
cd Archtech_v3_backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8013
```

## Main API flow

1. Import old reference projects:

```bash
curl -X POST http://127.0.0.1:8013/api/reference-projects/import-path \
  -H "Content-Type: application/json" \
  -d '{"folder_path":"../Dataset"}'
```

2. Create a project from a new Tech Spec:

```bash
curl -X POST http://127.0.0.1:8013/api/projects/import-techspec-path \
  -H "Content-Type: application/json" \
  -d '{"project_name":"NewDisplayUnit","file_path":"../MFD_Tech_Spec.pdf"}'
```

3. Generate documents:

```bash
curl -X POST http://127.0.0.1:8013/api/projects/<project_id>/generate \
  -H "Content-Type: application/json" \
  -d '{"doc_types":["SYRS","HRS","SRS","SDD"]}'
```

## Important notes

- The generator is designed to stay inside your template structure.
- If `OPENAI_API_KEY` is set, the backend can ask an LLM to refine section drafts.
- Without an API key, it still works using deterministic template filling and retrieval-based drafting.
- Final release documents should still go through human review.

