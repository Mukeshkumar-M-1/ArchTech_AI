#!/usr/bin/env python3
"""
Async Requirement Extraction Agent — CLI Entry Point
====================================================

Usage:
    python main.py ingest path/to/document.pdf
    python main.py demo
    python main.py db-dump

Environment Variables:
    LLM_PROVIDER=mock|openai    (default: mock)
    OPENAI_API_KEY              (required if provider=openai)
    OPENAI_BASE_URL             (optional)
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

from config import CONFIG
from llm_client import get_async_llm_client
from models import AgentEvent, AgentEventType
from pipeline import ReviewAction
from domain_agent import DomainAwareRequirementExtractionPipeline

load_dotenv()


# =============================================================================
# EVENT STREAMING — real-time console output
# =============================================================================

STAGE_ICONS = {
    "ingestion":      "📄",
    "cleaning":       "🧹",
    "structuring":    "🏗️",
    "extraction":     "🔍",
    "output_builder": "📦",
    "validation":     "✅",
    "review_queue":   "👁️",
    "storage":        "💾",
    "orchestrator":   "🚀",
}

EVENT_COLORS = {
    AgentEventType.STAGE_START:       "\033[96m",   # cyan
    AgentEventType.STAGE_COMPLETE:    "\033[92m",   # green
    AgentEventType.STAGE_ERROR:       "\033[91m",   # red
    AgentEventType.LLM_CALL_START:    "\033[93m",   # yellow
    AgentEventType.LLM_CALL_COMPLETE: "\033[92m",   # green
    AgentEventType.LLM_CALL_RETRY:    "\033[33m",   # orange
    AgentEventType.DUPLICATE_DETECTED:"\033[35m",   # magenta
    AgentEventType.CONFLICT_DETECTED: "\033[91m",   # red
    AgentEventType.REVIEW_QUEUED:     "\033[33m",   # orange
    AgentEventType.STORED:            "\033[94m",   # blue
    AgentEventType.PIPELINE_COMPLETE: "\033[92m",   # green
}
RESET = "\033[0m"


async def console_event_stream(event: AgentEvent):
    """Pretty-print pipeline events to console in real-time."""
    icon  = STAGE_ICONS.get(event.stage, "⚙️")
    color = EVENT_COLORS.get(event.event_type, "")
    ts    = event.timestamp.strftime("%H:%M:%S.%f")[:-3]
    print(f"{color}[{ts}] {icon} [{event.stage:>14}] {event.message}{RESET}")


# =============================================================================
# SETUP
# =============================================================================

def setup_logging():
    logging.basicConfig(
        level=getattr(logging, CONFIG.log_level),
        format=CONFIG.log_format,
    )


def create_sample_document(path: str = "sample_spec.txt") -> str:
    content = """\
3.0 System Overview
===================

This document specifies the requirements for the Authentication Module.

3.1 Authentication
------------------

3.1.1 Login
~~~~~~~~~~~

REQ-001: The system shall authenticate users via username and password.

REQ-002: The system must lock the account after 5 failed login attempts.

The login page should be responsive and accessible.

3.1.2 Password Policy
~~~~~~~~~~~~~~~~~~~~~

REQ-003: Passwords shall be at least 12 characters long and contain uppercase,
lowercase, and special characters.

Passwords must be hashed using bcrypt with a minimum cost factor of 12.

3.2 Network Requirements
------------------------

REQ-004: The system shall timeout idle sessions after 30 seconds.

REQ-005: All API communications must use TLS 1.3 or higher.

The network latency should not exceed 100ms under normal load.

3.3 Performance
---------------

REQ-006: The system shall handle 10,000 concurrent users with 99.9% availability.

Response time must be under 200ms for 95th percentile.

3.4 Constraints
---------------

REQ-007: The system must comply with GDPR and SOC2 standards.

REQ-008: Deployment shall use Kubernetes v1.28 or higher.

Note: This is a description, not a requirement.

4.0 User Management
===================

4.1 Registration
----------------

REQ-009: Users must provide a valid email address during registration.

REQ-010: The system shall send a verification email within 60 seconds.

Duplicate entry for testing:
REQ-010: The system shall send a verification email within 60 seconds.

