"""Area 2 - strict mainland-SF-proper ZIP bubble: 94102-94129, 94131-94134, 94158 ONLY."""
import re

import pytest

from backend import scout
from backend.models import (
    DonorSubmissionCreate, EscalationCreate, SF_PROPER_ZIPS, SearchRequest, ToyDriveCard,
    is_bay_area_zip, is_sf_proper_zip, normalize_zip,
)
from conftest import SF_ALLOWED_ZIPS, live_card

EXCLUDED = {
    "94130": "Treasure Island", "94080": "South San Francisco", "94083": "South SF PO", "94014": "Daly City",
    "94015": "Daly City", "94005": "Brisbane", "94607": "Oakland", "94704": "Berkeley", "94501": "Alameda",
    "94965": "Sausalito (Marin)", "94901": "San Rafael (Marin)", "94101": "SF but outside contract",
    "94135": "outside contract", "94159": "outside contract", "94188": "outside contract",
    "94401": "San Mateo", "95112": "San Jose", "10001": "NYC", "00000": "zeros",
}
# Names that must never be the physical location of an in_zip / nearby_sf card (word-bounded so "Marina" is fine).
BAD_PLACE = re.compile(
    r"\b(south san francisco|south sf|daly city|brisbane|treasure island|yerba buena island|oakland|berkeley|alameda|"
    r"emeryville|san rafael|sausalito|mill valley|tiburon|marin county|san mateo|pacifica|colma|san bruno|"
    r"millbrae|burlingame|redwood city|palo alto|san jose)\b", re.I)


# ------------------------------------------------------------------ helper
def test_allowed_set_is_exactly_the_contract():
    assert set(SF_ALLOWED_ZIPS) == set(SF_PROPER_ZIPS)
    assert len(SF_PROPER_ZIPS) == 33


@pytest.mark.parametrize("z", SF_ALLOWED_ZIPS)
def test_allowed_zip_accepted_by_helper_and_models(z):
    assert is_sf_proper_zip(z)
    assert is_sf_proper_zip(" %s " % z) and is_sf_proper_zip(z + "-1234")
    assert SearchRequest(zip_code=z).zip_code == z
    assert DonorSubmissionCreate(program_name="ab", organization="cd", zip_code=z).zip_code == z
    assert EscalationCreate(message="help me", zip_code=z).zip_code == z


@pytest.mark.parametrize("z", sorted(EXCLUDED))
def test_excluded_zip_rejected_by_helper(z):
    assert not is_sf_proper_zip(z)


@pytest.mark.parametrize("bad", [None, "", " ", "9411", "941100", "abcde", "94 110", "9411O", "94110-12", "94110x", "-94110", "94110\u0000"])
def test_malformed_zip_not_normalized(bad):
    assert normalize_zip(bad) is None
    assert not is_sf_proper_zip(bad)


def test_non_ascii_digits_are_not_treated_as_zip():
    """KNOWN-BUG CHECK: regex uses \\d which matches any Unicode digit (fullwidth / Arabic-Indic), so these pass as '5-digit ZIP'."""
    assert normalize_zip("\uff19\uff14\uff11\uff11\uff10") is None
    assert normalize_zip("\u0669\u0664\u0661\u0661\u0660") is None


# ------------------------------------------------------------------ search endpoint (mock)
@pytest.mark.parametrize("z", SF_ALLOWED_ZIPS)
def test_search_accepts_every_allowed_zip(mock_client, z):
    r = mock_client.post("/api/search", json={"zip_code": z})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["zip_code"] == z and body["outside_sf"] is False
    assert all(c["zip_code"] == z for c in body["in_zip"])
    assert all(is_sf_proper_zip(c["zip_code"]) for c in body["in_zip"] + body["nearby_sf"])
    assert body["online"]


def test_search_get_and_post_agree(mock_client):
    a = mock_client.get("/api/search", params={"zip_code": "94110", "kids_ages": "3, 7"}).json()
    b = mock_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "3, 7"}).json()
    assert a == b and a["kids_ages"] == [3, 7]


OUTSIDE_BAY = {"95814": "Sacramento", "90001": "Los Angeles", "93940": "Monterey", "95060": "Santa Cruz", "94101": "not a ZIP we serve"}


@pytest.mark.parametrize("z", ["94014", "94080", "94607", "95112", "94901", "94130"])
def test_search_bay_area_zip_is_in_the_service_area(mock_client, z):
    body = mock_client.post("/api/search", json={"zip_code": z}).json()
    assert body["outside_sf"] is False and body["zip_code"] == z
    assert is_bay_area_zip(z)


