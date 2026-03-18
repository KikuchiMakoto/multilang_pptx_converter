from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

from openai import OpenAI
from openai import OpenAIError

from .config import (
    DEFAULT_HIGH_EXTRA_BODY,
    DEFAULT_NORMAL_EXTRA_BODY,
    GenerationMode,
    TargetLanguage,
)
from .errors import TranslationApiError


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


class OpenAICompatibleTranslator:
    def __init__(self, settings: TranslatorSettings) -> None:
        self._settings = settings
        self._client = OpenAI(base_url=settings.base_url, api_key=settings.api_key)

    def translate_jp_to_target(
        self,
        original_jp: str,
        jp_for_prompt: str,
        en_reference: str,
        jp_reference: str,
        target: TargetLanguage,
        mode: GenerationMode,
    ) -> str:
        extra_body = self._settings.normal_extra_body
        if mode == GenerationMode.HIGH:
            extra_body = self._settings.high_extra_body

        LOGGER.debug(
            "API request target=%s mode=%s en_ref=%s jp_ref=%s",
            target.tag,
            mode.value,
            bool(en_reference),
            bool(jp_reference),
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

        try:
            response = self._client.chat.completions.create(
                model=self._settings.model,
                messages=[
                    {
                        "role": "system",
                        "content": TRANSLATION_SYSTEM_PROMPT,
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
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

        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise TranslationApiError(
                f"Empty translation response received for target {target.locale}."
            )

        LOGGER.debug(
            "API response target=%s output_len=%s",
            target.tag,
            len(content.strip()),
        )
        return content.strip()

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
            target=target,
            mode=mode,
        )


def build_translator_settings(
    model: str,
    base_url: str,
    api_key: str,
    normal_extra_body: dict[str, Any] | None,
    high_extra_body: dict[str, Any] | None,
) -> TranslatorSettings:
    return TranslatorSettings(
        model=model,
        base_url=base_url,
        api_key=api_key,
        normal_extra_body=normal_extra_body or DEFAULT_NORMAL_EXTRA_BODY,
        high_extra_body=high_extra_body or DEFAULT_HIGH_EXTRA_BODY,
    )
