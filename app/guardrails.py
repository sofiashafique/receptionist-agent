"""Deterministic checks on the model's final reply.

LLMs occasionally glitch: they stutter, repeat a paragraph, emit invisible characters, or
mistype a value they were supposed to copy (we saw "0f546bd5? actually 0f546bd7"). Critical
values must never depend on the model copying them correctly, so code enforces them here.
"""

from __future__ import annotations

import re

_INVISIBLE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_TRAILING_JUNK = re.compile(r"(?:[\s.…]*(?:\.\.\.|…)[\s.…]*)+$")


def clean_reply(text: str) -> str:
    """Remove invisible characters, stutters and duplicated or abandoned paragraphs."""
    text = _INVISIBLE.sub("", text)
    text = re.sub(r"\b(\w+)( \1\b)+", r"\1", text)  # "let me me" -> "let me"
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]

    kept: list[str] = []
    for i, para in enumerate(paragraphs):
        para = _TRAILING_JUNK.sub("", para).strip()
        if not para:
            continue
        later = paragraphs[i + 1 :]
        # Drop a paragraph the model abandoned and restarted later (same opening words).
        opening = para[:40]
        if len(opening) >= 25 and any(p.startswith(opening) and p != para for p in later):
            continue
        if para in kept:  # exact duplicate
            continue
        kept.append(para)
    return "\n\n".join(kept)


def ensure_mentions(reply: str, required: list[tuple[str, str]]) -> str:
    """For each (value, sentence): if `value` isn't in the reply verbatim, append `sentence`.

    Used so a booking ID the tool generated always reaches the patient exactly."""
    missing = [sentence for value, sentence in required if value and value not in reply]
    if not missing:
        return reply
    return reply.rstrip() + "\n\n" + "\n".join(missing)
