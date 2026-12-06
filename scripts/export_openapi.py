"""Export FastAPI OpenAPI specification deterministically to packages/contracts/openapi.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
API_ROOT = REPO_ROOT / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from axiom.core.config import Settings  # noqa: E402
from axiom.main import create_app  # noqa: E402


def main() -> None:
    temp_settings = Settings(
        database_url="sqlite:///:memory:",
        storage_location=REPO_ROOT / "var" / "openapi_probe_storage",
        cache_location=REPO_ROOT / "var" / "openapi_probe_cache",
        export_location=REPO_ROOT / "var" / "openapi_probe_exports",
    )
    app = create_app(temp_settings)
    schema = app.openapi()

    output_path = REPO_ROOT / "packages" / "contracts" / "openapi.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote OpenAPI schema to {output_path}")


if __name__ == "__main__":
    main()
