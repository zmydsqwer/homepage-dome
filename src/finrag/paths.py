"""Stable project paths; optional repo-local dependency bootstrap."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEPS = ROOT / ".deps"
if DEPS.exists() and str(DEPS) not in sys.path:
    sys.path.insert(0, str(DEPS))

DATA = ROOT / "data"
REPORTS = DATA / "reports"
PDFS = REPORTS / "pdf"
MANIFEST = REPORTS / "annual_reports_2024.json"
PROCESSED = DATA / "processed"
CHUNKS = PROCESSED / "chunks.jsonl"
EXTRACTION = PROCESSED / "extraction_report.json"
CACHE = PROCESSED / "_pages"
EVAL = ROOT / "eval"
WEB = ROOT / "web"
