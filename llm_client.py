"""
Async Requirement Extraction Agent — LLM Client
===============================================
Fully async LLM clients with retry logic, rate-limit handling,
concurrency semaphores, and structured JSON output.

All calls use asyncio — zero blocking I/O.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Base Async LLM Interface
# ---------------------------------------------------------------------------

class BaseAsyncLLMClient(ABC):
    """Abstract async interface for all LLM providers."""

    @abstractmethod
    async def analyze_requirement(
        self,
        sentence: str,
        section: Optional[str] = None,
        subsection: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Analyze a sentence and return structured extraction JSON."""
        ...

    @abstractmethod
    async def fill_missing_fields(
        self,
        requirement_text: str,
        section: Optional[str],
        missing_fields: list,
    ) -> Dict[str, Any]:
        """Infer and fill missing requirement fields."""
        ...

    @abstractmethod
    async def re_score_with_context(
        self,
        sentence: str,
        section: Optional[str],
        previous_confidence: float,
    ) -> Dict[str, Any]:
        """Re-evaluate a low-confidence candidate with richer context."""
        ...


# ---------------------------------------------------------------------------
# Async Mock Client (deterministic, no I/O)
# ---------------------------------------------------------------------------

class AsyncMockLLMClient(BaseAsyncLLMClient):
    """
    Async mock — deterministic keyword heuristics with simulated
    latency. Safe for offline/CI/demo use. Zero cost.
    """

    def __init__(self, seed_confidence: float = 0.82, simulated_latency: float = 0.0):
        self.seed_confidence = seed_confidence
        self.simulated_latency = simulated_latency

    async def analyze_requirement(
        self,
        sentence: str,
        section: Optional[str] = None,
        subsection: Optional[str] = None,
    ) -> Dict[str, Any]:
        if self.simulated_latency:
            await asyncio.sleep(self.simulated_latency)

        text_lower = sentence.lower()

        if any(k in text_lower for k in ["performance", "latency", "throughput", "timeout", "availability", "scalability"]):
            req_type = "non-functional"
        elif any(k in text_lower for k in ["constraint", "must use", "shall use", "compliance", "standard"]):
            req_type = "constraint"
        else:
            req_type = "functional"

        if any(k in text_lower for k in ["user shall", "user must", "administrator shall"]):
            actor = "user"
        elif any(k in text_lower for k in ["external system", "third-party", "api shall"]):
            actor = "external"
        else:
            actor = "system"

        action = self._extract_action(sentence)
        confidence = self._compute_confidence(sentence, section)
        priority = self._infer_priority(text_lower)

        return {
            "is_requirement": True,
            "requirement_text": sentence,
            "type": req_type,
            "actor": actor,
            "action": action,
            "condition": None,
            "confidence": confidence,
            "priority": priority,
            "component": "software",
        }

    async def fill_missing_fields(
        self,
        requirement_text: str,
        section: Optional[str],
        missing_fields: list,
    ) -> Dict[str, Any]:
        if self.simulated_latency:
            await asyncio.sleep(self.simulated_latency)

        result = {}
        if "type" in missing_fields:
            result["type"] = "functional"
        if "actor" in missing_fields:
            result["actor"] = "system"
        if "priority" in missing_fields:
            result["priority"] = "medium"
        if "component" in missing_fields:
            result["component"] = "interface" if section and "network" in section.lower() else "software"
        if "id" in missing_fields:
            result["id"] = None
        return result

    async def re_score_with_context(
        self,
        sentence: str,
        section: Optional[str],
        previous_confidence: float,
    ) -> Dict[str, Any]:
        if self.simulated_latency:
            await asyncio.sleep(self.simulated_latency)

        boost = 0.05 if section else 0.0
        return {
            "is_requirement": True,
            "confidence": round(min(0.95, previous_confidence + boost), 3),
            "requirement_text": sentence,
            "type": "functional",
            "actor": "system",
            "action": self._extract_action(sentence),
            "priority": "medium",
            "component": "software",
        }

    def _extract_action(self, sentence: str) -> str:
        match = re.search(
            r"(?:shall|must|should|will|needs to|is required to)\s+(.{3,60}?)(?:\.|,|\s+to\s+|$)",
            sentence, re.IGNORECASE,
        )
        return match.group(1).strip() if match else " ".join(sentence.split()[:10])

    def _compute_confidence(self, sentence: str, section: Optional[str]) -> float:
        base = self.seed_confidence
        length = len(sentence.split())
        if length < 5:
            base -= 0.15
        elif length > 40:
            base -= 0.10
        if section:
            base += 0.03
        return round(max(0.0, min(1.0, base)), 3)

    def _infer_priority(self, text_lower: str) -> str:
        if any(k in text_lower for k in ["must", "shall", "critical", "mandatory"]):
            return "high"
        if any(k in text_lower for k in ["should", "recommended"]):
            return "medium"
        if any(k in text_lower for k in ["may", "optional", "could"]):
            return "low"
        return "medium"


# ---------------------------------------------------------------------------
# Async OpenAI-Compatible Client
# ---------------------------------------------------------------------------

