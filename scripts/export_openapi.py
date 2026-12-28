"""Export the FastAPI OpenAPI schema to docs/openapi.json.

Usage: python scripts/export_openapi.py
CI regenerates and fails on diff — the committed schema can never drift.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("WARPSPEED_DB_PATH", ":memory:")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.main import app  # noqa: E402


def main() -> int:
    out = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    schema = app.openapi()
    out.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n")
    print(f"Wrote {out} ({len(schema.get('paths', {}))} paths)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
