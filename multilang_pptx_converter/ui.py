from __future__ import annotations

import logging
import tempfile
import threading
from pathlib import Path

import gradio as gr

from .config import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL_PRESET_KEY,
    GenerationMode,
    MODEL_PRESET_KEYS,
    DEFAULT_SUFFIX,
    resolve_model_preset,
)
from .dictionary import (
    format_dictionary_text,
    parse_dictionary_text,
    parse_dictionary_tsv_text,
)
from .errors import PptxProcessingError, ProcessingCancelledError
from .glossary import format_glossary_text, parse_glossary_text
from .processor import extract_jp_source_texts_from_pptx, process_pptx
from .sleep_guard import prevent_system_sleep
from .translator import OpenAICompatibleTranslator, build_translator_settings


LOGGER = logging.getLogger(__name__)
_UI_CANCEL_EVENT = threading.Event()


def _build_translator_and_mode(
    model_preset_key: str,
    base_url: str,
    api_key: str,
) -> tuple[OpenAICompatibleTranslator, str, GenerationMode]:
    resolved_preset = resolve_model_preset(model_preset_key)
    settings = build_translator_settings(
        model=resolved_preset.hf_model,
        base_url=base_url.strip() or DEFAULT_BASE_URL,
        api_key=api_key.strip() or "lm-studio",
        normal_extra_body=resolved_preset.normal_extra_body,
        high_extra_body=resolved_preset.high_extra_body,
        normal_generation_params=resolved_preset.normal_generation_params,
        high_generation_params=resolved_preset.high_generation_params,
        precise_coding_generation_params=resolved_preset.precise_coding_generation_params,
    )
    return OpenAICompatibleTranslator(settings), resolved_preset.mode.value, resolved_preset.mode


def _run_processing(
    input_file: str | None,
    model_preset_key: str,
    base_url: str,
    api_key: str,
    suffix: str,
    dictionary_text: str,
    glossary_text: str,
    progress: gr.Progress,
) -> str:
    _UI_CANCEL_EVENT.clear()
    if not input_file:
        raise PptxProcessingError("Select an input .pptx file.")
    if not model_preset_key.strip():
        raise PptxProcessingError("Model is required.")
    if not suffix:
        raise PptxProcessingError("Suffix cannot be empty.")

    dictionary_entries = parse_dictionary_text(dictionary_text)
    glossary_entries = parse_glossary_text(glossary_text)
    translator, selected_mode_value, selected_mode = _build_translator_and_mode(
        model_preset_key=model_preset_key.strip(),
        base_url=base_url,
        api_key=api_key,
    )
    LOGGER.info(
        "UI process start input=%s mode=%s model=%s base_url=%s dictionary_entries=%s glossary_entries=%s",
        input_file,
        selected_mode_value,
        model_preset_key.strip(),
        base_url.strip() or DEFAULT_BASE_URL,
        len(dictionary_entries),
        len(glossary_entries),
    )

    input_path = Path(input_file)
    temp_dir = Path(tempfile.mkdtemp(prefix="multilang_pptx_"))
    output_path = temp_dir / f"{input_path.stem}{suffix}{input_path.suffix}"

    selected_parallel_workers: int | str = "auto"

    def _as_int(value: object, default: int = 0) -> int:
        try:
            return int(str(value))
        except (TypeError, ValueError):
            return default

    def _as_float(value: object, default: float = 0.0) -> float:
        try:
            return float(str(value))
        except (TypeError, ValueError):
            return default

    def _progress_callback(event: dict[str, object]) -> None:
        completed_tasks = _as_int(event.get("completed_tasks", 0))
        total_tasks = _as_int(event.get("total_tasks", 0))
        slide_index = _as_int(event.get("slide_index", 0))
        slide_count = _as_int(event.get("slide_count", 0))
        target_tag = str(event.get("target_tag", ""))
        percent = _as_float(event.get("percent", 0.0))
        phase = str(event.get("phase", ""))
        last_tokens_per_sec = _as_float(event.get("last_tokens_per_sec", 0.0))
        average_tokens_per_sec = _as_float(event.get("average_tokens_per_sec", 0.0))
        eta_sec_raw = _as_float(event.get("eta_sec", -1.0))
        has_exact_tokens = bool(event.get("has_exact_tokens", False))
        fraction = completed_tasks / total_tasks if total_tasks > 0 else 0.0

        def _format_duration(total_seconds: float) -> str:
            seconds = max(0, int(round(total_seconds)))
            hours, rem = divmod(seconds, 3600)
            minutes, sec = divmod(rem, 60)
            if hours > 0:
                return f"{hours:02d}:{minutes:02d}:{sec:02d}"
            return f"{minutes:02d}:{sec:02d}"

        eta_desc = "ETA --:--"
        if eta_sec_raw >= 0:
            eta_desc = f"ETA {_format_duration(eta_sec_raw)}"

        speed_label = "last tok/s"
        if not has_exact_tokens:
            speed_label = "last tok/s~"
        speed_desc = f"{speed_label} {last_tokens_per_sec:.1f}, avg {average_tokens_per_sec:.1f}"

        if phase == "start":
            desc = (
                f"Starting translation... 0/{total_tasks} (0.0%)"
                if total_tasks > 0
                else "Starting translation..."
            )
        elif phase == "running":
            desc = (
                f"Slide {slide_index}/{slide_count}, Lang {target_tag}, "
                f"{completed_tasks}/{total_tasks} ({percent:.1f}%), {speed_desc}, {eta_desc}"
            )
        else:
            desc = (
                f"Completed slide {slide_index}/{slide_count}, Lang {target_tag}, "
                f"{completed_tasks}/{total_tasks} ({percent:.1f}%), {speed_desc}, {eta_desc}"
            )
        progress(fraction, desc=desc)

    with prevent_system_sleep("multilang-pptx UI translation is running"):
        result = process_pptx(
            input_path=input_path,
            output_path=output_path,
            translator=translator,
            mode=selected_mode,
            dictionary_entries=dictionary_entries,
            glossary_entries=glossary_entries,
            parallel_workers=selected_parallel_workers,
            progress_callback=_progress_callback,
            cancel_check=_UI_CANCEL_EVENT.is_set,
        )
    LOGGER.info("UI process success output=%s", result)
    return str(result)


