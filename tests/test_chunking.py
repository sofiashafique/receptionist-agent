import pytest

from app.rag.chunking import chunk_markdown, load_directory
from tests.conftest import DOCS_DIR


def test_splits_on_level_two_headings_and_drops_title():
    text = "# Title\n\n## Hours\nOpen 9-5.\n\n## Parking\nFree parking."
    chunks = chunk_markdown(text, "doc.md")
    assert [c.heading for c in chunks] == ["Hours", "Parking"]
    assert chunks[0].text == "Open 9-5."
    assert all(c.source == "doc.md" for c in chunks)


def test_text_before_first_heading_is_kept_if_meaningful():
    chunks = chunk_markdown("Intro paragraph.\n## A\nBody", "doc.md")
    assert chunks[0].heading == "" and chunks[0].text == "Intro paragraph."


def test_document_without_headings_is_one_chunk():
    chunks = chunk_markdown("Just some text.", "plain.md")
    assert len(chunks) == 1 and chunks[0].heading == ""


@pytest.mark.parametrize("text", ["", "   ", "# Only a title\n", "## Empty section\n"])
def test_empty_content_produces_no_chunks(text):
    assert chunk_markdown(text, "x.md") == []


def test_long_section_is_windowed_with_overlap():
    body = "".join(str(i % 10) for i in range(250))
    chunks = chunk_markdown(f"## Long\n{body}", "long.md", max_chars=100, overlap=20)
    assert len(chunks) == 3
    assert all(len(c.text) <= 100 for c in chunks)
    assert chunks[0].text[-20:] == chunks[1].text[:20]  # overlap preserved
    assert "".join(c.text[20:] if i else c.text for i, c in enumerate(chunks)) == body


def test_invalid_overlap_raises():
    with pytest.raises(ValueError):
        chunk_markdown("## A\nB", "x.md", max_chars=50, overlap=50)


def test_chunk_ids_are_unique_and_stable():
    first = load_directory(DOCS_DIR)
    second = load_directory(DOCS_DIR)
    ids = [c.id for c in first]
    assert len(ids) == len(set(ids))
    assert ids == [c.id for c in second]


def test_missing_directory_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_directory(tmp_path / "nope")
