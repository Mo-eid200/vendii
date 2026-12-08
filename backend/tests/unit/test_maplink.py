import pytest

from vendii.core.errors import ValidationFailed
from vendii.modules.geo import maplink


def test_coords_in_full_google_links():
    assert maplink.coords_in("https://www.google.com/maps/place/X/@41.3275,19.8187,17z/data=!3d41.32761!4d19.81902") == (41.32761, 19.81902)
    assert maplink.coords_in("https://www.google.com/maps/@41.33,19.82,15z") == (41.33, 19.82)
    assert maplink.coords_in("https://maps.google.com/?q=41.1,19.5") == (41.1, 19.5)
    assert maplink.coords_in("https://consent.google.com/m?continue=https://www.google.com/maps/place/A/%4041.31%2C19.44%2C17z") == (41.31, 19.44)
    assert maplink.coords_in("https://www.google.com/maps") is None


def test_hosts():
    assert maplink.allowed_host("maps.app.goo.gl")
    assert maplink.allowed_host("www.google.al")
    assert not maplink.allowed_host("evil.com")
    assert not maplink.allowed_host("google.com.evil.com")


@pytest.mark.asyncio
async def test_rejects_other_hosts():
    with pytest.raises(ValidationFailed):
        await maplink.resolve("https://example.com/@41.1,19.1")


@pytest.mark.asyncio
async def test_short_link_followed(monkeypatch):
    async def fake_follow(url, safe_get):
        return "https://www.google.com/maps/place/Skanderbeg/@41.3275,19.8187,17z", "text/html", b""
    monkeypatch.setattr(maplink, "_follow", fake_follow)
    assert await maplink.resolve("https://maps.app.goo.gl/eSTUWv4sh3N49Mgq8") == (41.3275, 19.8187)


@pytest.mark.asyncio
async def test_coords_from_page_body(monkeypatch):
    async def fake_follow(url, safe_get):
        return "https://www.google.com/maps/place/X", "text/html", b'window.APP_INITIALIZATION_STATE=[[[1.0,19.81,41.32],[0,0,0]],[null,null,41.3201,19.8102]]'
    monkeypatch.setattr(maplink, "_follow", fake_follow)
    assert await maplink.resolve("https://maps.app.goo.gl/abc") == (41.3201, 19.8102)


def test_street_from_nominatim_address():
    from vendii.modules.geo.reverse import street_from

    assert street_from({"road": "Rruga Myslym Shyri", "house_number": "24", "suburb": "Blloku", "city": "Tirana"}) == {
        "street": "Rruga Myslym Shyri 24", "area": "Blloku", "city": "Tirana"}
    assert street_from({"city": "Durrës"})["street"] is None
