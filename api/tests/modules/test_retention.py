"""AC-05-22, AC-05-23, W-3: the daily retention job."""

from collections.abc import AsyncIterator
from datetime import date, datetime

import asyncpg
import pytest

from app.core.crypto import FieldCipher
from app.modules.privacy.retention import run_retention
from tests.modules.conftest import Seeder
from tests.rls.catalogue import Catalogue, build, insert

TODAY = date(2026, 12, 18)


@pytest.fixture
async def rules_reset(su: asyncpg.Connection) -> AsyncIterator[None]:
    await su.execute("UPDATE retention_rules SET years = NULL, end_action = NULL")
    yield
    await su.execute("UPDATE retention_rules SET years = NULL, end_action = NULL")


async def contact(
    su: asyncpg.Connection, cat: Catalogue, cipher: FieldCipher, plant: int, closed: str
) -> object:
    cell = cat.cells[0][0][plant]
    claim = cell.id("claims")
    await su.execute("UPDATE claims SET stage='closed', close_outcome='settled' WHERE id=$1", claim)
    await su.execute(
        "INSERT INTO claim_status_history(group_id,company_id,plant_id,claim_id,to_stage,changed_at)"
        " VALUES($1,$2,(SELECT plant_id FROM claims WHERE id=$3),$3,'closed',$4)",
        cell.group, cell.company, claim, datetime.fromisoformat(f"{closed}T10:00:00+00:00"),
    )  # fmt: skip
    row = {**cat.row("claim_contacts", cell), "claim_id": claim}
    row["name_enc"] = cipher.encrypt("name", "Surveyor Sam")
    row["email_enc"] = cipher.encrypt("email", "sam@surveyor.example")
    row["phone_enc"] = cipher.encrypt("phone", "+91 90000 11111")
    await insert(su, "claim_contacts", row)
    return row["id"]


async def test_unset_rules_do_nothing_and_set_rules_anonymise_by_closing_date(
    su: asyncpg.Connection, seed: Seeder, rules_reset: None
) -> None:
    cat = await build(su)
    company = cat.cells[0][0][0].company
    cipher = await seed.cipher("company", company)
    old = await contact(su, cat, cipher, 0, "2018-12-17")
    new = await contact(su, cat, cipher, 1, "2018-12-19")

    async def state(cid: object) -> tuple[bool, bool]:
        r = await su.fetchrow("SELECT name_enc, email_enc, phone_enc FROM claim_contacts WHERE id=$1", cid)
        assert r is not None
        gone = r["email_enc"] is None and r["phone_enc"] is None
        return gone, cipher.decrypt("name", bytes(r["name_enc"])).startswith("Former contact ")

    # AC-05-22: nothing set, nothing happens.
    report = await run_retention(TODAY)
    assert report.anonymised == 0 and await state(old) == (False, False)
    # AC-05-23: a delete rule is not carried out either (D-007).
    await su.execute("UPDATE retention_rules SET years=8, end_action='delete' WHERE record_type='claims'")
    report = await run_retention(TODAY)
    assert (
        report.anonymised == 0 and report.skipped_delete == ["claims"] and await state(old) == (False, False)
    )
    await su.execute("UPDATE retention_rules SET years=8, end_action='anonymise' WHERE record_type='claims'")
    report = await run_retention(TODAY)
    assert report.anonymised >= 1
    assert await state(old) == (True, True) and await state(new) == (False, False)
    assert (
        await su.fetchval(
            "SELECT count(*) FROM audit_log WHERE action='retention.anonymise' AND company_id=$1", company
        )
        == 1
    )
    again = await run_retention(TODAY)  # idempotent
    assert again.anonymised == 0
    # The claim itself is untouched.
    assert (
        await su.fetchval("SELECT stage FROM claims WHERE id=$1", cat.cells[0][0][0].id("claims")) == "closed"
    )
