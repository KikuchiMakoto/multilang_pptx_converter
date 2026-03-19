from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import logging
import math
from pathlib import Path
import time
from typing import Any, Callable, cast

from pptx import Presentation

from .config import DEFAULT_SUFFIX, GenerationMode, TARGET_LANGUAGES
from .dictionary import DictionaryEntry, apply_readings_to_source
from .errors import (
    MissingJABlockError,
    PptxProcessingError,
    ProcessingCancelledError,
    TranslationApiError,
)
from .glossary import GlossaryEntry
from .notes_parser import parse_language_blocks, serialize_language_blocks
from .translator import OpenAICompatibleTranslator


LOGGER = logging.getLogger(__name__)

ProgressCallback = Callable[[dict[str, object]], None]
CancelCheck = Callable[[], bool]


@dataclass
class _PreparedSlide:
    slide_index: int
    text_frame: Any
    blocks: dict[str, str]
    order: list[str]
    source_jp_text: str
    source_tag: str
    en_reference: str
    jp_reference: str
    jp_for_prompt: str


@dataclass
class _ProgressStats:
    started_at: float
    last_tokens_per_sec: float | None = None
    average_tokens_per_sec: float | None = None
    eta_sec: float | None = None
    has_exact_tokens: bool = False
    _known_token_total: int = 0
    _known_elapsed_total: float = 0.0

    def register_completed_task(
        self,
        *,
        completion_tokens: int,
        has_exact_tokens: bool,
        elapsed_sec: float,
        completed_tasks: int,
        total_tasks: int,
    ) -> None:
        normalized_elapsed = max(elapsed_sec, 1e-6)
        self.last_tokens_per_sec = completion_tokens / normalized_elapsed
        self._known_token_total += completion_tokens
        self._known_elapsed_total += normalized_elapsed
        self.has_exact_tokens = self.has_exact_tokens or has_exact_tokens
        if self._known_elapsed_total > 0 and self._known_token_total > 0:
            self.average_tokens_per_sec = self._known_token_total / self._known_elapsed_total

        now = time.perf_counter()
        elapsed_wall = max(now - self.started_at, 1e-6)
        throughput = completed_tasks / elapsed_wall if completed_tasks > 0 else 0.0
        remaining_tasks = max(total_tasks - completed_tasks, 0)
        self.eta_sec = (remaining_tasks / throughput) if throughput > 0 else None


def build_output_path(input_path: Path, suffix: str = DEFAULT_SUFFIX) -> Path:
    return input_path.with_name(f"{input_path.stem}{suffix}{input_path.suffix}")


def _extract_source_jp_text(blocks: dict[str, str], slide_index: int) -> tuple[str, str, str, str]:
    jp_text = blocks.get("JP", "").strip()
    ja_fallback_text = blocks.get("JA", "").strip()
    source_jp_text = jp_text or ja_fallback_text
    source_tag = "JP" if jp_text else "JA"
    if not source_jp_text:
        raise MissingJABlockError(f"Missing JP block on slide {slide_index}.")

    en_reference = blocks.get("EN", "").strip()
    jp_reference = ""
    if source_tag != "JP":
        jp_reference = jp_text
    return source_jp_text, source_tag, en_reference, jp_reference


def extract_jp_source_texts_from_pptx(input_path: Path) -> list[str]:
    LOGGER.info("Extracting JP source scripts input=%s", input_path)
    if not input_path.exists():
        raise PptxProcessingError(f"Input file does not exist: {input_path}")
    if input_path.suffix.lower() != ".pptx":
        raise PptxProcessingError("Input file must be a .pptx file.")

    presentation = Presentation(str(input_path))
    sources: list[str] = []
    for slide_index, slide in enumerate(presentation.slides, start=1):
        if not slide.has_notes_slide:
            raise MissingJABlockError(
                f"Missing JP block on slide {slide_index}: speaker notes are empty."
            )

        text_frame = cast(Any, slide.notes_slide.notes_text_frame)
        note_text = text_frame.text or ""
        blocks, _order = parse_language_blocks(note_text)
        source_jp_text, _source_tag, _en_reference, _jp_reference = _extract_source_jp_text(
            blocks,
            slide_index,
        )
        sources.append(source_jp_text)

    LOGGER.info("Extracted JP source scripts count=%s", len(sources))
    return sources


