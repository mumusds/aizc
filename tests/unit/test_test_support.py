"""The test support derives role URLs from TECHVAULT_TEST_DATABASE_URL without carrying the superuser's credentials."""

import pytest
from conftest import BOOTSTRAP_SECRET, PAGE, TEST_ORIGIN, _url, page_double

from app import fetch
from app.config import AppConfig


def test_role_urls_drop_credentials_given_as_query_parameters() -> None:
    secret = "zc-sentinel-admin-password"
    base = f"postgresql://127.0.0.1:55432/postgres?user=postgres&password={secret}&sslmode=disable&dbname=postgres"
    derived = _url(base, dbname="tv_test", user="tv_app", password="app-pw")
    assert secret not in derived and "user=postgres" not in derived
    assert derived == "postgresql://tv_app:app-pw@127.0.0.1:55432/tv_test?sslmode=disable"
    # Without a new role the admin credentials stay (they are needed), only the database changes.
    assert _url(base, dbname="tv_test").endswith(f"/tv_test?user=postgres&password={secret}&sslmode=disable")


def test_kept_query_values_are_not_re_encoded() -> None:
    """Closing check C1: %20 and %2B in kept values stay exactly as given (libpq reads + as a literal plus)."""
    base = "postgresql://127.0.0.1:55432/postgres?user=postgres&password=a%20b%2Bc&options=-c%20search_path%3Dpublic"
    assert _url(base, dbname="tv").endswith("/tv?user=postgres&password=a%20b%2Bc&options=-c%20search_path%3Dpublic")
    derived = _url(base, dbname="tv", user="tv_app", password="pw")
    assert derived == "postgresql://tv_app:pw@127.0.0.1:55432/tv?options=-c%20search_path%3Dpublic"


# The stand-in for the web refuses, before it sends anything, what the fetcher refuses (ADR-050 point 7): an address
# that is not public included, written as one; a name is a public site's.
OFFLINE = AppConfig(
    database_url="postgresql://127.0.0.1:1/none", public_origin=TEST_ORIGIN, bootstrap_secret=BOOTSTRAP_SECRET
)


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("http://10.0.0.5/a", "address_not_allowed"),
        ("http://127.0.0.1/a", "address_not_allowed"),
        ("http://169.254.169.254/latest", "address_not_allowed"),
        ("http://[fd00::5]/a", "address_not_allowed"),
        ("http://[::ffff:10.0.0.5]/a", "address_not_allowed"),
        ("http://localhost/a", "address_not_allowed"),
        ("http://example.org:8443/a", "port_not_allowed"),
        ("http://pages.example/a\\b", "bad_url"),
        ("ftp://example.org/a", "bad_scheme"),
    ],
)
def test_the_page_double_refuses_what_the_fetcher_refuses(url: str, reason: str) -> None:
    with pytest.raises(fetch.Refused) as refused:
        page_double(OFFLINE, url)
    assert refused.value.reason == reason


@pytest.mark.parametrize("url", ["http://93.184.215.14/a", "http://[2606:4700::1111]/a", "https://example.org/a?"])
def test_the_page_double_gives_its_page_for_a_public_address_or_a_name(url: str) -> None:
    assert page_double(OFFLINE, url) == fetch.Page(url, 200, "text/html", "utf-8", PAGE)
