from __future__ import annotations

import re

TAG_PATTERN = re.compile(r"\[(?P<tag>[A-Z][A-Z0-9-]*)\]\[(?P=tag)\]")
WRAPPED_TAG_PATTERN = re.compile(
    r"\[(?P<tag>[A-Z][A-Z0-9-]*)\](?P<text>.*?)\[(?P=tag)\]",
    re.DOTALL,
)


def parse_language_blocks(note_text: str) -> tuple[dict[str, str], list[str]]:
    blocks: dict[str, str] = {}
    order: list[str] = []
    matches = list(TAG_PATTERN.finditer(note_text))
    if matches:
        for idx, match in enumerate(matches):
            lang_tag = match.group("tag")
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(note_text)
            text = note_text[start:end].strip()
            if lang_tag in blocks and text:
                blocks[lang_tag] = f"{blocks[lang_tag]}\n\n{text}".strip()
            else:
                blocks[lang_tag] = text
                order.append(lang_tag)

        return blocks, order

    wrapped_matches = list(WRAPPED_TAG_PATTERN.finditer(note_text))
    for match in wrapped_matches:
        lang_tag = match.group("tag")
        text = match.group("text").strip()
        if lang_tag in blocks and text:
            blocks[lang_tag] = f"{blocks[lang_tag]}\n\n{text}".strip()
        else:
            blocks[lang_tag] = text
            order.append(lang_tag)

    return blocks, order


def serialize_language_blocks(blocks: dict[str, str], order: list[str]) -> str:
    final_order = [tag for tag in order if tag in blocks]
    for tag in blocks:
        if tag not in final_order:
            final_order.append(tag)

    chunks: list[str] = []
    for tag in final_order:
        body = blocks[tag].strip()
        chunks.append(f"[{tag}]\n{body}\n[{tag}]")
    return "\n\n".join(chunks).strip() + "\n"
