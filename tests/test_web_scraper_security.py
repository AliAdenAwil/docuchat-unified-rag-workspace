import pytest

from backend.app.services.web_scraper import WebScraperService


@pytest.mark.parametrize(
    "host",
    [
        "localhost",
        "127.0.0.1",
        "0.0.0.0",
        "::1",
        "10.0.0.10",
        "192.168.1.12",
        "172.16.5.3",
    ],
)
def test_validate_public_url_blocks_local_and_private_hosts(host):
    service = WebScraperService()
    with pytest.raises(ValueError):
        service._validate_public_url(host)


def test_validate_public_url_allows_public_hostname():
    service = WebScraperService()
    service._validate_public_url("en.wikipedia.org")
