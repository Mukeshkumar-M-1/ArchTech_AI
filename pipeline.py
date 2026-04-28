"""
Async Requirement Extraction Agent — Pipeline
=============================================
All 8 stages reimplemented as async agents:

  Stage 1  IngestionAgent       — async file I/O, parallel page parsing
  Stage 2  CleaningAgent        — async sentence segmentation
  Stage 3  StructuringAgent     — async candidate building
  Stage 4  ExtractionAgent      — async 3-layer extraction with asyncio.gather
  Stage 5  OutputBuilderAgent   — async normalization
  Stage 6  ValidationAgent      — async duplicate/conflict + parallel LLM calls
  Stage 7  ReviewQueueAgent     — async queue building
  Stage 8  StorageAgent         — async SQLite writes via run_in_executor

All agents:
  • Emit structured AgentEvents for observability
  • Accept an optional event_callback: AgentEventCallback
  • Never block the event loop (run_in_executor for sync I/O)
  • Use asyncio.Semaphore for LLM call concurrency control
  • Support asyncio.TaskGroup (Python 3.11+) with gather fallback
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import sqlite3
from functools import partial
from pathlib import Path
from typing import Any, Callable, Coroutine, Dict, List, Optional, Set, Tuple

import numpy as np

from config import CONFIG, PRIORITY_KEYWORDS, REQUIREMENT_KEYWORDS, PipelineConfig
from image_preprocessor import preprocess_for_ocr
from llm_client import AsyncMockLLMClient, BaseAsyncLLMClient, get_async_llm_client
from models import (
    Actor,
    AgentEvent,
    AgentEventCallback,
    AgentEventType,
    BlockType,
    Component,
    ExtractedRequirement,
    ExtractionSignals,
    FileType,
    Priority,
    RawBlock,
    RequirementType,
    ReviewAction,
    ReviewQueueItem,
    SentenceObject,
    Status,
    StructuredCandidate,
    auto_increment_id,
    generate_req_id,
)

logger = logging.getLogger(__name__)

# ─── optional dependencies ────────────────────────────────────────────────────
try:
    import spacy
    SPACY_AVAILABLE = True
except ImportError:
    SPACY_AVAILABLE = False
    logger.warning("spaCy not installed. NLP classifier will use heuristics.")

try:
    from sentence_transformers import SentenceTransformer
    ST_AVAILABLE = True
except ImportError:
    ST_AVAILABLE = False
    logger.warning("sentence-transformers not installed. Duplicate detection will use basic similarity.")

try:
    import pytesseract
    from PIL import Image
    TESSERACT_AVAILABLE = True
except ImportError:
    TESSERACT_AVAILABLE = False

try:
    from pdf2image import convert_from_path
    PDF2IMAGE_AVAILABLE = True
except ImportError:
    PDF2IMAGE_AVAILABLE = False

try:
    import docx as python_docx
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False

try:
    import PyPDF2
    PYPDF2_AVAILABLE = True
except ImportError:
    PYPDF2_AVAILABLE = False

try:
    from odf import opendocument
    from odf.text import P
    ODFPY_AVAILABLE = True
except ImportError:
    ODFPY_AVAILABLE = False

try:
    import openpyxl
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False

try:
    import xlrd
    XLRD_AVAILABLE = True
except ImportError:
    XLRD_AVAILABLE = False


# =============================================================================
# BASE AGENT
# =============================================================================

class BaseAgent:
    """
    Base class for all pipeline agents.
    Provides event emission helpers and executor access for sync I/O.
    """

    STAGE_NAME: str = "base"

    def __init__(
        self,
        config: PipelineConfig = CONFIG,
        event_callback: Optional[AgentEventCallback] = None,
    ):
        self.config = config
        self._event_callback = event_callback
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    async def _emit(
        self,
        event_type: AgentEventType,
        message: str,
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Emit a structured event to the registered callback (if any)."""
        if self._event_callback:
            event = AgentEvent(
                event_type=event_type,
                stage=self.STAGE_NAME,
                message=message,
                data=data or {},
            )
            await self._event_callback(event)

    async def _run_sync(self, func: Callable, *args, **kwargs) -> Any:
        """Run a blocking sync function in the default executor (thread pool)."""
        loop = asyncio.get_running_loop()
        fn = partial(func, *args, **kwargs)
        return await loop.run_in_executor(None, fn)


# =============================================================================
# QUALITY FILTER (shared utility, unchanged logic)
# =============================================================================

