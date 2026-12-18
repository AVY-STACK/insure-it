"""Password hashing (argon2id), complexity rules and age check."""

import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

MIN_LENGTH = 12
MAX_LENGTH = 128  # bounds hashing work for an oversized submission
_COMMON = ("password", "welcome", "qwerty", "letmein", "insureit", "admin123", "123456")
_MIN_TOKEN = 4
_LEET = str.maketrans("013457@$", "oleastas")

# argon2-cffi defaults are argon2id with the RFC 9106 low-memory profile (t=3, m=64 MiB, p=4).
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


@lru_cache
def _dummy_hash() -> str:
    """Hash of a throwaway value, made once, so a missing account costs the same as a wrong password."""
    return _hasher.hash("insure-it-constant-work-placeholder")


def verify_password(stored_hash: str | None, password: str) -> bool:
    """Always performs one argon2 verification. Pass None when the account does not exist or has no
    password: the same work is done and the answer is False."""
    target = stored_hash or _dummy_hash()
    try:
        ok = _hasher.verify(target, password)
    except (VerificationError, InvalidHashError):
        return False
    return ok and stored_hash is not None


def needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)


def validate_complexity(password: str, *, personal: Sequence[str] = ()) -> list[str]:
    """Return violation codes (empty when acceptable). `personal` holds the user's own name or email
    so they cannot be used inside the password."""
    problems: list[str] = []
    if len(password) < MIN_LENGTH:
        problems.append("too_short")
    if len(password) > MAX_LENGTH:
        problems.append("too_long")
    if not re.search(r"[a-z]", password):
        problems.append("needs_lowercase")
    if not re.search(r"[A-Z]", password):
        problems.append("needs_uppercase")
    if not re.search(r"[0-9]", password):
        problems.append("needs_digit")
    if not re.search(r"[^A-Za-z0-9]", password):
        problems.append("needs_symbol")
    if re.search(r"(.)\1{3,}", password, re.IGNORECASE):
        problems.append("repeated_characters")
    low = password.lower()
    if any(w in low or w in low.translate(_LEET) for w in _COMMON):
        problems.append("too_common")
    parts = (t for item in personal for t in re.split(r"[^a-z0-9]+", item.lower()) if len(t) >= _MIN_TOKEN)
    if any(t in low for t in parts):
        problems.append("contains_personal_detail")
    return problems


def password_expired(
    changed_at: datetime | None, *, now: datetime | None = None, max_age_days: int | None = None
) -> bool:
    """90-day rotation. No recorded change date counts as expired."""
    if changed_at is None:
        return True
    days = get_settings().password_max_age_days if max_age_days is None else max_age_days
    return (now or datetime.now(UTC)) - changed_at >= timedelta(days=days)
