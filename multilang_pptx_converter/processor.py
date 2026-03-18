from __future__ import annotations

import logging
from pathlib import Path

from pptx import Presentation

from .config import DEFAULT_SUFFIX, GenerationMode, TARGET_LANGUAGES
from .dictionary import DictionaryEntry, apply_readings_to_source
from .errors import MissingJABlockError, PptxProcessingError, TranslationApiError
from .notes_parser import parse_language_blocks, serialize_language_blocks
from .translator import OpenAICompatibleTranslator


LOGGER = logging.getLogger(__name__)


def build_output_path(input_path: Path, suffix: str = DEFAULT_SUFFIX) -> Path:
    return input_path.with_name(f"{input_path.stem}{suffix}{input_path.suffix}")


def process_pptx(
    input_path: Path,
    output_path: Path,
    translator: OpenAICompatibleTranslator,
    mode: GenerationMode,
    dictionary_entries: list[DictionaryEntry],
) -> Path:
    LOGGER.info("Loading PPTX input=%s", input_path)
    if not input_path.exists():
        raise PptxProcessingError(f"Input file does not exist: {input_path}")
    if input_path.suffix.lower() != ".pptx":
        raise PptxProcessingError("Input file must be a .pptx file.")

    presentation = Presentation(str(input_path))
    LOGGER.info("Slide count=%s", len(presentation.slides))

    for slide_index, slide in enumerate(presentation.slides, start=1):
        LOGGER.info("Processing slide=%s", slide_index)
        if not slide.has_notes_slide:
            raise MissingJABlockError(
                f"Missing JP block on slide {slide_index}: speaker notes are empty."
            )

        text_frame = slide.notes_slide.notes_text_frame
        note_text = text_frame.text or ""
        blocks, order = parse_language_blocks(note_text)
        LOGGER.debug("Slide=%s parsed tags=%s", slide_index, order)

        jp_text = blocks.get("JP", "").strip()
        ja_fallback_text = blocks.get("JA", "").strip()
        source_jp_text = jp_text or ja_fallback_text
        source_tag = "JP" if jp_text else "JA"
        LOGGER.info(
            "Slide=%s source_tag=%s source_len=%s has_en_ref=%s",
            slide_index,
            source_tag,
            len(source_jp_text),
            bool(blocks.get("EN", "").strip()),
        )
        if not source_jp_text:
            raise MissingJABlockError(f"Missing JP block on slide {slide_index}.")

        jp_for_prompt = apply_readings_to_source(source_jp_text, dictionary_entries)
        en_reference = blocks.get("EN", "").strip()
        jp_reference = ""
        if source_tag != "JP":
            jp_reference = jp_text

        removed_empty_tags: list[str] = []
        for tag in list(blocks.keys()):
            if tag in {"JP", "JA"}:
                continue
            if blocks[tag].strip():
                continue
            removed_empty_tags.append(tag)
            blocks.pop(tag, None)
            order = [existing_tag for existing_tag in order if existing_tag != tag]
        if removed_empty_tags:
            LOGGER.info(
                "Slide=%s removed empty non-JP tags=%s",
                slide_index,
                ",".join(removed_empty_tags),
            )

        for target in TARGET_LANGUAGES:
            try:
                LOGGER.info("Slide=%s translating target=%s", slide_index, target.tag)
                translated = translator.translate_jp_to_target(
                    original_jp=source_jp_text,
                    jp_for_prompt=jp_for_prompt,
                    en_reference=en_reference,
                    jp_reference=jp_reference,
                    target=target,
                    mode=mode,
                )
            except TranslationApiError as exc:
                raise TranslationApiError(
                    f"Slide {slide_index}: {exc}"
                ) from exc

            blocks[target.tag] = translated
            LOGGER.debug(
                "Slide=%s target=%s translated_len=%s",
                slide_index,
                target.tag,
                len(translated),
            )
            if target.tag not in order:
                order.append(target.tag)

        blocks["JP"] = source_jp_text
        order = [tag for tag in order if tag != "JA"]
        blocks.pop("JA", None)
        if "JP" not in order:
            order.insert(0, "JP")

        text_frame.text = serialize_language_blocks(blocks, order)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(str(output_path))
    LOGGER.info("Saved output=%s", output_path)
    return output_path
