"""
Domain Intelligence Agent
=========================
Automatically understands the document's domain, vocabulary, and
key:value pattern language — then injects adapted rules into the pipeline.

HOW IT WORKS
------------
1.  DomainProbeAgent  scans a sample of raw blocks and detects:
      - Domain label (embedded-systems, auth-system, web-platform, generic, …)
      - Modal verb usage rate (decides if RFC-style rules apply)
      - Key:value label patterns  ("Fallback:", "Secure Boot:", "Scheduling:")
      - Numeric constraint patterns  ("< 150ms", "@ 500m", "30fps")
      - Domain-specific obligation verbs  ("stores", "executes", "triggers")

2.  AdaptedRuleSet   is built from the probe output and used by:
      - AdaptedQualityFilter  (replaces static QualityFilter)
      - AdaptedExtractionAgent (replaces ExtractionAgent)
      - AdaptedMockLLMClient  (replaces AsyncMockLLMClient)

3.  AdaptedValidationAgent uses relaxed confidence thresholds for
    low-modal-verb documents.

All logic is async and event-emitting.
"""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

from config import CONFIG, PipelineConfig
from models import (
    Actor, AgentEvent, AgentEventCallback, AgentEventType,
    BlockType, Component, ExtractedRequirement, ExtractionSignals,
    Priority, RawBlock, RequirementType, Status,
    StructuredCandidate, generate_req_id, SentenceObject,
    ReviewQueueItem, ReviewAction,
)
from llm_client import BaseAsyncLLMClient, AsyncMockLLMClient
from pipeline import (
    AsyncRequirementExtractionPipeline, IngestionAgent, CleaningAgent,
    StructuringAgent, OutputBuilderAgent, ValidationAgent,
    ReviewQueueAgent, StorageAgent
)

def enum_map_helper(value, enum_cls, default):
    """Helper to map string values to enum classes safely."""
    if not value:
        return default
    # Try case-insensitive matches
    for v in [str(value).lower(), str(value).upper(), str(value).capitalize()]:
        try:
            return enum_cls(v)
        except ValueError:
            pass
    return default

# ─────────────────────────────────────────────────────────────────────────────
# 1.  DOMAIN PROFILE
# ─────────────────────────────────────────────────────────────────────────────

KNOWN_DOMAINS = {
    "embedded-systems": {
        "keywords": ["jetson", "stm32", "nvme", "mavlink", "tensorrt", "uart",
                     "sched_", "bootloader", "dm-crypt", "eo", "ir", "imu",
                     "gimbal", "rtb", "autonomous", "firmware", "rtos", "flir",
                     "lidar", "radar", "isp", "fpga", "mcu", "soc", "dma",
                     "can bus", "gpio", "interrupt", "dsp", "npu", "dla"],
        "obligation_verbs": ["stores", "executes", "triggers", "operates",
                             "routes", "processes", "converts", "offloads",
                             "handles", "manages", "controls", "monitors",
                             "detects", "classifies", "tracks", "transmits",
                             "receives", "encrypts", "boots", "initializes",
                             "schedules", "allocates", "configures"],
        "kv_prefixes": ["fallback", "fail-safe", "constraint", "scheduling",
                        "secure boot", "data pipeline", "edge", "target detection",
                        "range & latency", "detection", "provides", "fail safe"],
        "numeric_units": [r"\d+\s*ms", r"\d+\s*fps", r"\d+\s*m\b", r"\d+\s*°C",
                          r"\d+\s*MHz", r"\d+\s*GHz", r"\d+\s*MB", r"\d+\s*GB",
                          r"\d+\s*W\b", r"\d+\s*mA", r"\d+\s*V\b"],
        "min_words": 4,
        "confidence_base": 0.72,
        "confidence_high": 0.55,  # relaxed for implicit-obligation style
        "confidence_retry": 0.35,
    },
    "auth-web": {
        "keywords": ["authenticate", "login", "password", "session", "token",
                     "oauth", "jwt", "tls", "ssl", "cookie", "csrf", "cors",
                     "registration", "verification", "2fa", "mfa"],
        "obligation_verbs": ["authenticate", "validate", "authorize", "lock",
                             "unlock", "expire", "refresh", "redirect", "hash",
                             "encrypt", "decrypt", "sanitize", "throttle"],
        "kv_prefixes": [],
        "numeric_units": [r"\d+\s*ms", r"\d+\s*s\b", r"\d+\s*min", r"\d+\s*hours"],
        "min_words": 5,
        "confidence_base": 0.82,
        "confidence_high": 0.75,
        "confidence_retry": 0.50,
    },
    "data-platform": {
        "keywords": ["pipeline", "kafka", "spark", "flink", "hdfs", "s3",
                     "etl", "schema", "partition", "shard", "replica",
                     "throughput", "latency", "ingestion", "batch", "stream"],
        "obligation_verbs": ["ingests", "transforms", "publishes", "consumes",
                             "partitions", "replicates", "compresses", "indexes",
                             "archives", "deduplicates", "aggregates"],
        "kv_prefixes": ["ingestion", "throughput", "retention", "schema",
                        "partitioning", "backup"],
        "numeric_units": [r"\d+\s*TB", r"\d+\s*GB", r"\d+\s*MB/s",
                          r"\d+\s*Mbps", r"\d+\s*ms", r"\d+\s*hours"],
        "min_words": 5,
        "confidence_base": 0.78,
        "confidence_high": 0.70,
        "confidence_retry": 0.45,
    },
}


