"""uiFix2: address/ZIP/neighborhood search, kids' age fit, festive "For the Kids" shell, roomy map popups."""
import re

import httpx
import pytest

from backend import scout
from backend.models import (
    LocationError, SearchRequest, ToyDriveCard, age_focus_label, ages_match, is_bay_area_zip, parse_ages, resolve_location_input,
)
from conftest import REAL_GEOCODE_ADDRESS, ROOT, SF_ALLOWED_ZIPS, live_card

STATIC = ROOT / "static"


def _stub_geocode(monkeypatch, result):
    async def fake(text):
        fake.calls.append(text)
        return result

    fake.calls = []
    monkeypatch.setattr(scout, "geocode_address", fake)
    return fake


def _miles_of(card):
    m = re.search(r"about ([0-9.]+) mi", card["distance_note"] or "")
    return float(m.group(1)) if m else None


# ---------------------------------------------------------------- location resolver (no network)
@pytest.mark.parametrize("text,zip_code,outside", [
    ("94110", "94110", False),
    ("  94110-1234 ", "94110", False),
    ("362 Capp St, San Francisco, CA 94110", "94110", False),
    ("Mission District", "94110", False),
    ("mission bay", "94158", False),
    ("Castro", "94114", False), ("Noe Valley", "94114", False), ("Outer Sunset", "94122", False),
    ("Sunset", "94122", False), ("Richmond", "94118", False), ("Chinatown", "94108", False),
    ("Tenderloin", "94102", False), ("Civic Center", "94102", False), ("SoMa", "94103", False),
    ("Bayview", "94124", False), ("Excelsior", "94112", False), ("Marina", "94123", False),
    ("North Beach", "94133", False), ("Haight", "94117", False), ("Potrero Hill", "94107", False),
    ("Visitacion Valley", "94134", False), ("Bernal Heights", "94110", False), ("Glen Park", "94131", False),
    ("Hayes Valley", "94102", False), ("Dogpatch", "94107", False), ("Nob Hill", "94109", False),
    ("Russian Hill", "94109", False), ("Pacific Heights", "94115", False),
    ("Daly City", "94014", False), ("South San Francisco", "94080", False), ("Brisbane", "94005", False),
    ("Treasure Island", "94130", False), ("Yerba Buena Island", "94130", False), ("Oakland, CA", "94607", False),
    ("Berkeley", "94704", False), ("Marin", "94901", False), ("Sausalito", "94965", False),
    ("San Mateo", "94401", False), ("Pacifica", "94044", False), ("94130", "94130", False), ("94014", "94014", False),
    ("95814", "95814", True),
])
def test_resolver_zip_neighborhood_and_outside_places(text, zip_code, outside):
    loc = resolve_location_input(text)
    assert loc.zip_code == zip_code and loc.outside_sf is outside
    if not outside:
        assert is_bay_area_zip(zip_code)


def test_resolver_extracts_zip_from_full_address_and_keeps_label():
    loc = resolve_location_input("362 Capp St, San Francisco, CA 94110")
    assert loc.zip_code == "94110" and loc.label == "362 Capp St" and loc.street_address


def test_resolver_street_address_without_zip_needs_geocoding():
    loc = resolve_location_input("1200 Market St, San Francisco")
    assert loc.zip_code is None and loc.street_address and loc.label == "1200 Market St"


def test_resolver_marina_is_not_marin_and_sf_streets_are_not_cities():
    assert resolve_location_input("Marina").outside_sf is False
    assert resolve_location_input("123 Marin St").street_address is True  # a street, not Marin County
    assert resolve_location_input("Marin County").outside_sf is False


@pytest.mark.parametrize("text", ["abc", "", "   ", "hello world", "\uff19\uff14\uff11\uff11\uff10", "9411", "x" * 300])
def test_resolver_rejects_gibberish(text):
    with pytest.raises(LocationError):
        resolve_location_input(text)


# ---------------------------------------------------------------- API: backwards compatible + new inputs
def test_post_zip_code_still_works_exactly_as_before(mock_client):
    r = mock_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "3, 7"})
    assert r.status_code == 200
    b = r.json()
    assert b["zip_code"] == "94110" and b["searched_address"] is None and b["search_point"] is None
    assert b["kids_ages"] == [3, 7] and b["in_zip"] and not b["outside_sf"]


