"""Listings with a deadline before today are marked ended and kept out of the current tiers."""
from datetime import date

from backend.models import program_has_ended

TODAY = date(2026, 12, 14)


def test_open_range_and_same_day_stay_current():
    assert program_has_ended("Gift pickup Dec 17–19, 2026", TODAY) is False
    assert program_has_ended("Request by Dec 14, 2026", TODAY) is False
    assert program_has_ended("ongoing holiday gift cards", TODAY) is False
    assert program_has_ended("", TODAY) is False
    assert program_has_ended(None, TODAY) is False


def test_past_date_or_past_year_is_ended():
    assert program_has_ended("Sat Dec 10, 2026, 9am–12pm", TODAY) is True
    assert program_has_ended("Dec 1-12, 2026", TODAY) is True
    assert program_has_ended("Holiday toy drive 2025", TODAY) is True


def test_january_written_in_december_is_next_year():
    assert program_has_ended("through Jan 5", TODAY) is False
    assert program_has_ended("Jan 5, 2026", TODAY) is True


def test_search_moves_an_expired_card_out_of_the_current_list(monkeypatch):
    monkeypatch.setattr("backend.scout.program_has_ended", lambda text: text == "PAST")
    from backend import scout
    from backend.models import ToyDriveCard

    current, ended = scout.split_ended([
        ToyDriveCard(program_name="Still open", organization="Org", dates_or_deadline="Dec 20, 2026"),
        ToyDriveCard(program_name="Already over", organization="Org", dates_or_deadline="PAST"),
    ])
    assert [c.program_name for c in current] == ["Still open"]
    assert [c.program_name for c in ended] == ["Already over"]
    assert ended[0].expired is True
