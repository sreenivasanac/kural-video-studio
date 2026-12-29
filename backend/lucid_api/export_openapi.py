"""`uv run lucid-export-openapi FILE`: write the API description the web types are generated from."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from lucid_api.main import create_app


def main() -> None:
    Path(sys.argv[1]).write_text(
        json.dumps(create_app().openapi(), indent=2, ensure_ascii=False) + "\n"
    )