class QualityFilter:
    """Precision-first heuristic pre-filter — removes junk before extraction."""

    TECH_TERMS: Set[str] = {
        "gpu", "cpu", "dla", "pva", "isp", "som", "pmic", "rtk", "lwir",
        "eo", "ir", "imu", "ffc", "flash", "ram", "rom", "adc", "dac",
        "gpio", "i2c", "spi", "uart", "can", "usb", "hdmi", "mipi",
        "csi", "dsi", "gmsl", "pcie", "nvme", "emmc", "sd", "ddr",
        "bom", "pcb", "emc", "emi", "rf", "fhss", "ofdm", "qam",
        "tls", "gdpr", "soc2", "iso", "api", "ui", "ux", "db",
    }
    HEADER_WORDS: Set[str] = {
        "component", "model", "specs", "specification", "qty", "quantity",
        "parameter", "value", "notes", "part", "number", "production",
        "resolution", "frame", "rate", "interface", "power", "voltage",
        "capacity", "weight", "energy", "input", "output", "frequency",
        "modulation", "sensitivity", "compression", "latency", "cells",
    }
    OBLIGATION_WORDS: Set[str] = {
        "shall", "must", "should", "will", "required", "mandatory",
        "provide", "support", "ensure", "maintain", "detect", "classify",
        "track", "encrypt", "authenticate", "operate", "execute", "trigger",
        "store", "transmit", "receive", "process", "handle", "manage",
        "control", "monitor", "log", "report", "alert", "notify",
        "verify", "validate", "lock", "unlock", "timeout", "restrict",
        "allow", "deny", "backup", "recover", "failover", "secure",
    }
    MODAL_VERBS: Set[str] = {"shall", "must", "should", "will"}
    CAPABILITY_WORDS: Set[str] = {
        "allows", "enables", "provides", "supports", "includes", "uses",
        "runs", "operates", "features", "contains", "offers", "delivers",
    }
    CALCULATION_RE = re.compile(
        r"="
        r"|^~?\d+(\.\d+)?\s*(oz|mm|kg|Wh|W|V|A|Hz|Mbps|kbps|ms|fps|°C|dBm|dBi|TOPS|GB|MB|MP|mAh|km|m|cm|in|ft)$"
        r"|^[\d\W]+$|^[A-Z]{1,5}$|^[=-~\u2013\u2014]+$"
    )
    LABEL_VALUE_RE = re.compile(r"^[A-Za-z\s]+[:\|\t]\s*\S+$")
    DESCRIPTIVE_PREFIXES: Tuple = (
        "why ", "how ", "what ", "this ", "the ", "a ", "an ",
        "for example", "e.g.", "i.e.", "note:", "see ", "refer to",
        "figure", "table", "diagram",
    )

    @classmethod
    def should_keep(
        cls,
        text: str,
        block_type: BlockType = BlockType.PARAGRAPH,
        min_words: int = 5,
        min_chars: int = 25,
    ) -> bool:
        text = text.strip()
        if not text:
            return False
        text_lower = text.lower()
        words = text.split()
        word_count = len(words)

        if word_count < min_words or len(text) < min_chars:
            return False
        if word_count == 1 and words[0].lower().rstrip(":,.;!") not in cls.OBLIGATION_WORDS:
            return False

        first_word = words[0].lower().rstrip(":,.;!")
        if first_word in cls.HEADER_WORDS and word_count < 8:
            if not any(w in text_lower for w in cls.OBLIGATION_WORDS):
                return False

        if cls.CALCULATION_RE.search(text) and not any(w in text_lower for w in cls.OBLIGATION_WORDS):
            return False
        if cls.LABEL_VALUE_RE.match(text) and word_count < 10:
            if not any(w in text_lower for w in cls.OBLIGATION_WORDS):
                return False

        for prefix in cls.DESCRIPTIVE_PREFIXES:
            if text_lower.startswith(prefix):
                if not any(w in text_lower for w in ["shall", "must", "should", "will", "required"]):
                    return False
                break

        if not any(w in text_lower for w in cls.OBLIGATION_WORDS):
            return False

        has_modal = any(w in text_lower for w in cls.MODAL_VERBS)
        if not has_modal:
            if word_count < 10:
                return False
            if any(w in text_lower for w in cls.CAPABILITY_WORDS) and word_count < 15:
                return False

        if block_type == BlockType.TABLE and not has_modal and word_count < 10:
            return False

        return True


# =============================================================================
# STAGE 1 — INGESTION AGENT
# =============================================================================

