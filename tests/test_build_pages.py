import pytest

from scripts.build_pages import SOURCE, build_page

URL = "https://receptionist-agent.example.uaenorth.azurecontainerapps.io"


def test_page_points_widget_and_links_at_backend():
    page = build_page(SOURCE.read_text(encoding="utf-8"), URL + "/")  # trailing slash tolerated
    assert f'<script src="{URL}/widget.js" defer data-api="{URL}"' in page
    assert f'href="{URL}/console"' in page and f'href="{URL}/docs"' in page
    assert 'href="./"' in page
    assert 'src="/widget.js"' not in page and 'href="/console"' not in page


@pytest.mark.parametrize("bad", ["", "http://insecure.example", "not a url"])
def test_rejects_missing_or_insecure_url(bad):
    with pytest.raises(ValueError):
        build_page(SOURCE.read_text(encoding="utf-8"), bad)


def test_fails_loudly_if_landing_page_changes():
    with pytest.raises(ValueError, match="Expected to find"):
        build_page("<html>no widget here</html>", URL)
