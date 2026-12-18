"""Column encryption: AES-256-GCM with one data key per tenant scope, wrapped by KMS (or a local key)."""

import hashlib
import hmac
import os
from typing import Protocol
from uuid import UUID

import aioboto3
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

_VERSION = b"\x01"
_NONCE = 12


class KeyWrapper(Protocol):
    async def wrap(self, key: bytes, scope_id: UUID) -> bytes: ...
    async def unwrap(self, blob: bytes, scope_id: UUID) -> bytes: ...


def seal(key: bytes, plaintext: bytes, aad: bytes) -> bytes:
    nonce = os.urandom(_NONCE)
    return _VERSION + nonce + AESGCM(key).encrypt(nonce, plaintext, aad)


def unseal(key: bytes, blob: bytes, aad: bytes) -> bytes:
    if blob[:1] != _VERSION:
        raise ValueError("unknown ciphertext version")
    return AESGCM(key).decrypt(blob[1 : 1 + _NONCE], blob[1 + _NONCE :], aad)


class LocalKeyWrapper:
    """Local development and tests only. Settings refuse to start production without KMS."""

    def __init__(self, secret: str) -> None:
        self._key = hashlib.sha256(secret.encode()).digest()

    async def wrap(self, key: bytes, scope_id: UUID) -> bytes:
        return seal(self._key, key, scope_id.bytes)

    async def unwrap(self, blob: bytes, scope_id: UUID) -> bytes:
        return unseal(self._key, blob, scope_id.bytes)


class KmsKeyWrapper:
    def __init__(self, key_id: str, region: str) -> None:
        self._key_id, self._region = key_id, region

    async def wrap(self, key: bytes, scope_id: UUID) -> bytes:
        async with aioboto3.Session().client("kms", region_name=self._region) as kms:
            out = await kms.encrypt(
                KeyId=self._key_id, Plaintext=key, EncryptionContext={"scope": str(scope_id)}
            )
        return bytes(out["CiphertextBlob"])

    async def unwrap(self, blob: bytes, scope_id: UUID) -> bytes:
        async with aioboto3.Session().client("kms", region_name=self._region) as kms:
            out = await kms.decrypt(
                KeyId=self._key_id, CiphertextBlob=blob, EncryptionContext={"scope": str(scope_id)}
            )
        return bytes(out["Plaintext"])


def get_wrapper() -> KeyWrapper:
    s = get_settings()
    if s.kms_key_id:
        return KmsKeyWrapper(s.kms_key_id, s.aws_region)
    return LocalKeyWrapper(s.local_master_key.get_secret_value())


class FieldCipher:
    """Encrypts personal fields. The scope and field name are authenticated, so values cannot be moved."""

    def __init__(self, key: bytes, scope_id: UUID) -> None:
        self._key, self._scope = key, scope_id

    def _aad(self, field: str) -> bytes:
        return self._scope.bytes + field.encode()

    def encrypt(self, field: str, value: str) -> bytes:
        return seal(self._key, value.encode(), self._aad(field))

    def decrypt(self, field: str, blob: bytes) -> str:
        return unseal(self._key, blob, self._aad(field)).decode()


def email_hmac(email: str) -> bytes:
    secret = get_settings().hmac_secret.get_secret_value().encode()
    return hmac.new(secret, email.strip().lower().encode(), hashlib.sha256).digest()