class IngestionAgent(BaseAgent):
    """
    Async agent: detect file type, extract raw blocks.
    PDF page parsing runs concurrently via asyncio.gather.
    All blocking file I/O runs in executor threads.
    """

    STAGE_NAME = "ingestion"

    async def run(self, file_path: str) -> List[RawBlock]:
        await self._emit(AgentEventType.STAGE_START, f"Ingesting: {file_path}")
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        file_type = self._detect_type(path)
        logger.info("Stage 1: %s → %s", file_path, file_type.name)

        dispatcher = {
            FileType.PDF:   self._parse_pdf,
            FileType.DOCX:  self._parse_docx,
            FileType.ODT:   self._parse_odt,
            FileType.TXT:   self._parse_txt,
            FileType.MD:    self._parse_md,
            FileType.EXCEL: self._parse_excel,
            FileType.CSV:   self._parse_csv,
        }
        if file_type not in dispatcher:
            raise ValueError(f"Unsupported file type: {path.suffix}")

        blocks = await dispatcher[file_type](path)

        await self._emit(
            AgentEventType.STAGE_COMPLETE,
            f"Ingested {len(blocks)} blocks",
            {"blocks": len(blocks), "file_type": file_type.name},
        )
        return blocks

    def _detect_type(self, path: Path) -> FileType:
        ext = path.suffix.lower()
        return {
            ".pdf": FileType.PDF, ".docx": FileType.DOCX, ".odt": FileType.ODT,
            ".txt": FileType.TXT, ".rst": FileType.TXT, ".md": FileType.MD,
            ".xlsx": FileType.EXCEL, ".xls": FileType.EXCEL, ".csv": FileType.CSV,
        }.get(ext, FileType.UNKNOWN)

    async def _parse_pdf(self, path: Path) -> List[RawBlock]:
        """Parse each PDF page concurrently."""
        if not PYPDF2_AVAILABLE:
            raise RuntimeError("PyPDF2 required: pip install PyPDF2")

        def _read_pages():
            with open(path, "rb") as f:
                reader = PyPDF2.PdfReader(f)
                return [(i + 1, page.extract_text() or "") for i, page in enumerate(reader.pages)]

        pages = await self._run_sync(_read_pages)

        async def _process_page(page_num: int, text: str) -> Optional[RawBlock]:
            needs_ocr = (
                len(text.strip()) < self.config.min_text_length_threshold
                and self.config.ocr_enabled
            )
            if needs_ocr:
                text = await self._run_ocr(path, page_num)
            if not text.strip():
                return None
            return RawBlock(
                raw_text=text,
                page_number=page_num,
                source_file=str(path),
                block_type=BlockType.PARAGRAPH,
                metadata={"pdf_page": page_num, "ocr_used": needs_ocr},
            )

        # All pages processed concurrently
        tasks = [_process_page(pnum, txt) for pnum, txt in pages]
        results = await asyncio.gather(*tasks)
        return [r for r in results if r is not None]

    async def _run_ocr(self, file_path: Path, page_num: int) -> str:
        """Run OCR in executor so it never blocks the event loop."""
        if not (TESSERACT_AVAILABLE and PDF2IMAGE_AVAILABLE):
            return ""

        def _do_ocr():
            images = convert_from_path(
                str(file_path), dpi=self.config.ocr_dpi,
                first_page=page_num, last_page=page_num,
                fmt="png", grayscale=True,
            )
            if not images:
                return ""
            img = preprocess_for_ocr(images[0])
            return pytesseract.image_to_string(img, config=r"--oem 3 --psm 6 -l eng").strip()

        try:
            return await self._run_sync(_do_ocr)
        except Exception as exc:
            logger.error("OCR failed on page %d: %s", page_num, exc)
            return ""

    async def _parse_docx(self, path: Path) -> List[RawBlock]:
        if not DOCX_AVAILABLE:
            raise RuntimeError("python-docx required: pip install python-docx")

        def _read():
            doc = python_docx.Document(str(path))
            blocks = []
            for i, para in enumerate(doc.paragraphs):
                text = para.text.strip()
                if not text:
                    continue
                style = para.style.name.lower() if para.style else ""
                btype = BlockType.HEADING if "heading" in style else BlockType.PARAGRAPH
                blocks.append(RawBlock(raw_text=text, source_file=str(path), block_type=btype,
                                       metadata={"docx_para_index": i, "style": style}))
            for tidx, table in enumerate(doc.tables, 1):
                for ridx, row in enumerate(table.rows):
                    row_text = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                    if row_text:
                        blocks.append(RawBlock(raw_text=row_text, source_file=str(path),
                                               block_type=BlockType.TABLE,
                                               metadata={"table_index": tidx, "row_index": ridx}))
            return blocks

        return await self._run_sync(_read)

    async def _parse_txt(self, path: Path) -> List[RawBlock]:
        text = await self._run_sync(path.read_text, encoding="utf-8", errors="ignore")
        return [RawBlock(raw_text=text, source_file=str(path), block_type=BlockType.PARAGRAPH)]

    async def _parse_md(self, path: Path) -> List[RawBlock]:
        text = await self._run_sync(path.read_text, encoding="utf-8", errors="ignore")
        blocks = []
        for line in text.splitlines():
            line = line.rstrip()
            if not line:
                continue
            btype = BlockType.HEADING if line.startswith("#") else BlockType.PARAGRAPH
            blocks.append(RawBlock(raw_text=line, source_file=str(path),
                                   block_type=btype, metadata={"md_line": True}))
        return blocks

    async def _parse_odt(self, path: Path) -> List[RawBlock]:
        if not ODFPY_AVAILABLE:
            raise RuntimeError("odfpy required: pip install odfpy")

        def _read():
            doc = opendocument.load(str(path))
            blocks = []
            for elem in doc.text.getElementsByType(P):
                text = re.sub(r"<[^>]+>", "", str(elem)).strip()
                if text:
                    blocks.append(RawBlock(raw_text=text, source_file=str(path),
                                           block_type=BlockType.PARAGRAPH))
            return blocks

        return await self._run_sync(_read)

    async def _parse_excel(self, path: Path) -> List[RawBlock]:
        ext = path.suffix.lower()

        def _read():
            blocks = []
            if ext == ".xlsx":
                if not OPENPYXL_AVAILABLE:
                    raise RuntimeError("openpyxl required: pip install openpyxl")
                wb = openpyxl.load_workbook(str(path), data_only=True)
                for sname in wb.sheetnames:
                    for row in wb[sname].iter_rows(values_only=True):
                        row_text = " | ".join(str(c) for c in row if c is not None)
                        if row_text.strip():
                            blocks.append(RawBlock(raw_text=row_text, source_file=str(path),
                                                   block_type=BlockType.TABLE,
                                                   metadata={"sheet": sname}))
            elif ext == ".xls":
                if not XLRD_AVAILABLE:
                    raise RuntimeError("xlrd required: pip install xlrd")
                wb = xlrd.open_workbook(str(path))
                for si in range(wb.nsheets):
                    sheet = wb.sheet_by_index(si)
                    for ri in range(sheet.nrows):
                        row_text = " | ".join(str(c) for c in sheet.row_values(ri) if str(c).strip())
                        if row_text.strip():
                            blocks.append(RawBlock(raw_text=row_text, source_file=str(path),
                                                   block_type=BlockType.TABLE,
                                                   metadata={"sheet": sheet.name}))
            return blocks

        return await self._run_sync(_read)

    async def _parse_csv(self, path: Path) -> List[RawBlock]:
        import csv

        def _read():
            blocks = []
            with open(path, "r", encoding="utf-8", errors="ignore", newline="") as f:
                for row in csv.reader(f):
                    row_text = " | ".join(c.strip() for c in row if c.strip())
                    if row_text:
                        blocks.append(RawBlock(raw_text=row_text, source_file=str(path),
                                               block_type=BlockType.TABLE))
            return blocks

        return await self._run_sync(_read)


# =============================================================================
# STAGE 2 — CLEANING AGENT
# =============================================================================

