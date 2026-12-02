from datetime import date

from app.domains.validation.dates import is_ambiguous_numeric, parse_loose


def test_parses_iso():
    assert parse_loose("2025-11-10") == date(2025, 11, 10)


def test_numeric_dates_are_read_day_first():
    # UK customer, so 10/11/2025 is 10 November, not 11 October.
    assert parse_loose("10/11/2025") == date(2025, 11, 10)
    assert parse_loose("10-11-2025") == date(2025, 11, 10)
    assert parse_loose("10.11.2025") == date(2025, 11, 10)


def test_parses_written_months_and_ordinals():
    assert parse_loose("1st April 2025") == date(2025, 4, 1)
    assert parse_loose("3rd Feb 2025") == date(2025, 2, 3)
    assert parse_loose("April 1, 2025") == date(2025, 4, 1)
    assert parse_loose("10 November 2025") == date(2025, 11, 10)


def test_parses_two_digit_years():
    assert parse_loose("10/11/25") == date(2025, 11, 10)


def test_unparseable_returns_none():
    assert parse_loose("sometime last month") is None
    assert parse_loose("") is None
    assert parse_loose(None) is None


def test_ambiguity_detection():
    assert is_ambiguous_numeric("03/04/2025") is True
    # 25 cannot be a month, so there is no ambiguity.
    assert is_ambiguous_numeric("25/12/2025") is False
    # Same number both sides reads identically either way.
    assert is_ambiguous_numeric("04/04/2025") is False
    assert is_ambiguous_numeric("10 November 2025") is False
