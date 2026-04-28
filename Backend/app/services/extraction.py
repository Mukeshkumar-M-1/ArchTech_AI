from __future__ import annotations

import re
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone

from .parsing import ParsedDocument, ParsedSection


KEYWORD_STOPWORDS = {
    "the", "and", "for", "with", "this", "that", "from", "shall", "must", "will",
    "system", "software", "hardware", "document", "requirements", "requirement",
}

CATEGORY_HINTS = {
    "interface": {"interface", "connector", "communication", "can", "uart", "spi", "i2c", "ethernet"},
    "hardware": {"processor", "power", "voltage", "board", "memory", "fpga", "adc", "temperature"},
    "software": {"software", "firmware", "application", "algorithm", "gui", "api", "service", "database"},
    "mechanical": {"dimension", "weight", "mounting", "material", "cooling", "enclosure"},
    "environmental": {"humidity", "shock", "vibration", "storage", "operating temperature", "environment"},
}


@dataclass
class ExtractedRequirement:
    id: str
    source_path: str
    section_title: str
    page_number: int
    category: str
    priority: str
    text: str
    keywords: list[str]
    created_at: str


def extract_requirements(project_id: str, parsed: ParsedDocument) -> list[ExtractedRequirement]:
    extracted: list[ExtractedRequirement] = []
    for section in parsed.sections:
        section_requirements = _requirements_from_section(project_id, parsed.source_path, section)
        extracted.extend(section_requirements)
    if not extracted:
        fallback = _fallback_requirement(project_id, parsed)
        if fallback:
            extracted.append(fallback)
    return extracted


def _requirements_from_section(project_id: str, source_path: str, section: ParsedSection) -> list[ExtractedRequirement]:
    text = section.content.replace("\r", " ")
    segments = re.split(r"(?<=[.!?])\s+|\n+", text)
    results: list[ExtractedRequirement] = []
    for segment in segments:
        sentence = normalize_sentence(segment)
        if len(sentence) < 30:
            continue
        if not _looks_requirement_like(sentence):
            continue
        category = classify_requirement(sentence, section.title)
        priority = "High" if re.search(r"\b(shall|must|required|mandatory)\b", sentence, re.IGNORECASE) else "Normal"
        results.append(
            ExtractedRequirement(
                id=f"{project_id}-{uuid.uuid4().hex[:8]}",
                source_path=source_path,
                section_title=section.title,
                page_number=section.page_number,
                category=category,
                priority=priority,
                text=sentence,
                keywords=extract_keywords(sentence),
                created_at=datetime.now(timezone.utc).isoformat(),
            )
        )
    return results


def _looks_requirement_like(text: str) -> bool:
    if re.search(r"\b(shall|must|required|mandatory|will|should)\b", text, re.IGNORECASE):
        return True
    if re.search(r"\b\d+\s*(V|A|W|MHz|GHz|ms|us|mm|kg|degC|C)\b", text, re.IGNORECASE):
        return True
    if re.search(r"\b(CAN|UART|SPI|I2C|Ethernet|RS232|RS422)\b", text, re.IGNORECASE):
        return True
    return len(text.split()) > 12


def normalize_sentence(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip(" -\t")
    return cleaned


def classify_requirement(text: str, section_title: str) -> str:
    lowered = f"{section_title} {text}".lower()
    for category, hints in CATEGORY_HINTS.items():
        if any(hint in lowered for hint in hints):
            return category
    return "system"


def extract_keywords(text: str, top_k: int = 8) -> list[str]:
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", text.lower())
    filtered = [token for token in tokens if token not in KEYWORD_STOPWORDS]
    return [word for word, _ in Counter(filtered).most_common(top_k)]


def _fallback_requirement(project_id: str, parsed: ParsedDocument) -> ExtractedRequirement | None:
    if not parsed.full_text.strip():
        return None
    snippet = normalize_sentence(parsed.full_text[:500])
    return ExtractedRequirement(
        id=f"{project_id}-{uuid.uuid4().hex[:8]}",
        source_path=parsed.source_path,
        section_title="Overview",
        page_number=1,
        category="system",
        priority="Normal",
        text=snippet,
        keywords=extract_keywords(snippet),
        created_at=datetime.now(timezone.utc).isoformat(),
    )

