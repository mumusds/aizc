"""HTTP dates as a Retry-After field may give them (RFC 9110 section 5.6.7): three forms, each in GMT, and nothing
else; a two-digit year read as at most 50 years ahead."""

from datetime import UTC, datetime

import pytest

from app.fetch import http_date

NOW = datetime(2026, 12, 8, 12, 0, 0, 123456, tzinfo=UTC)
WHEN = datetime(1994, 11, 6, 8, 49, 37, tzinfo=UTC)


@pytest.mark.parametrize(
    "value",
    ["Sun, 06 Nov 1994 08:49:37 GMT", "Sunday, 06-Nov-94 08:49:37 GMT", "Sun Nov  6 08:49:37 1994"],
)  # IMF-fixdate, rfc850-date, asctime-date: the RFC's own example in each
def test_each_of_the_three_forms_is_read(value: str) -> None:
    assert http_date(value, NOW) == WHEN


@pytest.mark.parametrize(
    ("value", "year"),
    [
        ("Tuesday, 01-Jan-75 00:00:00 GMT", 2075),
        ("Wednesday, 01-Jan-76 00:00:00 GMT", 2076),
        ("Tuesday, 08-Dec-76 12:00:00 GMT", 2076),  # 50 years ahead to the second: not more
        ("Tuesday, 08-Dec-76 12:00:01 GMT", 1976),  # a second more: the century before
        ("Thursday, 31-Dec-76 00:00:00 GMT", 1976),
        ("Friday, 01-Jan-77 00:00:00 GMT", 1977),
        ("Wednesday, 01-Jan-26 00:00:00 GMT", 2026),
        ("Sunday, 01-Jan-00 00:00:00 GMT", 2000),
    ],
)
def test_a_two_digit_year_is_at_most_50_years_ahead(value: str, year: int) -> None:
    found = http_date(value, NOW)
    assert found is not None and found.year == year


def test_a_two_digit_year_may_be_in_the_next_century() -> None:
    found = http_date("Monday, 01-Jan-05 00:00:00 GMT", datetime(2099, 6, 1, tzinfo=UTC))
    assert found == datetime(2105, 1, 1, tzinfo=UTC)


def test_a_leap_second_is_the_next_day_s_first() -> None:
    assert http_date("Wed, 31 Dec 2025 23:59:60 GMT", NOW) == datetime(2026, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize("value", ["Fri, 31 Dec 9999 23:59:60 GMT", "Fri Dec 31 23:59:60 9999"])
def test_a_leap_second_after_the_last_minute_a_datetime_holds_is_the_latest_instant_it_does(value: str) -> None:
    assert http_date(value, NOW) == datetime.max.replace(tzinfo=UTC)
    assert http_date(value.replace("60", "59"), NOW) == datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC)


@pytest.mark.parametrize(
    "value",
    [
        "Sun, 06 Nov 1994 08:49:37 +0000",  # GMT only, by name
        "Sun, 06 Nov 1994 08:49:37 UTC",
        "01 Jan 2040 00:00:00 +0530",  # a mail date
        "Sun, 6 Nov 1994 08:49:37 GMT",  # two digits for the day
        "sun, 06 Nov 1994 08:49:37 GMT",  # names as written in the RFC
        "Sun, 06 nov 1994 08:49:37 GMT",
        "Sun, 06 Nov 1994 08:49:37 gmt",
        "Sun,  06 Nov 1994 08:49:37 GMT",
        " Sun, 06 Nov 1994 08:49:37 GMT",
        "Sun, 06 Nov 1994 08:49:37 GMT ",
        "Sun, 06 Nov 94 08:49:37 GMT",
        "Sun, 06-Nov-94 08:49:37 GMT",  # rfc850 names the whole day
        "Sunday, 06-Nov-1994 08:49:37 GMT",
        "Sun Nov 06 08:49:37 1994 GMT",
        "Sun, \uff10\uff16 Nov 1994 08:49:37 GMT",  # full-width digits
        "Sun, 06 Nov \u0661\u0669\u0669\u0664 08:49:37 GMT",  # Arabic-Indic ones
        "Sun, 30 Feb 1994 08:49:37 GMT",  # no such day
        "Sun, 00 Nov 1994 08:49:37 GMT",
        "Sun, 06 Nov 1994 24:00:00 GMT",
        "Sun, 06 Nov 1994 08:60:00 GMT",
        "Sun, 06 Nov 1994 08:49:61 GMT",
        "Sun, 06 Nov 0000 08:49:37 GMT",
        "",
    ],
)
def test_anything_else_is_no_date(value: str) -> None:
    assert http_date(value, NOW) is None
