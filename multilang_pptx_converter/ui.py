from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path
from typing import Any

import gradio as gr

from .config import (
    DEFAULT_BASE_URL,
    DEFAULT_HIGH_EXTRA_BODY,
    DEFAULT_NORMAL_EXTRA_BODY,
    DEFAULT_SUFFIX,
    GenerationMode,
)
from .dictionary import parse_dictionary_text
from .errors import PptxProcessingError
from .processor import process_pptx
from .translator import OpenAICompatibleTranslator, build_translator_settings


LOGGER = logging.getLogger(__name__)


def _parse_json_object(raw: str, label: str) -> dict[str, Any]:
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PptxProcessingError(f"Invalid JSON for {label}: {exc}") from exc
    if not isinstance(loaded, dict):
        raise PptxProcessingError(f"{label} must be a JSON object.")
    return loaded


def _run_processing(
    input_file: str | None,
    model: str,
    base_url: str,
    api_key: str,
    mode: str,
    suffix: str,
    dictionary_text: str,
    normal_extra_json: str,
    high_extra_json: str,
) -> str:
    if not input_file:
        raise PptxProcessingError("Select an input .pptx file.")
    if not model.strip():
        raise PptxProcessingError("Model is required.")
    if not suffix:
        raise PptxProcessingError("Suffix cannot be empty.")

    dictionary_entries = parse_dictionary_text(dictionary_text)
    normal_extra = _parse_json_object(normal_extra_json, "normal extra body JSON")
    high_extra = _parse_json_object(high_extra_json, "high extra body JSON")

    settings = build_translator_settings(
        model=model.strip(),
        base_url=base_url.strip() or DEFAULT_BASE_URL,
        api_key=api_key.strip() or "lm-studio",
        normal_extra_body=normal_extra,
        high_extra_body=high_extra,
    )
    translator = OpenAICompatibleTranslator(settings)
    LOGGER.info(
        "UI process start input=%s mode=%s model=%s base_url=%s dictionary_entries=%s",
        input_file,
        mode,
        model.strip(),
        base_url.strip() or DEFAULT_BASE_URL,
        len(dictionary_entries),
    )

    input_path = Path(input_file)
    temp_dir = Path(tempfile.mkdtemp(prefix="multilang_pptx_"))
    output_path = temp_dir / f"{input_path.stem}{suffix}{input_path.suffix}"

    selected_mode = GenerationMode(mode)
    result = process_pptx(
        input_path=input_path,
        output_path=output_path,
        translator=translator,
        mode=selected_mode,
        dictionary_entries=dictionary_entries,
    )
    LOGGER.info("UI process success output=%s", result)
    return str(result)


def create_app() -> gr.Blocks:
    default_normal = json.dumps(DEFAULT_NORMAL_EXTRA_BODY, ensure_ascii=True)
    default_high = json.dumps(DEFAULT_HIGH_EXTRA_BODY, ensure_ascii=True)

    with gr.Blocks(title="Multilingual PPTX Note Augmenter") as app:
        gr.Markdown("# Multilingual PPTX Note Augmenter")
        gr.Markdown(
            "Upload a PPTX with [JP][JP] source blocks in speaker notes, then generate target language blocks."
        )

        input_file = gr.File(label="Input PPTX", file_types=[".pptx"], type="filepath")
        model = gr.Textbox(label="Model", placeholder="e.g. qwen2.5-7b-instruct")
        base_url = gr.Textbox(label="Base URL", value=DEFAULT_BASE_URL)
        api_key = gr.Textbox(label="API Key", value="lm-studio", type="password")
        mode = gr.Radio(
            choices=[GenerationMode.NORMAL.value, GenerationMode.HIGH.value],
            value=GenerationMode.NORMAL.value,
            label="Precision Mode",
        )
        suffix = gr.Textbox(label="Output Suffix", value=DEFAULT_SUFFIX)
        dictionary_text = gr.Textbox(
            label="JP Reading Dictionary (term=reading per line)",
            lines=8,
            placeholder="proper_noun=proh-per nah-oon\ntech_term=tehk turm",
        )
        normal_extra = gr.Textbox(
            label="Normal Mode Extra Body JSON",
            lines=3,
            value=default_normal,
        )
        high_extra = gr.Textbox(
            label="High Mode Extra Body JSON",
            lines=3,
            value=default_high,
        )

        run_button = gr.Button("Generate")
        output_file = gr.File(label="Output PPTX")
        status = gr.Textbox(label="Status", interactive=False)

        def _run_and_handle(*args: Any) -> tuple[str | None, str]:
            try:
                output = _run_processing(*args)
                return output, f"Success: wrote {output}"
            except PptxProcessingError as exc:
                LOGGER.error("UI process failed: %s", exc)
                return None, f"Error: {exc}"
            except Exception as exc:  # pragma: no cover - defensive fallback
                LOGGER.exception("UI process failed with unexpected error")
                return None, f"Unexpected error: {exc}"

        run_button.click(
            _run_and_handle,
            inputs=[
                input_file,
                model,
                base_url,
                api_key,
                mode,
                suffix,
                dictionary_text,
                normal_extra,
                high_extra,
            ],
            outputs=[output_file, status],
        )

    return app


def launch_app(host: str, port: int, share: bool) -> None:
    app = create_app()
    app.launch(server_name=host, server_port=port, share=share)
