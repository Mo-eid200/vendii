"""Which address the API takes as the visitor's, behind the web edge (Vercel) and Cloud Run's load balancer."""

from __future__ import annotations

from pydantic import SecretStr
from starlette.requests import Request

from vendii.config import Settings
from vendii.core.deps import came_through_edge, client_ip

KEY = "k" * 64


def _request(xff: str | None = None, edge_key: str | None = None, peer: str = "169.254.1.1") -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if xff is not None:
        headers.append((b"x-forwarded-for", xff.encode()))
    if edge_key is not None:
        headers.append((b"x-vendii-edge-key", edge_key.encode()))
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "client": (peer, 1234)})


def _settings(trusted: int = 2, key: str = "") -> Settings:
    return Settings.model_construct(trusted_proxies=trusted, edge_key=SecretStr(key))


def test_without_a_key_the_edge_hop_is_read_as_before() -> None:
    s = _settings()
    # Through Vercel: Vercel sets the visitor, Cloud Run appends Vercel's own address.
    assert client_ip(_request("203.0.113.7, 76.76.21.9"), s) == "203.0.113.7"
    # Nothing in front: the socket peer.
    assert client_ip(_request(), _settings(trusted=0)) == "169.254.1.1"


def test_a_request_through_the_edge_with_its_key_keeps_the_visitors_address() -> None:
    s = _settings(key=KEY)
    req = _request("203.0.113.7, 76.76.21.9", edge_key=KEY)
    assert came_through_edge(req, s)
    assert client_ip(req, s) == "203.0.113.7"


def test_a_request_straight_to_the_api_host_cannot_name_its_own_address() -> None:
    s = _settings(key=KEY)
    # The sender wrote 1.2.3.4; Cloud Run appended the real address it saw.
    spoofed = _request("1.2.3.4, 198.51.100.20")
    assert not came_through_edge(spoofed, s)
    assert client_ip(spoofed, s) == "198.51.100.20"
    # A wrong key counts as no key.
    assert client_ip(_request("1.2.3.4, 198.51.100.20", edge_key="k" * 63 + "x"), s) == "198.51.100.20"
    # A plain direct request: only Cloud Run's entry.
    assert client_ip(_request("198.51.100.20"), s) == "198.51.100.20"


def test_rotating_fake_addresses_straight_to_the_api_host_all_land_on_one_address() -> None:
    s = _settings(key=KEY)
    seen = {client_ip(_request(f"10.0.0.{i}, 198.51.100.20"), s) for i in range(20)}
    assert seen == {"198.51.100.20"}


def test_launch_warnings_flag_a_missing_or_short_edge_key() -> None:
    def warnings(**kw: object) -> str:
        base = Settings.model_construct(env="prod", trusted_proxies=2, s3_access_key_id="r2",
                                        public_api_url="https://api.vendii.net", web_origins=["https://vendii.net"],
                                        cookie_secure=True, **kw)
        return " ".join(base.launch_warnings())

    assert "VENDII_EDGE_KEY is empty" in warnings()
    assert "shorter than 32" in warnings(edge_key=SecretStr("short"))
    assert "VENDII_EDGE_KEY" not in warnings(edge_key=SecretStr(KEY))


async def test_the_edge_check_reports_what_the_api_sees(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import httpx

    import vendii.main
    from vendii.config import get_settings

    base = get_settings()

    async def check(key: str, headers: dict[str, str]) -> tuple[bool, str]:
        monkeypatch.setattr(vendii.main, "get_settings", lambda: base.model_copy(update={"edge_key": SecretStr(key)}))
        app = vendii.main.create_app()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api") as c:
            r = await c.get("/v1/edge-check", headers=headers)
        return r.json()["edge"], r.headers["cache-control"]

    # Before the API has the key: it says whether the edge sent one at all.
    assert await check("", {"x-vendii-edge-key": KEY}) == (True, "no-store")
    assert (await check("", {"x-vendii-edge-key": "$VENDII_EDGE_KEY"}))[0] is False
    assert (await check("", {}))[0] is False
    # Once it has the key: only the matching key counts.
    assert (await check(KEY, {"x-vendii-edge-key": KEY}))[0] is True
    assert (await check(KEY, {"x-vendii-edge-key": "x" * 64}))[0] is False
    assert (await check(KEY, {}))[0] is False
