"""Daily retention job. Schedule once a day (EventBridge to an ECS task). Prints counts only.

uv run python scripts/retention.py"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.logs import configure_logging
from app.modules.privacy.retention import run_retention


def main() -> int:
    configure_logging()
    r = asyncio.run(run_retention())
    print(
        f"anonymised={r.anonymised} companies={r.companies} skipped_delete={len(r.skipped_delete)}"
        f" unsupported={len(r.unsupported)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
