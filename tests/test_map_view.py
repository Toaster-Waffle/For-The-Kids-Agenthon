"""Area 1 - Zillow-style SF map view: #sf-map markup, Leaflet assets, static files, and lat/lng contract."""
import math
import re
import shutil
import subprocess

import pytest

from backend import scout
from backend.models import SF_BBOX, ToyDriveCard
from conftest import ROOT, SF_ALLOWED_ZIPS, STRICT_LAT, STRICT_LNG, live_card

STATIC = ROOT / "static"
JS_FILES = ["recipient.js", "donor.js", "hr.js"]


# ------------------------------------------------------------------ HTML shell
@pytest.fixture
def html(client):
    r = client.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    return r.text


def test_index_has_map_container_and_split_view(html):
    for needle in ('id="sf-map"', 'id="map-pane"', 'id="list-pane"', 'id="split-view"',
                   'id="map-reset"', 'id="map-fallback"', 'id="results-list"', 'id="online-list"'):
        assert needle in html, "missing " + needle


def test_index_loads_leaflet_css_and_js_with_sri(html):
    assert re.search(r'<link[^>]+leaflet[^>]*\.css', html), "Leaflet CSS missing"
    assert re.search(r'<script[^>]+leaflet[^>]*\.js', html), "Leaflet JS missing"
    # Subresource integrity pinned for both Leaflet assets.
    assert html.count("integrity=\"sha256-") >= 2
    # Leaflet must be loaded BEFORE recipient.js (which touches window.L).
    assert html.index("leaflet.js") < html.index("/static/recipient.js")


def test_index_loads_frontend_scripts_and_css_in_order(html):
    srcs = re.findall(r'<script[^>]+src="(/static/[^"]+)"', html)
    # donor-mvp added /static/donor-account.js (donor accounts + pledges) between recipient.js and donor.js.
    assert srcs == ["/static/recipient.js", "/static/donor-account.js", "/static/donor.js", "/static/hr.js"]
    assert '/static/recipient.css' in html
    assert "cdn.tailwindcss.com" in html


def test_every_local_asset_referenced_by_index_returns_200(client, html):
    refs = set(re.findall(r'(?:src|href)="(/static/[^"]+)"', html))
    assert refs, "no /static references found"
    for ref in refs:
        r = client.get(ref)
        assert r.status_code == 200, ref
        assert len(r.content) > 100, ref + " looks empty"


def test_static_content_types(client):
    assert "javascript" in client.get("/static/recipient.js").headers["content-type"]
    assert "css" in client.get("/static/recipient.css").headers["content-type"]


def test_static_missing_file_is_404_and_no_traversal(client):
    assert client.get("/static/does-not-exist.js").status_code == 404
    r = client.get("/static/..%2f..%2fmain.py")
    assert r.status_code in (400, 404)
    assert "FastAPI(" not in r.text


def test_mock_badge_flag_follows_mode(client, monkeypatch):
    monkeypatch.setenv("MOCK_MODE", "true")
    assert 'data-mock-mode="true"' in client.get("/").text
    monkeypatch.setenv("MOCK_MODE", "false")
    assert 'data-mock-mode="false"' in client.get("/").text


def test_mobile_first_markup(html):
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in html
    # List | Map toggle exists and is hidden on >= lg screens
    assert 'data-view-toggle="list"' in html and 'data-view-toggle="map"' in html
    assert re.search(r'class="mb-3 flex justify-center lg:hidden"', html)
    # tabs for all 3 flows
    for tab in ("find", "donate", "help"):
        assert 'data-tab="%s"' % tab in html and 'id="panel-%s"' % tab in html
    # donor preview + HR roots + flag dialog
    for needle in ('id="donor-root"', 'id="hr-root"', 'id="flag-dialog"'):
        assert needle in html


