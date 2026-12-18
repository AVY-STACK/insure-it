"""TOTP (RFC 6238) with replay protection, and single-use recovery codes."""

import base64
import hmac
import re
import secrets
import time
from collections.abc import Iterable

import pyotp

from app.core.config import Settings
from app.core.tokens import hash_token

ISSUER = "Insure-IT"
STEP_SECONDS = 30
DEFAULT_WINDOW = 1  # accept one step either side for clock drift
RECOVERY_CODE_COUNT = 10
_CODE = re.compile(r"^[0-9]{6}$")


def new_totp_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, account: str) -> str:
    """otpauth:// URI for the QR code, shown once during set-up."""
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=ISSUER)


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STEP_SECONDS)


def verify_totp(
    secret: str,
    code: str,
    *,
    last_used_step: int | None = None,
    now: float | None = None,
    window: int = DEFAULT_WINDOW,
) -> int | None:
    """Return the time step the code matched, or None. A step at or before `last_used_step` is a replay
    and is refused. The caller stores the returned step on the user in the same transaction."""
    candidate = code.strip()
    if not _CODE.match(candidate):
        return None
    totp = pyotp.TOTP(secret)
    center = current_step(now)
    matched: int | None = None
    for step in range(center - window, center + window + 1):  # every step compared: no early exit
        if hmac.compare_digest(totp.at(step * STEP_SECONDS), candidate) and matched is None:
            matched = step
    if matched is None or (last_used_step is not None and matched <= last_used_step):
        return None
    return matched


def _normalise(code: str) -> str:
    return code.replace("-", "").replace(" ", "").strip().upper()


def generate_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    """Plain codes to show the user once, e.g. ABCD-EFGH-JKLM-NPQR (80 bits each)."""
    codes: list[str] = []
    for _ in range(count):
        raw = base64.b32encode(secrets.token_bytes(10)).decode()
        codes.append("-".join(raw[i : i + 4] for i in range(0, 16, 4)))
    return codes


def hash_recovery_code(code: str, *, settings: Settings | None = None) -> bytes:
    return hash_token("recovery:" + _normalise(code), settings=settings)


def find_recovery_code(
    code: str, stored_hashes: Iterable[bytes], *, settings: Settings | None = None
) -> bytes | None:
    """Return the stored hash that matches, or None. Single use is the caller's job: mark that row used
    with `UPDATE ... SET used_at = now() WHERE code_hash = :h AND used_at IS NULL` and accept only if one
    row changed (this also closes the race between two tasks)."""
    candidate = hash_recovery_code(code, settings=settings)
    found: bytes | None = None
    for stored in stored_hashes:
        if hmac.compare_digest(stored, candidate):
            found = stored
    return found
