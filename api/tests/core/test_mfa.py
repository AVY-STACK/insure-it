import pyotp
import pytest

from app.core.mfa import (
    STEP_SECONDS,
    current_step,
    find_recovery_code,
    generate_recovery_codes,
    hash_recovery_code,
    new_totp_secret,
    provisioning_uri,
    verify_totp,
)

T0 = 1_800_000_000.0
SECRET = new_totp_secret()


def code_at(t: float) -> str:
    return pyotp.TOTP(SECRET).at(int(t))


def test_valid_code_returns_matched_step() -> None:
    assert verify_totp(SECRET, code_at(T0), now=T0) == current_step(T0)


def test_replayed_code_rejected_with_stored_step() -> None:
    step = verify_totp(SECRET, code_at(T0), now=T0)
    assert step is not None
    assert verify_totp(SECRET, code_at(T0), last_used_step=step, now=T0 + 5) is None
    # an older step inside the drift window is also refused once a newer one was used
    assert verify_totp(SECRET, code_at(T0 - STEP_SECONDS), last_used_step=step, now=T0) is None
    # the next step still works
    assert (
        verify_totp(SECRET, code_at(T0 + STEP_SECONDS), last_used_step=step, now=T0 + STEP_SECONDS)
        == step + 1
    )


def test_one_step_of_drift_only() -> None:
    assert verify_totp(SECRET, code_at(T0 - STEP_SECONDS), now=T0) == current_step(T0) - 1
    assert verify_totp(SECRET, code_at(T0 + STEP_SECONDS), now=T0) == current_step(T0) + 1
    assert verify_totp(SECRET, code_at(T0 - 2 * STEP_SECONDS), now=T0) is None
    assert verify_totp(SECRET, code_at(T0 + 2 * STEP_SECONDS), now=T0) is None


@pytest.mark.parametrize("bad", ["", "12345", "1234567", "abcdef", "12 456", "١٢٣٤٥٦"])
def test_malformed_codes_rejected(bad: str) -> None:
    assert verify_totp(SECRET, bad, now=T0) is None


def test_wrong_code_and_other_secret_rejected() -> None:
    other = pyotp.TOTP(new_totp_secret()).at(int(T0))
    assert verify_totp(SECRET, other, now=T0) is None


def test_provisioning_uri() -> None:
    uri = provisioning_uri(SECRET, "asha@corp.in")
    assert uri.startswith("otpauth://totp/") and "issuer=Insure-IT" in uri and f"secret={SECRET}" in uri


def test_recovery_codes_are_ten_unique_and_hash_normalises() -> None:
    codes = generate_recovery_codes()
    assert len(codes) == 10 == len(set(codes))
    c = codes[0]
    assert len(c) == 19 and c.count("-") == 3
    assert hash_recovery_code(c) == hash_recovery_code(c.lower().replace("-", " "))
    assert len({hash_recovery_code(x) for x in codes}) == 10
    assert hash_recovery_code(c) != c.encode()


def test_find_recovery_code() -> None:
    codes = generate_recovery_codes()
    hashes = [hash_recovery_code(c) for c in codes]
    assert find_recovery_code(codes[3], hashes) == hashes[3]
    assert find_recovery_code("AAAA-BBBB-CCCC-DDDD", hashes) is None
    assert find_recovery_code(codes[3], []) is None
