from __future__ import annotations

import secrets
import uuid
from typing import Annotated
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Cookie, Form, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.deps import Ctx, SettingsDep, UserCtx, limit
from vendii.core.errors import DomainError
from vendii.core.redis import redis
from vendii.modules.identity import business, groups, mfa, oauth, service
from vendii.modules.identity import schemas as s
from vendii.modules.identity.service import IssuedSession, MfaChallenge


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
                      account_id=issued.account_id, refresh_token=issued.refresh_token,
                      business_account_id=issued.business_account_id)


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


# --- social sign-in ------------------------------------------------------------------------------------------

def _web(settings: Settings, locale: str, path: str, **q: str) -> str:
    from urllib.parse import urlencode

    loc = locale if locale in {"sq", "en", "it", "ar"} else "sq"
    query = urlencode({k: v for k, v in q.items() if v})
    return f"{settings.public_web_url.rstrip('/')}/{loc}{path}" + (f"?{query}" if query else "")


@router.get("/v1/auth/oauth/providers")
async def oauth_providers(settings: SettingsDep) -> dict[str, list[str]]:
    """Ways in that work on this deployment: social providers with keys, and where one-time codes can go."""
    from vendii.modules.notify.channels import whatsapp_ready

    return {"providers": list(oauth.enabled(settings)),
            "otp_channels": ["email", *(["whatsapp"] if whatsapp_ready(settings) else [])]}


@router.get("/v1/auth/oauth/{provider}/start", dependencies=[limit("oauth_start", per_ip=30, window_s=600)])
async def oauth_start(provider: oauth.Provider, settings: SettingsDep, next: str | None = None,
                      locale: str = "sq", hop: int = 0) -> RedirectResponse:
    # The cookie that ties this sign-in to this browser must be set by the host the provider calls back
    # (public_api_url). The web app may reach this endpoint through its own origin (a proxy), so the browser is
    # first sent to that host once, and the cookie is set there.
    api = urlsplit(settings.public_api_url)
    if api.hostname and not hop:
        query = urlencode({k: v for k, v in {"next": next, "locale": locale, "hop": "1"}.items() if v})
        return RedirectResponse(f"{settings.public_api_url.rstrip('/')}/v1/auth/oauth/{provider}/start?{query}",
                                status_code=303, headers={"Cache-Control": "no-store"})
    browser = secrets.token_urlsafe(32)
    try:
        url = await oauth.start(settings, provider, next_path=next, locale=locale, browser=browser)
    except DomainError as exc:
        return RedirectResponse(_web(settings, locale, "/login", oauth_error=exc.code or "unavailable"), status_code=303)
    resp = RedirectResponse(url, status_code=303, headers={"Cache-Control": "no-store"})
    secure = api.scheme == "https"
    # SameSite=None so Apple's cross-site form POST back still carries it (Secure is required for that).
    resp.set_cookie(oauth.BROWSER_COOKIE, browser, max_age=oauth.STATE_TTL_S, path="/v1/auth/oauth", httponly=True,
                    secure=secure, samesite="none" if secure else "lax")
    return resp


async def _oauth_finish(provider: oauth.Provider, ctx: RequestContext, settings: Settings, *, code: str | None,
                        state: str | None, error: str | None, apple_user: str | None,
                        browser: str | None) -> RedirectResponse:
    import json

    locale, next_path = "sq", "/"
    try:
        data = await oauth.take_state(provider, state or "")
        locale, next_path = data["loc"], data["next"]
        oauth.check_browser(data, browser)
        if error or not code:
            raise oauth.OAuthError("cancelled" if error == "access_denied" or error == "user_cancelled_authorize" else "failed")
        tokens = await oauth.exchange(settings, provider, code, data["v"])
        user_blob = None
        if apple_user:
            try:
                user_blob = json.loads(apple_user)
            except ValueError:
                user_blob = None
        prof = await oauth.identify(settings, provider, tokens["id_token"], data["n"], user_blob)
        async with db.transaction(ctx) as conn:
            user_id = (await oauth.attach(conn, ctx, prof, uuid.UUID(data["link"])) if data.get("link")
                       else await oauth.link_or_create(conn, ctx, prof, locale))
            issued = await service._session_or_challenge(conn, settings, user_id)
    except oauth.OAuthError as exc:
        return RedirectResponse(_web(settings, locale, "/login", oauth_error=exc.code), status_code=303)
    except DomainError as exc:
        return RedirectResponse(_web(settings, locale, "/login", oauth_error=exc.code or "failed"), status_code=303)
    if isinstance(issued, MfaChallenge):
        return RedirectResponse(_web(settings, locale, "/auth/done", next=next_path, mfa=issued.mfa_token), status_code=303)
    # The provider calls back on the API host, which may be a different site from the web app. A cookie set
    # here would be third-party and dropped by the browser, so hand the session over with a one-time code
    # that the web app redeems through its own origin (POST /v1/auth/handoff), where the cookie is first-party.
    handoff = secrets.token_urlsafe(32)
    await redis().set(f"auth:handoff:{handoff}", issued.refresh_token, ex=HANDOFF_TTL_S)
    resp = RedirectResponse(_web(settings, locale, "/auth/done", next=next_path, h=handoff), status_code=303)
    resp.headers["Cache-Control"] = "no-store"
    return resp


