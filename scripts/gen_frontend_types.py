"""Generate frontend/src/api-types.ts from docs/openapi.json (ADR-0006).

Maps the handful of shared contract types the UI consumes. CI regenerates
and fails on diff, so types.ts can never silently drift from the API.
Usage: python scripts/gen_frontend_types.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "docs" / "openapi.json"
OUT = ROOT / "frontend" / "src" / "api-types.ts"


def main() -> int:
    schema = json.loads(SCHEMA.read_text())
    schemas = schema.get("components", {}).get("schemas", {})
    wanted = ["RunCreate", "Approval"]
    missing = [n for n in wanted if n not in schemas]
    if missing:
        raise SystemExit(f"openapi.json missing schemas: {missing} — rerun scripts/export_openapi.py")

    def fields(name: str) -> list[tuple[str, str, bool]]:
        props = schemas[name].get("properties", {}) or {}
        required = set(schemas[name].get("required", []) or [])
        out: list[tuple[str, str, bool]] = []
        for field_name, spec in props.items():
            ref = (spec.get("anyOf") or [spec])
            items = []
            for part in ref:
                if "$ref" in part:
                    items.append(str(part["$ref"]).rsplit("/", 1)[-1])
                elif part.get("type") == "array":
                    t = (part.get("items") or {}).get("type", "unknown")
                    items.append(f"{t}[]" if field_name != "steps" else "Record<string, unknown>[]")
                elif part.get("type") == "string":
                    items.append("string")
                elif part.get("type") == "boolean":
                    items.append("boolean")
                elif part.get("type"):
                    items.append(str(part["type"]))
                elif "default" in part:
                    items.append(type(part["default"]).__name__)
            uniq = [x for x in dict.fromkeys(items) if x != "null"]
            ts = " | ".join(uniq) if uniq else "unknown"
            optional = field_name not in required or "null" in [str(p.get("type")) for p in ref]
            out.append((field_name, ts, optional))
        return out

    lines = [
        "/**",
        " * GENERATED from docs/openapi.json by scripts/gen_frontend_types.py — do not edit.",
        " * CI regenerates and fails on diff (ADR-0006). OpenAPI version: "
        f"{schema.get('openapi', '?')}, API {schema.get('info', {}).get('version', '?')}.",
        " */",
        "",
        "export interface RunCreate {",
    ]
    for name, ts, optional in fields("RunCreate"):
        lines.append(f"  {name}{'?' if optional else ''}: {ts};")
    lines += ["}", "", "export interface ApprovalRequest {"]
    for name, ts, optional in fields("Approval"):
        lines.append(f"  {name}{'?' if optional else ''}: {ts};")
    lines += [
        "}",
        "",
        "/** SSE event payload (persisted event log, ADR-0003). seq is the per-run",
        " * monotonic id used for Last-Event-ID resume. */",
        "export interface ApiStepEvent {",
        "  seq?: number;",
        "  type: string;",
        "  run_id?: string;",
        "  step_id?: string;",
        "  agent?: string;",
        "  task?: string;",
        "  model?: string;",
        "  latency_ms?: number;",
        "  tokens?: number;",
        "  attempts?: number;",
        "  attempt?: number;",
        "  outcome?: string;",
        "  error?: string;",
        "  decision?: string;",
        "  actor?: string;",
        "  approval_token?: string;",
        "  expires_at?: number | null;",
        "  est_tokens?: number;",
        "  output?: Record<string, unknown>;",
        "  payload?: Record<string, unknown>;",
        "  message?: string;",
        "  status?: string;",
        "  ts?: number;",
        "  [key: string]: unknown;",
        "}",
        "",
    ]
    OUT.write_text("\n".join(lines))
    print(f"Wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
