"""
Async Requirement Extraction Agent — Configuration
===================================================
Centralized configuration, thresholds, weights, and concurrency settings.
"""
from dataclasses import dataclass
from typing import List


@dataclass(frozen=True)
class PipelineConfig:
    """Immutable pipeline configuration."""

    # -- Stage 1: Ingestion --
    ocr_enabled: bool = True
    ocr_dpi: int = 300
    min_text_length_threshold: int = 50

    # -- Stage 2: Cleaning --
    normalize_keywords: bool = True
    fix_broken_ids: bool = True

    # -- Stage 2/3: Quality Filter --
    min_requirement_words: int = 3
    min_requirement_chars: int = 15

    # -- Stage 4: Extraction Weights --
    weight_rule: float = 0.40
    weight_nlp: float = 0.30
    weight_llm: float = 0.30

    # -- Stage 4: Concurrency --
    # How many LLM calls run in parallel during extraction
    extraction_concurrency: int = 10
    # How many field-recovery LLM calls run in parallel
    validation_concurrency: int = 5

    # -- Stage 6: Validation Thresholds --
    confidence_high: float = 0.75
    confidence_retry: float = 0.50
    similarity_duplicate_threshold: float = 0.90
    penalty_per_recovered_field: float = 0.05

    # -- Stage 4: LLM Gate --
    llm_gate_rule_hit: bool = True
    llm_gate_nlp_score: float = 0.3

    # -- NLP / Embeddings --
    spacy_model: str = "en_core_web_sm"
    sentence_transformer_model: str = "all-MiniLM-L6-v2"

    # -- Storage --
    db_path: str = "requirements.db"

    # -- Logging --
    log_level: str = "INFO"
    log_format: str = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"


# -- Rule Patterns (Stage 4, Layer 1) --
REQUIREMENT_KEYWORDS: List[str] = [
    r"REQ-\d+",
    r"SYS-\d+",
    r"the system shall",
    r"\bmust\b",
    r"\bshall\b",
    r"\bshould\b",
    r"\brequired to\b",
    r"\bmandatory\b",
    r"\bwill\b",
    r"\bneeds to\b",
]

PRIORITY_KEYWORDS = {
    "high":   ["critical", "mandatory", "must", "shall", "high priority"],
    "medium": ["should", "recommended", "medium priority"],
    "low":    ["may", "could", "optional", "low priority", "nice to have"],
}

CONFIG = PipelineConfig()