class CleaningAgent(BaseAgent):
    """Async agent: normalize text, segment into sentences, apply quality filter."""

    STAGE_NAME = "cleaning"

    HEADER_FOOTER_RE = re.compile(r"^(Page\s+\d+\s+of\s+\d+|\d+|\s*Confidential\s*)$", re.IGNORECASE)
    PAGE_NUMBER_RE = re.compile(r"^\s*\d+\s*$")
    BROKEN_ID_RE = re.compile(r"(REQ|SYS)\s*[-—]\s*(\d+)")

    def __init__(self, config: PipelineConfig = CONFIG, event_callback: Optional[AgentEventCallback] = None):
        super().__init__(config, event_callback)
        self._nlp = None
        if SPACY_AVAILABLE:
            try:
                self._nlp = spacy.load(config.spacy_model)
            except OSError:
                logger.warning("spaCy model '%s' not found.", config.spacy_model)

    async def run(self, blocks: List[RawBlock]) -> List[SentenceObject]:
        await self._emit(AgentEventType.STAGE_START, f"Cleaning {len(blocks)} blocks")

        # Clean all blocks concurrently (CPU-bound but lightweight)
        async def _process_block(block: RawBlock) -> List[SentenceObject]:
            cleaned = self._clean(block.raw_text)
            if not cleaned.strip():
                return []
            segs = await self._run_sync(self._segment, cleaned)
            return [
                SentenceObject(
                    cleaned_text=seg,
                    original_text=block.raw_text,
                    page_number=block.page_number,
                    source_file=block.source_file,
                    block_type=block.block_type,
                    parent_block_metadata=block.metadata,
                )
                for seg in segs
            ]

        results = await asyncio.gather(*[_process_block(b) for b in blocks])
        all_sentences: List[SentenceObject] = [s for batch in results for s in batch]

        # Apply quality filter
        filtered = [
            s for s in all_sentences
            if QualityFilter.should_keep(
                s.cleaned_text, block_type=s.block_type,
                min_words=self.config.min_requirement_words,
                min_chars=self.config.min_requirement_chars,
            )
        ]

        await self._emit(
            AgentEventType.STAGE_COMPLETE,
            f"Cleaned: {len(filtered)}/{len(all_sentences)} sentences kept",
            {"total": len(all_sentences), "kept": len(filtered)},
        )
        return filtered

    def _clean(self, text: str) -> str:
        lines = [
            l for l in text.splitlines()
            if not self.HEADER_FOOTER_RE.match(l.strip())
            and not self.PAGE_NUMBER_RE.match(l.strip())
        ]
        text = "\n".join(lines)
        if self.config.normalize_keywords:
            text = re.sub(r"\bSYS\s+SHALL\b", "system shall", text, flags=re.IGNORECASE)
            text = re.sub(r"\bMUST\s+NOT\b", "must not", text, flags=re.IGNORECASE)
        if self.config.fix_broken_ids:
            text = self.BROKEN_ID_RE.sub(r"\1-\2", text)
        return re.sub(r"\s+", " ", text).strip()

    def _segment(self, text: str) -> List[str]:
        if self._nlp:
            doc = self._nlp(text)
            return [s.text.strip() for s in doc.sents if s.text.strip()]
        blocks = re.split(r"\n\s*\n", text)
        sentences = []
        for block in blocks:
            block = block.strip()
            if block:
                for part in re.split(r"(?<=[.!?])\s+", block):
                    if part.strip():
                        sentences.append(part.strip())
        return sentences


# =============================================================================
# STAGE 3 — STRUCTURING AGENT
# =============================================================================

class StructuringAgent(BaseAgent):
    """Async agent: assign document sections, produce StructuredCandidates."""

    STAGE_NAME = "structuring"

    HEADING_RE = re.compile(r"^(\d+(?:\.\d+)*)(?:\s+)?(.+?)(?:\s*[=\-~]+)?$")

    async def run(self, sentences: List[SentenceObject]) -> List[StructuredCandidate]:
        await self._emit(AgentEventType.STAGE_START, f"Structuring {len(sentences)} sentences")

        # Section tracking must be sequential (document order matters)
        candidates: List[StructuredCandidate] = []
        h1 = h2 = h3 = None

        for sent in sentences:
            is_heading = sent.block_type == BlockType.HEADING or bool(self.HEADING_RE.match(sent.cleaned_text))
            if is_heading:
                if re.match(r"^[=\-~#*]+$", sent.cleaned_text.strip()):
                    continue
                match = self.HEADING_RE.match(sent.cleaned_text)
                if match:
                    num, title = match.groups()
                    depth = num.count(".")
                    title = title.strip()
                    if depth == 0:
                        h1, h2, h3 = title, None, None
                    elif depth == 1:
                        h2, h3 = title, None
                    else:
                        h3 = title
                else:
                    h2, h3 = sent.cleaned_text, None
                continue

            candidates.append(StructuredCandidate(
                sentence=sent.cleaned_text,
                section=h1, subsection=h2, sub_subsection=h3,
                block_type=sent.block_type,
                page_number=sent.page_number,
                source_file=sent.source_file,
                table_context=sent.block_type == BlockType.TABLE,
                list_context=sent.block_type == BlockType.LIST_ITEM,
                original_text=sent.original_text,
            ))

        # Quality filter
        filtered = [
            c for c in candidates
            if QualityFilter.should_keep(
                c.sentence, block_type=c.block_type,
                min_words=self.config.min_requirement_words,
                min_chars=self.config.min_requirement_chars,
            )
        ]

        await self._emit(
            AgentEventType.STAGE_COMPLETE,
            f"Structured: {len(filtered)} candidates",
            {"candidates": len(filtered)},
        )
        return filtered


# =============================================================================
# STAGE 4 — EXTRACTION AGENT
# =============================================================================

