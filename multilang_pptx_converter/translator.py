from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import logging
import threading
import time
from typing import Any
from urllib.parse import urlparse

from openai import OpenAI
from openai import OpenAIError

from .config import (
    DEFAULT_HIGH_EXTRA_BODY,
    DEFAULT_NORMAL_EXTRA_BODY,
    GenerationParameters,
    GenerationMode,
    TargetLanguage,
)
from .errors import TranslationApiError
from .glossary import GlossaryEntry, parse_glossary_text_loose


LOGGER = logging.getLogger(__name__)

TRANSLATION_SYSTEM_PROMPT = """# Identity
You are an expert translator for narrated PPT speaker notes.

# Priority
Accuracy and fidelity are more important than creativity.

# Core rules
1) Translate from Japanese into the requested target locale only.
2) Preserve meaning completely: no omission, no addition, no speculation.
3) Keep speaker-note style: natural spoken phrasing suitable for narration.
4) Preserve line breaks and paragraph boundaries whenever possible.
5) Preserve numbers, units, dates, currencies, symbols, URLs, emails, file paths,
   model names, product names, and code-like tokens exactly unless locale requires
   a standard written form.
6) Use EN/JP reference text only as terminology/style hints. Never copy long spans
   verbatim from references unless exact term preservation is required.
7) If source text is ambiguous, choose the most literal safe interpretation and avoid
   stylistic invention.
8) Return only final translated text. No headings, no notes, no markdown, no quotes,
   no explanations.

# Quality gate (silent)
Before finalizing, internally verify:
- every source sentence is reflected
- terminology is consistent across lines
- punctuation and brackets are balanced
- output is fully in target language (except preserved terms/tokens)
"""


@dataclass(frozen=True)
class TranslatorSettings:
    model: str
    base_url: str
    api_key: str
    normal_extra_body: dict[str, Any]
    high_extra_body: dict[str, Any]
    normal_generation_params: GenerationParameters
    high_generation_params: GenerationParameters
    precise_coding_generation_params: GenerationParameters


@dataclass(frozen=True)
class TranslationResult:
    text: str
    completion_tokens: int | None
    elapsed_sec: float


