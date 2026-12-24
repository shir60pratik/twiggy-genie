#!/usr/bin/env python3
"""Import the Twiggy Genie v1 dataset into PostgreSQL.

Thin wrapper around ``app.seed`` so the import can be run from the repository root:

    .venv/Scripts/python.exe scripts/seed.py                 # upsert dataset records (safe to re-run)
    .venv/Scripts/python.exe scripts/seed.py --reset         # wipe catalog + commerce rows, then re-import
    .venv/Scripts/python.exe scripts/seed.py --verify-files  # compare JSON/CSV files without touching the DB
    .venv/Scripts/python.exe scripts/seed.py --create-tables # dev convenience: create schema via SQLAlchemy

Run ``alembic upgrade head`` from ``apps/api`` first so the schema exists (or pass ``--create-tables``
on a brand new development database).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
for p in (str(ROOT), str(API_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.seed import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
