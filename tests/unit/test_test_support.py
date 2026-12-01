"""The test support derives role URLs from TECHVAULT_TEST_DATABASE_URL without carrying the superuser's credentials."""

from conftest import _url


def test_role_urls_drop_credentials_given_as_query_parameters() -> None:
    secret = "zc-sentinel-admin-password"
    base = f"postgresql://127.0.0.1:55432/postgres?user=postgres&password={secret}&sslmode=disable&dbname=postgres"
    derived = _url(base, dbname="tv_test", user="tv_app", password="app-pw")
    assert secret not in derived and "user=postgres" not in derived
    assert derived == "postgresql://tv_app:app-pw@127.0.0.1:55432/tv_test?sslmode=disable"
    # Without a new role the admin credentials stay (they are needed), only the database changes.
    assert _url(base, dbname="tv_test").endswith(f"/tv_test?user=postgres&password={secret}&sslmode=disable")
