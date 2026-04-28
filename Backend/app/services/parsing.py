from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pdfplumber


@dataclass
class ParsedSection:
    title: str
    content: str
    page_number: int


@dataclass
class ParsedDocument:
    source_path: str
    file_type: str
    full_text: str
    sections: list[ParsedSection]


HEADING_PATTERN = re.compile(
    r"^(?:\d+(?:\.\d+)*)?\s*[A-Z][A-Z0-9 /()&.,:-]{3,}$|^(?:\d+(?:\.\d+)+)\s+.+$"
)


def parse_document(path: str) -> ParsedDocument:
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        return _parse_pdf(file_path)
    if suffix == ".odt":
        return _parse_odt(file_path)
    if suffix == ".docx":
        return _parse_docx(file_path)
    if suffix in {".txt", ".md"}:
        return _parse_text(file_path)
    raise ValueError(f"Unsupported file type: {suffix}")


def _parse_pdf(file_path: Path) -> ParsedDocument:
    pages: list[tuple[int, str]] = []
    with pdfplumber.open(str(file_path)) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                pages.append((page_number, text))
    return _build_parsed_document(file_path, "pdf", pages)


def _parse_odt(file_path: Path) -> ParsedDocument:
    with zipfile.ZipFile(file_path) as archive:
        content_xml = archive.read("content.xml").decode("utf-8", errors="ignore")
    normalized = _xmlish_to_text(content_xml)
    return _build_parsed_document(file_path, "odt", [(1, normalized)])


def _parse_docx(file_path: Path) -> ParsedDocument:
    with zipfile.ZipFile(file_path) as archive:
        document_xml = archive.read("word/document.xml").decode("utf-8", errors="ignore")
    normalized = _xmlish_to_text(document_xml)
    return _build_parsed_document(file_path, "docx", [(1, normalized)])


def _parse_text(file_path: Path) -> ParsedDocument:
    text = file_path.read_text(encoding="utf-8", errors="ignore")
    return _build_parsed_document(file_path, file_path.suffix.lower().lstrip("."), [(1, text)])


def _xmlish_to_text(raw_xml: str) -> str:
    text = raw_xml
    text = re.sub(r"</(?:text:p|w:p)>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _build_parsed_document(file_path: Path, file_type: str, pages: list[tuple[int, str]]) -> ParsedDocument:
    full_text = "\n\n".join(text for _, text in pages).strip()
    sections = split_into_sections(pages)
    return ParsedDocument(
        source_path=str(file_path.resolve()),
        file_type=file_type,
        full_text=full_text,
        sections=sections,
    )


def split_into_sections(pages: list[tuple[int, str]]) -> list[ParsedSection]:
    sections: list[ParsedSection] = []
    current_title = "Overview"
    current_lines: list[str] = []
    current_page = pages[0][0] if pages else 1

    for page_number, text in pages:
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if HEADING_PATTERN.match(line):
                if current_lines:
                    sections.append(
                        ParsedSection(
                            title=current_title,
                            content="\n".join(current_lines).strip(),
                            page_number=current_page,
                        )
                    )
                current_title = line
                current_lines = []
                current_page = page_number
            else:
                current_lines.append(line)

    if current_lines:
        sections.append(
            ParsedSection(
                title=current_title,
                content="\n".join(current_lines).strip(),
                page_number=current_page,
            )
        )

    if not sections and pages:
        sections.append(ParsedSection(title="Overview", content=pages[0][1].strip(), page_number=1))
    return sections