@dataclass
class DomainProfile:
    """Inferred domain profile for a document."""
    domain: str = "generic"
    modal_verb_rate: float = 0.0        # fraction of sentences with shall/must/should
    has_kv_labels: bool = False         # document uses "Label: value" patterns
    detected_kv_prefixes: Set[str] = field(default_factory=set)
    detected_obligation_verbs: Set[str] = field(default_factory=set)
    has_numeric_constraints: bool = False
    sample_size: int = 0

    # Adapted thresholds
    confidence_high: float = 0.75
    confidence_retry: float = 0.50
    min_words: int = 5
    confidence_base: float = 0.82

    # Adapted rule sets
    obligation_verbs: Set[str] = field(default_factory=set)
    kv_label_re: Optional[re.Pattern] = None
    numeric_unit_res: List[re.Pattern] = field(default_factory=list)

    def describe(self) -> str:
        return (
            f"Domain={self.domain} | modal_rate={self.modal_verb_rate:.0%} | "
            f"kv_labels={self.has_kv_labels} | numeric={self.has_numeric_constraints} | "
            f"obligation_verbs={len(self.obligation_verbs)} | "
            f"conf_high={self.confidence_high}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# 2.  DOMAIN PROBE AGENT
# ─────────────────────────────────────────────────────────────────────────────

class DomainProbeAgent:
    """
    Async agent that reads a sample of raw blocks, infers the document domain,
    and builds an AdaptedRuleSet.

    Runs BEFORE Stage 2 (cleaning) — operates on raw text.
    """

    STAGE_NAME = "domain_probe"
    MODAL_VERBS = {"shall", "must", "should", "will", "required", "mandatory"}
    SAMPLE_SIZE = 60  # number of blocks to sample

    def __init__(
        self,
        config: PipelineConfig = CONFIG,
        event_callback: Optional[AgentEventCallback] = None,
    ):
        self.config = config
        self._cb = event_callback

    async def _emit(self, event_type: AgentEventType, message: str, data: Optional[Dict] = None):
        if self._cb:
            await self._cb(AgentEvent(event_type, self.STAGE_NAME, message, data or {}))

    async def run(self, raw_blocks: List[RawBlock]) -> DomainProfile:
        await self._emit(AgentEventType.STAGE_START,
                         f"Probing domain from {len(raw_blocks)} blocks")

        # Sample blocks for analysis
        sample = raw_blocks[:self.SAMPLE_SIZE]
        texts = [b.raw_text.lower() for b in sample]
        all_text = " ".join(texts)

        profile = await asyncio.get_running_loop().run_in_executor(
            None, self._analyze, texts, all_text
        )

        await self._emit(
            AgentEventType.STAGE_COMPLETE,
            f"Domain probe complete: {profile.describe()}",
            {"domain": profile.domain, "modal_rate": profile.modal_verb_rate},
        )
        return profile

    def _analyze(self, texts: List[str], all_text: str) -> DomainProfile:
        profile = DomainProfile()
        profile.sample_size = len(texts)

        # ── 1. Detect domain via keyword density ──────────────────────────
        domain_scores: Dict[str, float] = {}
        for domain, ddef in KNOWN_DOMAINS.items():
            hits = sum(1 for kw in ddef["keywords"] if kw in all_text)
            domain_scores[domain] = hits / max(len(ddef["keywords"]), 1)

        best_domain = max(domain_scores, key=lambda d: domain_scores[d])
        if domain_scores[best_domain] > 0.05:
            profile.domain = best_domain
        else:
            profile.domain = "generic"

        ddef = KNOWN_DOMAINS.get(profile.domain, {})

        # ── 2. Modal verb rate ────────────────────────────────────────────
        modal_count = sum(
            1 for t in texts
            if any(f" {v} " in f" {t} " for v in self.MODAL_VERBS)
        )
        profile.modal_verb_rate = modal_count / max(len(texts), 1)

        # ── 3. Key:value label detection ─────────────────────────────────
        kv_pattern = re.compile(r"^([a-z][a-z &/-]{2,30}):\s*\S+", re.MULTILINE)
        kv_matches = kv_pattern.findall(all_text)
        profile.has_kv_labels = len(kv_matches) >= 3
        profile.detected_kv_prefixes = {m.strip().lower() for m in kv_matches[:30]}

        # Add known domain prefixes
        profile.detected_kv_prefixes |= set(ddef.get("kv_prefixes", []))

        if profile.detected_kv_prefixes:
            escaped = [re.escape(p) for p in sorted(profile.detected_kv_prefixes, key=len, reverse=True)]
            profile.kv_label_re = re.compile(
                r"^(" + "|".join(escaped) + r")\s*[:\-–]\s*",
                re.IGNORECASE,
            )

        # ── 4. Obligation verbs (domain-specific) ─────────────────────────
        base_verbs = {
            "shall", "must", "should", "will", "required", "mandatory",
            "provide", "support", "ensure", "maintain", "detect", "classify",
            "track", "encrypt", "authenticate", "operate", "execute", "trigger",
            "store", "transmit", "receive", "process", "handle", "manage",
            "control", "monitor", "log", "report", "alert", "notify",
            "verify", "validate", "lock", "unlock", "timeout",
            "restrict", "allow", "deny", "backup", "recover", "secure",
        }
        domain_verbs = set(ddef.get("obligation_verbs", []))
        profile.obligation_verbs = base_verbs | domain_verbs
        profile.detected_obligation_verbs = {
            v for v in domain_verbs if v in all_text
        }

        # ── 5. Numeric constraint detection ──────────────────────────────
        num_patterns = [re.compile(p) for p in ddef.get("numeric_units", [])]
        profile.has_numeric_constraints = any(p.search(all_text) for p in num_patterns)
        profile.numeric_unit_res = num_patterns

        # ── 6. Set adapted thresholds ─────────────────────────────────────
        profile.confidence_high  = ddef.get("confidence_high",  0.75)
        profile.confidence_retry = ddef.get("confidence_retry", 0.50)
        profile.min_words        = ddef.get("min_words",        5)
        profile.confidence_base  = ddef.get("confidence_base",  0.82)

        # If very few modal verbs → relax thresholds further
        if profile.modal_verb_rate < 0.10:
            profile.confidence_high  = max(0.40, profile.confidence_high  - 0.15)
            profile.confidence_retry = max(0.20, profile.confidence_retry - 0.15)

        return profile


# ─────────────────────────────────────────────────────────────────────────────
# 3.  ADAPTED QUALITY FILTER
# ─────────────────────────────────────────────────────────────────────────────

class AdaptedQualityFilter:
    """
    Domain-aware quality filter. Uses the DomainProfile's obligation_verbs,
    kv_label_re, and numeric patterns instead of a static hardcoded list.
    """

    ALWAYS_REJECT_RE = re.compile(
        r"^[=\-~*#\s]+$"                        # pure underline/header lines
        r"|^\s*\d+\s*$"                         # page numbers
        r"|^(Page\s+\d+|Confidential)\s*$",      # headers/footers
        re.IGNORECASE,
    )

    def __init__(self, profile: DomainProfile):
        self.profile = profile

    def should_keep(
        self,
        text: str,
        block_type: BlockType = BlockType.PARAGRAPH,
    ) -> bool:
        text = text.strip()
        if not text or self.ALWAYS_REJECT_RE.match(text):
            return False

        text_lower = text.lower()
        words = text.split()
        word_count = len(words)

        # Hard minimum length (respecting config limits)
        if word_count < self.profile.min_words or len(text) < CONFIG.min_requirement_chars:
            return False

        # ── Signal 1: Contains any obligation verb ────────────────────────
        has_obligation = any(v in text_lower for v in self.profile.obligation_verbs)

        # ── Signal 2: Starts with a known key:value label ─────────────────
        is_kv_label = (
            self.profile.kv_label_re is not None
            and self.profile.kv_label_re.match(text)
        )

        # ── Signal 3: Contains a domain numeric constraint ────────────────
        has_numeric = any(p.search(text) for p in self.profile.numeric_unit_res)

        # ── Signal 4: Contains modal verb (strongest signal) ──────────────
        has_modal = any(v in text_lower for v in {"shall", "must", "should", "will"})

        # Decision logic
        if has_modal:
            return True
        if is_kv_label and word_count >= 4:
            return True
        if has_obligation and word_count >= self.profile.min_words:
            return True
        if has_numeric and has_obligation:
            return True

        # Low-modal-verb documents: keep anything with numeric constraint + content
        if self.profile.modal_verb_rate < 0.15 and has_numeric and word_count >= 6:
            return True

        return False

    def filter_candidates(self, candidates: list) -> list:
        kept, total = [], len(candidates)
        for c in candidates:
            if self.should_keep(c.sentence, block_type=c.block_type):
                kept.append(c)
        return kept


class AdaptedCleaningAgent(CleaningAgent):
    """Domain-aware cleaning agent that uses AdaptedQualityFilter."""

    def __init__(self, profile: DomainProfile, config=CONFIG, event_callback=None):
        super().__init__(config, event_callback)
        self.profile = profile
        self.quality_filter = AdaptedQualityFilter(profile)

    async def run(self, blocks: List[RawBlock]) -> List[SentenceObject]:
        await self._emit(AgentEventType.STAGE_START, f"Cleaning {len(blocks)} blocks (Domain: {self.profile.domain})")
        
        async def _process_block(block: RawBlock) -> List[SentenceObject]:
            cleaned = self._clean(block.raw_text)
            if not cleaned.strip(): return []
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
        all_sentences = [s for batch in results for s in batch]

        # Use AdaptedQualityFilter
        filtered = [
            s for s in all_sentences
            if self.quality_filter.should_keep(s.cleaned_text, block_type=s.block_type)
        ]

        await self._emit(
            AgentEventType.STAGE_COMPLETE,
            f"Cleaned: {len(filtered)}/{len(all_sentences)} sentences kept",
            {"total": len(all_sentences), "kept": len(filtered)}
        )
        return filtered


# ─────────────────────────────────────────────────────────────────────────────
# 4.  ADAPTED MOCK LLM CLIENT
# ─────────────────────────────────────────────────────────────────────────────

class AdaptedMockLLMClient(BaseAsyncLLMClient):
    """
    Domain-aware mock LLM client.
    Understands key:value patterns and technical obligation verbs.
    Produces meaningful type/actor/component from the inferred profile.
    """

    def __init__(self, profile: DomainProfile):
        self.profile = profile

    async def analyze_requirement(
        self,
        sentence: str,
        section: Optional[str] = None,
        subsection: Optional[str] = None,
    ) -> Dict[str, Any]:
        text_lower = sentence.lower()

        req_type = self._infer_type(text_lower)
        actor    = self._infer_actor(text_lower)
        component = self._infer_component(text_lower)
        priority  = self._infer_priority(text_lower)
        confidence = self._compute_confidence(sentence, section)
        action    = self._extract_action(sentence)

        return {
            "is_requirement": True,
            "requirement_text": sentence,
            "type": req_type,
            "actor": actor,
            "action": action,
            "condition": None,
            "confidence": confidence,
            "priority": priority,
            "component": component,
        }

    async def fill_missing_fields(
        self,
        requirement_text: str,
        section: Optional[str],
        missing_fields: list,
    ) -> Dict[str, Any]:
        text_lower = requirement_text.lower()
        result = {}
        if "type" in missing_fields:
            result["type"] = self._infer_type(text_lower)
        if "actor" in missing_fields:
            result["actor"] = self._infer_actor(text_lower)
        if "priority" in missing_fields:
            result["priority"] = self._infer_priority(text_lower)
        if "component" in missing_fields:
            result["component"] = self._infer_component(text_lower)
        if "id" in missing_fields:
            result["id"] = None
        return result

    async def re_score_with_context(
        self,
        sentence: str,
        section: Optional[str],
        previous_confidence: float,
    ) -> Dict[str, Any]:
        # With context, always bump slightly
        new_conf = min(0.95, previous_confidence + 0.08 + (0.05 if section else 0))
        return {
            "is_requirement": True,
            "confidence": round(new_conf, 3),
            "requirement_text": sentence,
            "type": self._infer_type(sentence.lower()),
            "actor": self._infer_actor(sentence.lower()),
            "action": self._extract_action(sentence),
            "priority": self._infer_priority(sentence.lower()),
            "component": self._infer_component(sentence.lower()),
        }

    # ── Heuristic inference helpers ───────────────────────────────────────

    def _infer_type(self, t: str) -> str:
        if any(k in t for k in ["latency", "throughput", "fps", "performance",
                                  "timeout", "availability", "< ", "> ", "@"]):
            return "non-functional"
        if any(k in t for k in ["constraint", "must use", "shall use",
                                  "compliance", "°c", "emi", "temperature",
                                  "rain", "fog", "operate in"]):
            return "constraint"
        return "functional"

    def _infer_actor(self, t: str) -> str:
        if any(k in t for k in ["user", "operator", "pilot", "commander"]):
            return "user"
        if any(k in t for k in ["external", "gcs", "ground control", "api"]):
            return "external"
        return "system"

    def _infer_component(self, t: str) -> str:
        hw_hints = ["jetson", "stm32", "nvme", "imu", "sensor", "gimbal",
                    "motor", "battery", "antenna", "coax", "fpga", "mcu",
                    "camera", "lidar", "radar", "flir", "eo", "ir", "uart",
                    "can bus", "gpio", "pcb", "drone", "uav"]
        sw_hints = ["sched_", "tensorrt", "mavlink", "dm-crypt", "rootfs",
                    "bootloader", "firmware", "rtos", "thread", "process",
                    "socket", "pipeline", "model", "algorithm", "kernel",
                    "driver", "daemon", "service", "api", "database"]
        iface_hints = ["i2c", "spi", "uart", "can", "usb", "hdmi", "mipi",
                       "gmsl", "rf", "link", "channel", "protocol", "gcs",
                       "mavlink", "telemetry", "coax"]
        if any(k in t for k in hw_hints):
            return "hardware"
        if any(k in t for k in iface_hints):
            return "interface"
        if any(k in t for k in sw_hints):
            return "software"
        return "software"

    def _infer_priority(self, t: str) -> str:
        if any(k in t for k in ["critical", "mandatory", "must", "shall",
                                  "fail-safe", "fallback", "secure", "boot",
                                  "encrypted", "rtb", "return to home"]):
            return "high"
        if any(k in t for k in ["should", "recommended", "preferred"]):
            return "medium"
        if any(k in t for k in ["may", "optional", "could"]):
            return "low"
        return "medium"

    def _compute_confidence(self, sentence: str, section: Optional[str]) -> float:
        """
        Domain-adaptive confidence scoring.
        Key insight: in implicit-obligation documents, presence of domain verbs
        and numeric constraints is as strong a signal as modal verbs.
        """
        t = sentence.lower()
        score = self.profile.confidence_base

        # Positive signals
        if any(v in t for v in {"shall", "must", "should", "will"}):
            score += 0.12
        if any(v in t for v in self.profile.detected_obligation_verbs):
            score += 0.08
        if self.profile.kv_label_re and self.profile.kv_label_re.match(sentence):
            score += 0.06
        if any(p.search(sentence) for p in self.profile.numeric_unit_res):
            score += 0.05
        if section:
            score += 0.03

        # Negative signals
        words = sentence.split()
        if len(words) < 6:
            score -= 0.10
        if len(words) > 50:
            score -= 0.05
        if sentence.strip().endswith((".", "!")) is False and len(words) < 10:
            score -= 0.03

        return round(max(0.0, min(1.0, score)), 3)

    def _extract_action(self, sentence: str) -> str:
        # Try modal verb first
        match = re.search(
            r"(?:shall|must|should|will|needs to|is required to)\s+(.{3,60}?)(?:\.|,|\s+to\s+|$)",
            sentence, re.IGNORECASE,
        )
        if match:
            return match.group(1).strip()

        # Try key:value label — action is the value part
        if self.profile.kv_label_re:
            m = self.profile.kv_label_re.match(sentence)
            if m:
                # Everything after the label is the action
                rest = sentence[m.end():].strip()
                return rest[:80] if rest else ""

        # Try domain obligation verb
        for verb in sorted(self.profile.detected_obligation_verbs, key=len, reverse=True):
            idx = sentence.lower().find(verb)
            if idx != -1:
                return sentence[idx:idx + 80].strip()

        return " ".join(sentence.split()[:10])


# ─────────────────────────────────────────────────────────────────────────────
# 5.  ADAPTED EXTRACTION AGENT
# ─────────────────────────────────────────────────────────────────────────────

class AdaptedExtractionAgent:
    """
    Wraps ExtractionAgent but uses domain-profile-aware Layer 1 & 2 scoring.
    Key changes:
      - Layer 1 (rule-based) fires on domain obligation verbs, not just modal verbs
      - Layer 2 (NLP-based) fires on key:value patterns and numeric constraints
      - Layer 3 (LLM) gates open much more often for low-modal-verb documents
    """

    STAGE_NAME = "extraction"

    def __init__(
        self,
        profile: DomainProfile,
        llm_client: Optional[BaseAsyncLLMClient] = None,
        config: PipelineConfig = CONFIG,
        event_callback: Optional[AgentEventCallback] = None,
    ):
        self.profile = profile
        self.config = config
        self.llm = llm_client or AdaptedMockLLMClient(profile)
        self._cb = event_callback

    async def _emit(self, event_type: AgentEventType, message: str, data: Optional[Dict] = None):
        if self._cb:
            await self._cb(AgentEvent(event_type, self.STAGE_NAME, message, data or {}))

    async def run(self, candidates: List[StructuredCandidate]) -> List[ExtractedRequirement]:
        await self._emit(AgentEventType.STAGE_START, f"Extracting from {len(candidates)} candidates")
        sem = asyncio.Semaphore(self.config.extraction_concurrency)

        async def _extract_one(cand: StructuredCandidate) -> ExtractedRequirement:
            async with sem:
                score, signals = await self._extract_single(cand)
                return self._build_requirement(cand, score, signals)

        results = await asyncio.gather(*[_extract_one(c) for c in candidates])
        await self._emit(AgentEventType.STAGE_COMPLETE, f"Extracted {len(results)} requirements")
        return list(results)

    async def _extract_single(
        self, cand: StructuredCandidate
    ) -> Tuple[float, ExtractionSignals]:
        signals = ExtractionSignals()
        score = 0.0
        text_lower = cand.sentence.lower()

        # ── Layer 1: Domain-aware rule match ─────────────────────────────
        rule_score = self._rule_match(cand.sentence)
        signals.rule_hit = rule_score > 0
        score += rule_score * self.config.weight_rule

        # ── Layer 2: Domain-aware NLP score ──────────────────────────────
        nlp_score = self._nlp_classify(cand.sentence)
        signals.nlp_label = (
            "REQUIREMENT" if nlp_score >= 0.8
            else "CANDIDATE"  if nlp_score >= 0.4
            else "OTHER"
        )
        score += nlp_score * self.config.weight_nlp

        # ── Layer 3: LLM (gated — much more permissive for low-modal docs) ──
        gate_open = (
            signals.rule_hit
            or nlp_score >= 0.3
            or self.profile.modal_verb_rate < 0.15  # always gate-open for implicit docs
        )
        llm_conf = 0.0
        if gate_open:
            try:
                llm_data = await self.llm.analyze_requirement(
                    sentence=cand.sentence,
                    section=cand.section,
                    subsection=cand.subsection,
                )
                llm_conf = float(llm_data.get("confidence", 0.0))
                signals.llm_output = llm_data
                signals.llm_confidence = llm_conf
            except Exception as exc:
                pass

        score += llm_conf * self.config.weight_llm
        return round(min(1.0, score), 3), signals

    def _rule_match(self, sentence: str) -> float:
        """Returns 1.0 (strong), 0.6 (domain verb), or 0.0."""
        t = sentence.lower()
        # Strong: RFC-style modal
        modal_re = [r"\bshall\b", r"\bmust\b", r"\bshould\b", r"\brequired to\b",
                    r"\bmandatory\b", r"REQ-\d+", r"SYS-\d+"]
        if any(re.search(p, t) for p in modal_re):
            return 1.0
        # Medium: domain obligation verb
        if any(v in t for v in self.profile.obligation_verbs):
            return 0.6
        # Medium: key:value label
        if self.profile.kv_label_re and self.profile.kv_label_re.match(sentence):
            return 0.6
        # Weak: numeric constraint present
        if any(p.search(sentence) for p in self.profile.numeric_unit_res):
            return 0.3
        return 0.0

    def _nlp_classify(self, sentence: str) -> float:
        """Domain-aware classification score."""
        t = sentence.lower()
        score = 0.0

        if any(v in t for v in {"shall", "must", "should", "will", "required", "mandatory"}):
            score += 0.9
        elif any(v in t for v in self.profile.obligation_verbs):
            score += 0.6
        if self.profile.kv_label_re and self.profile.kv_label_re.match(sentence):
            score += 0.5
        if any(p.search(sentence) for p in self.profile.numeric_unit_res):
            score += 0.3
        if any(v in t for v in self.profile.detected_obligation_verbs):
            score += 0.2

        return min(1.0, score)

    def _build_requirement(
        self, cand: StructuredCandidate, score: float, signals: ExtractionSignals
    ) -> ExtractedRequirement:
        llm_data = signals.llm_output or {}

        req = ExtractedRequirement(
            id=llm_data.get("id") or generate_req_id(cand.sentence),
            text=llm_data.get("requirement_text", cand.sentence),
            original_text=cand.original_text,
            req_type=enum_map_helper(llm_data.get("type"), RequirementType, RequirementType.UNKNOWN),
            priority=enum_map_helper(llm_data.get("priority"), Priority, Priority.UNKNOWN),
            actor=enum_map_helper(llm_data.get("actor"), Actor, Actor.UNKNOWN),
            action=llm_data.get("action", ""),
            condition=llm_data.get("condition"),
            component=enum_map_helper(llm_data.get("component"), Component, Component.UNKNOWN),
            source_file=cand.source_file,
            section=cand.section,
            subsection=cand.subsection,
            page_number=cand.page_number,
            confidence=score,
            signals=signals,
        )
        if req.priority == Priority.UNKNOWN:
            req.priority = self._infer_priority_from_keywords(cand.sentence)
        return req

    def _infer_priority_from_keywords(self, text: str) -> Priority:
        t = text.lower()
        if any(k in t for k in ["critical", "mandatory", "must", "shall",
                                  "fail-safe", "fallback", "secure", "encrypted"]):
            return Priority.HIGH
        if any(k in t for k in ["should", "recommended"]):
            return Priority.MEDIUM
        if any(k in t for k in ["may", "optional", "could"]):
            return Priority.LOW
        return Priority.MEDIUM


# ─────────────────────────────────────────────────────────────────────────────
# 6.  ADAPTED VALIDATION AGENT (relaxed thresholds from profile)
# ─────────────────────────────────────────────────────────────────────────────

class AdaptedValidationAgent(ValidationAgent):
    """
    Subclasses ValidationAgent but uses profile-derived thresholds
    instead of the static CONFIG values.
    """

    def __init__(
        self,
        profile: DomainProfile,
        llm_client: Optional[BaseAsyncLLMClient] = None,
        config: PipelineConfig = CONFIG,
        event_callback: Optional[AgentEventCallback] = None,
    ):
        super().__init__(llm_client, config, event_callback)
        self.profile = profile
        # Override thresholds from profile
        # We use a custom sub-config dataclass trick: monkeypatch the instance
        object.__setattr__(self, '_conf_high', profile.confidence_high)
        object.__setattr__(self, '_conf_retry', profile.confidence_retry)

    async def _confidence_gate(self, reqs):
        """Override to use profile-derived thresholds."""
        sem = asyncio.Semaphore(self.config.validation_concurrency)

        async def _gate_one(req):
            if req.confidence >= self._conf_high:
                # Field Recovery Check: If missing actor/action, try to recover before validating
                if (req.actor == Actor.UNKNOWN or not req.action) and self.llm:
                    async with sem:
                        try:
                            recovered = await self.llm.fill_missing_fields(req.text)
                            if recovered.get("actor"):
                                req.actor = enum_map_helper(recovered.get("actor"), Actor, Actor.UNKNOWN)
                            if recovered.get("action"):
                                req.action = recovered.get("action")
                            if recovered.get("component") and req.component == Component.UNKNOWN:
                                req.component = enum_map_helper(recovered.get("component"), Component, Component.UNKNOWN)
                            req.signals.llm_retries += 1
                        except Exception:
                            pass
                req.status = Status.VALIDATED
                return req
            if req.confidence >= self._conf_retry:
                async with sem:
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
                        if new_conf >= self._conf_high:
                            req.status = Status.VALIDATED
                        else:
                            req.status = Status.NEEDS_REVIEW
                    except Exception:
                        req.status = Status.NEEDS_REVIEW
            else:
                # For implicit-obligation docs: never hard-reject, always queue for review
                if self.profile.modal_verb_rate < 0.15:
                    req.status = Status.NEEDS_REVIEW
                else:
                    req.status = Status.REJECTED
            return req

        results = await asyncio.gather(*[_gate_one(r) for r in reqs])
        return list(results)


class AdaptedReviewQueueAgent(ReviewQueueAgent):
    """Uses profile thresholds in queue decision."""

    def __init__(self, profile: DomainProfile, config=CONFIG, event_callback=None):
        super().__init__(config, event_callback)
        self.profile = profile
        object.__setattr__(self, '_conf_high', profile.confidence_high)

    async def run(self, requirements):
        await self._emit(AgentEventType.STAGE_START, f"Building review queue")
        queue, approved = [], []

        async def _classify(req):
            reason = None
            if req.confidence < self._conf_high:
                reason = "low_confidence"
            elif req.status == Status.CONFLICT:
                reason = "conflict_detected"
            elif not req.signals.rule_hit and req.signals.nlp_label not in ("REQUIREMENT", "CANDIDATE"):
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

        await self._emit(AgentEventType.STAGE_COMPLETE,
                         f"Queue: {len(queue)} | Approved: {len(approved)}")
        return queue, approved

# ─────────────────────────────────────────────────────────────────────────────
# 7.  DOMAIN-AWARE PIPELINE ORCHESTRATOR
# ─────────────────────────────────────────────────────────────────────────────

class DomainAwareRequirementExtractionPipeline(AsyncRequirementExtractionPipeline):
    """
    Extends the async pipeline to be domain-adaptive.
    1. Probes the document domain first.
    2. Swaps static agents for domain-adapted agents.
    """

    async def run(self, file_path: str, skip_storage: bool = False) -> Dict[str, Any]:
        await self._emit(AgentEventType.STAGE_START, f"Pipeline start: {file_path}")

        # Stage 1: Ingestion
        raw_blocks = await self.stage1.run(file_path)

        # Domain Probe (New Stage)
        probe = DomainProbeAgent(self.config, self._cb)
        profile = await probe.run(raw_blocks)
        
        # Adapt Stages based on Profile
        self.stage2 = AdaptedCleaningAgent(profile, self.config, self._cb)
        self.stage4 = AdaptedExtractionAgent(profile, self.llm, self.config, self._cb)
        self.stage6 = AdaptedValidationAgent(profile, self.llm, self.config, self._cb)
        self.stage7 = AdaptedReviewQueueAgent(profile, self.config, self._cb)

        # Execute the rest of the pipeline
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

        await self._emit(AgentEventType.PIPELINE_COMPLETE, "Pipeline complete", stats)

        return {
            "requirements": validated,
            "review_queue": review_queue,
            "approved":     approved,
            "stats":        stats,
            "domain_profile": profile,
        }