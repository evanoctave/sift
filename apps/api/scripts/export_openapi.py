"""Writes the OpenAPI schema to apps/web/openapi.json (input for the generated TS types)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sift.config import REPO_ROOT  # noqa: E402
from sift.main import app  # noqa: E402

out = REPO_ROOT / "apps" / "web" / "openapi.json"
out.write_text(json.dumps(app.openapi(), indent=1) + "\n")
print(f"wrote {out}")
