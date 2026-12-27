"""Stable imports for regressions independent of the editable startup file."""

from pathlib import Path

LEGACY_BOARD = Path(__file__).with_name("nfb_legacy.s3dx")