def _emit_progress(
    callback: ProgressCallback | None,
    *,
    slide_index: int,
    slide_count: int,
    target_tag: str,
    completed_tasks: int,
    total_tasks: int,
    phase: str,
    last_tokens_per_sec: float | None = None,
    average_tokens_per_sec: float | None = None,
    eta_sec: float | None = None,
    has_exact_tokens: bool = False,
) -> None:
    if callback is None:
        return
    percent = (completed_tasks / total_tasks * 100) if total_tasks > 0 else 0.0
    callback(
        {
            "phase": phase,
            "slide_index": slide_index,
            "slide_count": slide_count,
            "target_tag": target_tag,
            "completed_tasks": completed_tasks,
            "total_tasks": total_tasks,
            "percent": percent,
            "last_tokens_per_sec": last_tokens_per_sec,
            "average_tokens_per_sec": average_tokens_per_sec,
            "eta_sec": eta_sec,
            "has_exact_tokens": has_exact_tokens,
        }
    )


def _estimate_token_count(text: str) -> int:
    stripped = text.strip()
    if not stripped:
        return 1
    cjk_count = sum(1 for char in stripped if "\u3040" <= char <= "\u9FFF")
    cjk_ratio = cjk_count / len(stripped)
    if cjk_ratio >= 0.35:
        return max(1, cjk_count)
    whitespace_split = len(stripped.split())
    char_based = math.ceil(len(stripped) / 4)
    return max(1, whitespace_split, char_based)


def _raise_if_cancelled(
    cancel_check: CancelCheck | None,
    *,
    slide_index: int,
    target_tag: str,
) -> None:
    if cancel_check is None:
        return
    try:
        is_cancelled = bool(cancel_check())
    except Exception:  # pragma: no cover - defensive fallback
        LOGGER.exception("Cancel check failed unexpectedly")
        is_cancelled = False
    if not is_cancelled:
        return
    raise ProcessingCancelledError(
        f"Processing cancelled by user at slide {slide_index}, target {target_tag or '-'}"
    )


def _is_retryable_parallel_error(exc: TranslationApiError) -> bool:
    lower_message = str(exc).lower()
    retryable_markers = (
        "429",
        "rate limit",
        "too many requests",
        "overload",
        "overloaded",
        "busy",
        "timeout",
        "timed out",
        "temporarily unavailable",
        "connection",
        "reset",
    )
    return any(marker in lower_message for marker in retryable_markers)


def _build_worker_levels(start_workers: int) -> list[int]:
    normalized_start = max(1, start_workers)
    anchor_levels = [8, 6, 4, 2, 1]
    levels = [normalized_start]
    levels.extend(level for level in anchor_levels if level < normalized_start)
    deduped: list[int] = []
    for level in levels:
        if level in deduped:
            continue
        deduped.append(level)
    return deduped


def _prepare_slides(
    presentation,
    dictionary_entries: list[DictionaryEntry],
) -> list[_PreparedSlide]:
    prepared: list[_PreparedSlide] = []
    for slide_index, slide in enumerate(presentation.slides, start=1):
        if not slide.has_notes_slide:
            raise MissingJABlockError(
                f"Missing JP block on slide {slide_index}: speaker notes are empty."
            )

        text_frame = slide.notes_slide.notes_text_frame
        note_text = text_frame.text or ""
        blocks, order = parse_language_blocks(note_text)
        source_jp_text, source_tag, en_reference, jp_reference = _extract_source_jp_text(
            blocks,
            slide_index,
        )
        jp_for_prompt = apply_readings_to_source(source_jp_text, dictionary_entries)
        prepared.append(
            _PreparedSlide(
                slide_index=slide_index,
                text_frame=text_frame,
                blocks=dict(blocks),
                order=list(order),
                source_jp_text=source_jp_text,
                source_tag=source_tag,
                en_reference=en_reference,
                jp_reference=jp_reference,
                jp_for_prompt=jp_for_prompt,
            )
        )
    return prepared


