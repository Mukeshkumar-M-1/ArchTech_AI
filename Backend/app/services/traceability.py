from __future__ import annotations

import re


def build_trace_links(project_id: str, document_id: str, document_text: str, requirements: list[dict]) -> list[dict]:
    sections = _split_sections(document_text)
    links: list[dict] = []
    for requirement in requirements:
        req_tokens = _tokens(requirement["text"])
        best_section = None
        best_overlap = 0
        for title, body in sections:
            overlap = len(req_tokens & _tokens(body))
            if overlap > best_overlap:
                best_overlap = overlap
                best_section = (title, body)
        if best_section and best_overlap > 0:
            title, body = best_section
            links.append(
                {
                    "project_id": project_id,
                    "requirement_id": requirement["id"],
                    "document_id": document_id,
                    "document_section": title,
                    "evidence_text": body[:240],
                    "confidence": min(0.99, 0.3 + best_overlap * 0.08),
                }
            )
    return links


def _split_sections(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    current_title = "Overview"
    current_body: list[str] = []
    for line in text.splitlines():
        heading = re.match(r"^(#{1,6})\s+(.*)$", line.strip())
        if heading:
            if current_body:
                sections.append((current_title, "\n".join(current_body).strip()))
            current_title = heading.group(2).strip()
            current_body = []
        else:
            current_body.append(line)
    if current_body:
        sections.append((current_title, "\n".join(current_body).strip()))
    return sections


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_+-]{4,}", text.lower()))

