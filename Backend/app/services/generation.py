from __future__ import annotations

import json
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from app.config import Settings
from app.database import Database, json_dumps

from .retrieval import score_similarity
from .templates import parse_headings
from .traceability import build_trace_links
from .validation import validate_document


@dataclass
class GenerationContext:
    project: dict
    requirements: list[dict]
    template_content: str
    template_name: str
    style_guide_name: str
    style_rules: dict
    additional_instructions: str
    reference_sections: list[dict]


class DocumentGenerator:
    def __init__(self, db: Database, settings: Settings):
        self.db = db
        self.settings = settings

    def generate(self, project_id: str, doc_types: list[str], template_name: str, style_guide_name: str, additional_instructions: str) -> list[dict]:
        project = self._get_project(project_id)
        requirements = self._get_requirements(project_id)
        style_rules = self._get_style_guide(style_guide_name)
        generated_docs: list[dict] = []

        for doc_type in doc_types:
            template_content = self._get_template(doc_type, template_name)
            reference_sections = self._find_references(doc_type, requirements)
            context = GenerationContext(
                project=project,
                requirements=requirements,
                template_content=template_content,
                template_name=template_name,
                style_guide_name=style_guide_name,
                style_rules=style_rules,
                additional_instructions=additional_instructions,
                reference_sections=reference_sections,
            )
            content = self._compose_document(doc_type, context)
            validation = validate_document(doc_type, content, template_content, requirements, style_rules)
            document_id = f"{doc_type.lower()}-{uuid.uuid4().hex[:10]}"

            self.db.execute(
                """
                INSERT INTO documents (id, project_id, doc_type, template_name, style_guide_name, content, validation_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    project_id,
                    doc_type,
                    template_name,
                    style_guide_name,
                    content,
                    json_dumps(validation),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

            trace_links = build_trace_links(project_id, document_id, content, requirements)
            if trace_links:
                self.db.executemany(
                    """
                    INSERT INTO trace_links (project_id, requirement_id, document_id, document_section, evidence_text, confidence)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            item["project_id"],
                            item["requirement_id"],
                            item["document_id"],
                            item["document_section"],
                            item["evidence_text"],
                            item["confidence"],
                        )
                        for item in trace_links
                    ],
                )

            generated_docs.append(
                {
                    "document_id": document_id,
                    "doc_type": doc_type,
                    "validation": validation,
                    "reference_count": len(reference_sections),
                    "content": content,
                }
            )
        return generated_docs

    def _compose_document(self, doc_type: str, context: GenerationContext) -> str:
        headings = parse_headings(context.template_content)
        rendered: list[str] = []
        for heading in headings:
            rendered.append(f"{'#' * heading.level} {heading.text}")
            rendered.append("")
            rendered.append(self._section_body(doc_type, heading.text, context))
            rendered.append("")

        if self.settings.openai_api_key:
            refined = self._try_llm_refinement(doc_type, context, "\n".join(rendered).strip())
            if refined:
                return refined
        return "\n".join(rendered).strip()

    def _section_body(self, doc_type: str, heading: str, context: GenerationContext) -> str:
        lowered = heading.lower()
        requirements = context.requirements
        grouped = _group_requirements(requirements)
        references = context.reference_sections

        if "introduction" in lowered or "purpose" in lowered:
            return (
                f"This {doc_type} is generated for **{context.project['name']}** based on the uploaded technical specification. "
                f"It follows the office template and reuses approved wording from earlier projects where relevant."
            )
        if "scope" in lowered:
            return (
                f"The scope of this document is limited to the requirements and constraints explicitly present in the source technical specification "
                f"located at `{context.project['source_file_path']}`. Unknown items are intentionally left for review rather than invented."
            )
        if "reference" in lowered:
            return _render_reference_table(context.project, references)
        if "acronym" in lowered or "abbreviation" in lowered or "definition" in lowered:
            return _render_glossary(requirements)
        if "overview" in lowered or "perspective" in lowered or "product functions" in lowered:
            return _render_overview(requirements, references)
        if "specification" in lowered and doc_type == "HRS":
            return _render_specs_table(grouped.get("hardware", []) or requirements[:10])
        if "system level requirements" in lowered or ("requirements" in lowered and doc_type == "SYRS"):
            return _render_requirement_table(requirements[:25], prefix=doc_type)
        if "software requirements" in lowered and doc_type in {"SYRS", "SRS"}:
            return _render_requirement_table(grouped.get("software", []) or requirements[:20], prefix=doc_type)
        if "hardware requirements" in lowered and doc_type in {"SYRS", "HRS"}:
            return _render_requirement_table(grouped.get("hardware", []) or requirements[:20], prefix=doc_type)
        if "external interface" in lowered or "communication" in lowered:
            return _render_requirement_table(grouped.get("interface", []) or requirements[:15], prefix=doc_type)
        if "mechanical" in lowered:
            return _render_requirement_table(grouped.get("mechanical", []) or requirements[:10], prefix=doc_type)
        if "environment" in lowered:
            return _render_requirement_table(grouped.get("environmental", []) or requirements[:10], prefix=doc_type)
        if "functional requirement" in lowered:
            return _render_requirement_table(grouped.get("software", []) or requirements[:20], prefix=doc_type)
        if "design and implementation constraints" in lowered:
            return _render_constraints_table(requirements)
        if "module decomposition" in lowered:
            return _render_module_decomposition(requirements)
        if "data decomposition" in lowered:
            return _render_data_decomposition(requirements)
        if "process decomposition" in lowered:
            return _render_process_decomposition(requirements)
        if "dependency" in lowered:
            return _render_dependencies(requirements)
        if "traceability" in lowered:
            return _render_traceability_summary(requirements)
        if "detailed design" in lowered or "detailed description" in lowered:
            return _render_detailed_description(requirements, references)

        return _render_generic_section(heading, requirements, references, context.additional_instructions)

    def _get_project(self, project_id: str) -> dict:
        row = self.db.fetchone("SELECT * FROM projects WHERE id = ?", (project_id,))
        if not row:
            raise ValueError(f"Project not found: {project_id}")
        return dict(row)

    def _get_requirements(self, project_id: str) -> list[dict]:
        return [dict(row) | {"keywords": json.loads(row["keywords_json"])} for row in self.db.fetchall("SELECT * FROM requirements WHERE project_id = ?", (project_id,))]

    def _get_template(self, doc_type: str, name: str) -> str:
        row = self.db.fetchone("SELECT content FROM templates WHERE doc_type = ? AND name = ?", (doc_type, name))
        if not row:
            row = self.db.fetchone("SELECT content FROM templates WHERE doc_type = ? AND is_default = 1", (doc_type,))
        if not row:
            raise ValueError(f"No template found for {doc_type}")
        return row["content"]

    def _get_style_guide(self, name: str) -> dict:
        row = self.db.fetchone("SELECT rules_json FROM style_guides WHERE name = ?", (name,))
        if not row:
            row = self.db.fetchone("SELECT rules_json FROM style_guides WHERE name = ?", (self.settings.default_style_guide,))
        if not row:
            return {"preferred_modal": "shall", "forbidden_words": ["maybe", "probably"]}
        return json.loads(row["rules_json"])

    def _find_references(self, doc_type: str, requirements: list[dict], limit: int = 8) -> list[dict]:
        candidates = [dict(row) | {"tags": json.loads(row["tags_json"])} for row in self.db.fetchall("SELECT * FROM reference_sections WHERE document_type = ?", (doc_type,))]
        project_query = " ".join(req["text"] for req in requirements[:20])
        project_keywords = [kw for req in requirements for kw in req["keywords"]][:20]
        scored = []
        for item in candidates:
            score = score_similarity(project_query, item["content"], project_keywords, item["tags"])
            if score > 0.1:
                scored.append((score, item))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in scored[:limit]]

    def _try_llm_refinement(self, doc_type: str, context: GenerationContext, draft: str) -> str | None:
        prompt = (
            "You are a senior systems and requirements engineer.\n"
            "Refine the following draft without changing the heading structure.\n"
            "Stay within the office standard, keep requirement statements explicit, and do not invent facts.\n\n"
            f"Document type: {doc_type}\n"
            f"Style rules: {json.dumps(context.style_rules)}\n"
            f"Additional instructions: {context.additional_instructions or 'None'}\n"
            f"Draft:\n{draft}\n"
        )
        payload = json.dumps(
            {
                "model": self.settings.openai_model,
                "messages": [
                    {"role": "system", "content": "You refine engineering documents and preserve markdown headings exactly."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.1,
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            url=f"{self.settings.openai_base_url}/chat/completions",
            data=payload,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.settings.openai_api_key}",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                body = json.loads(response.read().decode("utf-8"))
            return body["choices"][0]["message"]["content"].strip()
        except Exception:
            return None


def _group_requirements(requirements: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for item in requirements:
        grouped.setdefault(item["category"], []).append(item)
    return grouped


def _render_reference_table(project: dict, references: list[dict]) -> str:
    rows = [
        "| Source | Document Type | Section | Approval |",
        "|---|---|---|---|",
        f"| {project['source_file_path']} | Tech Spec | Uploaded source | current |",
    ]
    for item in references[:6]:
        rows.append(
            f"| {item['project_name']} | {item['document_type']} | {item['section_title']} | {item['approval_status']} |"
        )
    return "\n".join(rows)


def _render_glossary(requirements: list[dict]) -> str:
    glossary = {
        "SYRS": "System Requirements Specification",
        "HRS": "Hardware Requirements Specification",
        "SRS": "Software Requirements Specification",
        "SDD": "Software Design Document",
        "CAN": "Controller Area Network",
        "UART": "Universal Asynchronous Receiver/Transmitter",
        "SPI": "Serial Peripheral Interface",
    }
    rows = ["| Term | Meaning |", "|---|---|"]
    for key, value in glossary.items():
        rows.append(f"| {key} | {value} |")
    dynamic = sorted({kw.upper() for req in requirements for kw in req["keywords"] if len(kw) <= 8})[:10]
    for term in dynamic:
        if term not in glossary:
            rows.append(f"| {term} | Project-specific term extracted from source specification |")
    return "\n".join(rows)


def _render_overview(requirements: list[dict], references: list[dict]) -> str:
    high_priority = [req["text"] for req in requirements if req["priority"] == "High"][:5]
    lines = [
        "The product is described as a technical system composed of hardware, software, and external interfaces derived from the supplied Tech Spec.",
        "",
        "Key capabilities identified from the source:",
    ]
    for item in high_priority or [req["text"] for req in requirements[:5]]:
        lines.append(f"- {item}")
    if references:
        lines.extend(["", f"Relevant approved references were reused from {len(references)} historical sections."])
    return "\n".join(lines)


def _render_specs_table(requirements: list[dict]) -> str:
    rows = ["| Parameter | Specification |", "|---|---|"]
    for item in requirements[:10]:
        label = item["section_title"][:40].replace("|", "/")
        rows.append(f"| {label} | {item['text']} |")
    return "\n".join(rows)


def _render_requirement_table(requirements: list[dict], prefix: str) -> str:
    rows = ["| Requirement ID | Category | Priority | Statement |", "|---|---|---|---|"]
    for item in requirements[:25]:
        rows.append(f"| {item['id']} | {item['category']} | {item['priority']} | {item['text']} |")
    if len(rows) == 2:
        rows.append(f"| {prefix}-TBD-001 | system | Normal | Requirement detail shall be confirmed during review. |")
    return "\n".join(rows)


def _render_constraints_table(requirements: list[dict]) -> str:
    rows = ["| Constraint Type | Description | Impact |", "|---|---|---|"]
    for item in requirements[:10]:
        rows.append(f"| {item['category'].title()} | {item['text']} | Implementation shall comply with this constraint. |")
    return "\n".join(rows)


def _render_module_decomposition(requirements: list[dict]) -> str:
    rows = ["| Module ID | Module Name | Description | Sub-Modules |", "|---|---|---|---|"]
    for index, item in enumerate(requirements[:8], start=1):
        rows.append(
            f"| M{index:02d} | {item['category'].title()} Module | {item['text']} | To be finalized during design review |"
        )
    return "\n".join(rows)


def _render_data_decomposition(requirements: list[dict]) -> str:
    rows = ["| S.No. | Data Name | Input/Output | Data Description | Data Type | Source/Destination |", "|---|---|---|---|---|---|"]
    for index, item in enumerate(requirements[:8], start=1):
        rows.append(f"| {index} | Data_{index} | Input/Output | {item['text']} | Derived | Tech Spec / Module |")
    return "\n".join(rows)


def _render_process_decomposition(requirements: list[dict]) -> str:
    rows = ["| S.No. | Process Name | Description | Trigger | Frequency |", "|---|---|---|---|---|"]
    for index, item in enumerate(requirements[:8], start=1):
        rows.append(f"| {index} | Process_{index} | {item['text']} | System event | As required |")
    return "\n".join(rows)


def _render_dependencies(requirements: list[dict]) -> str:
    rows = ["| Source Module | Dependent Module | Dependency Type | Description | Resource Required |", "|---|---|---|---|---|"]
    for item in requirements[:8]:
        rows.append(f"| {item['category'].title()} | External/System | Uses | {item['text']} | Interface and configuration data |")
    return "\n".join(rows)


def _render_traceability_summary(requirements: list[dict]) -> str:
    rows = ["| Source Requirement | Trace Intent |", "|---|---|"]
    for item in requirements[:15]:
        rows.append(f"| {item['id']} | This requirement shall be traced into implementation and verification artifacts. |")
    return "\n".join(rows)


def _render_detailed_description(requirements: list[dict], references: list[dict]) -> str:
    lines = ["Detailed behavior extracted from the source specification and aligned with reusable approved sections:"]
    for item in requirements[:8]:
        lines.append(f"- {item['text']}")
    if references:
        lines.extend(["", "Reference-derived patterns considered during drafting:"])
        for ref in references[:4]:
            lines.append(f"- {ref['project_name']} / {ref['section_title']}: {ref['content'][:140]}...")
    return "\n".join(lines)


def _render_generic_section(heading: str, requirements: list[dict], references: list[dict], instructions: str) -> str:
    lines = [
        f"This section addresses **{heading}** using the uploaded technical specification and reusable approved material.",
    ]
    if requirements:
        lines.append("")
        lines.append(f"Primary source evidence: {requirements[0]['text']}")
    if references:
        lines.append(f"Reference support: {references[0]['project_name']} / {references[0]['section_title']}.")
    if instructions:
        lines.append(f"Additional generation note: {instructions}")
    return "\n".join(lines)