# ------------------------------------------------------------------ JS / CSS wiring
def read_static(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_recipient_js_wires_leaflet_map_and_markers():
    js = read_static("recipient.js")
    assert "getElementById('sf-map')" in js
    assert "L.map(" in js and "L.tileLayer(" in js and "L.marker(" in js and "L.divIcon(" in js
    assert "fitBounds" in js and "invalidateSize" in js
    assert "typeof window.L !== 'undefined'" in js, "must degrade gracefully when Leaflet fails to load"
    assert "map-fallback" in js
    assert "matchMedia('(min-width: 1024px)')" in js
    assert "data-view-toggle" in js
    assert "maxBounds" in js, "map should be fenced to SF"


def test_recipient_js_default_view_is_sf_and_bounds_exclude_ti_and_east_bay():
    js = read_static("recipient.js")
    assert "SF_CENTER = [37.76, -122.44]" in js
    m = re.search(r"SF_BOUNDS = \[\[([\d.\-]+), ([\d.\-]+)\], \[([\d.\-]+), ([\d.\-]+)\]\]", js)
    assert m, "SF_BOUNDS not found"
    s, w, n, e = map(float, m.groups())
    # sanity: contains SF proper entirely
    assert s <= STRICT_LAT[0] and n >= STRICT_LAT[1] and w <= STRICT_LNG[0] and e >= STRICT_LNG[1]


def test_tiles_need_no_api_key():
    js = read_static("recipient.js")
    m = re.search(r"TILE_URL = '([^']+)'", js)
    assert m
    url = m.group(1)
    assert url.startswith("https://") and "key" not in url.lower() and "token" not in url.lower()


def test_user_text_rendered_with_textcontent_not_innerhtml():
    """XSS guard: the only HTML-string injection allowed is the Leaflet divIcon pin, whose payload is the integer pin number."""
    for name in JS_FILES:
        js = read_static(name)
        assert ".innerHTML" not in js and "insertAdjacentHTML" not in js and "document.write" not in js, name
    js = read_static("recipient.js")
    assert js.count("html: '<div class=\"pin ") == 1


def test_links_are_scheme_checked_in_js():
    js = read_static("recipient.js")
    assert "function safeUrl" in js and "https?" in js
    assert "noopener noreferrer" in js


def test_css_has_split_view_and_responsive_rules():
    css = read_static("recipient.css")
    for sel in ("#sf-map", "#map-pane", "#list-pane", ".pin.in", ".pin.near", ".pin.active", ".view-toggle", ".map-popup"):
        assert sel in css, sel
    assert "@media (min-width: 1024px)" in css
    assert "@media (min-width: 640px)" in css
    assert "position: sticky" in css  # desktop map pane
    assert "prefers-reduced-motion" in css


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("name", JS_FILES)
def test_js_files_parse(name):
    r = subprocess.run(["node", "--check", str(STATIC / name)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


# ------------------------------------------------------------------ lat / lng in mock search
def _search(client, zip_code):
    r = client.post("/api/search", json={"zip_code": zip_code})
    assert r.status_code == 200, (zip_code, r.text)
    return r.json()


def _all_physical(body):
    return body["in_zip"] + body["nearby_sf"]


def test_mock_physical_cards_have_valid_float_coordinates(mock_client):
    for z in ("94110", "94103", "94122", "94124", "94158", "94104", "94080", "94130"):
        body = _search(mock_client, z)
        assert body["mode"] == "mock"
        cards = _all_physical(body)
        assert cards, z
        for c in cards:
            assert isinstance(c["lat"], float) and isinstance(c["lng"], float), (z, c["program_name"])
            assert math.isfinite(c["lat"]) and math.isfinite(c["lng"])


def test_mock_online_cards_have_null_coordinates(mock_client):
    for z in ("94110", "94080"):
        body = _search(mock_client, z)
        assert body["online"], "online tier should never be empty in mock mode"
        for c in body["online"]:
            assert c["lat"] is None and c["lng"] is None
            assert c["zip_code"] is None and c["address"] is None


def test_mock_coordinates_inside_strict_mainland_sf(mock_client):
    seen = set()
    for z in SF_ALLOWED_ZIPS + ["94080", "94130", "94014", "94607"]:
        for c in _all_physical(_search(mock_client, z)):
            lat, lng = c["lat"], c["lng"]
            assert STRICT_LAT[0] <= lat <= STRICT_LAT[1], (c["program_name"], lat)
            assert STRICT_LNG[0] <= lng <= STRICT_LNG[1], (c["program_name"], lng)
            assert SF_BBOX[0] <= lat <= SF_BBOX[1] and SF_BBOX[2] <= lng <= SF_BBOX[3]
            seen.add(c["program_name"])
    assert len(seen) >= 30  # all 30 sample drives are reachable through some search


def test_mock_coordinates_match_their_zip(mock_client):
    """A pin must sit near its own ZIP's centroid (catches swapped/typo'd lat/lng)."""
    body = _search(mock_client, "94110")
    cards = scout._SF_DRIVES
    for c in cards:
        center = scout.SF_ZIP_CENTERS[c["zip_code"]]
        mi = scout._miles(center, (c["lat"], c["lng"]))
        assert mi <= 2.5, "%s pin is %.1f mi from ZIP %s centroid" % (c["program_name"], mi, c["zip_code"])
    assert body["zip_center"] == list(scout.SF_ZIP_CENTERS["94110"])


def test_zip_center_present_for_sf_zip_and_null_outside(mock_client):
    for z in SF_ALLOWED_ZIPS:
        zc = _search(mock_client, z)["zip_center"]
        assert zc is not None and STRICT_LAT[0] <= zc[0] <= STRICT_LAT[1] and STRICT_LNG[0] <= zc[1] <= STRICT_LNG[1], z
    for z in ("94130", "94080", "94607"):
        assert _search(mock_client, z)["zip_center"] is None


def test_mock_cards_are_not_duplicated_across_tiers(mock_client):
    body = _search(mock_client, "94110")
    keys = [(c["program_name"], c["address"]) for c in _all_physical(body)]
    assert len(keys) == len(set(keys))


# ------------------------------------------------------------------ ToyDriveCard coordinate validator
@pytest.mark.parametrize("lat,lng", [
    (37.823, -122.370),   # Treasure Island
    (37.9, -122.5),       # Marin side
    (37.80, -122.27),     # Oakland waterfront
    (37.65, -122.40),     # Brisbane / SSF
    (37.6879, -122.4702), # Daly City
])
def test_card_drops_coordinates_outside_sf(lat, lng):
    c = ToyDriveCard(program_name="x", organization="y", lat=lat, lng=lng)
    assert c.lat is None and c.lng is None


def test_card_keeps_valid_sf_coordinates_and_coerces_strings():
    c = ToyDriveCard(program_name="x", organization="y", lat="37.7650", lng="-122.4210")
    assert (c.lat, c.lng) == (37.765, -122.421)


@pytest.mark.parametrize("lat,lng", [(37.765, None), (None, -122.42), ("abc", "def"), (float("nan"), -122.4), (float("inf"), -122.4)])
def test_card_requires_both_finite_coordinates(lat, lng):
    c = ToyDriveCard(program_name="x", organization="y", lat=lat, lng=lng)
    assert c.lat is None and c.lng is None


def test_card_strict_bounds_exclude_yerba_buena_island():
    """KNOWN-BUG CHECK: Yerba Buena Island / Treasure Island causeway (37.810, -122.362) is across the bridge, not mainland SF.
    backend.models.SF_BBOX allows lng up to -122.355 so this pin is kept; strict bound is lng <= -122.380."""
    c = ToyDriveCard(program_name="x", organization="y", lat=37.810, lng=-122.362)
    assert c.lat is None and c.lng is None


def test_card_strict_bounds_exclude_daly_city_border_sliver():
    """KNOWN-BUG CHECK: lat 37.705 is south of the SF/Daly City line (~37.708) but inside SF_BBOX (min lat 37.703)."""
    c = ToyDriveCard(program_name="x", organization="y", lat=37.705, lng=-122.46)
    assert c.lat is None and c.lng is None


def test_live_filter_keeps_zip_but_drops_bad_pin(live_client, xai):
    """A card in a valid SF ZIP with a Treasure-Island pin keeps its card but loses the pin."""
    xai.respond_tiers(in_zip=[live_card(lat=37.823, lng=-122.37)])
    body = live_client.post("/api/search", json={"zip_code": "94110"}).json()
    assert len(body["in_zip"]) == 1
    assert body["in_zip"][0]["lat"] is None and body["in_zip"][0]["lng"] is None


def test_live_online_cards_never_carry_coordinates(live_client, xai):
    """KNOWN-BUG CHECK: scout.filter_tiers nulls zip_code on online cards but not lat/lng; a model-supplied pin leaks through."""
    xai.respond_tiers(online=[live_card(program_name="Online thing", zip_code=None, address=None, lat=37.77, lng=-122.42)])
    body = live_client.post("/api/search", json={"zip_code": "94110"}).json()
    assert body["online"], "online tier unexpectedly empty"
    for c in body["online"]:
        assert c["lat"] is None and c["lng"] is None, c


# ---------------------------------------------------------------- uiFixes: ZIP highlight + numbered present-box pins
def test_sf_zips_geojson_serves_only_mainland_sf_zips(client):
    from backend.models import SF_PROPER_ZIPS

    r = client.get("/static/sf_zips.geojson")
    assert r.status_code == 200
    assert len(r.content) < 120_000, "keep the boundary file small"
    fc = r.json()
    assert fc["type"] == "FeatureCollection" and fc["features"]
    zips = [f["properties"]["zip"] for f in fc["features"]]
    assert len(zips) == len(set(zips))
    assert set(zips) <= SF_PROPER_ZIPS
    assert "94130" not in zips and "94110" in zips
    for f in fc["features"]:
        assert f["geometry"]["type"] in ("Polygon", "MultiPolygon")
        polys = f["geometry"]["coordinates"] if f["geometry"]["type"] == "MultiPolygon" else [f["geometry"]["coordinates"]]
        for poly in polys:
            for ring in poly:
                assert ring[0] == ring[-1] and len(ring) >= 4
                for lng, lat in ring:
                    assert 37.70 <= lat <= 37.82 and -122.52 <= lng <= -122.35, (f["properties"]["zip"], lat, lng)
                    assert len(repr(lng).split(".")[1]) <= 5 and len(repr(lat).split(".")[1]) <= 5


def test_recipient_js_highlights_zip_area_and_numbers_pins():
    js = read_static("recipient.js")
    assert "/static/sf_zips.geojson" in js and "L.geoJSON(" in js and "L.circle(" in js
    for token in ("#22c55e", "0.16", "#15803d", "interactive: false", "radius: 750"):
        assert token in js, token
    assert "it.num = i + 1" in js          # 1-based, in_zip first then nearby_sf
    assert "num-badge" in js               # same number on cards + popups
    assert "it.c.zip_code || " not in js   # pins no longer print the ZIP text


def test_css_and_html_have_present_box_pin_and_zip_legend():
    css = read_static("recipient.css")
    for sel in (".pin-num", ".p-bow", ".num-badge", "scale(1.18)", ".dot.zip"):
        assert sel in css, sel
    assert "Searched ZIP area" in (ROOT / "templates" / "index.html").read_text()

# ---------------------------------------------------------------- uiFixes: Socials dropdown
def test_recipient_socials_dropdown():
    js = read_static("recipient.js")
    css = read_static("recipient.css")
    assert "function socialsMenu(" in js
    assert "'Socials'" in js
    assert "'aria-haspopup', 'true'" in js and "'aria-expanded'" in js
    assert "'Escape'" in js and "document.addEventListener('click'" in js
    assert "stopPropagation" in js
    assert "noopener noreferrer" in js
    for sel in (".socials-btn", ".socials-menu", ".social-badge", "position: fixed"):
        assert sel in css, sel
    assert "chip" not in js, "per-platform chips should be replaced by the Socials button"


def test_map_legend_clears_zoom_control():
    css = read_static("recipient.css")
    assert "left: 52px" in css
