from __future__ import annotations

import json
import os
import sys

# Add the parent directory to sys.path so 'app' can be resolved when running directly
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI, File, HTTPException, UploadFile, Request

from app.config import get_settings
from app.database import Database
from app.schemas import (
    GenerateDocumentsRequest,
    HealthResponse,
    PathImportRequest,
    ProjectPathImportRequest,
    StyleGuideUpsertRequest,
    TemplateUpsertRequest,
)
from app.services.generation import DocumentGenerator
from app.services.project_service import ProjectService
from app.services.templates import seed_templates


settings = get_settings()
db = Database(settings.db_path)
project_service = ProjectService(db, settings.storage_root)
generator = DocumentGenerator(db, settings)

app = FastAPI(title="Archtech AI v3 Backend", version="3.0.0")

@app.middleware("http")
async def log_requests(request: Request, call_next):
    print(f"--> [BACKEND] Received {request.method} request to {request.url.path}")
    response = await call_next(request)
    print(f"<-- [BACKEND] Responded with status {response.status_code}")
    return response

@app.on_event("startup")
def startup() -> None:
    db.initialize()
    seed_templates(db, settings.template_root)
    settings.style_guide_root.mkdir(parents=True, exist_ok=True)
    db.execute(
        """
        INSERT OR IGNORE INTO style_guides (name, rules_json, created_at)
        VALUES (?, ?, datetime('now'))
        """,
        (
            settings.default_style_guide,
            json.dumps(
                {
                    "preferred_modal": "shall",
                    "forbidden_words": ["maybe", "probably", "approximately unless justified"],
                    "template_policy": "Keep the office heading structure unchanged.",
                    "unknown_fact_policy": "Mark uncertain values as TBD for review.",
                }
            ),
        ),
    )


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@app.get("/api/projects")
def list_projects() -> list[dict]:
    return [dict(row) for row in db.fetchall("SELECT * FROM projects ORDER BY created_at DESC")]


@app.get("/api/projects/{project_id}")
def get_project(project_id: str) -> dict:
    project = db.fetchone("SELECT * FROM projects WHERE id = ?", (project_id,))
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    requirements = [
        dict(row) | {"keywords": json.loads(row["keywords_json"])}
        for row in db.fetchall("SELECT * FROM requirements WHERE project_id = ?", (project_id,))
    ]
    documents = [
        dict(row) | {"validation": json.loads(row["validation_json"])}
        for row in db.fetchall("SELECT * FROM documents WHERE project_id = ?", (project_id,))
    ]
    return {"project": dict(project), "requirements": requirements, "documents": documents}


@app.get("/api/projects/{project_id}/documents")
def list_project_documents(project_id: str) -> list[dict]:
    project = db.fetchone("SELECT * FROM projects WHERE id = ?", (project_id,))
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return [
        dict(row) | {"validation": json.loads(row["validation_json"])}
        for row in db.fetchall("SELECT * FROM documents WHERE project_id = ? ORDER BY created_at DESC", (project_id,))
    ]


@app.get("/api/documents/{document_id}")
def get_document(document_id: str) -> dict:
    row = db.fetchone("SELECT * FROM documents WHERE id = ?", (document_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")
    return dict(row) | {"validation": json.loads(row["validation_json"])}


@app.post("/api/reference-projects/import-path")
def import_reference_path(request: PathImportRequest) -> dict:
    try:
        return project_service.import_reference_folder(request.folder_path, request.project_name, request.approval_status)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Reference folder not found")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/projects/import-techspec-path")
def import_techspec_path(request: ProjectPathImportRequest) -> dict:
    try:
        return project_service.create_project_from_path(request.project_name, request.file_path, request.description)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Tech Spec file not found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/projects/upload-techspec")
async def upload_techspec(project_name: str, description: str = "", file: UploadFile = File(...)) -> dict:
    try:
        return await project_service.create_project_from_upload(project_name, description, file)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/projects/{project_id}/generate")
def generate_documents(project_id: str, request: GenerateDocumentsRequest) -> dict:
    try:
        generated = generator.generate(
            project_id=project_id,
            doc_types=request.doc_types,
            template_name=request.template_name,
            style_guide_name=request.style_guide_name,
            additional_instructions=request.additional_instructions,
        )
        return {"project_id": project_id, "generated_documents": generated}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/projects/{project_id}/traceability")
def get_traceability(project_id: str) -> dict:
    project = db.fetchone("SELECT * FROM projects WHERE id = ?", (project_id,))
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    rows = [dict(row) for row in db.fetchall("SELECT * FROM trace_links WHERE project_id = ? ORDER BY confidence DESC", (project_id,))]
    return {"project_id": project_id, "trace_links": rows, "count": len(rows)}


@app.get("/api/templates")
def list_templates() -> list[dict]:
    return [dict(row) for row in db.fetchall("SELECT doc_type, name, is_default, created_at FROM templates ORDER BY doc_type, name")]


@app.post("/api/templates")
def upsert_template(request: TemplateUpsertRequest) -> dict:
    db.execute(
        """
        INSERT INTO templates (doc_type, name, content, is_default, created_at)
        VALUES (?, ?, ?, ?, datetime('now'))
        ON CONFLICT(doc_type, name) DO UPDATE SET
            content = excluded.content,
            is_default = excluded.is_default
        """,
        (request.doc_type, request.name, request.content, 1 if request.is_default else 0),
    )
    return {"status": "saved", "doc_type": request.doc_type, "name": request.name}


@app.get("/api/style-guides")
def list_style_guides() -> list[dict]:
    return [dict(row) | {"rules": json.loads(row["rules_json"])} for row in db.fetchall("SELECT * FROM style_guides ORDER BY name")]


@app.post("/api/style-guides")
def upsert_style_guide(request: StyleGuideUpsertRequest) -> dict:
    db.execute(
        """
        INSERT INTO style_guides (name, rules_json, created_at)
        VALUES (?, ?, datetime('now'))
        ON CONFLICT(name) DO UPDATE SET
            rules_json = excluded.rules_json
        """,
        (request.name, json.dumps(request.rules)),
    )
    return {"status": "saved", "name": request.name}


@app.get("/api/reference-sections")
def list_reference_sections(document_type: str | None = None) -> list[dict]:
    if document_type:
        rows = db.fetchall("SELECT * FROM reference_sections WHERE document_type = ? LIMIT 200", (document_type,))
    else:
        rows = db.fetchall("SELECT * FROM reference_sections LIMIT 200")
    return [dict(row) | {"tags": json.loads(row["tags_json"])} for row in rows]

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8013, reload=True)
