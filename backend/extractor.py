"""
extractor.py  —  ArchTech RAG v3
Fixes vs v2:
  • scan_folder() was broken for directory paths (returned empty [])
    — now recursively scans all PDFs, infers doc_type from filename
  • Added _infer_doc_type() helper
  • Added scan_file() for clarity
  • Cleaned up imports
"""

import pdfplumber
import json
import uuid
from pathlib import Path
import datetime
import yake
import re
import time

kw_extractor = yake.KeywordExtractor(lan="en", n=3, dedupLim=0.8, top=12, features=None)

TECH_UNITS = r'\b(V|W|A|mA|MHz|GHz|mm|cm|°C|%|bps|ms|μs)\b'
DIRECTIVES = r'\b(shall|must|will|should|required|mandatory|specifies|defines|complies|meets)\b'
PROTOCOLS   = {'i2c', 'spi', 'uart', 'pci', 'can', 'rs232', 'rs422', 'pcie', 'jtag',
               'adc', 'dac', 'ethernet', 'usart'}

# ─── Doc-type inference from filename ────────────────────────────────────────

_DOC_TYPE_MAP = [
    ("syrs",    "SyRS"),
    ("sysrs",   "SyRS"),
    ("hrs",     "HRS"),
    ("srs",     "SRS"),
    ("sdd",     "SDD"),
    ("techspec","TechSpec"),
    ("tech_spec","TechSpec"),
]

def _infer_doc_type(stem: str) -> str:
    s = stem.lower().replace("-", "").replace("_", "")
    for fragment, dtype in _DOC_TYPE_MAP:
        if fragment in s:
            return dtype
    return "TechSpec"


# ─── Filtering & keyword extraction ──────────────────────────────────────────

def is_technically_significant(text: str) -> bool:
    if len(text.strip()) < 25:
        return False
    lower = text.lower()
    if re.search(DIRECTIVES, lower):
        return True
    if re.search(r'\d+\s*' + TECH_UNITS, text, re.IGNORECASE):
        return True
    if any(p in lower for p in PROTOCOLS):
        return True
    return len(text) > 40


def extract_keywords(text: str):
    keywords = []
    lower = text.lower()
    for p in PROTOCOLS:
        if p in lower:
            keywords.append(p)
    try:
        raw = kw_extractor.extract_keywords(text)
        for kw, score in raw[:10]:
            clean = kw.lower().strip()
            if len(clean) > 3 and clean not in keywords:
                keywords.append(clean)
    except Exception:
        pass
    return list(dict.fromkeys(keywords))[:8]


# ─── Core extraction from a single PDF ───────────────────────────────────────

def extract_requirements(pdf_path: str, doc_type: str) -> list[dict]:
    """
    Extracts technically significant requirements from a single PDF file.

    Logic:
        1. Opens PDF using pdfplumber.
        2. Iterates through pages and extracts text.
        3. Splits text into segments (sentences).
        4. Filters segments using is_technically_significant().
        5. Extracts keywords using yake and protocol mapping.
        6. Assigns priority based on keywords like 'shall' or 'must'.

    Args:
        pdf_path (str): Path to the source PDF.
        doc_type (str): The document category (e.g., SyRS, HRS).

    Returns:
        list[dict]: List of requirement dictionaries with metadata.
    """
    requirements = []
    pdf_file = Path(pdf_path)
    start = time.time()
    print(f"🚀 Fast extraction started: {pdf_file.name}  [{doc_type}]")

    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page_num, page in enumerate(pdf.pages, 1):
                text = page.extract_text() or ""
                if not text:
                    continue

                segments = re.split(r'(?<=[.!?])\s+', text.replace('\n', ' '))
                page_count = 0

                for seg in segments:
                    seg = seg.strip()
                    if len(seg) < 25:
                        continue
                    if seg.lower().startswith(('page ', 'figure ', 'table ')):
                        continue

                    if is_technically_significant(seg):
                        req_id   = f"{doc_type[:3].upper()}-{uuid.uuid4().hex[:8]}"
                        keywords = extract_keywords(seg)
                        priority = "High" if re.search(r'\b(shall|must)\b', seg.lower()) else "Normal"

                        requirements.append({
                            "id":           req_id,
                            "type":         doc_type,
                            "priority":     priority,
                            "text":         seg,
                            "source":       pdf_file.name,
                            "page":         page_num,
                            "keywords":     keywords,
                            "extracted_at": datetime.datetime.now().isoformat(),
                        })
                        page_count += 1

                page.flush_cache()
                print(f"  Page {page_num}: {page_count} requirements")

        elapsed = time.time() - start
        print(f"✅ Extraction done in {elapsed:.1f}s | Total: {len(requirements)} requirements")
    except Exception as e:
        print(f"Extraction error: {e}")

    return requirements


# ─── Save helpers ─────────────────────────────────────────────────────────────

from config import REQ_DIR

def save_to_json(requirements: list, output_dir: str = None) -> list:
    out_path = Path(output_dir) if output_dir else REQ_DIR
    out_path.mkdir(exist_ok=True)
    saved = []
    for req in requirements:
        fpath = out_path / f"{req['id']}.json"
        with open(fpath, 'w', encoding='utf-8') as f:
            json.dump(req, f, indent=2)
        saved.append(req['id'])
    return saved


# ─── Public entry-point: scan a file OR a directory ──────────────────────────

def scan_file(file_path: str, doc_type: str = None) -> list:
    """Extract from a single PDF.  doc_type is inferred from filename if not given."""
    p = Path(file_path)
    dtype = doc_type or _infer_doc_type(p.stem)
    return extract_requirements(str(p), dtype)


def scan_folder(folder_path: str) -> list:
    """
    Scan a single PDF file or an entire directory (recursive).
    Returns aggregated list of all extracted requirements.
    """
    folder = Path(folder_path)
    all_reqs: list = []

    if folder.is_file():
        if folder.suffix.lower() == '.pdf':
            dtype = _infer_doc_type(folder.stem)
            return extract_requirements(str(folder), dtype)
        else:
            print(f"⚠️  Not a PDF: {folder}")
            return []

    if not folder.is_dir():
        print(f"⚠️  Path does not exist: {folder}")
        return []

    pdf_files = sorted(folder.rglob("*.pdf"))
    if not pdf_files:
        print(f"⚠️  No PDF files found under: {folder}")
        return []

    print(f"📂 Found {len(pdf_files)} PDF(s) in {folder}")
    for pdf in pdf_files:
        dtype = _infer_doc_type(pdf.stem)
        reqs  = extract_requirements(str(pdf), dtype)
        all_reqs.extend(reqs)

    print(f"📊 Grand total: {len(all_reqs)} requirements from {len(pdf_files)} file(s)")
    return all_reqs