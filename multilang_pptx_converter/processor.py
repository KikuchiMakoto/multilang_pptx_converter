from __future__ import annotations

from pathlib import Path

from pptx import Presentation

from .config import DEFAULT_SUFFIX, GenerationMode, TARGET_LANGUAGES
from .dictionary import DictionaryEntry, apply_readings_to_source
from .errors import MissingJABlockError, PptxProcessingError, TranslationApiError
from .notes_parser import parse_language_blocks, serialize_language_blocks
from .translator import OpenAICompatibleTranslator


def build_output_path(input_path: Path, suffix: str = DEFAULT_SUFFIX) -> Path:
    return input_path.with_name(f"{input_path.stem}{suffix}{input_path.suffix}")


def process_pptx(
    input_path: Path,
    output_path: Path,
    translator: OpenAICompatibleTranslator,
    mode: GenerationMode,
    dictionary_entries: list[DictionaryEntry],
) -> Path:
    if not input_path.exists():
        raise PptxProcessingError(f"Input file does not exist: {input_path}")
    if input_path.suffix.lower() != ".pptx":
        raise PptxProcessingError("Input file must be a .pptx file.")

    presentation = Presentation(str(input_path))

    for slide_index, slide in enumerate(presentation.slides, start=1):
        if not slide.has_notes_slide:
            raise MissingJABlockError(
                f"Missing JA block on slide {slide_index}: speaker notes are empty."
            )

        text_frame = slide.notes_slide.notes_text_frame
        note_text = text_frame.text or ""
        blocks, order = parse_language_blocks(note_text)

        ja_text = blocks.get("JA", "").strip()
        if not ja_text:
            raise MissingJABlockError(f"Missing JA block on slide {slide_index}.")

        ja_for_prompt = apply_readings_to_source(ja_text, dictionary_entries)
        en_reference = blocks.get("EN", "").strip()
        jp_reference = blocks.get("JP", "").strip()

        for target in TARGET_LANGUAGES:
            try:
                translated = translator.translate_ja_to_target(
                    original_ja=ja_text,
                    ja_for_prompt=ja_for_prompt,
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
            if target.tag not in order:
                order.append(target.tag)

        blocks["JA"] = ja_text
        if "JA" not in order:
            order.insert(0, "JA")

        text_frame.text = serialize_language_blocks(blocks, order)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(str(output_path))
    return output_path
