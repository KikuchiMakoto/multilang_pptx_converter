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
            "Translate the following Japanese speaker script into "
            f"{target.label} ({target.locale}). Keep speaker-note style and preserve line breaks where natural.",
            "Return translation text only in the target language.",
            "Original JP script:\n"
            f"{original_jp}",
            "JP script with reading hints (term(reading)):\n"
            f"{jp_for_prompt}",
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

        prompt = "\n\n".join(prompt_parts)

        try:
            response = self._client.chat.completions.create(
                model=self._settings.model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a professional translation assistant for PPT speaker notes. "
                            "Output only final translation text with no explanations."
                        ),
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
