"""Turn source files into markdown-style text the chunker understands."""

from __future__ import annotations

import re
from pathlib import Path

# A line that is only a price ("$90", "from $1,600") or a short value ("Price").
_VALUE_ONLY = re.compile(r"^(?:from\s+)?\$[\d,]+(?:\.\d{2})?$", re.IGNORECASE)


def repair_table_rows(lines: list[str]) -> list[str]:
    """PDF text extraction splits table cells onto separate lines ("Porcelain crown" / "$700").
    Re-join a value-only line onto the line before it so each row stays one unit of meaning:
    "Porcelain crown: $700". Otherwise a chunk boundary could separate a price from its item."""
    out: list[str] = []
    for line in lines:
        if _VALUE_ONLY.match(line) and out and not _VALUE_ONLY.match(out[-1]):
            out[-1] = f"{out[-1]}: {line}"
        else:
            out.append(line)
    return out


def pdf_to_text(path: str | Path) -> str:
    """Extract a PDF as '## Page N' sections with table rows repaired."""
    from pypdf import PdfReader  # lazy: only needed when PDFs are present

    reader = PdfReader(str(path))
    sections = []
    for number, page in enumerate(reader.pages, start=1):
        raw = page.extract_text() or ""
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if lines:
            sections.append(f"## Page {number}\n" + "\n".join(repair_table_rows(lines)))
    return "\n\n".join(sections)


def read_source(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".md":
        return path.read_text(encoding="utf-8")
    if suffix == ".pdf":
        return pdf_to_text(path)
    raise ValueError(f"Unsupported file type: {path.name}")


SUPPORTED_SUFFIXES = (".md", ".pdf")
