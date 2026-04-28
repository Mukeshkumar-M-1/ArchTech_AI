"""
Async Requirement Extraction Agent — Data Models
================================================
Core dataclasses, enums, and agent event types.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from typing import Any, Callable, Coroutine, Dict, List, Optional, Set


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class FileType(Enum):
    PDF = auto()
    DOCX = auto()
    ODT = auto()
    MD = auto()
    TXT = auto()
    EXCEL = auto()
    CSV = auto()
    UNKNOWN = auto()


class BlockType(Enum):
    HEADING = auto()
    PARAGRAPH = auto()
    TABLE = auto()
    LIST_ITEM = auto()
    UNKNOWN = auto()


class RequirementType(Enum):
    FUNCTIONAL = "functional"
    NON_FUNCTIONAL = "non-functional"
    CONSTRAINT = "constraint"
    UNKNOWN = "unknown"


class Priority(Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class Actor(Enum):
    SYSTEM = "system"
    USER = "user"
    EXTERNAL = "external"
    UNKNOWN = "unknown"


class Component(Enum):
    SOFTWARE = "software"
    HARDWARE = "hardware"
    INTERFACE = "interface"
    UNKNOWN = "unknown"


class Status(Enum):
    PENDING = "pending"
    VALIDATED = "validated"
    REJECTED = "rejected"
    NEEDS_REVIEW = "needs_review"
    CONFLICT = "conflict"
    SUPERSEDED = "superseded"


class ReviewAction(Enum):
    APPROVE = auto()
    EDIT = auto()
    REJECT = auto()


# ---------------------------------------------------------------------------
# Agent Event System
# ---------------------------------------------------------------------------

class AgentEventType(Enum):
    """Events emitted by each agent stage for observability."""
    STAGE_START = "stage_start"
    STAGE_COMPLETE = "stage_complete"
    STAGE_ERROR = "stage_error"
    ITEM_PROCESSED = "item_processed"
    LLM_CALL_START = "llm_call_start"
    LLM_CALL_COMPLETE = "llm_call_complete"
    LLM_CALL_RETRY = "llm_call_retry"
    QUALITY_FILTER = "quality_filter"
    DUPLICATE_DETECTED = "duplicate_detected"
    CONFLICT_DETECTED = "conflict_detected"
    REVIEW_QUEUED = "review_queued"
    STORED = "stored"
    PIPELINE_COMPLETE = "pipeline_complete"


@dataclass
class AgentEvent:
    """Structured event emitted by async agents."""
    event_type: AgentEventType
    stage: str
    message: str
    data: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event": self.event_type.value,
            "stage": self.stage,
            "message": self.message,
            "data": self.data,
            "timestamp": self.timestamp.isoformat(),
        }


# Async event callback type
AgentEventCallback = Callable[[AgentEvent], Coroutine[Any, Any, None]]


# ---------------------------------------------------------------------------
# Stage Data Models
# ---------------------------------------------------------------------------

@dataclass
class RawBlock:
    """Output of Stage 1 — Document Ingestion."""
    raw_text: str
    page_number: Optional[int] = None
    source_file: str = ""
    block_type: BlockType = BlockType.UNKNOWN
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SentenceObject:
    """Output of Stage 2 — Parsing & Cleaning."""
    cleaned_text: str
    original_text: str
    page_number: Optional[int] = None
    source_file: str = ""
    block_type: BlockType = BlockType.UNKNOWN
    parent_block_metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class StructuredCandidate:
    """Output of Stage 3 — Semantic Structuring."""
    sentence: str
    section: Optional[str] = None
    subsection: Optional[str] = None
    sub_subsection: Optional[str] = None
    block_type: BlockType = BlockType.UNKNOWN
    page_number: Optional[int] = None
    source_file: str = ""
    table_context: bool = False
    list_context: bool = False
    original_text: str = ""


@dataclass
class ExtractionSignals:
    """Signals collected during Stage 4 extraction."""
    rule_hit: bool = False
    nlp_label: str = "UNKNOWN"
    llm_confidence: float = 0.0
    llm_output: Optional[Dict[str, Any]] = None
    llm_retries: int = 0


@dataclass
class ExtractedRequirement:
    """Core requirement object — flows through Stages 4-8."""
    id: Optional[str] = None
    text: str = ""
    original_text: str = ""
    req_type: RequirementType = RequirementType.UNKNOWN
    priority: Priority = Priority.UNKNOWN
    actor: Actor = Actor.UNKNOWN
    action: str = ""
    condition: Optional[str] = None
    component: Component = Component.UNKNOWN
    source_file: str = ""
    section: Optional[str] = None
    subsection: Optional[str] = None
    page_number: Optional[int] = None
    confidence: float = 0.0
    signals: ExtractionSignals = field(default_factory=ExtractionSignals)
    version: int = 1
    status: Status = Status.PENDING
    created_at: datetime = field(default_factory=datetime.utcnow)
    conflict_id: Optional[str] = None
    duplicate_of: Optional[str] = None


@dataclass
class ReviewQueueItem:
    """Item in the human review queue (Stage 7)."""
    requirement: ExtractedRequirement
    reason: str
    suggested_action: Optional[str] = None


# ---------------------------------------------------------------------------
# Utility Functions
# ---------------------------------------------------------------------------

def generate_req_id(text: str, prefix: str = "REQ") -> str:
    short_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()[:4].upper()
    return f"{prefix}-{short_hash}"


def auto_increment_id(existing_id: str, existing_ids: Set[str]) -> str:
    suffix = ord("A")
    new_id = f"{existing_id}-{chr(suffix)}"
    while new_id in existing_ids:
        suffix += 1
        if suffix > ord("Z"):
            new_id = f"{existing_id}-AA"
            break
        new_id = f"{existing_id}-{chr(suffix)}"
    return new_id