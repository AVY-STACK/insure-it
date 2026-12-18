import time
from datetime import UTC, datetime, timedelta
from typing import Literal

import pytest
from argon2 import PasswordHasher

from app.core import passwords as pw
from app.core.passwords import (
    hash_password,
    needs_rehash,
    password_expired,
    validate_complexity,
    verify_password,
)

GOOD = "Tr1cky-Horse-Battery"


def test_hash_is_argon2id_and_salted() -> None:
    a, b = hash_password(GOOD), hash_password(GOOD)
    assert a.startswith("$argon2id$") and a != b
    assert verify_password(a, GOOD) and not verify_password(a, GOOD + "x")
    assert not needs_rehash(a)


def test_missing_account_still_does_argon2_work(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    class Spy(PasswordHasher):
        def verify(self, hash: str | bytes, password: str | bytes) -> Literal[True]:
            calls.append(str(hash))
            return super().verify(hash, password)

    monkeypatch.setattr(pw, "_hasher", Spy())
    assert verify_password(None, GOOD) is False
    assert len(calls) == 1 and calls[0].startswith("$argon2id$")
    # even the dummy's own placeholder text never authenticates
    assert verify_password(None, "insure-it-constant-work-placeholder") is False


def test_timing_of_missing_account_is_close_to_wrong_password() -> None:
    h = hash_password(GOOD)
    verify_password(None, "warm")
    t0 = time.perf_counter()
    verify_password(h, "wrong")
    known = time.perf_counter() - t0
    t0 = time.perf_counter()
    verify_password(None, "wrong")
    unknown = time.perf_counter() - t0
    assert unknown > known * 0.4


def test_garbage_hash_is_false_not_error() -> None:
    assert verify_password("not-a-hash", GOOD) is False


@pytest.mark.parametrize(
    ("candidate", "code"),
    [
        ("Sh0rt!a", "too_short"),
        ("alllowercase-1234!", "needs_uppercase"),
        ("ALLUPPERCASE-1234!", "needs_lowercase"),
        ("NoDigitsHere-abc!", "needs_digit"),
        ("NoSymbols1234Abcd", "needs_symbol"),
        ("Passw0rd-Strong!", "too_common"),
        ("Aaaa-bcdefg-1234", "repeated_characters"),
        ("A1!" + "b" * 130, "too_long"),
    ],
)
def test_complexity_violations(candidate: str, code: str) -> None:
    assert code in validate_complexity(candidate)


def test_complexity_accepts_good_and_rejects_personal_detail() -> None:
    assert validate_complexity(GOOD) == []
    assert "contains_personal_detail" in validate_complexity("Asha.Verma-2026!x", personal=["asha@corp.in"])


def test_age_check() -> None:
    now = datetime(2026, 12, 18, tzinfo=UTC)
    assert not password_expired(now - timedelta(days=89), now=now)
    assert password_expired(now - timedelta(days=90), now=now)
    assert password_expired(None, now=now)