Conflict example:
REQ-011: The idle timeout shall be 45 seconds.
"""
    Path(path).write_text(content, encoding="utf-8")
    return path


def print_requirement(req, indent: int = 2):
    prefix = " " * indent
    print(f"{prefix}ID:          {req.id}")
    print(f"{prefix}Text:        {req.text[:100]}{'...' if len(req.text) > 100 else ''}")
    print(f"{prefix}Type:        {req.req_type.value}")
    print(f"{prefix}Priority:    {req.priority.value}")
    print(f"{prefix}Actor:       {req.actor.value}")
    print(f"{prefix}Action:      {req.action}")
    print(f"{prefix}Component:   {req.component.value}")
    print(f"{prefix}Section:     {req.section or 'N/A'}")
    print(f"{prefix}Confidence:  {req.confidence}")
    print(f"{prefix}Status:      {req.status.value}")
    if req.conflict_id:
        print(f"{prefix}Conflict ID: {req.conflict_id}")
    if req.duplicate_of:
        print(f"{prefix}Duplicate of: {req.duplicate_of}")
    print()


# =============================================================================
# COMMANDS
# =============================================================================

async def async_cmd_ingest(args):
    setup_logging()
    provider = os.getenv("LLM_PROVIDER", "mock")
    llm = get_async_llm_client(provider)
    pipeline = DomainAwareRequirementExtractionPipeline(
        llm_client=llm,
        event_callback=console_event_stream,
    )

    t0 = time.perf_counter()
    result = await pipeline.run(args.file)
    elapsed = time.perf_counter() - t0

    print("\n" + "=" * 70)
    print(f"PIPELINE RESULTS  ({elapsed:.2f}s)")
    print("=" * 70)
    print(f"\nStats: {json.dumps(result['stats'], indent=2)}\n")

    print("-" * 70)
    print("AUTO-APPROVED REQUIREMENTS")
    print("-" * 70)
    for req in result["approved"]:
        print_requirement(req)

    if result["review_queue"]:
        print("-" * 70)
        print("REVIEW QUEUE (Human-in-Loop)")
        print("-" * 70)
        for item in result["review_queue"]:
            print(f"  Reason: {item.reason}")
            print_requirement(item.requirement)

    if args.store:
        print("Requirements stored in database:", CONFIG.db_path)


async def async_cmd_demo(args):
    setup_logging()
    samples = {
        "TXT": create_sample_document("sample_spec.txt"),
    }

    provider = os.getenv("LLM_PROVIDER", "mock")
    llm = get_async_llm_client(provider)
    pipeline = DomainAwareRequirementExtractionPipeline(
        llm_client=llm,
        event_callback=console_event_stream,
    )

    for fmt_name, file_path in samples.items():
        if not os.path.exists(file_path):
            print(f"Skipping {fmt_name} — file not found")
            continue

        print("\n" + "=" * 70)
        print(f"TESTING FORMAT: {fmt_name}")
        print("=" * 70)

        try:
            t0 = time.perf_counter()
            result = await pipeline.run(file_path, skip_storage=True)
            elapsed = time.perf_counter() - t0

            print(f"\nElapsed: {elapsed:.2f}s")
            print(f"Stats: {json.dumps(result['stats'], indent=2)}\n")

            print("-" * 70)
            print("APPROVED REQUIREMENTS")
            print("-" * 70)
            for req in result["approved"]:
                print_requirement(req)

            if result["review_queue"]:
                print("-" * 70)
                print("REVIEW QUEUE")
                print("-" * 70)
                for item in result["review_queue"]:
                    print(f"  Reason: {item.reason}")
                    print_requirement(item.requirement)

        except Exception as exc:
            print(f"ERROR processing {fmt_name}: {exc}")
            import traceback
            traceback.print_exc()

    print("\n" + "=" * 70)
    print("DEMO COMPLETE")
    print("=" * 70)


async def async_cmd_db_dump(args):
    from pipeline import StorageAgent
    store = StorageAgent(db_path=CONFIG.db_path)
    rows = await store.fetch_all()
    output_path = args.output or "requirements_dump.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, default=str)
    print(f"Database contents ({len(rows)} rows) saved to: {output_path}")


# =============================================================================
# SYNC WRAPPERS (asyncio.run entry points)
# =============================================================================

def cmd_ingest(args):
    asyncio.run(async_cmd_ingest(args))


def cmd_demo(args):
    asyncio.run(async_cmd_demo(args))


def cmd_db_dump(args):
    asyncio.run(async_cmd_db_dump(args))


# =============================================================================
# ARGPARSE
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Async Requirement Extraction Agent Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_ingest = subparsers.add_parser("ingest", help="Ingest a document")
    p_ingest.add_argument("file", help="Path to PDF, DOCX, ODT, MD, TXT, XLSX, XLS, or CSV")
    p_ingest.add_argument("--store", action="store_true", default=True)
    p_ingest.set_defaults(func=cmd_ingest)

    p_demo = subparsers.add_parser("demo", help="Run demo with sample document")
    p_demo.set_defaults(func=cmd_demo)

    p_db = subparsers.add_parser("db-dump", help="Dump database contents as JSON")
    p_db.add_argument("--output", "-o", help="Output path (default: requirements_dump.json)")
    p_db.set_defaults(func=cmd_db_dump)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()