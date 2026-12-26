"""Export Kural Video Studio FastAPI OpenAPI schema to ``backend/openapi.json``."""

from __future__ import annotations

import json
from pathlib import Path

from kural_api.main import create_app


def export_openapi_schema(output_path: Path | None = None) -> Path:
    """Write ``openapi.json`` deterministically and return its path."""
    target = output_path or (Path(__file__).resolve().parent.parent / "openapi.json")
    app = create_app()
    schema = app.openapi()
    target.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


def main() -> None:
    out = export_openapi_schema()
    schema = json.loads(out.read_text(encoding="utf-8"))
    print(f"Exported OpenAPI {schema.get('openapi')} ({len(schema.get('paths', {}))} paths) -> {out}")


if __name__ == "__main__":
    main()