def test_get_zip_code_still_works(mock_client):
    assert mock_client.get("/api/search", params={"zip_code": "94122"}).json()["zip_code"] == "94122"


@pytest.mark.parametrize("payload", [{"zip_code": "abc"}, {"zip_code": "\uff19\uff14\uff11\uff11\uff10"}, {"zip_code": "9411"}, {}, {"query": "abc"}, {"address": "abc"}, {"query": "\uff19\uff14\uff11\uff11\uff10"}])
def test_gibberish_is_422(mock_client, payload):
    assert mock_client.post("/api/search", json=payload).status_code == 422


def test_get_gibberish_and_empty_are_422(mock_client):
    assert mock_client.get("/api/search", params={"zip_code": "abc"}).status_code == 422
    assert mock_client.get("/api/search", params={"query": "abc"}).status_code == 422
    assert mock_client.get("/api/search").status_code == 422


def test_full_address_with_zip_resolves_and_geocodes_for_exact_point(mock_client, monkeypatch):
    fake = _stub_geocode(monkeypatch, {"zip_code": "94110", "lat": 37.7610, "lng": -122.4185})
    b = mock_client.post("/api/search", json={"address": "362 Capp St, San Francisco, CA 94110"}).json()
    assert b["zip_code"] == "94110" and b["searched_address"] == "362 Capp St"
    assert b["search_point"] == [37.7610, -122.4185] and b["outside_sf"] is False
    assert b["in_zip"] and fake.calls


def test_full_address_with_zip_still_works_when_geocoder_is_down(mock_client):
    b = mock_client.post("/api/search", json={"query": "362 Capp St, San Francisco, CA 94110"}).json()
    assert b["zip_code"] == "94110" and b["searched_address"] == "362 Capp St" and b["search_point"] is None


def test_neighborhood_resolves_without_any_network(mock_client, monkeypatch):
    fake = _stub_geocode(monkeypatch, None)
    b = mock_client.post("/api/search", json={"query": "Mission District"}).json()
    assert b["zip_code"] == "94110" and b["searched_address"] == "Mission District" and not fake.calls
    assert b["in_zip"]


def test_street_address_without_zip_uses_geocoded_zip(mock_client, monkeypatch):
    _stub_geocode(monkeypatch, {"zip_code": "94102", "lat": 37.7786, "lng": -122.4153})
    b = mock_client.post("/api/search", json={"query": "1200 Market St"}).json()
    assert b["zip_code"] == "94102" and b["searched_address"] == "1200 Market St" and b["search_point"]


def test_street_address_without_zip_and_dead_geocoder_is_a_friendly_422(mock_client):
    r = mock_client.post("/api/search", json={"query": "1200 Market St"})
    assert r.status_code == 422 and "ZIP" in r.json()["detail"] and "street address" in r.json()["detail"]


def test_geocoded_address_outside_the_bay_gets_the_warm_fallback(mock_client, monkeypatch):
    _stub_geocode(monkeypatch, {"zip_code": "95814", "lat": None, "lng": None})
    b = mock_client.post("/api/search", json={"query": "1 Capitol Ave"}).json()
    assert b["outside_sf"] is True and b["in_zip"] == [] and b["nearby_sf"] and b["online"] and b["zip_center"] is None


@pytest.mark.parametrize("place,zip_code", [("Daly City", "94014"), ("Oakland", "94607"), ("Treasure Island", "94130"), ("South San Francisco", "94080")])
def test_bay_area_places_are_in_the_service_area(mock_client, place, zip_code):
    b = mock_client.post("/api/search", json={"query": place}).json()
    assert b["outside_sf"] is False and b["zip_code"] == zip_code and b["searched_address"] == place
    assert b["nearby_sf"] and b["online"]


def test_explicit_valid_zip_wins_over_free_text(mock_client):
    b = mock_client.post("/api/search", json={"zip_code": "94122", "query": "Mission District"}).json()
    assert b["zip_code"] == "94122"


def test_live_cache_does_not_leak_one_familys_address_to_another(live_client, xai):
    xai.respond_tiers(in_zip=[live_card()])
    a = live_client.post("/api/search", json={"query": "362 Capp St, San Francisco, CA 94110"}).json()
    b = live_client.post("/api/search", json={"zip_code": "94110"}).json()
    assert a["searched_address"] == "362 Capp St" and b["searched_address"] is None
    assert len([c for c in xai.calls if "x.ai" in str(c.url)]) == 1  # second call came from cache


