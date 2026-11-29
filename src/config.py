"""Paths and constants shared by every module."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
ORIGINAL_XLSX = DATA / "original" / "Attendee Dataset.xlsx"
SAMPLE_XLSX = DATA / "sample" / "Sample Attendee Data.xlsx"
# CAMPUSPULSE_DATA_DIR lets the test-suite run against a throw-away folder.
PROCESSED = Path(os.environ.get("CAMPUSPULSE_DATA_DIR", DATA / "processed"))
IMPORTS = PROCESSED / "imports"
APP_DB = PROCESSED / "campuspulse_app.db"
PLAN_CONFIG = DATA / "scenarios" / "delhi_2027.json"

HISTORY_START = "2025-01-15"
HISTORY_END = "2025-04-20"
EVENT_START = "2025-04-12"
EVENT_END = "2025-04-13"
TZ = "Asia/Kolkata"


def has_original() -> bool:
    return ORIGINAL_XLSX.exists()


def base_workbook() -> Path:
    """The supplied workbook, or the labelled synthetic sample when the workbook is not shared."""
    return ORIGINAL_XLSX if has_original() else SAMPLE_XLSX


def base_label() -> str:
    return "CampusFest 2025 (original workbook)" if has_original() else "SYNTHETIC SAMPLE (not the RISA workbook)"


def source_db_path(dataset_id: str) -> Path:
    return PROCESSED / f"source_{dataset_id}.db"
