"""docs/openapi.json is generated (scripts/seed.py --write-openapi); a stale file fails here."""

import json
from pathlib import Path

from app.main import create_app

SPEC = Path(__file__).resolve().parents[3] / "docs" / "openapi.json"


def test_committed_openapi_matches_the_app() -> None:
    assert json.loads(SPEC.read_text()) == json.loads(json.dumps(create_app().openapi()))