@pytest.mark.parametrize("z", sorted(OUTSIDE_BAY))
def test_search_excluded_zip_is_handled_cleanly_without_leakage(mock_client, z):
    r = mock_client.post("/api/search", json={"zip_code": z})
    assert r.status_code == 200, r.text  # contract: warm notice, not an error
    body = r.json()
    assert body["outside_sf"] is True
    assert body["in_zip"] == [], "excluded ZIP %s (%s) must have an empty in_zip tier" % (z, OUTSIDE_BAY[z])
    assert body["zip_center"] is None
    assert body["notice"] and "San Francisco" in body["notice"] and z in body["notice"]
    assert body["nearby_sf"], "should still show SF programs"
    assert body["online"], "should still show online programs"
    for c in body["nearby_sf"]:
        assert is_sf_proper_zip(c["zip_code"])
    # nothing the user typed leaks a non-SF location into cards
    for c in body["in_zip"] + body["nearby_sf"]:
        blob = " ".join(filter(None, [c["program_name"], c["organization"], c["address"], c["distance_note"]]))
        assert not BAD_PLACE.search(blob), blob


@pytest.mark.parametrize("bad", ["9411", "941100", "abcde", "", "94 110", "94110-12", "<script>", "94110; DROP TABLE"])
def test_search_malformed_zip_is_422(mock_client, bad):
    assert mock_client.post("/api/search", json={"zip_code": bad}).status_code == 422
    assert mock_client.get("/api/search", params={"zip_code": bad}).status_code == 422


def test_search_missing_or_wrong_type_zip_is_422(mock_client):
    assert mock_client.post("/api/search", json={}).status_code == 422
    assert mock_client.post("/api/search", json={"zip_code": None}).status_code == 422
    assert mock_client.post("/api/search", json={"zip_code": ["94110"]}).status_code == 422
    assert mock_client.get("/api/search").status_code == 422


def test_search_accepts_zip_plus4_and_whitespace(mock_client):
    for z in ("94110-1234", " 94110 "):
        b = mock_client.post("/api/search", json={"zip_code": z}).json()
        assert b["zip_code"] == "94110" and b["outside_sf"] is False


def test_search_kids_ages_validation(mock_client):
    ok = mock_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "3, 7 and 12, 40, 7"}).json()
    assert ok["kids_ages"] == [3, 7, 12]
    assert mock_client.post("/api/search", json={"zip_code": "94110", "kids_ages": [5, 2]}).json()["kids_ages"] == [2, 5]
    assert mock_client.post("/api/search", json={"zip_code": "94110", "kids_ages": "x" * 101}).status_code == 422


def test_every_mock_drive_is_sf_proper_and_not_in_excluded_city():
    for d in scout._SF_DRIVES:
        assert d["zip_code"] in SF_PROPER_ZIPS, d["program_name"]
        blob = " ".join(filter(None, [d["program_name"], d["organization"], d["address"]]))
        assert not BAD_PLACE.search(blob), blob
        if d["address"] and ", CA " in d["address"]:
            assert d["address"].endswith("San Francisco, CA " + d["zip_code"]), d["address"]


def test_online_programs_have_no_physical_location():
    for p in scout._ONLINE_PROGRAMS:
        assert p["zip_code"] is None and p["address"] is None and p["lat"] is None


# ------------------------------------------------------------------ live-mode filter (model output is untrusted)
LEAKY = [
    live_card(program_name="SSF drive", zip_code="94080", address="1 Grand Ave, South San Francisco, CA 94080"),
    live_card(program_name="Daly zip", zip_code="94014", address="2 Mission St, Daly City, CA 94014"),
    live_card(program_name="Daly text, SF zip", zip_code="94110", address="3 Mission St, Daly City, CA"),
    live_card(program_name="Brisbane", zip_code="94005", address="4 Visitacion Ave, Brisbane, CA 94005"),
    live_card(program_name="Treasure Island", zip_code="94130", address="5 Ave of the Palms, Treasure Island, CA 94130", lat=37.823, lng=-122.370),
    live_card(program_name="Oakland", zip_code="94607", address="6 Broadway, Oakland, CA 94607", lat=37.80, lng=-122.27),
    live_card(program_name="Berkeley", zip_code="94704", address="7 Telegraph Ave, Berkeley, CA"),
    live_card(program_name="Marin", zip_code="94965", address="8 Bridgeway, Sausalito, CA 94965"),
    live_card(program_name="No zip", zip_code=None, address="9 Somewhere"),
    live_card(program_name="Bad zip", zip_code="abcde"),
    live_card(program_name="Org in Oakland", zip_code="94110", organization="Oakland Toy Friends"),
]
GOOD = live_card(program_name="Legit Mission Drive", zip_code="94110")


