from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final


class GenerationMode(str, Enum):
    NORMAL = "normal"
    HIGH = "high"


@dataclass(frozen=True)
class TargetLanguage:
    tag: str
    locale: str
    label: str


@dataclass(frozen=True)
class GenerationParameters:
    temperature: float
    top_p: float
    top_k: int
    min_p: float
    presence_penalty: float
    repetition_penalty: float

    def to_extra_body(self) -> dict[str, object]:
        return {
            "top_k": self.top_k,
            "min_p": self.min_p,
            "repetition_penalty": self.repetition_penalty,
        }


@dataclass(frozen=True)
class ModelPreset:
    key: str
    hf_model: str
    mode: GenerationMode


@dataclass(frozen=True)
class ResolvedModelPreset:
    key: str
    hf_model: str
    mode: GenerationMode
    normal_extra_body: dict[str, object]
    high_extra_body: dict[str, object]
    normal_generation_params: GenerationParameters
    high_generation_params: GenerationParameters
    precise_coding_generation_params: GenerationParameters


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
    "chat_template_kwargs": {"enable_thinking": False}
}
DEFAULT_HIGH_EXTRA_BODY: dict[str, object] = {
    "chat_template_kwargs": {"enable_thinking": True}
}

# Qwen3.5 text tasks defaults
INSTRUCT_TEXT_TASKS_GENERATION_PARAMS: Final[GenerationParameters] = GenerationParameters(
    temperature=0.7,
    top_p=0.8,
    top_k=20,
    min_p=0.0,
    presence_penalty=1.5,
    repetition_penalty=1.0,
)
SMALL_MODEL_INSTRUCT_TEXT_TASKS_GENERATION_PARAMS: Final[GenerationParameters] = (
    GenerationParameters(
        temperature=1.0,
        top_p=1.0,
        top_k=20,
        min_p=0.0,
        presence_penalty=2.0,
        repetition_penalty=1.0,
    )
)
THINKING_TEXT_TASKS_GENERATION_PARAMS: Final[GenerationParameters] = GenerationParameters(
    temperature=1.0,
    top_p=0.95,
    top_k=20,
    min_p=0.0,
    presence_penalty=1.5,
    repetition_penalty=1.0,
)

# Reserved for future use (not active by default)
THINKING_PRECISE_CODING_TASKS_GENERATION_PARAMS: Final[GenerationParameters] = (
    GenerationParameters(
        temperature=0.6,
        top_p=0.95,
        top_k=20,
        min_p=0.0,
        presence_penalty=0.0,
        repetition_penalty=1.0,
    )
)

MODEL_PRESETS: tuple[ModelPreset, ...] = (
    ModelPreset(
        key="qwen3.5-35b-a3b-instruct",
        hf_model="unsloth/Qwen3.5-35B-A3B-GGUF",
        mode=GenerationMode.NORMAL,
    ),
    ModelPreset(
        key="qwen3.5-35b-a3b-thinking",
        hf_model="unsloth/Qwen3.5-35B-A3B-GGUF",
        mode=GenerationMode.HIGH,
    ),
    ModelPreset(
        key="qwen3.5-27b-instruct",
        hf_model="unsloth/Qwen3.5-27B-GGUF",
        mode=GenerationMode.NORMAL,
    ),
    ModelPreset(
        key="qwen3.5-27b-thinking",
        hf_model="unsloth/Qwen3.5-27B-GGUF",
        mode=GenerationMode.HIGH,
    ),
    ModelPreset(
        key="qwen3.5-9b-instruct",
        hf_model="unsloth/Qwen3.5-9B-GGUF",
        mode=GenerationMode.NORMAL,
    ),
    ModelPreset(
        key="qwen3.5-9b-thinking",
        hf_model="unsloth/Qwen3.5-9B-GGUF",
        mode=GenerationMode.HIGH,
    ),
    ModelPreset(
        key="qwen3.5-4b-instruct",
        hf_model="unsloth/Qwen3.5-4B-GGUF",
        mode=GenerationMode.NORMAL,
    ),
    ModelPreset(
        key="qwen3.5-4b-thinking",
        hf_model="unsloth/Qwen3.5-4B-GGUF",
        mode=GenerationMode.HIGH,
    ),
    ModelPreset(
        key="qwen3.5-2b-instruct",
        hf_model="unsloth/Qwen3.5-2B-GGUF",
        mode=GenerationMode.NORMAL,
    ),
    ModelPreset(
        key="qwen3.5-2b-thinking",
        hf_model="unsloth/Qwen3.5-2B-GGUF",
        mode=GenerationMode.HIGH,
    ),
    ModelPreset(
        key="qwen3.5-0.8b-instruct",
        hf_model="unsloth/Qwen3.5-0.8B-GGUF",
        mode=GenerationMode.NORMAL,
    ),
    ModelPreset(
        key="qwen3.5-0.8b-thinking",
        hf_model="unsloth/Qwen3.5-0.8B-GGUF",
        mode=GenerationMode.HIGH,
    ),
)

MODEL_PRESET_KEYS: tuple[str, ...] = tuple(preset.key for preset in MODEL_PRESETS)
DEFAULT_MODEL_PRESET_KEY = "qwen3.5-4b-instruct"
_MODEL_PRESET_BY_KEY = {preset.key: preset for preset in MODEL_PRESETS}


def _is_small_model_variant(model_key: str) -> bool:
    return model_key.startswith("qwen3.5-2b-") or model_key.startswith("qwen3.5-0.8b-")


def resolve_model_preset(model_key: str) -> ResolvedModelPreset:
    preset = _MODEL_PRESET_BY_KEY.get(model_key)
    if preset is None:
        allowed = ", ".join(MODEL_PRESET_KEYS)
        raise ValueError(f"Unsupported model preset: {model_key}. Choose one of: {allowed}")

    normal_generation_params = INSTRUCT_TEXT_TASKS_GENERATION_PARAMS
    if _is_small_model_variant(model_key):
        normal_generation_params = SMALL_MODEL_INSTRUCT_TEXT_TASKS_GENERATION_PARAMS

    return ResolvedModelPreset(
        key=preset.key,
        hf_model=preset.hf_model,
        mode=preset.mode,
        normal_extra_body=DEFAULT_NORMAL_EXTRA_BODY,
        high_extra_body=DEFAULT_HIGH_EXTRA_BODY,
        normal_generation_params=normal_generation_params,
        high_generation_params=THINKING_TEXT_TASKS_GENERATION_PARAMS,
        precise_coding_generation_params=THINKING_PRECISE_CODING_TASKS_GENERATION_PARAMS,
    )