# ---------------------------------------------------------------- Nominatim client
class _Recorder:
    def __init__(self, response):
        self.requests, self.response = [], response

    def handler(self, request):
        self.requests.append(request)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


@pytest.fixture
def nominatim(monkeypatch):
    def install(response):
        rec = _Recorder(response)
        real = httpx.AsyncClient
        monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: real(transport=httpx.MockTransport(rec.handler), **{x: y for x, y in k.items() if x in ("headers", "timeout")}))
        return rec
    return install


import asyncio  # noqa: E402


def _geocode(text):
    return asyncio.run(REAL_GEOCODE_ADDRESS(text))


def test_nominatim_request_is_polite_and_us_scoped(nominatim):
    rec = nominatim(httpx.Response(200, json=[{"lat": "37.7610", "lon": "-122.4185", "address": {"postcode": "94110"}}]))
    g = _geocode("362 Capp St")
    assert g == {"zip_code": "94110", "lat": 37.761, "lng": -122.4185}
    req = rec.requests[0]
    assert str(req.url).startswith("https://nominatim.openstreetmap.org/search")
    assert req.headers["user-agent"] == "ForTheKidsSF/1.0"
    q = req.url.params
    assert q["countrycodes"] == "us" and "California" in q["q"] and q["format"] == "jsonv2" and q["limit"] == "1"
    assert scout.NOMINATIM_TIMEOUT == 2.5


def test_nominatim_missing_postcode_falls_back_to_nearest_sf_zip(nominatim):
    nominatim(httpx.Response(200, json=[{"lat": "37.7610", "lon": "-122.4185", "address": {}}]))
    assert _geocode("362 Capp St")["zip_code"] == "94110"


def test_nominatim_outside_bay_point_drops_coordinates(nominatim):
    nominatim(httpx.Response(200, json=[{"lat": "38.5816", "lon": "-121.4944", "address": {"postcode": "95814"}}]))
    g = _geocode("1 Capitol Mall")
    assert g == {"zip_code": "95814", "lat": None, "lng": None}


@pytest.mark.parametrize("response", [
    httpx.Response(200, json=[]), httpx.Response(500, text="boom"), httpx.Response(200, text="not json"),
    httpx.Response(200, json={"oops": 1}), httpx.Response(200, json=[{"lat": "x", "lon": "y"}]),
    httpx.ConnectTimeout("slow"), httpx.ConnectError("down"),
])
def test_nominatim_failures_return_none_never_raise(nominatim, response):
    nominatim(response)
    assert _geocode("362 Capp St") is None


# ---------------------------------------------------------------- kids' ages
@pytest.mark.parametrize("text,expected", [
    ("3, 14", [3, 14]), ("5-8", [5, 6, 7, 8]), ("5 to 8", [5, 6, 7, 8]), ("5\u20138", [5, 6, 7, 8]),
    ("toddler", [1, 2, 3]), ("baby", [0, 1]), ("teen", [13, 14, 15, 16, 17]), ("preschooler", [3, 4, 5]),
    ("baby, 7, teen", [0, 1, 7, 13, 14, 15, 16, 17]), ("3, 7 and 12, 40, 7", [3, 7, 12]),
    ("", []), (None, []), ("lots", []), ("\uff13", []), ([5, 2], [2, 5]),
])
def test_parse_ages_numbers_ranges_and_words(text, expected):
    assert parse_ages(text) == expected


def test_age_helpers():
    assert age_focus_label(0, 4) == "Great for babies & toddlers (0\u20134)"
    assert age_focus_label(0, 8) == "Great for younger kids (0\u20138)"
    assert age_focus_label(5, 11) == "Great for elementary kids (5\u201311)"
    assert age_focus_label(12, 17) == "Great for tweens & teens (12\u201317)"
    assert age_focus_label(0, 17) == "All ages welcome (0\u201317)"
    assert age_focus_label(None, 5) is None
    assert ages_match(0, 4, [3, 14]) and not ages_match(12, 17, [3]) and not ages_match(0, 4, [])


