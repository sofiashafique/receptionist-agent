"""Split markdown documents into heading-aware chunks."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Chunk:
    id: str  # e.g. "policies.md#2"
    source: str  # file name
    heading: str  # nearest "## " heading, or "" if none
    text: str


_HEADING = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)


def _split_sections(text: str) -> list[tuple[str, str]]:
    """Return (heading, body) pairs. Text before the first '## ' heading gets heading ''."""
    matches = list(_HEADING.finditer(text))
    preamble = text[: matches[0].start()] if matches else text
    # Drop "# Title" lines from the preamble; keep it only if it has real content.
    preamble_body = re.sub(r"^#\s+.*$", "", preamble, flags=re.MULTILINE).strip()
    if not matches:
        return [("", preamble_body)]
    sections = []
    if preamble_body:
        sections.append(("", preamble_body))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        sections.append((m.group(1).strip(), text[m.end() : end].strip()))
    return sections


def _window(text: str, max_chars: int, overlap: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    step = max_chars - overlap
    return [text[i : i + max_chars] for i in range(0, len(text) - overlap, step)]


def chunk_markdown(text: str, source: str, max_chars: int = 800, overlap: int = 100) -> list[Chunk]:
    """Chunk by '## ' sections; window any section longer than max_chars with overlap."""
    if overlap >= max_chars:
        raise ValueError("overlap must be smaller than max_chars")
    chunks: list[Chunk] = []
    for heading, body in _split_sections(text):
        if not body.strip():
            continue
        for piece in _window(body, max_chars, overlap):
            chunks.append(
                Chunk(id=f"{source}#{len(chunks)}", source=source, heading=heading, text=piece)
            )
    return chunks


def load_directory(path: str | Path, **kwargs) -> list[Chunk]:
    """Load and chunk every supported file (.md, .pdf) in a directory, in sorted order so
    chunk ids are deterministic."""
    from app.rag.loaders import SUPPORTED_SUFFIXES, read_source

    directory = Path(path)
    if not directory.is_dir():
        raise FileNotFoundError(f"Docs directory not found: {directory}")
    chunks: list[Chunk] = []
    files = sorted(f for f in directory.iterdir() if f.suffix.lower() in SUPPORTED_SUFFIXES)
    for file in files:
        chunks.extend(chunk_markdown(read_source(file), file.name, **kwargs))
    return chunks