class ExtractionAgent(BaseAgent):
    """
    Async agent: 3-layer hybrid extraction with full concurrency.
    Layers 1 & 2 are synchronous (fast). Layer 3 (LLM) runs via
    asyncio.gather with a semaphore inside the LLM client.
    """

    STAGE_NAME = "extraction"

    def __init__(
        self,
        llm_client: Optional[BaseAsyncLLMClient] = None,
        config: PipelineConfig = CONFIG,
        event_callback: Optional[AgentEventCallback] = None,
    ):
        super().__init__(config, event_callback)
        self.llm = llm_client or AsyncMockLLMClient()
        self._nlp = None
        if SPACY_AVAILABLE:
            try:
                self._nlp = spacy.load(config.spacy_model)
            except OSError:
                pass

    async def run(self, candidates: List[StructuredCandidate]) -> List[ExtractedRequirement]:
        await self._emit(AgentEventType.STAGE_START, f"Extracting from {len(candidates)} candidates")

        # Semaphore limits concurrent LLM calls
        sem = asyncio.Semaphore(self.config.extraction_concurrency)

        async def _extract_one(cand: StructuredCandidate) -> ExtractedRequirement:
            async with sem:
                score, signals = await self._extract_single(cand)
                return self._build_requirement(cand, score, signals)

        results = await asyncio.gather(*[_extract_one(c) for c in candidates])

        await self._emit(
            AgentEventType.STAGE_COMPLETE,
            f"Extracted {len(results)} requirements",
            {"extracted": len(results)},
        )
        return list(results)

    async def _extract_single(
        self, cand: StructuredCandidate
    ) -> Tuple[float, ExtractionSignals]:
        signals = ExtractionSignals()
        score = 0.0

        # Layer 1: Rule-based (sync, fast)
        rule_score = 1.0 if self._rule_match(cand.sentence) else 0.0
        signals.rule_hit = rule_score > 0
        score += rule_score * self.config.weight_rule

        # Layer 2: NLP classifier (sync, fast)
        nlp_score = self._nlp_classify(cand.sentence)
        signals.nlp_label = (
            "REQUIREMENT" if nlp_score == 1.0
            else "DESCRIPTION" if nlp_score == 0.3
            else "OTHER"
        )
        score += nlp_score * self.config.weight_nlp

        # Layer 3: LLM (async, gated)
        gate_open = (
            (self.config.llm_gate_rule_hit and signals.rule_hit)
            or nlp_score >= self.config.llm_gate_nlp_score
        )
        llm_conf = 0.0
        if gate_open:
            await self._emit(AgentEventType.LLM_CALL_START, f"LLM analyzing: {cand.sentence[:60]}")
            try:
                llm_data = await self.llm.analyze_requirement(
                    sentence=cand.sentence,
                    section=cand.section,
                    subsection=cand.subsection,
                )
                llm_conf = float(llm_data.get("confidence", 0.0))
                signals.llm_output = llm_data
                signals.llm_confidence = llm_conf
                await self._emit(AgentEventType.LLM_CALL_COMPLETE,
                                  f"LLM conf={llm_conf:.2f}", {"confidence": llm_conf})
            except Exception as exc:
                logger.warning("LLM call failed: %s", exc)

        score += llm_conf * self.config.weight_llm
        return round(min(1.0, score), 3), signals

    def _rule_match(self, sentence: str) -> bool:
        text_lower = sentence.lower()
        return any(re.search(p, text_lower) for p in REQUIREMENT_KEYWORDS)

    def _nlp_classify(self, sentence: str) -> float:
        text_lower = sentence.lower()
        req_indicators = ["shall", "must", "should", "required", "mandatory"]
        desc_indicators = ["e.g.", "for example", "i.e.", "note:", "description"]
        if self._nlp:
            doc = self._nlp(sentence)
            for token in doc:
                if token.lemma_.lower() in ("shall", "must", "should", "require"):
                    if token.dep_ in ("aux", "ROOT", "xcomp"):
                        return 1.0
            return 0.0
        if any(w in text_lower for w in req_indicators):
            return 1.0
        if any(w in text_lower for w in desc_indicators):
            return 0.3
        return 0.0

    def _build_requirement(
        self, cand: StructuredCandidate, score: float, signals: ExtractionSignals
    ) -> ExtractedRequirement:
        llm_data = signals.llm_output or {}

        def _map(value: Any, enum_cls, default):
            if not value:
                return default
            try:
                return enum_cls(str(value).upper())
            except ValueError:
                try:
                    return enum_cls(str(value).lower())
                except ValueError:
                    return default

        req = ExtractedRequirement(
            id=llm_data.get("id") or generate_req_id(cand.sentence),
            text=llm_data.get("requirement_text", cand.sentence),
            original_text=cand.original_text,
            req_type=_map(llm_data.get("type"), RequirementType, RequirementType.UNKNOWN),
            priority=_map(llm_data.get("priority"), Priority, Priority.UNKNOWN),
            actor=_map(llm_data.get("actor"), Actor, Actor.UNKNOWN),
            action=llm_data.get("action", ""),
            condition=llm_data.get("condition"),
            component=_map(llm_data.get("component"), Component, Component.UNKNOWN),
            source_file=cand.source_file,
            section=cand.section,
            subsection=cand.subsection,
            page_number=cand.page_number,
            confidence=score,
            signals=signals,
        )
        if req.priority == Priority.UNKNOWN:
            req.priority = self._infer_priority(cand.sentence)
        return req

    def _infer_priority(self, text: str) -> Priority:
        text_lower = text.lower()
        for level, keywords in PRIORITY_KEYWORDS.items():
            if any(k in text_lower for k in keywords):
                return Priority(level)
        return Priority.UNKNOWN


# =============================================================================
# STAGE 5 — OUTPUT BUILDER AGENT
# =============================================================================

class OutputBuilderAgent(BaseAgent):
    """Async agent: normalize and enrich requirement objects."""

    STAGE_NAME = "output_builder"

    async def run(self, requirements: List[ExtractedRequirement]) -> List[ExtractedRequirement]:
        await self._emit(AgentEventType.STAGE_START, f"Building output for {len(requirements)} reqs")

        async def _enrich(req: ExtractedRequirement) -> ExtractedRequirement:
            if not req.id:
                req.id = generate_req_id(req.text)
            if req.status == Status.PENDING and req.confidence >= self.config.confidence_high:
                req.status = Status.VALIDATED
            return req

        results = await asyncio.gather(*[_enrich(r) for r in requirements])

        await self._emit(AgentEventType.STAGE_COMPLETE, f"Output built: {len(results)} reqs")
        return list(results)


# =============================================================================
# STAGE 6 — VALIDATION AGENT
# =============================================================================

