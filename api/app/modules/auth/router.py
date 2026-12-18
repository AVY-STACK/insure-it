from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.core.session import ApiRoute, ClientInfo, limiter_of, mailer_of, public
from app.core.tokens import REFRESH_COOKIE, clear_refresh_cookie, set_refresh_cookie
from app.modules.auth import service
from app.modules.auth.schemas import (
    AccessTokenResponse,
    ChallengeOnly,
    ChallengeResponse,
    EmptyBody,
    ForgotRequest,
    InviteAcceptRequest,
    InviteInfo,
    InviteTokenRequest,
    MfaSetupConfirmRequest,
    MfaSetupConfirmResponse,
    MfaSetupStartRequest,
    MfaSetupStartResponse,
    MfaVerifyRequest,
    PasswordRules,
    ResetRequest,
    SignInRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"], route_class=ApiRoute)
Client = Annotated[ClientInfo, Depends(public())]


@router.post("/sign-in", response_model=ChallengeResponse)
async def sign_in(body: SignInRequest, request: Request, client: Client) -> ChallengeResponse:
    return await service.sign_in(body, client, limiter_of(request))


@router.post("/mfa/verify", response_model=AccessTokenResponse)
async def mfa_verify(
    body: MfaVerifyRequest, request: Request, response: Response, client: Client
) -> AccessTokenResponse:
    session = await service.verify_second_factor(body, client, limiter_of(request))
    set_refresh_cookie(response, session.refresh_token)
    return AccessTokenResponse(access_token=session.access_token)


@router.post("/mfa/setup", response_model=MfaSetupStartResponse)
async def mfa_setup(body: MfaSetupStartRequest, request: Request, client: Client) -> MfaSetupStartResponse:
    secret, uri = await service.mfa_setup_start(body.challenge_token, client, limiter_of(request))
    return MfaSetupStartResponse(secret=secret, otpauth_uri=uri)


@router.post("/mfa/setup/confirm", response_model=MfaSetupConfirmResponse)
async def mfa_setup_confirm(
    body: MfaSetupConfirmRequest, request: Request, response: Response, client: Client
) -> MfaSetupConfirmResponse:
    session, codes = await service.mfa_setup_confirm(
        body.challenge_token, body.code, client, limiter_of(request)
    )
    set_refresh_cookie(response, session.refresh_token)
    return MfaSetupConfirmResponse(access_token=session.access_token, recovery_codes=codes)


@router.post("/refresh", response_model=AccessTokenResponse)
async def refresh(_: EmptyBody, request: Request, response: Response, client: Client) -> AccessTokenResponse:
    session = await service.refresh(request.cookies.get(REFRESH_COOKIE), client, mailer_of(request))
    set_refresh_cookie(response, session.refresh_token)
    return AccessTokenResponse(access_token=session.access_token)


@router.post("/sign-out", status_code=204)
async def sign_out(_: EmptyBody, request: Request, client: Client) -> Response:
    """Bound to the refresh cookie, not to an access token, so an expired token can still sign out."""
    await service.sign_out(request.cookies.get(REFRESH_COOKIE), client)
    response = Response(status_code=204)
    clear_refresh_cookie(response)
    return response


@router.post("/password/forgot", status_code=202)
async def forgot(body: ForgotRequest, request: Request, client: Client) -> dict[str, str]:
    await service.forgot_password(
        body.tier, body.alias, body.email, client, limiter_of(request), mailer_of(request)
    )
    return {"status": "accepted"}


@router.post("/password/reset", status_code=204)
async def reset(body: ResetRequest, request: Request, client: Client) -> Response:
    await service.reset_password(body.token, body.password, client, limiter_of(request))
    return Response(status_code=204)


@router.get("/password/rules", response_model=PasswordRules)
async def rules(_: Client) -> PasswordRules:
    return PasswordRules(rules=service.RULES)


@router.post("/invite/info", response_model=InviteInfo)
async def invite_info(body: InviteTokenRequest, client: Client) -> InviteInfo:
    email, scope = await service.invite_info(body.token, client)
    return InviteInfo(email=email, scope_name=scope)


@router.post("/invite/accept", response_model=ChallengeOnly)
async def invite_accept(body: InviteAcceptRequest, client: Client) -> ChallengeOnly:
    return ChallengeOnly(challenge_token=await service.accept_invite(body.token, body.password, client))