def _translate_targets_with_fallback(
    *,
    prepared_slide: _PreparedSlide,
    translator: OpenAICompatibleTranslator,
    mode: GenerationMode,
    glossary_entries: list[GlossaryEntry],
    base_workers: int,
    progress_callback: ProgressCallback | None,
    completed_tasks: int,
    total_tasks: int,
    slide_count: int,
    progress_stats: _ProgressStats,
    cancel_check: CancelCheck | None,
) -> tuple[dict[str, str], int]:
    pending_targets = list(TARGET_LANGUAGES)
    translated_by_tag: dict[str, str] = {}
    worker_levels = _build_worker_levels(base_workers)

    for worker_level in worker_levels:
        _raise_if_cancelled(
            cancel_check,
            slide_index=prepared_slide.slide_index,
            target_tag="",
        )
        LOGGER.info(
            "Slide=%s translation batch start workers=%s pending_targets=%s",
            prepared_slide.slide_index,
            worker_level,
            len(pending_targets),
        )

        next_pending: list = []
        had_retryable_failure = False
        executor = ThreadPoolExecutor(max_workers=min(worker_level, len(pending_targets)))
        future_to_target = {}
        cancelled = False
        try:
            for target in pending_targets:
                _raise_if_cancelled(
                    cancel_check,
                    slide_index=prepared_slide.slide_index,
                    target_tag=target.tag,
                )
                _emit_progress(
                    progress_callback,
                    slide_index=prepared_slide.slide_index,
                    slide_count=slide_count,
                    target_tag=target.tag,
                    completed_tasks=completed_tasks,
                    total_tasks=total_tasks,
                    phase="running",
                    last_tokens_per_sec=progress_stats.last_tokens_per_sec,
                    average_tokens_per_sec=progress_stats.average_tokens_per_sec,
                    eta_sec=progress_stats.eta_sec,
                    has_exact_tokens=progress_stats.has_exact_tokens,
                )
                future = executor.submit(
                    translator.translate_jp_to_target_with_stats,
                    original_jp=prepared_slide.source_jp_text,
                    jp_for_prompt=prepared_slide.jp_for_prompt,
                    en_reference=prepared_slide.en_reference,
                    jp_reference=prepared_slide.jp_reference,
                    glossary_entries=glossary_entries,
                    target=target,
                    mode=mode,
                )
                future_to_target[future] = target

            for future in as_completed(future_to_target):
                target = future_to_target[future]
                _raise_if_cancelled(
                    cancel_check,
                    slide_index=prepared_slide.slide_index,
                    target_tag=target.tag,
                )
                try:
                    translated_result = future.result()
                except KeyboardInterrupt as exc:
                    cancelled = True
                    raise ProcessingCancelledError(
                        f"Processing cancelled by Ctrl+C at slide {prepared_slide.slide_index}, "
                        f"target {target.tag}"
                    ) from exc
                except TranslationApiError as exc:
                    if _is_retryable_parallel_error(exc):
                        had_retryable_failure = True
                        next_pending.append(target)
                        LOGGER.warning(
                            "Slide=%s target=%s failed with retryable error on workers=%s: %s",
                            prepared_slide.slide_index,
                            target.tag,
                            worker_level,
                            exc,
                        )
                        continue
                    raise TranslationApiError(
                        f"Slide {prepared_slide.slide_index} target {target.tag}: {exc}"
                    ) from exc

                translated_by_tag[target.tag] = translated_result.text
                completed_tasks += 1
                has_exact_tokens = translated_result.completion_tokens is not None
                completion_tokens = translated_result.completion_tokens
                if completion_tokens is None:
                    completion_tokens = _estimate_token_count(translated_result.text)
                progress_stats.register_completed_task(
                    completion_tokens=completion_tokens,
                    has_exact_tokens=has_exact_tokens,
                    elapsed_sec=translated_result.elapsed_sec,
                    completed_tasks=completed_tasks,
                    total_tasks=total_tasks,
                )
                _emit_progress(
                    progress_callback,
                    slide_index=prepared_slide.slide_index,
                    slide_count=slide_count,
                    target_tag=target.tag,
                    completed_tasks=completed_tasks,
                    total_tasks=total_tasks,
                    phase="completed",
                    last_tokens_per_sec=progress_stats.last_tokens_per_sec,
                    average_tokens_per_sec=progress_stats.average_tokens_per_sec,
                    eta_sec=progress_stats.eta_sec,
                    has_exact_tokens=progress_stats.has_exact_tokens,
                )
        except ProcessingCancelledError:
            cancelled = True
            raise
        finally:
            executor.shutdown(wait=not cancelled, cancel_futures=cancelled)

        if not next_pending:
            return translated_by_tag, completed_tasks

        if not had_retryable_failure:
            break

        LOGGER.warning(
            "Slide=%s retrying failed targets with lower workers current=%s next_pending=%s",
            prepared_slide.slide_index,
            worker_level,
            len(next_pending),
        )
        pending_targets = next_pending

    failed_tags = [target.tag for target in pending_targets if target.tag not in translated_by_tag]
    raise TranslationApiError(
        f"Slide {prepared_slide.slide_index}: failed targets after parallel fallback: {', '.join(failed_tags)}"
    )