class ValidationAgent(BaseAgent):
    """
    Async agent:
      6.1 Async confidence gating with LLM retry
      6.2 Async duplicate detection (embeddings computed in executor)
      6.3 Async conflict detection
      6.4 Parallel missing-field recovery via asyncio.gather
      6.5 ID normalization
    """

    STAGE_NAME = "validation"

    def __init__(
        self,
        llm_client: Optional[BaseAsyncLLMClient] = None,
        config: PipelineConfig = CONFIG,
        event_callback: Optional[AgentEventCallback] = None,
    ):
        super().__init__(config, event_callback)
        self.llm = llm_client or AsyncMockLLMClient()
        self._embedder = None
        if ST_AVAILABLE:
            try:
                self._embedder = SentenceTransformer(config.sentence_transformer_model)
            except Exception as exc:
                logger.warning("SentenceTransformer failed to load: %s", exc)

    async def run(self, requirements: List[ExtractedRequirement]) -> List[ExtractedRequirement]:
        await self._emit(AgentEventType.STAGE_START, f"Validating {len(requirements)} requirements")

        gated = await self._confidence_gate(requirements)
        deduped = await self._detect_duplicates(gated)
        checked = self._detect_conflicts(deduped)
        recovered = await self._recover_missing_fields(checked)
        final = self._normalize_ids(recovered)

        await self._emit(
            AgentEventType.STAGE_COMPLETE,
            f"Validation complete: {len(final)} requirements",
            {"final": len(final)},
        )
        return final

    async def _confidence_gate(
        self, reqs: List[ExtractedRequirement]
    ) -> List[ExtractedRequirement]:
        """Gate on confidence; retry low-confidence with async LLM call."""
        sem = asyncio.Semaphore(self.config.validation_concurrency)

        async def _gate_one(req: ExtractedRequirement) -> ExtractedRequirement:
            if req.confidence >= self.config.confidence_high:
                return req
            if req.confidence >= self.config.confidence_retry:
                async with sem:
                    await self._emit(AgentEventType.LLM_CALL_RETRY,
                                     f"Retrying: {req.id}", {"id": req.id})
                    try:
                        result = await self.llm.re_score_with_context(
                            sentence=req.text,
                            section=req.section,
                            previous_confidence=req.confidence,
                        )
                        new_conf = float(result.get("confidence", req.confidence))
                        req.confidence = round(new_conf, 3)
                        req.signals.llm_confidence = new_conf
                        req.signals.llm_retries += 1
                        if new_conf < self.config.confidence_high:
                            req.status = Status.NEEDS_REVIEW
                    except Exception as exc:
                        logger.warning("Retry failed for %s: %s", req.id, exc)
                        req.status = Status.NEEDS_REVIEW
            else:
                req.status = Status.REJECTED
            return req

        results = await asyncio.gather(*[_gate_one(r) for r in reqs])
        return list(results)

    async def _detect_duplicates(
        self, reqs: List[ExtractedRequirement]
    ) -> List[ExtractedRequirement]:
        if len(reqs) < 2:
            return reqs

        # Compute embeddings in executor (avoids blocking event loop)
        texts = [r.text for r in reqs]
        embeddings = await self._run_sync(self._embed, texts)

        keep = [True] * len(reqs)
        for i in range(len(reqs)):
            if not keep[i]:
                continue
            for j in range(i + 1, len(reqs)):
                if not keep[j]:
                    continue
                sim = self._cosine_sim(embeddings[i], embeddings[j])
                if sim > self.config.similarity_duplicate_threshold:
                    await self._emit(
                        AgentEventType.DUPLICATE_DETECTED,
                        f"Duplicate: {reqs[i].id} ≈ {reqs[j].id} ({sim:.2f})",
                        {"req_a": reqs[i].id, "req_b": reqs[j].id, "similarity": sim},
                    )
                    if reqs[i].confidence >= reqs[j].confidence:
                        keep[j] = False
                        reqs[j].duplicate_of = reqs[i].id
                        reqs[j].status = Status.REJECTED
                    else:
                        keep[i] = False
                        reqs[i].duplicate_of = reqs[j].id
                        reqs[i].status = Status.REJECTED
                        break

        return [r for k, r in zip(keep, reqs) if k]

    def _detect_conflicts(
        self, reqs: List[ExtractedRequirement]
    ) -> List[ExtractedRequirement]:
        for i in range(len(reqs)):
            for j in range(i + 1, len(reqs)):
                if reqs[i].section != reqs[j].section:
                    continue
                nums_i = set(re.findall(r"\b\d+(?:\.\d+)?\s*(?:s|ms|sec|min|hours|%)\\b", reqs[i].text.lower()))
                nums_j = set(re.findall(r"\b\d+(?:\.\d+)?\s*(?:s|ms|sec|min|hours|%)\\b", reqs[j].text.lower()))
                if nums_i and nums_j and nums_i != nums_j:
                    sim = self._text_similarity(reqs[i].text, reqs[j].text)
                    if sim > 0.6:
                        cid = f"CONFLICT-{i}-{j}"
                        reqs[i].conflict_id = cid
                        reqs[i].status = Status.CONFLICT
                        reqs[j].conflict_id = cid
                        reqs[j].status = Status.CONFLICT
        return reqs

    async def _recover_missing_fields(
        self, reqs: List[ExtractedRequirement]
    ) -> List[ExtractedRequirement]:
        sem = asyncio.Semaphore(self.config.validation_concurrency)

        async def _recover_one(req: ExtractedRequirement) -> ExtractedRequirement:
            missing = []
            if not req.id:
                missing.append("id")
            if req.req_type == RequirementType.UNKNOWN:
                missing.append("type")
            if req.component == Component.UNKNOWN:
                missing.append("component")
            if req.priority == Priority.UNKNOWN:
                missing.append("priority")
            if not missing:
                return req

            async with sem:
                try:
                    recovered = await self.llm.fill_missing_fields(
                        requirement_text=req.text,
                        section=req.section,
                        missing_fields=missing,
                    )
                    if "type" in recovered and req.req_type == RequirementType.UNKNOWN:
                        try:
                            req.req_type = RequirementType(recovered["type"].lower())
                        except ValueError:
                            pass
                    if "component" in recovered and req.component == Component.UNKNOWN:
                        try:
                            req.component = Component(recovered["component"].lower())
                        except ValueError:
                            pass
                    if "priority" in recovered and req.priority == Priority.UNKNOWN:
                        try:
                            req.priority = Priority(recovered["priority"].lower())
                        except ValueError:
                            pass
                    penalty = len(missing) * self.config.penalty_per_recovered_field
                    req.confidence = round(max(0.0, req.confidence - penalty), 3)
                except Exception as exc:
                    logger.warning("Field recovery failed for %s: %s", req.id, exc)
            return req

        results = await asyncio.gather(*[_recover_one(r) for r in reqs])
        return list(results)

    def _normalize_ids(self, reqs: List[ExtractedRequirement]) -> List[ExtractedRequirement]:
        seen: Set[str] = set()
        for req in reqs:
            if req.id in seen:
                req.id = auto_increment_id(req.id, seen)
            if not req.id:
                req.id = generate_req_id(req.text)
            seen.add(req.id)
        return reqs

    def _embed(self, texts: List[str]) -> List[np.ndarray]:
        if self._embedder:
            return self._embedder.encode(texts, convert_to_numpy=True, show_progress_bar=False)

        def _hash_embed(t: str) -> np.ndarray:
            vec = np.zeros(128, dtype=np.float32)
            for i, ch in enumerate(t[:128]):
                vec[i] = ord(ch) / 255.0
            norm = np.linalg.norm(vec)
            return vec / (norm + 1e-9)

        return [_hash_embed(t) for t in texts]

    def _cosine_sim(self, a: np.ndarray, b: np.ndarray) -> float:
        return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))

    def _text_similarity(self, a: str, b: str) -> float:
        sa, sb = set(a.lower().split()), set(b.lower().split())
        if not sa or not sb:
            return 0.0
        return len(sa & sb) / len(sa | sb)


