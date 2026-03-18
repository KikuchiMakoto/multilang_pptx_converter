from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class GenerationMode(str, Enum):
    NORMAL = "normal"
    HIGH = "high"


@dataclass(frozen=True)
class TargetLanguage:
    tag: str
    locale: str
    label: str


TARGET_LANGUAGES: tuple[TargetLanguage, ...] = (
    TargetLanguage(tag="EN", locale="EN-GB", label="English (UK)"),
    TargetLanguage(tag="ZH", locale="ZH-Hans", label="Chinese (Simplified)"),
    TargetLanguage(tag="ES", locale="ES", label="Spanish"),
    TargetLanguage(tag="IT", locale="IT", label="Italian"),
    TargetLanguage(tag="FR", locale="FR", label="French"),
    TargetLanguage(tag="KO", locale="KO", label="Korean"),
    TargetLanguage(tag="DE", locale="DE", label="German"),
    TargetLanguage(tag="RU", locale="RU", label="Russian"),
    TargetLanguage(tag="PT", locale="PT", label="Portuguese"),
)

DEFAULT_BASE_URL = "http://localhost:1234/v1"
DEFAULT_SUFFIX = "_multilang"

DEFAULT_NORMAL_EXTRA_BODY: dict[str, object] = {
    "chat_template_kwargs": {"thinking_enable": False}
}
DEFAULT_HIGH_EXTRA_BODY: dict[str, object] = {
    "chat_template_kwargs": {"thinking_enable": True}
}
