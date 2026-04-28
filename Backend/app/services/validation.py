from __future__ import annotations

import re

from .templates import parse_headings


def validate_document(
    doc_type: str,
    content: str,
    template_content: str,
    requirements: list[dict],
    style_guide_rules: dict,
) -> dict:
    issues: list[str] = []
    template_headings = {heading.text.lower() for heading in parse_headings(template_content)}
    doc_headings = {heading.text.lower() for heading in parse_headings(content)}

    missing_headings = sorted(template_headings - doc_headings)
    if missing_headings:
        issues.append(f"Missing template headings: {', '.join(missing_headings[:10])}")

    uncovered = []
    for requirement in requirements:
        req_tokens = _important_tokens(requirement["text"])
        if not req_tokens:
            continue
        overlap = len(req_tokens & _important_tokens(content))
        if overlap == 0:
            uncovered.append(requirement["id"])
    if uncovered:
        issues.append(f"Uncovered requirements detected: {', '.join(uncovered[:10])}")

    preferred = style_guide_rules.get("preferred_modal", "shall").lower()
    if preferred == "shall" and "shall" not in content.lower():
        issues.append("Preferred modal verb 'shall' is missing from the generated content.")

    forbidden_words = style_guide_rules.get("forbidden_words", [])
    bad_words = [word for word in forbidden_words if re.search(rf"\b{re.escape(word)}\b", content, re.IGNORECASE)]
    if bad_words:
        issues.append(f"Forbidden words found: {', '.join(bad_words)}")

    score = max(0, 100 - len(issues) * 20 - min(len(uncovered), 10) * 3)
    return {
        "doc_type": doc_type,
        "score": score,
        "issues": issues,
        "requirement_count": len(requirements),
        "template_heading_count": len(template_headings),
    }


def _important_tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_+-]{4,}", text.lower()))

