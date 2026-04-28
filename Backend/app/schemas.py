from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


DocType = Literal["SYRS", "HRS", "SRS", "SDD"]


class HealthResponse(BaseModel):
    status: str


class PathImportRequest(BaseModel):
    folder_path: str
    project_name: str | None = None
    approval_status: str = "approved"


class ProjectPathImportRequest(BaseModel):
    project_name: str
    file_path: str
    description: str = ""


class GenerateDocumentsRequest(BaseModel):
    doc_types: list[DocType] = Field(default_factory=lambda: ["SYRS", "HRS", "SRS", "SDD"])
    template_name: str = "default"
    style_guide_name: str = "office_default"
    additional_instructions: str = ""


class TemplateUpsertRequest(BaseModel):
    doc_type: DocType
    name: str
    content: str
    is_default: bool = False


class StyleGuideUpsertRequest(BaseModel):
    name: str
    rules: dict

