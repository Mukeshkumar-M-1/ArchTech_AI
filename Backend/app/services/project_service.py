from __future__ import annotations

import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import UploadFile

from app.database import Database, json_dumps

from .extraction import extract_requirements
from .parsing import parse_document


DOC_TYPE_ALIASES = {
    "syrs": "SYRS",
    "hrs": "HRS",
    "srs": "SRS",
    "sdd": "SDD",
    "tech": "TECHSPEC",
    "spec": "TECHSPEC",
}


class ProjectService:
    def __init__(self, db: Database, storage_root: Path):
        self.db = db
        self.storage_root = storage_root
        self.storage_root.mkdir(parents=True, exist_ok=True)

    def import_reference_folder(self, folder_path: str, project_name: str | None, approval_status: str) -> dict:
        root = Path(folder_path).resolve()
        if not root.exists():
            raise FileNotFoundError(folder_path)

        imported = 0
        for file_path in root.rglob("*"):
            if not file_path.is_file():
                continue
            if file_path.suffix.lower() not in {".pdf", ".odt", ".docx", ".txt", ".md"}:
                continue
            document_type = detect_document_type(file_path)
            if document_type not in {"SYRS", "HRS", "SRS", "SDD"}:
                continue
            parsed = parse_document(str(file_path))
            ref_project_name = project_name or detect_project_name(file_path)
            for section in parsed.sections:
                if len(section.content.strip()) < 80:
                    continue
                section_id = f"ref-{uuid.uuid4().hex[:12]}"
                tags = infer_reference_tags(section.title, section.content, document_type)
                self.db.execute(
                    """
                    INSERT INTO reference_sections (id, project_name, document_type, section_title, source_path, content, tags_json, approval_status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        section_id,
                        ref_project_name,
                        document_type,
                        section.title,
                        str(file_path),
                        section.content,
                        json_dumps(tags),
                        approval_status,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                imported += 1
        return {"imported_sections": imported, "source_root": str(root)}

    def create_project_from_path(self, project_name: str, file_path: str, description: str = "") -> dict:
        source_path = Path(file_path).resolve()
        if not source_path.exists():
            raise FileNotFoundError(file_path)
        stored_path = self._copy_into_storage(source_path)
        return self._ingest_project(project_name, stored_path, description)

    async def create_project_from_upload(self, project_name: str, description: str, upload: UploadFile) -> dict:
        suffix = Path(upload.filename or "uploaded.bin").suffix.lower()
        destination = self.storage_root / "uploads" / f"{uuid.uuid4().hex}{suffix}"
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("wb") as output:
            shutil.copyfileobj(upload.file, output)
        return self._ingest_project(project_name, destination, description)

    def _copy_into_storage(self, source_path: Path) -> Path:
        destination = self.storage_root / "sources" / f"{uuid.uuid4().hex}{source_path.suffix.lower()}"
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, destination)
        return destination

    def _ingest_project(self, project_name: str, stored_path: Path, description: str) -> dict:
        project_id = f"prj-{uuid.uuid4().hex[:10]}"
        parsed = parse_document(str(stored_path))
        requirements = extract_requirements(project_id, parsed)
        created_at = datetime.now(timezone.utc).isoformat()
        self.db.execute(
            """
            INSERT INTO projects (id, name, description, source_file_path, source_file_type, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (project_id, project_name, description, str(stored_path), parsed.file_type, created_at),
        )
        self.db.executemany(
            """
            INSERT INTO requirements (id, project_id, source_path, section_title, page_number, category, priority, text, keywords_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    req.id,
                    project_id,
                    req.source_path,
                    req.section_title,
                    req.page_number,
                    req.category,
                    req.priority,
                    req.text,
                    json_dumps(req.keywords),
                    req.created_at,
                )
                for req in requirements
            ],
        )
        return {
            "project_id": project_id,
            "project_name": project_name,
            "stored_source_path": str(stored_path),
            "requirements_extracted": len(requirements),
        }


def detect_document_type(file_path: Path) -> str | None:
    lowered = str(file_path).lower()
    for key, value in DOC_TYPE_ALIASES.items():
        if key in lowered:
            return value
    return None


def detect_project_name(file_path: Path) -> str:
    for part in reversed(file_path.parts):
        if part.lower().startswith("project"):
            return part
    return file_path.parent.name


def infer_reference_tags(section_title: str, content: str, document_type: str) -> list[str]:
    joined = f"{document_type} {section_title} {content}".lower()
    tags = []
    for keyword in ["can", "uart", "spi", "i2c", "fpga", "power", "temperature", "interface", "diagnostic", "startup"]:
        if keyword in joined:
            tags.append(keyword)
    if not tags:
        tags.append(document_type.lower())
    return tags