HANDOFF_TTL_S = 120


class HandoffIn(BaseModel):
    code: str = Field(min_length=20, max_length=100)


@router.post("/v1/auth/handoff", response_model=s.TokenOut,
             dependencies=[limit("auth_handoff", per_ip=30, window_s=600)])
async def auth_handoff(body: HandoffIn, ctx: Ctx, settings: SettingsDep, response: Response) -> s.TokenOut:
    """Redeem the one-time code from a social sign-in: sets the session cookie on the caller's origin."""
    token = await redis().getdel(f"auth:handoff:{body.code}")
    if not token:
        from vendii.core.errors import Unauthenticated

        raise Unauthenticated("sign-in link expired, please try again", code="handoff_invalid")
    return _session_response(response, settings, await service.refresh(settings, ctx, str(token)))


OAuthBrowser = Annotated[str | None, Cookie(alias=oauth.BROWSER_COOKIE)]


def _forget_browser(resp: RedirectResponse) -> RedirectResponse:
    resp.delete_cookie(oauth.BROWSER_COOKIE, path="/v1/auth/oauth")
    return resp


@router.get("/v1/auth/oauth/{provider}/callback")
async def oauth_callback(provider: oauth.Provider, ctx: Ctx, settings: SettingsDep, browser: OAuthBrowser = None,
                         code: str | None = None, state: str | None = None, error: str | None = None) -> RedirectResponse:
    return _forget_browser(await _oauth_finish(provider, ctx, settings, code=code, state=state, error=error,
                                               apple_user=None, browser=browser))


@router.post("/v1/auth/oauth/{provider}/callback")
async def oauth_callback_post(provider: oauth.Provider, ctx: Ctx, settings: SettingsDep, browser: OAuthBrowser = None,
                              code: Annotated[str | None, Form()] = None, state: Annotated[str | None, Form()] = None,
                              error: Annotated[str | None, Form()] = None,
                              user: Annotated[str | None, Form()] = None) -> RedirectResponse:
    """Apple answers with a form POST (response_mode=form_post)."""
    return _forget_browser(await _oauth_finish(provider, ctx, settings, code=code, state=state, error=error,
                                               apple_user=user, browser=browser))