class AsyncOpenAILLMClient(BaseAsyncLLMClient):
    """
    Async OpenAI-compatible LLM client.
    - Concurrency-limited via asyncio.Semaphore
    - Exponential backoff on rate-limit / transient errors
    - Structured JSON output with fallback to mock on parse failure
    """

    def __init__(
        self,
        max_concurrent: int = 5,
        max_retries: int = 3,
        base_delay: float = 1.0,
    ):
        self.model = os.getenv("MODEL_NAME", "gpt-4o-mini")
        self.temperature = float(os.getenv("MODEL_TEMPERATURE", "0.1"))
        self.max_retries = max_retries
        self.base_delay = base_delay
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._fallback = AsyncMockLLMClient()

        try:
            from openai import AsyncOpenAI
            self._client = AsyncOpenAI(
                api_key=os.getenv("OPENAI_API_KEY"),
                base_url=os.getenv("OPENAI_BASE_URL"),
            )
        except ImportError:
            logger.error("openai package not installed. Run: pip install openai")
            raise

    async def _call_with_retry(self, messages: list) -> str:
        """Make an API call with exponential backoff retry."""
        async with self._semaphore:
            for attempt in range(self.max_retries):
                try:
                    resp = await self._client.chat.completions.create(
                        model=self.model,
                        messages=messages,
                        temperature=self.temperature,
                        response_format={"type": "json_object"},
                    )
                    return resp.choices[0].message.content
                except Exception as exc:
                    if attempt == self.max_retries - 1:
                        raise
                    wait = self.base_delay * (2 ** attempt)
                    logger.warning("LLM call failed (attempt %d/%d): %s — retrying in %.1fs",
                                   attempt + 1, self.max_retries, exc, wait)
                    await asyncio.sleep(wait)

    def _parse_json(self, content: str) -> Dict[str, Any]:
        try:
            clean = content.strip().lstrip("```json").rstrip("```").strip()
            return json.loads(clean)
        except json.JSONDecodeError:
            logger.warning("LLM returned invalid JSON: %s...", content[:80])
            return {}

    async def analyze_requirement(
        self,
        sentence: str,
        section: Optional[str] = None,
        subsection: Optional[str] = None,
    ) -> Dict[str, Any]:
        messages = [
            {"role": "system", "content": (
                "You are a precise requirements engineering assistant. "
                "Analyze the sentence and return ONLY a JSON object."
            )},
            {"role": "user", "content": f"""Sentence: {sentence}
Section: {section or "N/A"}
Subsection: {subsection or "N/A"}

Is this a software/system requirement?
Return JSON with keys:
  is_requirement (bool), requirement_text (str),
  type (functional|non-functional|constraint),
  actor (system|user|external), action (str),
  condition (str|null), confidence (0.0-1.0),
  priority (high|medium|low),
  component (software|hardware|interface)

If not a requirement: {{"is_requirement": false, "confidence": 0.0}}"""},
        ]
        try:
            content = await self._call_with_retry(messages)
            result = self._parse_json(content)
            if not result:
                return await self._fallback.analyze_requirement(sentence, section, subsection)
            return result
        except Exception as exc:
            logger.error("analyze_requirement failed: %s — using mock fallback", exc)
            return await self._fallback.analyze_requirement(sentence, section, subsection)

    async def fill_missing_fields(
        self,
        requirement_text: str,
        section: Optional[str],
        missing_fields: list,
    ) -> Dict[str, Any]:
        messages = [
            {"role": "system", "content": "Fill missing requirement fields. Return ONLY JSON."},
            {"role": "user", "content": f"""Requirement: {requirement_text}
Section: {section or "N/A"}
Missing fields: {', '.join(missing_fields)}
Return JSON with only the missing fields filled in."""},
        ]
        try:
            content = await self._call_with_retry(messages)
            return self._parse_json(content) or await self._fallback.fill_missing_fields(requirement_text, section, missing_fields)
        except Exception:
            return await self._fallback.fill_missing_fields(requirement_text, section, missing_fields)

    async def re_score_with_context(
        self,
        sentence: str,
        section: Optional[str],
        previous_confidence: float,
    ) -> Dict[str, Any]:
        messages = [
            {"role": "system", "content": "Re-evaluate requirement confidence. Return ONLY JSON."},
            {"role": "user", "content": f"""Sentence: {sentence}
Section: {section or "N/A"}
Previous confidence: {previous_confidence}
Return JSON: is_requirement, confidence, requirement_text, type, actor, action, priority, component"""},
        ]
        try:
            content = await self._call_with_retry(messages)
            return self._parse_json(content) or await self._fallback.re_score_with_context(sentence, section, previous_confidence)
        except Exception:
            return await self._fallback.re_score_with_context(sentence, section, previous_confidence)


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def get_async_llm_client(provider: str = "mock", **kwargs) -> BaseAsyncLLMClient:
    """Factory for async LLM clients."""
    provider = provider.lower()
    if provider == "mock":
        return AsyncMockLLMClient(**kwargs)
    if provider in ("openai", "azure"):
        return AsyncOpenAILLMClient(**kwargs)
    raise ValueError(f"Unknown LLM provider: {provider}")