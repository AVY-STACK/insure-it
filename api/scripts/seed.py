"""Seed a new environment with its first Platform Admin.

    uv run python scripts/seed.py --name "Asha Rao" --email asha@example.com
    uv run python scripts/seed.py --write-openapi            # docs/openapi.json

The invite link is e-mailed through the configured sender (SES API in AWS, SMTP locally).
Nothing secret is printed.
Refuses to run if a Platform user already exists. No demo data: that belongs to the demo seed."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.errors import Problem  # noqa: E402
from app.core.mail import configured_mail_sender  # noqa: E402
from app.main import create_app  # noqa: E402
from app.modules.users.bootstrap import create_platform_admin  # noqa: E402


def write_openapi(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    spec = create_app().openapi()
    path.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n", encoding="utf-8")


async def seed(name: str, email: str) -> None:
    await create_platform_admin(name, email, configured_mail_sender())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name")
    ap.add_argument("--email")
    ap.add_argument("--write-openapi", action="store_true")
    ap.add_argument("--openapi-path", default=str(ROOT.parent / "docs" / "openapi.json"))
    a = ap.parse_args()
    if a.write_openapi:
        write_openapi(Path(a.openapi_path))
        print(f"wrote {a.openapi_path}")
        return 0
    if not (a.name and a.email):
        ap.error("--name and --email are required")
    try:
        asyncio.run(seed(a.name, a.email))
    except Problem as exc:
        print(f"not seeded: {exc.detail}", file=sys.stderr)
        return 1
    print("invite sent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