def test_toy_drive_card_age_fields_are_optional_and_sanitized():
    c = ToyDriveCard(program_name="x", organization="y")
    assert (c.age_min, c.age_max, c.age_focus, c.age_match) == (None, None, None, False)
    c = ToyDriveCard(program_name="x", organization="y", age_min="12", age_max=5, age_focus="  Teens  ")
    assert (c.age_min, c.age_max, c.age_focus) == (5, 12, "Teens")  # swapped back into order
    assert ToyDriveCard(program_name="x", organization="y", age_min=99, age_max=5).age_min is None
    assert ToyDriveCard(program_name="x", organization="y", age_min=3).age_max is None


def test_every_mock_drive_and_online_program_has_age_info():
    for d in scout._SF_DRIVES + scout._ONLINE_PROGRAMS:
        assert 0 <= d["age_min"] <= d["age_max"] <= 17, d["program_name"]
        assert d["age_focus"] and "(%d\u2013%d)" % (d["age_min"], d["age_max"]) in d["age_focus"]
    assert len(scout._SF_DRIVES) == 30


def test_mock_drives_have_varied_age_focus():
    focus = {d["age_focus"].split(" (")[0] for d in scout._SF_DRIVES}
    assert {"Great for babies & toddlers", "Great for elementary kids", "Great for tweens & teens", "All ages welcome", "Great for younger kids"} <= focus


def _all(b):
    return b["in_zip"] + b["nearby_sf"] + b["online"]


def test_age_fields_for_toddler_vs_teen(mock_client):
    little = mock_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "3"}).json()
    teen = mock_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "15"}).json()
    plain = mock_client.post("/api/search", json={"zip_code": "94110"}).json()
    for body, age in ((little, 3), (teen, 15)):
        for c in _all(body):
            assert {"age_min", "age_max", "age_focus", "age_match"} <= set(c)
            assert c["age_match"] is (c["age_min"] <= age <= c["age_max"])
    assert not any(c["age_match"] for c in _all(plain))  # no ages entered -> nothing highlighted
    assert little["kids_ages"] == [3] and teen["kids_ages"] == [15]
    # a toddler-only drive matches 3 but not 15; a teen-only drive the other way round
    noe = lambda b: next(c for c in b["nearby_sf"] if c["program_name"].startswith("Noe Valley"))
    glen = lambda b: [c for c in b["nearby_sf"] if c["program_name"].startswith("Glen Park")]
    assert noe(little)["age_match"] and not noe(teen)["age_match"]
    assert glen(teen) and glen(teen)[0]["age_match"]
    assert not any(c["age_match"] for c in glen(little))  # teen-only drive never "matches" a 3-year-old


@pytest.mark.parametrize("ages", ["3", "15", "9", "3, 14"])
def test_matching_drives_sort_first_and_keep_distance_order(mock_client, ages):
    b = mock_client.post("/api/search", json={"zip_code": "94110", "kids_ages": ages}).json()
    for tier in ("in_zip", "nearby_sf", "online"):
        flags = [c["age_match"] for c in b[tier]]
        assert flags == sorted(flags, reverse=True), (tier, flags)
    for group in (True, False):
        miles = [_miles_of(c) for c in b["nearby_sf"] if c["age_match"] is group]
        assert miles == sorted(miles)


def test_ages_as_ranges_and_words_work_through_the_api(mock_client):
    a = mock_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "5-8"}).json()
    assert a["kids_ages"] == [5, 6, 7, 8]
    b = mock_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "toddler"}).json()
    assert b["kids_ages"] == [1, 2, 3] and any(c["age_match"] for c in _all(b))


def test_live_cards_get_age_info_from_model_or_text(live_client, xai):
    xai.respond_tiers(in_zip=[
        live_card(program_name="Teen gift cards", eligibility="Teens 13-17 only", age_min=None),
        live_card(program_name="Baby bundle", address="2 Valencia St, San Francisco, CA 94110", eligibility="Families", age_min=0, age_max=4),
        live_card(program_name="Open to all", address="3 Valencia St, San Francisco, CA 94110", eligibility="Children and families"),
    ])
    b = live_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "15"}).json()
    by = {c["program_name"]: c for c in b["in_zip"]}
    assert (by["Teen gift cards"]["age_min"], by["Teen gift cards"]["age_max"]) == (13, 17) and by["Teen gift cards"]["age_match"]
    assert (by["Baby bundle"]["age_min"], by["Baby bundle"]["age_max"]) == (0, 4) and not by["Baby bundle"]["age_match"]
    assert by["Open to all"]["age_focus"].startswith("All ages") and by["Open to all"]["age_match"]
    assert [c["program_name"] for c in b["in_zip"]][-1] == "Baby bundle"  # non-matching sorted after matching


