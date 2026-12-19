from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.context import Tier

Next = Literal["totp", "mfa_setup", "password_change"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SignInRequest(Strict):
    tier: Tier
    alias: str | None = Field(None, max_length=32)
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=1024)


class ChallengeResponse(BaseModel):
    next: Next
    challenge_token: str


class MfaVerifyRequest(Strict):
    challenge_token: str = Field(max_length=2048)
    code: str | None = Field(None, max_length=16)
    recovery_code: str | None = Field(None, max_length=64)


class AccessTokenResponse(BaseModel):
    access_token: str


class MfaSetupStartRequest(Strict):
    challenge_token: str = Field(max_length=2048)


class MfaSetupStartResponse(BaseModel):
    secret: str
    otpauth_uri: str


class MfaSetupConfirmRequest(Strict):
    challenge_token: str = Field(max_length=2048)
    code: str = Field(max_length=16)


class MfaSetupConfirmResponse(BaseModel):
    access_token: str
    recovery_codes: list[str]


class EmptyBody(Strict):
    pass


class ForgotRequest(Strict):
    tier: Tier
    alias: str | None = Field(None, max_length=32)
    email: str = Field(max_length=254)


class ResetRequest(Strict):
    token: str = Field(max_length=2048)
    password: str = Field(min_length=1, max_length=1024)


class PasswordRules(BaseModel):
    rules: list[str]


class InviteTokenRequest(Strict):
    token: str = Field(max_length=2048)


class InviteInfo(BaseModel):
    email: str
    scope_name: str


class InviteAcceptRequest(Strict):
    token: str = Field(max_length=2048)
    password: str = Field(min_length=1, max_length=1024)


class ChallengeOnly(BaseModel):
    challenge_token: str