# =============================================================================
# STAGE 7 — REVIEW QUEUE AGENT
# =============================================================================

class ReviewQueueAgent(BaseAgent):
    """Async agent: categorize requirements into approved vs. needs-review."""

    STAGE_NAME = "review_queue"

    async def run(
        self, requirements: List[ExtractedRequirement]
    ) -> Tuple[List[ReviewQueueItem], List[ExtractedRequirement]]:
        await self._emit(AgentEventType.STAGE_START, f"Building review queue for {len(requirements)} reqs")

        queue: List[ReviewQueueItem] = []
        approved: List[ExtractedRequirement] = []

        async def _classify(req: ExtractedRequirement):
            reason = None
            if req.confidence < self.config.confidence_high:
                reason = "low_confidence"
            elif req.status == Status.CONFLICT:
                reason = "conflict_detected"
            elif not req.signals.rule_hit and req.signals.nlp_label != "REQUIREMENT":
                reason = "llm_only_detection"

            if reason:
                await self._emit(AgentEventType.REVIEW_QUEUED,
                                  f"Queued: {req.id} ({reason})",
                                  {"id": req.id, "reason": reason})
                return ("queue", ReviewQueueItem(requirement=req, reason=reason))
            return ("approved", req)

        results = await asyncio.gather(*[_classify(r) for r in requirements])

        for kind, item in results:
            if kind == "queue":
                queue.append(item)
            else:
                approved.append(item)

        await self._emit(
            AgentEventType.STAGE_COMPLETE,
            f"Queue: {len(queue)} | Auto-approved: {len(approved)}",
            {"queued": len(queue), "approved": len(approved)},
        )
        return queue, approved

    @staticmethod
    def apply_review_action(
        item: ReviewQueueItem,
        action: ReviewAction,
        edited_text: Optional[str] = None,
    ) -> ExtractedRequirement:
        req = item.requirement
        if action == ReviewAction.APPROVE:
            req.confidence = 1.0
            req.status = Status.VALIDATED
        elif action == ReviewAction.EDIT:
            if edited_text:
                req.text = edited_text
            req.confidence = 0.95
            req.status = Status.VALIDATED
        elif action == ReviewAction.REJECT:
            req.status = Status.REJECTED
        return req


# =============================================================================
# STAGE 8 — STORAGE AGENT
# =============================================================================