@router.get("/v1/me/sign-in-methods")
async def sign_in_methods(ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    return {"available": list(oauth.enabled(settings)), "connected": await oauth.my_identities(ctx)}


@router.post("/v1/me/sign-in-methods/{provider}/connect")
async def connect_sign_in(provider: oauth.Provider, ctx: UserCtx, settings: SettingsDep, locale: str = "sq") -> dict[str, str]:
    """Returns the provider URL; the browser goes there and comes back connected to this user."""
    return {"url": await oauth.start(settings, provider, next_path="/account/security", locale=locale,
                                     link_user=ctx.actor.require_user())}


@router.delete("/v1/me/sign-in-methods/{provider}", status_code=204)
async def unlink_sign_in(provider: oauth.Provider, ctx: UserCtx) -> None:
    await oauth.unlink(ctx, provider)


# --- business accounts (act as the business with X-Acting-Account) ------------------------------------------

@router.get("/v1/me/businesses")
async def my_businesses(ctx: UserCtx) -> dict[str, object]:
    return {"items": await business.my_businesses(ctx)}


@router.post("/v1/businesses", status_code=201)
async def create_business(body: business.BusinessIn, ctx: UserCtx) -> dict[str, object]:
    return await business.create_business(ctx, body)


@router.get("/v1/business")
async def get_business(ctx: UserCtx) -> dict[str, object]:
    return await business.get_business(ctx)


@router.patch("/v1/business")
async def patch_business(body: business.BusinessPatch, ctx: UserCtx) -> dict[str, object]:
    return await business.update_business(ctx, body)


@router.post("/v1/business/email/request", status_code=202,
             dependencies=[limit("biz_email", per_ip=20, window_s=3600, per_user=10)])
async def business_email_request(body: business.EmailRequestIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    return await business.request_email_code(settings, ctx, body)


@router.post("/v1/business/email/confirm", dependencies=[limit("biz_email_confirm", per_ip=30, window_s=600)])
async def business_email_confirm(body: business.EmailConfirmIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    return await business.confirm_email_code(settings, ctx, body)


@router.post("/v1/business/phone/request", status_code=202,
             dependencies=[limit("biz_phone_request", per_ip=20, window_s=3600, per_user=10)])
async def business_phone_request(body: business.PhoneRequestIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    return await business.request_phone_code(settings, ctx, body)


@router.post("/v1/business/phone/confirm", dependencies=[limit("biz_phone_confirm", per_ip=30, window_s=600)])
async def business_phone_confirm(body: business.PhoneConfirmIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    return await business.confirm_phone_code(settings, ctx, body)


@router.post("/v1/business/phone/use-mine")
async def business_phone_use_mine(ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    return await business.use_my_phone(settings, ctx)


@router.delete("/v1/business/phone")
async def business_phone_remove(ctx: UserCtx) -> dict[str, object]:
    return await business.remove_phone(ctx)


@router.get("/v1/business/members")
async def business_members(ctx: UserCtx) -> dict[str, object]:
    return {"items": await business.members(ctx)}


# Colleagues join by an invitation to their work address, which they accept from their own VENDII account.
@router.get("/v1/business/invites")
async def business_invites(ctx: UserCtx) -> dict[str, object]:
    return {"items": await business.invites(ctx)}


@router.post("/v1/business/invites", status_code=201, dependencies=[limit("biz_invite", per_ip=60, window_s=3600)])
async def business_invite(body: business.InviteIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    return {"items": await business.invite_member(settings, ctx, body)}


@router.post("/v1/business/invites/{invite_id}/resend", dependencies=[limit("biz_invite", per_ip=60, window_s=3600)])
async def business_invite_resend(invite_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    return {"items": await business.resend_invite(settings, ctx, invite_id)}


@router.delete("/v1/business/invites/{invite_id}")
async def business_invite_revoke(invite_id: uuid.UUID, ctx: UserCtx) -> dict[str, object]:
    return {"items": await business.revoke_invite(ctx, invite_id)}


# A business's internal groups (departments, branches, project teams), sent to its team chat.
@router.get("/v1/business/groups")
async def business_groups(ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    return await groups.list_groups(settings, ctx)


@router.post("/v1/business/groups", status_code=201, dependencies=[limit("biz_group", per_ip=120, window_s=3600)])
async def business_group_create(body: groups.GroupIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    return await groups.save_group(settings, ctx, body)


@router.put("/v1/business/groups/{group_id}", dependencies=[limit("biz_group", per_ip=120, window_s=3600)])
async def business_group_save(group_id: uuid.UUID, body: groups.GroupIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    return await groups.save_group(settings, ctx, body, group_id)


@router.delete("/v1/business/groups/{group_id}")
async def business_group_archive(group_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, object]:
    return await groups.archive_group(settings, ctx, group_id)


@router.post("/v1/team-invites/preview", dependencies=[limit("team_invite_look", per_ip=60, window_s=600)])
async def team_invite_preview(body: business.InviteTokenIn, ctx: Ctx) -> dict[str, object]:
    return await business.invite_preview(body.token)


@router.post("/v1/team-invites/accept", dependencies=[limit("team_invite_accept", per_ip=30, window_s=600)])
async def team_invite_accept(body: business.InviteTokenIn, ctx: UserCtx) -> dict[str, object]:
    return await business.accept_invite(ctx, body)


@router.get("/v1/me/team-invites")
async def my_team_invites(ctx: UserCtx) -> dict[str, object]:
    """Invitations to join a company's team, sent to the work address this account has proved."""
    return {"items": await business.my_invites(ctx)}


@router.post("/v1/me/team-invites/{invite_id}/accept", dependencies=[limit("team_invite_accept", per_ip=30, window_s=600)])
async def my_team_invite_accept(invite_id: uuid.UUID, ctx: UserCtx) -> dict[str, object]:
    return await business.accept_my_invite(ctx, invite_id)


@router.patch("/v1/business/members/{user_id}")
async def business_change_member(user_id: uuid.UUID, body: business.MemberPatch, ctx: UserCtx) -> dict[str, object]:
    return {"items": await business.change_member(ctx, user_id, body)}


@router.delete("/v1/business/members/{user_id}")
async def business_remove_member(user_id: uuid.UUID, ctx: UserCtx) -> dict[str, object]:
    return {"items": await business.remove_member(ctx, user_id)}