class OpenAICompatibleTranslator:
    def __init__(self, settings: TranslatorSettings) -> None:
        self._settings = settings
        self._thread_local = threading.local()

    def _get_client(self) -> OpenAI:
        client = getattr(self._thread_local, "client", None)
        if client is None:
            client = OpenAI(
                base_url=self._settings.base_url,
                api_key=self._settings.api_key,
            )
            self._thread_local.client = client
        return client

    def is_localhost_endpoint(self) -> bool:
        parsed = urlparse(self._settings.base_url)
        hostname = (parsed.hostname or "").lower()
        return hostname in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}

    def translate_jp_to_target(
        self,
        original_jp: str,
        jp_for_prompt: str,
        en_reference: str,
        jp_reference: str,
        glossary_entries: list[GlossaryEntry] | None,
        target: TargetLanguage,
        mode: GenerationMode,
    ) -> str:
        result = self.translate_jp_to_target_with_stats(
            original_jp=original_jp,
            jp_for_prompt=jp_for_prompt,
            en_reference=en_reference,
            jp_reference=jp_reference,
            glossary_entries=glossary_entries,
            target=target,
            mode=mode,
        )
        return result.text

    def _extract_completion_tokens(self, response: Any) -> int | None:
        usage = getattr(response, "usage", None)
        if usage is None:
            return None
        completion_tokens = getattr(usage, "completion_tokens", None)
        if completion_tokens is None:
            return None
        try:
            normalized = int(completion_tokens)
        except (TypeError, ValueError):
            return None
        return max(0, normalized)

    def translate_jp_to_target_with_stats(
        self,
        original_jp: str,
        jp_for_prompt: str,
        en_reference: str,
        jp_reference: str,
        glossary_entries: list[GlossaryEntry] | None,
        target: TargetLanguage,
        mode: GenerationMode,
    ) -> TranslationResult:
        glossary_entries = glossary_entries or []
        extra_body, generation_params = self._resolve_request_controls(mode)

        LOGGER.debug(
            "API request target=%s mode=%s en_ref=%s jp_ref=%s glossary_entries=%s",
            target.tag,
            mode.value,
            bool(en_reference),
            bool(jp_reference),
            len(glossary_entries),
        )

        prompt_parts = [
            "<task>",
            "Translate Japanese PPT speaker notes to the target locale.",
            "</task>",
            "<target>",
            f"language={target.label}",
            f"locale={target.locale}",
            "</target>",
            "<source_jp>",
            original_jp,
            "</source_jp>",
            "<source_with_reading_hints>",
            jp_for_prompt,
            "</source_with_reading_hints>",
        ]

        if glossary_entries:
            glossary_lines = [
                f"- {entry.jp_term} => {entry.en_term}" for entry in glossary_entries
            ]
            if target.tag == "EN":
                glossary_header = (
                    "Terminology preferences (highest priority): use the exact EN term "
                    "for matching JP terms whenever context matches."
                )
            else:
                glossary_header = (
                    "Terminology concept anchors: use EN term as the concept anchor, then "
                    "render with the standard equivalent for the target locale."
                )
            prompt_parts.append(
                "\n".join([glossary_header, "Glossary JP=>EN:", *glossary_lines])
            )

        if en_reference or jp_reference:
            reference_lines = [
                "Reference context (for terminology/style hints only; do not copy verbatim):"
            ]
            if en_reference:
                reference_lines.append(f"EN reference:\n{en_reference}")
            if jp_reference:
                reference_lines.append(f"JP reference:\n{jp_reference}")
            prompt_parts.append("\n\n".join(reference_lines))

        prompt_parts.append("Output translation text only.")

        prompt = "\n\n".join(prompt_parts)

        client = self._get_client()
        start_time = time.perf_counter()

        try:
            response = client.chat.completions.create(
                model=self._settings.model,
                messages=[
                    {
                        "role": "system",
                        "content": TRANSLATION_SYSTEM_PROMPT,
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=generation_params.temperature,
                top_p=generation_params.top_p,
                presence_penalty=generation_params.presence_penalty,
                extra_body=extra_body,
            )
        except OpenAIError as exc:
            LOGGER.exception(
                "API request failed target=%s mode=%s", target.tag, mode.value
            )
            raise TranslationApiError(
                "Translation API request failed. "
                f"Target={target.locale}. "
                "If you set custom extra body JSON, verify provider compatibility. "
                f"Original error: {exc}"
            ) from exc
        elapsed_sec = max(0.0, time.perf_counter() - start_time)

        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise TranslationApiError(
                f"Empty translation response received for target {target.locale}."
            )

        completion_tokens = self._extract_completion_tokens(response)

        LOGGER.debug(
            "API response target=%s output_len=%s completion_tokens=%s elapsed_sec=%.3f",
            target.tag,
            len(content.strip()),
            completion_tokens,
            elapsed_sec,
        )
        return TranslationResult(
            text=content.strip(),
            completion_tokens=completion_tokens,
            elapsed_sec=elapsed_sec,
        )

    def _run_parallel_probe_once(self, mode: GenerationMode) -> float:
        extra_body, generation_params = self._resolve_request_controls(mode)

        prompt = "Translate to English: 安全確認を開始します。"
        start_time = time.perf_counter()
        client = self._get_client()
        response = client.chat.completions.create(
            model=self._settings.model,
            messages=[
                {
                    "role": "system",
                    "content": "You are a precise translator. Return translation only.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=min(1.0, generation_params.temperature),
            top_p=generation_params.top_p,
            presence_penalty=generation_params.presence_penalty,
            max_tokens=40,
            extra_body=extra_body,
        )
        content = response.choices[0].message.content if response.choices else None
        if not content or not content.strip():
            raise TranslationApiError("Empty response during parallel worker probe.")
        return time.perf_counter() - start_time

    def auto_tune_parallel_workers(
        self,
        mode: GenerationMode,
        candidates: tuple[int, ...] = (4, 6, 8),
        rounds: int = 2,
    ) -> int:
        normalized_candidates = tuple(sorted({max(1, worker) for worker in candidates}))
        if not normalized_candidates:
            return 4

        per_candidate_rounds = max(1, rounds)
        best_worker = normalized_candidates[0]
        best_score: tuple[float, float, int] | None = None

        for worker in normalized_candidates:
            durations: list[float] = []
            failures = 0
            total = worker * per_candidate_rounds
            LOGGER.info(
                "Parallel probe start workers=%s rounds=%s total_requests=%s",
                worker,
                per_candidate_rounds,
                total,
            )
            with ThreadPoolExecutor(max_workers=worker) as executor:
                futures = [
                    executor.submit(self._run_parallel_probe_once, mode)
                    for _ in range(total)
                ]
                for future in as_completed(futures):
                    try:
                        durations.append(future.result())
                    except (OpenAIError, TranslationApiError) as exc:
                        failures += 1
                        LOGGER.warning(
                            "Parallel probe request failed workers=%s: %s",
                            worker,
                            exc,
                        )

            failure_rate = failures / total
            average_duration = (
                sum(durations) / len(durations) if durations else float("inf")
            )
            score = (failure_rate, average_duration, worker)
            LOGGER.info(
                "Parallel probe result workers=%s failure_rate=%.2f avg_sec=%.3f successful=%s failed=%s",
                worker,
                failure_rate,
                average_duration,
                len(durations),
                failures,
            )

            if best_score is None or score < best_score:
                best_score = score
                best_worker = worker

        LOGGER.info("Parallel auto-tune selected workers=%s", best_worker)
        return best_worker

    def propose_glossary_from_jp_texts(
        self,
        jp_texts: list[str],
        mode: GenerationMode,
        max_terms: int = 40,
    ) -> list[GlossaryEntry]:
        if not jp_texts:
            return []

        extra_body, generation_params = self._resolve_request_controls(mode)

        clipped_terms = max(1, min(max_terms, 200))
        joined_source = "\n\n---\n\n".join(jp_texts)
        prompt = "\n\n".join(
            [
                "Extract likely proper nouns and domain-specific terms from Japanese PPT speaker notes.",
                f"Return at most {clipped_terms} entries.",
                "Output format constraints:",
                "- One line per entry",
                "- Use JP_TERM=EN_TERM",
                "- No numbering, no bullets, no explanations, no markdown",
                "- Only output lines that follow JP_TERM=EN_TERM",
                "<jp_source_texts>",
                joined_source,
                "</jp_source_texts>",
            ]
        )

        client = self._get_client()

        try:
            response = client.chat.completions.create(
                model=self._settings.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You extract bilingual glossary candidates from Japanese text.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=generation_params.temperature,
                top_p=generation_params.top_p,
                presence_penalty=generation_params.presence_penalty,
                extra_body=extra_body,
            )
        except OpenAIError as exc:
            LOGGER.exception("Glossary planning request failed mode=%s", mode.value)
            raise TranslationApiError(
                "Glossary planning request failed. "
                "If you set custom extra body JSON, verify provider compatibility. "
                f"Original error: {exc}"
            ) from exc

        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise TranslationApiError("Empty glossary planning response received.")

        raw_non_empty_lines = sum(1 for line in content.splitlines() if line.strip())
        parsed_entries = parse_glossary_text_loose(content)
        deduped: list[GlossaryEntry] = []
        seen: set[tuple[str, str]] = set()
        for entry in parsed_entries:
            key = (entry.jp_term, entry.en_term)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(entry)
            if len(deduped) >= clipped_terms:
                break

        LOGGER.info(
            "Glossary planning raw_lines=%s parsed_entries=%s dropped_or_invalid=%s deduped_entries=%s max_terms=%s",
            raw_non_empty_lines,
            len(parsed_entries),
            raw_non_empty_lines - len(parsed_entries),
            len(deduped),
            clipped_terms,
        )
        return deduped

    def translate_ja_to_target(
        self,
        original_ja: str,
        ja_for_prompt: str,
        en_reference: str,
        jp_reference: str,
        target: TargetLanguage,
        mode: GenerationMode,
    ) -> str:
        return self.translate_jp_to_target(
            original_jp=original_ja,
            jp_for_prompt=ja_for_prompt,
            en_reference=en_reference,
            jp_reference=jp_reference,
            glossary_entries=None,
            target=target,
            mode=mode,
        )

    def _resolve_request_controls(
        self,
        mode: GenerationMode,
    ) -> tuple[dict[str, Any], GenerationParameters]:
        if mode == GenerationMode.HIGH:
            base_extra_body = self._settings.high_extra_body
            generation_params = self._settings.high_generation_params
        else:
            base_extra_body = self._settings.normal_extra_body
            generation_params = self._settings.normal_generation_params

        merged_extra_body = dict(base_extra_body)
        merged_extra_body.update(generation_params.to_extra_body())
        return merged_extra_body, generation_params


def build_translator_settings(
    model: str,
    base_url: str,
    api_key: str,
    normal_extra_body: dict[str, Any] | None,
    high_extra_body: dict[str, Any] | None,
    normal_generation_params: GenerationParameters,
    high_generation_params: GenerationParameters,
    precise_coding_generation_params: GenerationParameters,
) -> TranslatorSettings:
    return TranslatorSettings(
        model=model,
        base_url=base_url,
        api_key=api_key,
        normal_extra_body=normal_extra_body or DEFAULT_NORMAL_EXTRA_BODY,
        high_extra_body=high_extra_body or DEFAULT_HIGH_EXTRA_BODY,
        normal_generation_params=normal_generation_params,
        high_generation_params=high_generation_params,
        precise_coding_generation_params=precise_coding_generation_params,
    )
