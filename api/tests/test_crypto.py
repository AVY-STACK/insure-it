from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidTag
from pydantic import ValidationError

from app.core.config import Settings
from app.core.crypto import FieldCipher, LocalKeyWrapper, email_hmac


def test_round_trip_and_random_nonce() -> None:
    c = FieldCipher(b"k" * 32, uuid4())
    a, b = c.encrypt("email", "a@b.in"), c.encrypt("email", "a@b.in")
    assert a != b and b"a@b.in" not in a and c.decrypt("email", a) == "a@b.in"


def test_value_cannot_move_between_fields_or_tenants() -> None:
    c = FieldCipher(b"k" * 32, uuid4())
    blob = c.encrypt("email", "x")
    with pytest.raises(InvalidTag):
        c.decrypt("phone", blob)
    with pytest.raises(InvalidTag):
        FieldCipher(b"k" * 32, uuid4()).decrypt("email", blob)


async def test_wrapped_key_is_bound_to_its_scope() -> None:
    w, s = LocalKeyWrapper("secret"), uuid4()
    blob = await w.wrap(b"d" * 32, s)
    assert await w.unwrap(blob, s) == b"d" * 32
    with pytest.raises(InvalidTag):
        await w.unwrap(blob, uuid4())


def test_email_lookup_ignores_case_and_space() -> None:
    assert email_hmac(" A@B.in ") == email_hmac("a@b.in") != email_hmac("c@b.in")


def test_production_refuses_dev_secrets() -> None:
    with pytest.raises(ValidationError):
        Settings(env="production")