def _plan_glossary(
    input_file: str | None,
    model_preset_key: str,
    base_url: str,
    api_key: str,
    max_terms: float,
) -> str:
    if not input_file:
        raise PptxProcessingError("Select an input .pptx file.")
    if not model_preset_key.strip():
        raise PptxProcessingError("Model is required.")

    translator, _, selected_mode = _build_translator_and_mode(
        model_preset_key=model_preset_key.strip(),
        base_url=base_url,
        api_key=api_key,
    )
    jp_texts = extract_jp_source_texts_from_pptx(Path(input_file))
    with prevent_system_sleep("multilang-pptx UI glossary planning is running"):
        entries = translator.propose_glossary_from_jp_texts(
            jp_texts=jp_texts,
            mode=selected_mode,
            max_terms=int(max_terms),
        )
    LOGGER.info(
        "UI glossary plan success input=%s source_blocks=%s glossary_entries=%s",
        input_file,
        len(jp_texts),
        len(entries),
    )
    return format_glossary_text(entries)


def create_app() -> gr.Blocks:
    with gr.Blocks(title="Multilingual PPTX Note Augmenter") as app:
        gr.Markdown("# Multilingual PPTX Note Augmenter")
        gr.Markdown(
            "Upload a PPTX with [JP]... [JP] source blocks in speaker notes, then generate target language blocks."
        )

        input_file = gr.File(label="Input PPTX", file_types=[".pptx"], type="filepath")
        model = gr.Dropdown(
            label="Model",
            choices=list(MODEL_PRESET_KEYS),
            value=DEFAULT_MODEL_PRESET_KEY,
            allow_custom_value=False,
        )
        base_url = gr.Textbox(label="Base URL", value=DEFAULT_BASE_URL)
        api_key = gr.Textbox(label="API Key", value="lm-studio", type="password")
        suffix = gr.Textbox(label="Output Suffix", value=DEFAULT_SUFFIX)
        dictionary_text = gr.Textbox(
            label="JP Reading Dictionary (term=reading per line)",
            lines=8,
            placeholder="proper_noun=proh-per nah-oon\ntech_term=tehk turm",
        )
        dictionary_tsv_file = gr.File(
            label="Import Dictionary TSV",
            file_types=[".tsv"],
            type="filepath",
        )
        dictionary_import_status = gr.Textbox(
            label="Dictionary Import Status",
            interactive=False,
        )
        with gr.Group():
            gr.Markdown("### Glossary Plan (Optional JP->EN terminology)")
            gr.Markdown(
                "Generate candidate JP->EN terms from the uploaded PPTX, then edit before processing."
            )
            glossary_max_terms = gr.Slider(
                minimum=10,
                maximum=100,
                step=1,
                value=40,
                label="Max glossary terms",
            )
            plan_glossary_button = gr.Button("Plan Glossary from PPTX")
            glossary_text = gr.Textbox(
                label="JP->EN Glossary (JP_TERM=EN_TERM per line)",
                lines=10,
                placeholder="製品A=Product A\n実験室安全基準=Laboratory Safety Standard",
            )
            glossary_status = gr.Textbox(label="Glossary Planning Status", interactive=False)

        run_button = gr.Button("Generate")
        stop_button = gr.Button("Stop", variant="stop")
        output_file = gr.File(label="Output PPTX")
        status = gr.Textbox(label="Status", interactive=False)

        def _run_and_handle(
            input_file_value: str | None,
            model_value: str,
            base_url_value: str,
            api_key_value: str,
            suffix_value: str,
            dictionary_text_value: str,
            glossary_text_value: str,
            progress: gr.Progress = gr.Progress(),
        ) -> tuple[str | None, str]:
            try:
                output = _run_processing(
                    input_file=input_file_value,
                    model_preset_key=model_value,
                    base_url=base_url_value,
                    api_key=api_key_value,
                    suffix=suffix_value,
                    dictionary_text=dictionary_text_value,
                    glossary_text=glossary_text_value,
                    progress=progress,
                )
                return output, f"Success: wrote {output}"
            except ProcessingCancelledError as exc:
                LOGGER.info("UI process cancelled: %s", exc)
                return None, f"Cancelled: {exc}"
            except PptxProcessingError as exc:
                LOGGER.error("UI process failed: %s", exc)
                return None, f"Error: {exc}"
            except Exception as exc:  # pragma: no cover - defensive fallback
                LOGGER.exception("UI process failed with unexpected error")
                return None, f"Unexpected error: {exc}"

        def _plan_and_handle(
            input_file_value: str | None,
            model_value: str,
            base_url_value: str,
            api_key_value: str,
            max_terms_value: float,
        ) -> tuple[str, str]:
            try:
                glossary = _plan_glossary(
                    input_file=input_file_value,
                    model_preset_key=model_value,
                    base_url=base_url_value,
                    api_key=api_key_value,
                    max_terms=max_terms_value,
                )
                return glossary, "Success: glossary candidates generated"
            except PptxProcessingError as exc:
                LOGGER.error("UI glossary plan failed: %s", exc)
                return "", f"Error: {exc}"
            except Exception as exc:  # pragma: no cover - defensive fallback
                LOGGER.exception("UI glossary plan failed with unexpected error")
                return "", f"Unexpected error: {exc}"

        def _import_dictionary_tsv_and_handle(
            dictionary_tsv_file_value: str | None,
        ) -> tuple[str, str]:
            if not dictionary_tsv_file_value:
                return "", "Error: select a .tsv file"
            try:
                tsv_path = Path(dictionary_tsv_file_value)
                raw_tsv = tsv_path.read_text(encoding="utf-8")
                entries = parse_dictionary_tsv_text(raw_tsv)
                dictionary_as_text = format_dictionary_text(entries)
                return (
                    dictionary_as_text,
                    f"Success: imported {len(entries)} dictionary entries",
                )
            except UnicodeDecodeError:
                return "", "Error: TSV must be UTF-8 encoded"
            except PptxProcessingError as exc:
                LOGGER.error("UI dictionary TSV import failed: %s", exc)
                return "", f"Error: {exc}"
            except Exception as exc:  # pragma: no cover - defensive fallback
                LOGGER.exception("UI dictionary TSV import failed with unexpected error")
                return "", f"Unexpected error: {exc}"

        def _request_cancel() -> str:
            _UI_CANCEL_EVENT.set()
            return "Cancellation requested. Waiting for in-flight requests to stop."

        run_event = run_button.click(
            _run_and_handle,
            inputs=[
                input_file,
                model,
                base_url,
                api_key,
                suffix,
                dictionary_text,
                glossary_text,
            ],
            outputs=[output_file, status],
        )

        stop_button.click(
            _request_cancel,
            outputs=[status],
            cancels=[run_event],
        )

        dictionary_tsv_file.change(
            _import_dictionary_tsv_and_handle,
            inputs=[dictionary_tsv_file],
            outputs=[dictionary_text, dictionary_import_status],
        )

        plan_glossary_button.click(
            _plan_and_handle,
            inputs=[
                input_file,
                model,
                base_url,
                api_key,
                glossary_max_terms,
            ],
            outputs=[glossary_text, glossary_status],
        )

    return app


def launch_app(host: str, port: int, share: bool) -> None:
    app = create_app()
    app.queue(default_concurrency_limit=4)
    app.launch(server_name=host, server_port=port, share=share)
