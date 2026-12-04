from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Cookie, Response

from vendii.config import Settings
from vendii.core.deps import Ctx, SettingsDep, UserCtx
from vendii.modules.identity import schemas as s
from vendii.modules.identity import service
from vendii.modules.identity import mfa
from vendii.modules.identity.service import IssuedSession, MfaChallenge
from pydantic import BaseModel, Field


class MfaChallengeOut(BaseModel):
    mfa_required: bool = True
    mfa_token: str


class MfaLoginIn(BaseModel):
    mfa_token: str
    code: str = Field(min_length=6, max_length=12)


class MfaCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=6)


def _session_or_mfa(response: Response, settings: Settings, out: IssuedSession | MfaChallenge) -> s.TokenOut | MfaChallengeOut:
    if isinstance(out, MfaChallenge):
        return MfaChallengeOut(mfa_token=out.mfa_token)
    return _session_response(response, settings, out)

router = APIRouter(tags=["identity"])


def _session_response(response: Response, settings: Settings, issued: IssuedSession) -> s.TokenOut:
    response.set_cookie(
        settings.refresh_cookie_name, issued.refresh_token, max_age=settings.refresh_token_ttl_s,
        httponly=True, secure=settings.cookie_secure, samesite="lax", path="/v1/auth",
    )
    response.headers["Cache-Control"] = "no-store"
    return s.TokenOut(access_token=issued.access_token, expires_in=issued.expires_in,
                      account_id=issued.account_id, refresh_token=issued.refresh_token)


@router.post("/v1/auth/register", response_model=s.TokenOut, status_code=201)
async def register(body: s.RegisterIn, ctx: Ctx, settings: SettingsDep, response: Response) -> s.TokenOut:
    return _session_response(response, settings, await service.register(settings, ctx, body))


@router.post("/v1/auth/login", response_model=s.TokenOut | MfaChallengeOut)
async def login(body: s.LoginIn, ctx: Ctx, settings: SettingsDep, response: Response) -> s.TokenOut | MfaChallengeOut:
    return _session_or_mfa(response, settings, await service.login(settings, ctx, body))


@router.post("/v1/auth/mfa", response_model=s.TokenOut)
async def login_mfa(body: MfaLoginIn, ctx: Ctx, settings: SettingsDep, response: Response) -> s.TokenOut:
    return _session_response(response, settings, await mfa.complete_login(settings, ctx, body.mfa_token, body.code))


@router.post("/v1/me/mfa/totp/setup")
async def mfa_setup(ctx: UserCtx, settings: SettingsDep) -> dict[str, str]:
    return await mfa.setup(settings, ctx)


@router.post("/v1/me/mfa/totp/confirm")
async def mfa_confirm(body: MfaCodeIn, ctx: UserCtx, settings: SettingsDep, response: Response) -> dict[str, object]:
    out = await mfa.confirm(settings, ctx, body.code)
    return {"recovery_codes": out["recovery_codes"], "session": _session_response(response, settings, out["session"])}


@router.post("/v1/auth/otp/request", response_model=s.OtpChallengeOut, status_code=202)
async def otp_request(body: s.OtpRequestIn, ctx: Ctx, settings: SettingsDep) -> s.OtpChallengeOut:
    return await service.request_otp(settings, ctx, body)


@router.post("/v1/auth/otp/verify", response_model=s.TokenOut | MfaChallengeOut | None)
async def otp_verify(body: s.OtpVerifyIn, ctx: Ctx, settings: SettingsDep, response: Response) -> s.TokenOut | MfaChallengeOut | None:
    issued = await service.verify_otp(settings, ctx, body)
    if issued is None:
        response.status_code = 204
        return None
    return _session_or_mfa(response, settings, issued)


@router.post("/v1/auth/refresh", response_model=s.TokenOut)
async def refresh(
    ctx: Ctx, settings: SettingsDep, response: Response, body: s.RefreshIn | None = None,
    vendii_rt: Annotated[str | None, Cookie()] = None,
) -> s.TokenOut:
    token = (body.refresh_token if body else None) or vendii_rt
    if not token:
        from vendii.core.errors import Unauthenticated

        raise Unauthenticated("no session", code="session_invalid")
    return _session_response(response, settings, await service.refresh(settings, ctx, token))


@router.post("/v1/auth/logout", status_code=204)
async def logout(ctx: Ctx, settings: SettingsDep, response: Response, body: s.RefreshIn | None = None,
                 vendii_rt: Annotated[str | None, Cookie()] = None) -> None:
    await service.logout(ctx, (body.refresh_token if body else None) or vendii_rt)
    response.delete_cookie(settings.refresh_cookie_name, path="/v1/auth")


@router.get("/v1/me", response_model=s.MeOut)
async def get_me(ctx: UserCtx) -> s.MeOut:
    return await service.me(ctx)


@router.patch("/v1/me", response_model=s.MeOut)
async def patch_me(body: s.MePatch, ctx: UserCtx) -> s.MeOut:
    return await service.update_me(ctx, body)


@router.post("/v1/organizations", response_model=s.AccountOut, status_code=201)
async def create_org(body: s.OrgIn, ctx: UserCtx) -> s.AccountOut:
    return await service.create_organization(ctx, body)


@router.get("/v1/me/export")
async def export_data(ctx: UserCtx, response: Response) -> dict[str, object]:
    response.headers["Content-Disposition"] = 'attachment; filename="vendii-my-data.json"'
    return await service.export_my_data(ctx)


class DeleteMeIn(BaseModel):
    confirm: str = Field(pattern=r"^DELETE$")


@router.post("/v1/me/delete", status_code=204)
async def delete_me(body: DeleteMeIn, ctx: UserCtx, settings: SettingsDep, response: Response) -> None:
    await service.delete_my_account(ctx)
    response.delete_cookie(settings.refresh_cookie_name, path="/v1/auth")