def test_live_search_keeps_bay_area_cards_and_drops_cards_with_no_zip(live_client, xai):
    xai.respond_tiers(in_zip=LEAKY + [GOOD], nearby_sf=[live_card(program_name="Legit Sunset", zip_code="94122", address="1305 18th Ave, San Francisco, CA 94122")])
    r = live_client.post("/api/search", json={"zip_code": "94110"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert {c["program_name"] for c in body["in_zip"]} == {"Legit Mission Drive", "Daly text, SF zip", "Org in Oakland"}
    assert "SSF drive" in {c["program_name"] for c in body["nearby_sf"]}
    assert "Oakland" in {c["program_name"] for c in body["nearby_sf"]}
    assert "No zip" not in {c["program_name"] for c in body["in_zip"] + body["nearby_sf"]}
    assert "Bad zip" not in {c["program_name"] for c in body["in_zip"] + body["nearby_sf"]}


@pytest.mark.parametrize("z", ["95814", "90001", "93940"])
def test_live_search_excluded_zip_never_gets_in_zip_tier(live_client, xai, z):
    xai.respond_tiers(in_zip=LEAKY + [GOOD], nearby_sf=[live_card(program_name="Legit Sunset", zip_code="94122")])
    body = live_client.post("/api/search", json={"zip_code": z}).json()
    assert body["outside_sf"] is True and body["in_zip"] == [] and body["zip_center"] is None
    names = {c["program_name"] for c in body["nearby_sf"]}
    assert names and names <= {
        "SSF drive", "Daly zip", "Daly text, SF zip", "Brisbane", "Treasure Island", "Oakland",
        "Berkeley", "Marin", "Org in Oakland", "Legit Mission Drive", "Legit Sunset",
    }
    assert "No zip" not in names and "Bad zip" not in names
    assert "Thank you for reaching out" in body["notice"]


def test_live_prompt_states_the_bubble_rule(live_client, xai):
    live_client.post("/api/search", json={"zip_code": "94110"})
    sent = xai.calls[0].content.decode()
    for needle in ("nine-county", "San Mateo", "Alameda", "Sacramento", "Monterey", "Santa Cruz"):
        assert needle in sent, needle


def test_live_online_cards_with_excluded_address_are_dropped_and_zip_cleared(live_client, xai):
    xai.respond_tiers(online=[
        live_card(program_name="Sacramento office", zip_code=None, address="1 Capitol Mall, Sacramento, CA"),
        live_card(program_name="Web program", zip_code="94110", address=None, lat=None, lng=None),
    ])
    body = live_client.post("/api/search", json={"zip_code": "94110"}).json()
    assert [c["program_name"] for c in body["online"]] == ["Web program"]
    assert body["online"][0]["zip_code"] is None


@pytest.mark.parametrize("name,addr,z", [
    ("Marina Neighbors Toy Drive", "1890 Chestnut St, San Francisco, CA 94123", "94123"),   # exact mock-data drive
    ("Toy giveaway", "2000 San Bruno Ave, San Francisco, CA 94134", "94134"),               # real SF street
    ("Toy giveaway", "1500 San Jose Ave, San Francisco, CA 94112", "94112"),                # real SF street
    ("Toy giveaway", "300 Marin St, San Francisco, CA 94124", "94124"),                     # real SF street
    ("Marina Green Toy Table", "3 Marina Blvd, San Francisco, CA 94123", "94123"),          # real SF street
])
def test_live_filter_does_not_drop_legit_sf_cards_with_lookalike_names(live_client, xai, name, addr, z):
    """KNOWN-BUG CHECK: scout._EXCLUDED_PLACES is an unanchored substring regex ('marin', 'san bruno', 'san jose'),
    so genuine SF listings in the Marina district / on San Bruno Ave / San Jose Ave / Marin St are silently discarded."""
    xai.respond_tiers(in_zip=[live_card(program_name=name, address=addr, zip_code=z)])
    body = live_client.post("/api/search", json={"zip_code": z}).json()
    assert len(body["in_zip"]) == 1, "legit SF card %r was filtered out" % addr


def test_live_filter_keeps_every_mock_sf_drive():
    """Run the 30 sample SF drives through the same filter the live path uses; none of them should be rejected."""
    cards = [ToyDriveCard(**d) for d in scout._SF_DRIVES]
    in_zip, near, _ = scout.filter_tiers("94110", [], cards, [])
    dropped = {c.program_name for c in cards} - {c.program_name for c in in_zip + near}
    assert not dropped, "filter_tiers wrongly rejected real SF drives: %s" % sorted(dropped)


# ------------------------------------------------------------------ other endpoints keep the same contract
def test_donor_assist_flags_excluded_zip(mock_client):
    r = mock_client.post("/api/donor/assist", json={"description": "We are Daly Helpers. Toy drive at 1 Mission St, 94014 Dec 5-10."})
    assert r.status_code == 200
    assert any("San Francisco proper" in n for n in r.json()["notes"])


def test_hr_guidance_mentions_outside_zip_only_for_excluded(client):
    out = client.get("/api/hr/guidance", params={"zip_code": "95814"}).json()["guidance"]
    assert any("outside" in g for g in out)
    inside = client.get("/api/hr/guidance", params={"zip_code": "94110"}).json()["guidance"]
    assert not any("outside" in g for g in inside)


@pytest.mark.parametrize("addr,zip_code", [
    ("1 Capitol Mall, Sacramento, CA 95814", "95814"),
    ("2 Pacific Ave, Santa Cruz, CA 95060", "95060"),
    ("3 Alvarado St, Monterey, CA 93940", "93940"),
])
def test_live_filter_still_drops_cities_outside_the_bay(live_client, xai, addr, zip_code):
    xai.respond_tiers(in_zip=[live_card(program_name="Out of area drive", address=addr, zip_code=zip_code)])
    body = live_client.post("/api/search", json={"zip_code": "94110"}).json()
    names = [c["program_name"] for c in body["in_zip"] + body["nearby_sf"]]
    assert "Out of area drive" not in names, addr
