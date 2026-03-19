from __future__ import annotations

import csv
from io import StringIO
from dataclasses import dataclass

from .errors import DictionaryFormatError


@dataclass(frozen=True)
class DictionaryEntry:
    term: str
    reading: str


def parse_dictionary_text(raw_text: str) -> list[DictionaryEntry]:
    entries: list[DictionaryEntry] = []
    for idx, line in enumerate(raw_text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        if "=" not in stripped:
            raise DictionaryFormatError(
                f"Invalid dictionary line {idx}: expected term=reading."
            )
        term, reading = stripped.split("=", 1)
        term = term.strip()
        reading = reading.strip()
        if not term or not reading:
            raise DictionaryFormatError(
                f"Invalid dictionary line {idx}: term and reading are required."
            )
        entries.append(DictionaryEntry(term=term, reading=reading))
    return entries


def parse_dictionary_tsv_text(raw_text: str) -> list[DictionaryEntry]:
    entries: list[DictionaryEntry] = []
    reader = csv.reader(StringIO(raw_text), delimiter="\t")
    for idx, row in enumerate(reader, start=1):
        if not row:
            continue
        first = row[0].strip() if row[0] else ""
        if not first or first.startswith("#"):
            continue
        if len(row) < 2:
            raise DictionaryFormatError(
                f"Invalid TSV line {idx}: expected term<TAB>reading."
            )
        term = row[0].strip()
        reading = row[1].strip()
        if not term or not reading:
            raise DictionaryFormatError(
                f"Invalid TSV line {idx}: term and reading are required."
            )
        entries.append(DictionaryEntry(term=term, reading=reading))
    return entries


def format_dictionary_text(entries: list[DictionaryEntry]) -> str:
    return "\n".join(f"{entry.term}={entry.reading}" for entry in entries)


def apply_readings_to_source(source_text: str, entries: list[DictionaryEntry]) -> str:
    if not entries:
        return source_text

    converted = source_text
    for entry in sorted(entries, key=lambda item: len(item.term), reverse=True):
        converted = converted.replace(entry.term, f"{entry.term}({entry.reading})")
    return converted
