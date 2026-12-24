"""Runtime configuration. Every value comes from the environment (12-factor); see .env.example."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VENDII_", env_file=".env", extra="ignore")

    env: Literal["dev", "test", "staging", "prod"] = "dev"
    service_name: str = "vendii-api"
    log_level: str = "INFO"
    log_json: bool = False

    # HTTP
    public_api_url: str = "http://localhost:8000"
    # Comma-separated ("https://a.al,https://b.al") or a JSON list. NoDecode stops pydantic-settings from
    # insisting on JSON before our validator sees the value.
    web_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:3000"])
    trusted_proxies: int = 0
    # Shared secret the web edge (Vercel) sets as X-Vendii-Edge-Key on every request it proxies to the API.
    # When set, the hop that X-Forwarded-For says came through the edge is only believed for requests that
    # carry it; a request sent straight to the API host is read one hop closer, so it cannot name its own IP.
    edge_key: SecretStr = SecretStr("")

    # Data stores
    database_url: str = "postgresql+asyncpg://vendii:vendii@localhost:5432/vendii"
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_statement_timeout_ms: int = 8000
    redis_url: str = "redis://localhost:6379/0"

    # Object storage (Cloudflare R2 in prod, MinIO locally)
    s3_endpoint_url: str = "http://localhost:9000"
    s3_public_url: str = "http://localhost:9000/vendii-media"
    s3_bucket: str = "vendii-media"
    s3_region: str = "auto"
    s3_access_key_id: str = "vendii"
    s3_secret_access_key: SecretStr = SecretStr("vendii-secret")
    upload_max_bytes: int = 25 * 1024 * 1024
    # One listing video of up to 30 seconds: a phone films about 2 MB a second in 1080p. 4K clips are bigger:
    # the uploader asks for 1080p then.
    listing_video_max_bytes: int = 100 * 1024 * 1024
    # Make image variants inside the /complete request (works without a worker). Turn off once a dedicated
    # worker deployment runs, to keep request latency flat under load.
    media_inline_processing: bool = True
    # Run the relay, event consumers and periodic jobs inside the API process. For single-service hosting
    # (Cloud Run) where no separate `vendii worker` deployment exists. Needs CPU always allocated
    # (--no-cpu-throttling) and at least one warm instance (--min-instances=1).
    embedded_worker: bool = False

    # Browser push notifications (Web Push). Generate a key pair once with `vendii vapid-keys`; the public key
    # is served to the site, the private one stays here. Empty = push is off and the site hides the switch.
    vapid_public_key: str = ""
    vapid_private_key: SecretStr = SecretStr("")
    vapid_subject: str = "mailto:support@vendii.net"

    # Security
    jwt_secret: SecretStr = SecretStr("dev-only-change-me-dev-only-change-me")
    jwt_issuer: str = "vendii"
    access_token_ttl_s: int = 15 * 60
    refresh_token_ttl_s: int = 30 * 24 * 3600
    refresh_cookie_name: str = "vendii_rt"
    cookie_secure: bool = False
    otp_hmac_key: SecretStr = SecretStr("dev-only-otp-key")
    trust_hmac_key: SecretStr = SecretStr("dev-only-trust-key")
    # 32 bytes, urlsafe base64. Reservation prices are sealed with this (AES-256-GCM).
    negotiation_enc_key: SecretStr = SecretStr("ZGV2LW9ubHktbmVnb3RpYXRpb24ta2V5LTMyYnl0ZXM=")
    mfa_enc_key: SecretStr = SecretStr("ZGV2LW9ubHktbWZhLWtleS0zMi1ieXRlcy1sb25nISE=")

    # Messaging providers
    resend_api_key: SecretStr = SecretStr("")
    # Signing secret of the Resend webhook that delivers mail to the team inbox (email.received).
    resend_webhook_secret: SecretStr = SecretStr("")
    mail_from: str = "VENDII <no-reply@vendii.net>"
    mail_reply_to: str | None = None
    # Who each kind of email comes from (like OpenQCore): a reply goes back to that same address, so it lands in
    # that mailbox of the team inbox. Each can be changed on its own; all must be on the domain verified in Resend.
    mail_from_security: str = "VENDII Security <security@vendii.net>"
    mail_from_billing: str = "VENDII Billing <billing@vendii.net>"
    mail_from_team: str = "VENDII Teams <team@vendii.net>"
    mail_from_support: str = "VENDII Support <support@vendii.net>"
    mail_from_news: str = "VENDII <news@vendii.net>"
    # The logo at the top of every email (a PNG on a public https address). Empty: <site>/email/vendii-logo.png
    mail_logo_url: str = ""
    whatsapp_token: SecretStr = SecretStr("")
    whatsapp_phone_number_id: str = ""
    whatsapp_otp_template: str = "vendii_otp"
    whatsapp_api_version: str = "v21.0"
    public_web_url: str = "http://localhost:3000"

    # Speech-to-text for voice search (OpenAI-compatible /audio/transcriptions); empty = browser speech only
    # Payments for promotions. Provider is chosen in Dashboard → Settings (payments.provider).
    # Social sign-in (OpenID Connect). A provider shows on the sign-in page only once its keys are set.
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    microsoft_client_id: str = ""
    microsoft_client_secret: SecretStr = SecretStr("")
    apple_client_id: str = ""            # the Services ID, e.g. com.vendii.web
    apple_team_id: str = ""
    apple_key_id: str = ""
    apple_private_key: SecretStr = SecretStr("")   # contents of the .p8 key (PEM)
    stripe_secret_key: SecretStr = SecretStr("")
    stripe_webhook_secret: SecretStr = SecretStr("")
    # 2Checkout (Verifone) hosted checkout — same account setup as OpenQCore. Merchant code and the account
    # "Secret key" (Integrations → Webhooks & API) sign the IPN; the "Buy-link secret word" signs checkout links.
    twocheckout_merchant_code: str = ""
    twocheckout_secret_key: SecretStr = SecretStr("")
    twocheckout_buy_link_secret: SecretStr = SecretStr("")
    twocheckout_test_orders: bool = False   # true → links create test orders and test IPNs are accepted
    import_proxy_url: str = ""          # egress proxy for the listing importer (blocks private ranges)
    stt_url: str = ""
    stt_api_key: SecretStr = SecretStr("")
    stt_model: str = "whisper-1"

    # Product
    default_country: str = "AL"
    default_locale: str = "en"
    listing_expiry_days: int = 30

    # AI (OpenQCore)
    ai_base_url: str = ""
    ai_api_key: SecretStr = SecretStr("")
    ai_timeout_s: float = 20.0
    ai_model: str = ""          # model name for the OpenAI-compatible endpoint at ai_base_url; empty = rules only

    # Q-pip (team workspace for business accounts, translation). Empty base URL = the workspace is off.
    qpip_base_url: str = ""              # server-to-server, e.g. http://q-pip:8080
    qpip_public_url: str = ""            # what browsers load embed.js from, e.g. https://chat.vendii.al
    qpip_platform_key: SecretStr = SecretStr("")
    qpip_webhook_url: str = ""           # where Q-pip posts events, e.g. http://api:8000/v1/integrations/qpip/webhook
    integrations_enc_key: SecretStr = SecretStr("ZGV2LW9ubHktaW50ZWdyYXRpb25zLWtleS0zMmJ5dGU=")

    @field_validator("web_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                return json.loads(v)
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @model_validator(mode="after")
    def _real_site_in_prod(self) -> Settings:
        """Every link in an email (invitations, sign-in, alerts) is built on public_web_url. In production a local
        or plain-http value would send people to their own computer (http://localhost:3000/...), so it falls back to
        the site's first https origin, else https://vendii.net. VENDII_PUBLIC_WEB_URL should still be set."""
        if self.is_prod and _is_local_or_plain(self.public_web_url):
            site = next((o for o in self.web_origins if not _is_local_or_plain(o)), "https://vendii.net")
            object.__setattr__(self, "public_web_url", site.rstrip("/"))
            object.__setattr__(self, "public_web_url_fell_back", True)
        return self

    public_web_url_fell_back: bool = False

    @property
    def qpip_enabled(self) -> bool:
        return bool(self.qpip_base_url and self.qpip_platform_key.get_secret_value())

    @property
    def is_prod(self) -> bool:
        return self.env == "prod"

    @property
    def sync_database_url(self) -> str:
        """URL for Alembic (sync psycopg driver)."""
        return self.database_url.replace("+asyncpg", "+psycopg")

    def _dev_secrets(self) -> list[str]:
        return [
            name
            for name in ("jwt_secret", "otp_hmac_key", "trust_hmac_key", "negotiation_enc_key", "mfa_enc_key",
                         "integrations_enc_key")
            if "dev-only" in getattr(self, name).get_secret_value()
            or getattr(self, name).get_secret_value().startswith("ZGV2")
        ]

    def launch_warnings(self) -> list[str]:
        """Settings that work but are probably wrong on a public server. Logged at startup, never fatal, so a
        running deployment keeps starting while someone fixes its environment."""
        if self.env not in ("staging", "prod"):
            return []
        out: list[str] = []
        if self.env == "staging" and (weak := self._dev_secrets()):
            out.append(f"development secrets in use: {', '.join(weak)}")
        if self.trusted_proxies == 0:
            out.append("VENDII_TRUSTED_PROXIES is 0: behind a load balancer every visitor shares its address, so "
                       "rate limits and sign-in lockouts act on all of them at once")
        edge = self.edge_key.get_secret_value()
        if self.trusted_proxies >= 2 and not edge:
            out.append("VENDII_EDGE_KEY is empty: requests sent straight to the API host can put any address in "
                       "X-Forwarded-For and get around per-IP rate limits")
        elif edge and len(edge) < 32:
            out.append("VENDII_EDGE_KEY is shorter than 32 characters")
        if self.s3_access_key_id == "vendii" or self.s3_secret_access_key.get_secret_value() == "vendii-secret":
            out.append("object storage uses the local MinIO credentials (VENDII_S3_ACCESS_KEY_ID / "
                       "VENDII_S3_SECRET_ACCESS_KEY)")
        local = ("localhost", "127.0.0.1")
        if not self.public_api_url.startswith("https://") or any(h in self.public_api_url for h in local):
            out.append(f"VENDII_PUBLIC_API_URL is {self.public_api_url!r}: OAuth callbacks and links need the "
                       "public https address")
        if self.public_web_url_fell_back or _is_local_or_plain(self.public_web_url):
            out.append(f"VENDII_PUBLIC_WEB_URL is not set to the public site: links in emails use {self.public_web_url!r}")
        if any(any(h in o for h in local) or o.startswith("http://") for o in self.web_origins):
            out.append("VENDII_WEB_ORIGINS lists a local or plain-http origin")
        if self.env == "staging" and not self.cookie_secure:
            out.append("VENDII_COOKIE_SECURE is false")
        return out

    def assert_safe_for_prod(self) -> None:
        if not self.is_prod:
            return
        weak = self._dev_secrets()
        if weak:
            raise RuntimeError(f"refusing to start in prod with development secrets: {', '.join(weak)}")
        if not self.cookie_secure:
            raise RuntimeError("cookie_secure must be true in prod")
        if not self.resend_api_key.get_secret_value():
            raise RuntimeError("VENDII_RESEND_API_KEY is required in prod (emails)")
        # WhatsApp is optional until its production integration is configured.


def _is_local_or_plain(url: str) -> bool:
    u = (url or "").strip().lower()
    return not u.startswith("https://") or any(h in u for h in ("localhost", "127.0.0.1", "0.0.0.0"))  # noqa: S104 (a check, not a bind)


@lru_cache
def get_settings() -> Settings:
    return Settings()
