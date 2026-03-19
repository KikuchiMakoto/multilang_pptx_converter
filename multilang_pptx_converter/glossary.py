from __future__ import annotations

from dataclasses import dataclass

from .errors import GlossaryFormatError


@dataclass(frozen=True)
class GlossaryEntry:
    jp_term: str
    en_term: str


def _parse_glossary_line(stripped: str, idx: int, *, strict: bool) -> GlossaryEntry | None:
    if "=" not in stripped:
        if strict:
            raise GlossaryFormatError(
                f"Invalid glossary line {idx}: expected JP_TERM=EN_TERM."
            )
        return None

    jp_term, en_term = stripped.split("=", 1)
    jp_term = jp_term.strip()
    en_term = en_term.strip()
    if not jp_term or not en_term:
        if strict:
            raise GlossaryFormatError(
                f"Invalid glossary line {idx}: JP_TERM and EN_TERM are required."
            )
        return None

    return GlossaryEntry(jp_term=jp_term, en_term=en_term)


def parse_glossary_text(raw_text: str) -> list[GlossaryEntry]:
    entries: list[GlossaryEntry] = []
    for idx, line in enumerate(raw_text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        entry = _parse_glossary_line(stripped, idx, strict=True)
        if entry:
            entries.append(entry)
    return entries


def parse_glossary_text_loose(raw_text: str) -> list[GlossaryEntry]:
    entries: list[GlossaryEntry] = []
    for idx, line in enumerate(raw_text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        entry = _parse_glossary_line(stripped, idx, strict=False)
        if entry:
            entries.append(entry)
    return entries


def format_glossary_text(entries: list[GlossaryEntry]) -> str:
    return "\n".join(f"{entry.jp_term}={entry.en_term}" for entry in entries)