class StorageAgent(BaseAgent):
    """
    Async agent: stores requirements to SQLite via run_in_executor.
    All database operations run in a thread pool — never blocks asyncio.
    """

    STAGE_NAME = "storage"

    SCHEMA = """
    CREATE TABLE IF NOT EXISTS requirements (
        id TEXT PRIMARY KEY, text TEXT NOT NULL, original_text TEXT,
        type TEXT, priority TEXT, actor TEXT, action TEXT, condition TEXT,
        component TEXT, source_file TEXT, section TEXT, subsection TEXT,
        page_number INTEGER, confidence REAL, version INTEGER DEFAULT 1,
        status TEXT, created_at TEXT, conflict_id TEXT, duplicate_of TEXT,
        signals_json TEXT
    );
    CREATE TABLE IF NOT EXISTS requirement_versions (
        version_id INTEGER PRIMARY KEY AUTOINCREMENT,
        req_id TEXT NOT NULL, text TEXT, confidence REAL, status TEXT,
        version INTEGER, diff TEXT, stored_at TEXT,
        FOREIGN KEY (req_id) REFERENCES requirements(id)
    );
    CREATE TABLE IF NOT EXISTS relationships (
        parent_id TEXT, child_id TEXT, relation_type TEXT,
        PRIMARY KEY (parent_id, child_id)
    );
    """

    def __init__(
        self,
        db_path: str = CONFIG.db_path,
        config: PipelineConfig = CONFIG,
        event_callback: Optional[AgentEventCallback] = None,
    ):
        super().__init__(config, event_callback)
        self.db_path = db_path
        # Init runs synchronously at startup (before event loop spins)
        self._sync_init_db()

    def _sync_init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript(self.SCHEMA)
            conn.commit()

    async def store(self, requirements: List[ExtractedRequirement]) -> None:
        await self._emit(AgentEventType.STAGE_START, f"Storing {len(requirements)} requirements")

        def _do_store():
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                for req in requirements:
                    self._store_single(cursor, req)
                conn.commit()

        await self._run_sync(_do_store)

        await self._emit(
            AgentEventType.STORED,
            f"Stored {len(requirements)} requirements to {self.db_path}",
            {"count": len(requirements), "db": self.db_path},
        )
        await self._emit(AgentEventType.STAGE_COMPLETE, "Storage complete")

    def _store_single(self, cursor: sqlite3.Cursor, req: ExtractedRequirement) -> None:
        signals_json = json.dumps({
            "rule_hit": req.signals.rule_hit,
            "nlp_label": req.signals.nlp_label,
            "llm_confidence": req.signals.llm_confidence,
            "llm_retries": req.signals.llm_retries,
        })
        cursor.execute("SELECT version, status FROM requirements WHERE id = ?", (req.id,))
        row = cursor.fetchone()
        if row:
            old_version, old_status = row
            cursor.execute(
                """INSERT INTO requirement_versions
                   (req_id, text, confidence, status, version, diff, stored_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (req.id, req.text, req.confidence, old_status, old_version,
                 "superseded", req.created_at.isoformat()),
            )
            cursor.execute(
                """UPDATE requirements SET
                   text=?, original_text=?, type=?, priority=?, actor=?,
                   action=?, condition=?, component=?, source_file=?,
                   section=?, subsection=?, page_number=?, confidence=?,
                   version=?, status=?, created_at=?, conflict_id=?,
                   duplicate_of=?, signals_json=? WHERE id=?""",
                (req.text, req.original_text, req.req_type.value, req.priority.value,
                 req.actor.value, req.action, req.condition, req.component.value,
                 req.source_file, req.section, req.subsection, req.page_number,
                 req.confidence, old_version + 1, req.status.value,
                 req.created_at.isoformat(), req.conflict_id, req.duplicate_of,
                 signals_json, req.id),
            )
        else:
            cursor.execute(
                """INSERT INTO requirements VALUES
                   (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (req.id, req.text, req.original_text, req.req_type.value, req.priority.value,
                 req.actor.value, req.action, req.condition, req.component.value,
                 req.source_file, req.section, req.subsection, req.page_number,
                 req.confidence, req.version, req.status.value,
                 req.created_at.isoformat(), req.conflict_id, req.duplicate_of,
                 signals_json),
            )

    async def fetch_all(self) -> List[Dict[str, Any]]:
        def _fetch():
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                return [dict(r) for r in conn.execute(
                    "SELECT * FROM requirements ORDER BY created_at"
                ).fetchall()]
        return await self._run_sync(_fetch)


# =============================================================================
# ASYNC PIPELINE ORCHESTRATOR
# =============================================================================

class AsyncRequirementExtractionPipeline:
    """
    Orchestrates all 8 async stage agents.
    Each stage awaits the previous one — stages themselves are internally parallel.
    Supports streaming events via event_callback for real-time observability.

    Usage:
        async def on_event(event: AgentEvent):
            print(event.to_dict())

        pipeline = AsyncRequirementExtractionPipeline(
            llm_client=get_async_llm_client("mock"),
            event_callback=on_event,
        )
        result = await pipeline.run("spec.pdf")
    """

    def __init__(
        self,
        llm_client: Optional[BaseAsyncLLMClient] = None,
        config: PipelineConfig = CONFIG,
        event_callback: Optional[AgentEventCallback] = None,
    ):
        self.config = config
        self.llm = llm_client or get_async_llm_client("mock")
        cb = event_callback

        self.stage1 = IngestionAgent(config, cb)
        self.stage2 = CleaningAgent(config, cb)
        self.stage3 = StructuringAgent(config, cb)
        self.stage4 = ExtractionAgent(self.llm, config, cb)
        self.stage5 = OutputBuilderAgent(config, cb)
        self.stage6 = ValidationAgent(self.llm, config, cb)
        self.stage7 = ReviewQueueAgent(config, cb)
        self.stage8 = StorageAgent(config.db_path, config, cb)
        self._cb = cb

    async def _emit(self, event_type: AgentEventType, message: str, data: Optional[Dict] = None):
        if self._cb:
            await self._cb(AgentEvent(event_type, "orchestrator", message, data or {}))

    async def run(
        self, file_path: str, skip_storage: bool = False
    ) -> Dict[str, Any]:
        """Execute the full pipeline. Returns results dict."""
        await self._emit(AgentEventType.STAGE_START, f"Pipeline start: {file_path}")

        raw_blocks  = await self.stage1.run(file_path)
        sentences   = await self.stage2.run(raw_blocks)
        candidates  = await self.stage3.run(sentences)
        extracted   = await self.stage4.run(candidates)
        structured  = await self.stage5.run(extracted)
        validated   = await self.stage6.run(structured)
        review_queue, approved = await self.stage7.run(validated)

        if not skip_storage:
            await self.stage8.store(validated)

        stats = {
            "raw_blocks":    len(raw_blocks),
            "sentences":     len(sentences),
            "candidates":    len(candidates),
            "extracted":     len(extracted),
            "validated":     len([r for r in validated if r.status != Status.REJECTED]),
            "approved_auto": len(approved),
            "needs_review":  len(review_queue),
            "rejected":      len([r for r in validated if r.status == Status.REJECTED]),
            "conflicts":     len([r for r in validated if r.status == Status.CONFLICT]),
        }

        await self._emit(
            AgentEventType.PIPELINE_COMPLETE,
            "Pipeline complete",
            stats,
        )

        return {
            "requirements": validated,
            "review_queue": review_queue,
            "approved": approved,
            "stats": stats,
        }

    async def run_with_human_review(
        self,
        file_path: str,
        review_callbacks: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Run pipeline and apply human review decisions asynchronously."""
        result = await self.run(file_path, skip_storage=True)
        review_callbacks = review_callbacks or {}
        final_approved = list(result["approved"])

        async def _apply_review(item: ReviewQueueItem) -> Optional[ExtractedRequirement]:
            req_id = item.requirement.id
            if req_id in review_callbacks:
                action_str, edited = review_callbacks[req_id]
                action = ReviewAction[action_str.upper()]
                reviewed = ReviewQueueAgent.apply_review_action(item, action, edited)
                if reviewed.status != Status.REJECTED:
                    return reviewed
            return None

        reviewed_results = await asyncio.gather(*[_apply_review(item) for item in result["review_queue"]])
        final_approved.extend(r for r in reviewed_results if r is not None)

        await self.stage8.store(final_approved)

        return {
            "approved_requirements": final_approved,
            "review_queue": result["review_queue"],
            "stats": {**result["stats"], "final_approved": len(final_approved)},
        }