def process_pptx(
    input_path: Path,
    output_path: Path,
    translator: OpenAICompatibleTranslator,
    mode: GenerationMode,
    dictionary_entries: list[DictionaryEntry],
    glossary_entries: list[GlossaryEntry] | None = None,
    parallel_workers: int | str = "auto",
    progress_callback: ProgressCallback | None = None,
    cancel_check: CancelCheck | None = None,
) -> Path:
    glossary_entries = glossary_entries or []
    LOGGER.info("Loading PPTX input=%s", input_path)
    if not input_path.exists():
        raise PptxProcessingError(f"Input file does not exist: {input_path}")
    if input_path.suffix.lower() != ".pptx":
        raise PptxProcessingError("Input file must be a .pptx file.")

    presentation = Presentation(str(input_path))
    LOGGER.info(
        "Slide count=%s dictionary_entries=%s glossary_entries=%s",
        len(presentation.slides),
        len(dictionary_entries),
        len(glossary_entries),
    )

    prepared_slides = _prepare_slides(presentation, dictionary_entries)
    slide_count = len(prepared_slides)
    total_tasks = slide_count * len(TARGET_LANGUAGES)
    completed_tasks = 0
    progress_stats = _ProgressStats(started_at=time.perf_counter())

    is_localhost_endpoint = translator.is_localhost_endpoint()
    if is_localhost_endpoint:
        selected_workers = 1
        LOGGER.info(
            "Localhost API endpoint detected. Forcing single-worker translation (parallel disabled)."
        )
    elif isinstance(parallel_workers, str):
        if parallel_workers != "auto":
            raise PptxProcessingError(
                f"Invalid parallel_workers value: {parallel_workers}. Use 'auto' or a positive integer."
            )
        selected_workers = translator.auto_tune_parallel_workers(mode=mode)
    else:
        selected_workers = max(1, int(parallel_workers))

    LOGGER.info(
        "Translation execution plan slide_count=%s target_count=%s total_tasks=%s workers=%s",
        slide_count,
        len(TARGET_LANGUAGES),
        total_tasks,
        selected_workers,
    )
    _emit_progress(
        progress_callback,
        slide_index=0,
        slide_count=slide_count,
        target_tag="",
        completed_tasks=completed_tasks,
        total_tasks=total_tasks,
        phase="start",
        last_tokens_per_sec=progress_stats.last_tokens_per_sec,
        average_tokens_per_sec=progress_stats.average_tokens_per_sec,
        eta_sec=progress_stats.eta_sec,
        has_exact_tokens=progress_stats.has_exact_tokens,
    )

    for prepared_slide in prepared_slides:
        _raise_if_cancelled(
            cancel_check,
            slide_index=prepared_slide.slide_index,
            target_tag="",
        )
        slide_index = prepared_slide.slide_index
        LOGGER.info("Processing slide=%s", slide_index)
        blocks = prepared_slide.blocks
        order = prepared_slide.order
        LOGGER.debug("Slide=%s parsed tags=%s", slide_index, order)

        LOGGER.info(
            "Slide=%s source_tag=%s source_len=%s has_en_ref=%s glossary_entries=%s",
            slide_index,
            prepared_slide.source_tag,
            len(prepared_slide.source_jp_text),
            bool(prepared_slide.en_reference),
            len(glossary_entries),
        )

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

        translated_by_tag, completed_tasks = _translate_targets_with_fallback(
            prepared_slide=prepared_slide,
            translator=translator,
            mode=mode,
            glossary_entries=glossary_entries,
            base_workers=selected_workers,
            progress_callback=progress_callback,
            completed_tasks=completed_tasks,
            total_tasks=total_tasks,
            slide_count=slide_count,
            progress_stats=progress_stats,
            cancel_check=cancel_check,
        )

        for target in TARGET_LANGUAGES:
            translated = translated_by_tag[target.tag]
            blocks[target.tag] = translated
            LOGGER.debug(
                "Slide=%s target=%s translated_len=%s",
                slide_index,
                target.tag,
                len(translated),
            )
            if target.tag not in order:
                order.append(target.tag)

        blocks["JP"] = prepared_slide.source_jp_text
        order = [tag for tag in order if tag != "JA"]
        blocks.pop("JA", None)
        if "JP" not in order:
            order.insert(0, "JP")

        prepared_slide.text_frame.text = serialize_language_blocks(blocks, order)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(str(output_path))
    LOGGER.info("Saved output=%s", output_path)
    return output_path