# ---------------------------------------------------------------- festive "For the Kids" shell + roomy popups
@pytest.fixture
def html(client):
    return client.get("/").text


def test_festive_title_hero_and_subtitle(html):
    assert "<title>For the Kids \u2014 The SF Bay Area's Holiday Toy Drive Finder</title>" in html
    assert re.search(r"<h1[^>]*>\s*For the <span[^>]*>Kids</span>", html)
    assert "Santa needs all the help he can get" in html and "lucky for him, he has some friends near you" in html
    assert "nine counties" in html and "Sonoma" in html
    hr_js = (STATIC / "hr.js").read_text(encoding="utf-8")
    assert "Send to Santa!" in hr_js
    assert "slack.com" not in hr_js and "Join the Slack" not in hr_js
    assert "Enter your Bay Area address or ZIP code to find local holiday toy drives." in html


def test_all_three_tabs_and_existing_features_survive(html):
    assert "Find Toy Drives" in html and "Donate Toys" in html and "Need Human Help?" in html
    assert 'id="panel-donate"' in html and 'data-coming-soon="true"' in html and "Coming soon" in html
    assert 'id="donor-account-root"' in html and 'id="donor-root"' in html
    for tab in ("find", "donate", "help"):
        assert 'data-tab="%s"' % tab in html
    assert 'id="sf-map"' in html and "Zillow-style" in html and "Searched ZIP area" in html
    css = (STATIC / "recipient.css").read_text()
    js = (STATIC / "recipient.js").read_text()
    assert "socialsMenu" in js and ".socials-menu" in css and "sf_zips.geojson" in js and "pin-num" in js


def test_search_input_accepts_addresses(html):
    m = re.search(r'<input id="zip-input"[^>]*>', html, re.S)
    assert m, "zip-input missing"
    tag = m.group(0)
    assert "maxlength=\"5\"" not in tag and "inputmode=\"numeric\"" not in tag and "pattern=" not in tag
    assert 'placeholder="e.g. 94110, Mission District, or 362 Capp St"' in tag
    assert "Bay Area address or ZIP code" in html


def test_age_quick_tap_chips_exist(html):
    for rng in ("0-4", "5-11", "12-17"):
        assert 'data-ages="%s"' % rng in html
    assert 'id="ages-input"' in html


def test_recipient_js_age_pills_and_address_payload():
    js = (STATIC / "recipient.js").read_text()
    assert "Matches your kids" in js and "age-pill" in js and "age_match" in js and "age_focus" in js
    assert "{ query: where }" in js and "searched_address" in js
    assert "\\d{5}" in js  # bare ZIPs keep the original zip_code payload


def test_popup_is_roomy_and_never_truncates():
    js = (STATIC / "recipient.js").read_text()
    m = re.search(r"POPUP_OPTS = \{([^}]*)\}", js)
    assert m
    opts = m.group(1)
    assert "minWidth: 270" in opts and "maxWidth: 340" in opts and "autoPanPadding: [24, 24]" in opts
    assert "POPUP_OPTS" in js.split("bindPopup", 1)[1][:200]
    assert "slice(0, 107)" not in js and "...slice" not in js.split("function popupContent", 1)[1].split("function buildMarkers", 1)[0]
    css = (STATIC / "recipient.css").read_text()
    assert "min(330px, 82vw)" in css
    pop_css = css.split("roomy map popups", 1)[1]
    for needle in ("white-space: normal", "overflow-wrap: break-word", ".leaflet-popup-content-wrapper", ".leaflet-popup-content {"):
        assert needle in pop_css, needle
    assert "line-clamp" not in css and "text-overflow: ellipsis" not in pop_css


def test_new_files_have_no_secrets():
    for name in ("recipient.js", "recipient.css"):
        assert "xai-" not in (STATIC / name).read_text()
