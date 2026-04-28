from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.database import Database


@dataclass
class TemplateHeading:
    level: int
    text: str


DEFAULT_TEMPLATE_MAP = {
    "SYRS": "SyRS_Template.md",
    "HRS": "HRS_Template.md",
    "SRS": "SRS_Template.md",
    "SDD": "SDD_Template.md",
}


def seed_templates(db: Database, template_root: Path) -> None:
    template_root.mkdir(parents=True, exist_ok=True)
    for doc_type, filename in DEFAULT_TEMPLATE_MAP.items():
        path = template_root / filename
        if not path.exists():
            continue
        exists = db.fetchone("SELECT 1 FROM templates WHERE doc_type = ? AND name = ?", (doc_type, "default"))
        if exists:
            continue
        db.execute(
            "INSERT INTO templates (doc_type, name, content, is_default, created_at) VALUES (?, ?, ?, ?, ?)",
            (doc_type, "default", path.read_text(encoding="utf-8"), 1, datetime.now(timezone.utc).isoformat()),
        )


def parse_headings(template_content: str) -> list[TemplateHeading]:
    headings: list[TemplateHeading] = []
    for line in template_content.splitlines():
        match = re.match(r"^(#{1,6})\s+(.*)$", line.strip())
        if match:
            headings.append(TemplateHeading(level=len(match.group(1)), text=match.group(2).strip()))
    return headings

