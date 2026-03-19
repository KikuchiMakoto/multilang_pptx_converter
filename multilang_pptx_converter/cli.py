from __future__ import annotations

import argparse
import logging
from pathlib import Path

from .config import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL_PRESET_KEY,
    MODEL_PRESET_KEYS,
    DEFAULT_SUFFIX,
    resolve_model_preset,
)
from .dictionary import parse_dictionary_text
from .errors import PptxProcessingError, ProcessingCancelledError
from .glossary import format_glossary_text, parse_glossary_text
from .processor import build_output_path, extract_jp_source_texts_from_pptx, process_pptx
from .sleep_guard import prevent_system_sleep
from .translator import OpenAICompatibleTranslator, build_translator_settings
from .ui import launch_app


LOGGER = logging.getLogger(__name__)


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _read_text_file(path: str | None, label: str) -> str:
    if not path:
        return ""
    file_path = Path(path)
    if not file_path.exists():
        raise PptxProcessingError(f"{label} file not found: {file_path}")
    return file_path.read_text(encoding="utf-8")


def _parse_parallel_workers(raw: str) -> int | str:
    lowered = raw.strip().lower()
    if lowered == "auto":
        return "auto"
    try:
        parsed = int(lowered)
    except ValueError as exc:
        raise PptxProcessingError(
            "--parallel-workers must be 'auto' or a positive integer."
        ) from exc
    if parsed < 1:
        raise PptxProcessingError("--parallel-workers must be >= 1.")
    return parsed


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="multilang-pptx",
        description="Multilingual PPTX speaker-note augmentation via OpenAI-compatible APIs.",
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default="INFO",
        help="Console log level",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    process_parser = subparsers.add_parser("process", help="Process one PPTX file")
    process_parser.add_argument("--input", required=True, help="Input .pptx path")
    process_parser.add_argument("--output", help="Output .pptx path")
    process_parser.add_argument("--suffix", default=DEFAULT_SUFFIX, help="Output suffix")
    process_parser.add_argument(
        "--model",
        choices=MODEL_PRESET_KEYS,
        default=DEFAULT_MODEL_PRESET_KEY,
        help="Model preset key",
    )
    process_parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="API base URL")
    process_parser.add_argument("--api-key", default="lm-studio", help="API key")
    process_parser.add_argument(
        "--dictionary-file",
        help="Path to dictionary file with lines in term=reading format",
    )
    process_parser.add_argument(
        "--glossary-file",
        help="Path to optional JP->EN glossary with lines in JP_TERM=EN_TERM format",
    )
    process_parser.add_argument(
        "--parallel-workers",
        default="auto",
        help="Parallel worker count per slide target batch: auto or integer (e.g. 6)",
    )

    ui_parser = subparsers.add_parser("ui", help="Launch Gradio UI")
    ui_parser.add_argument("--host", default="127.0.0.1", help="Gradio host")
    ui_parser.add_argument("--port", default=7860, type=int, help="Gradio port")
    ui_parser.add_argument("--share", action="store_true", help="Enable Gradio share URL")

    plan_parser = subparsers.add_parser(
        "plan-glossary",
        help="Propose JP->EN glossary terms from an input PPTX",
    )
    plan_parser.add_argument("--input", required=True, help="Input .pptx path")
    plan_parser.add_argument("--output", help="Optional output text file path")
    plan_parser.add_argument(
        "--model",
        choices=MODEL_PRESET_KEYS,
        default=DEFAULT_MODEL_PRESET_KEY,
        help="Model preset key",
    )
    plan_parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="API base URL")
    plan_parser.add_argument("--api-key", default="lm-studio", help="API key")
    plan_parser.add_argument(
        "--max-terms",
        type=int,
        default=40,
        help="Maximum glossary candidates to propose",
    )
    return parser


def run_cli(argv: list[str] | None = None) -> int:
    try:
        parser = _build_parser()
        args = parser.parse_args(argv)
        _configure_logging(args.log_level)
        LOGGER.info("Command=%s", args.command)

        if args.command == "ui":
            LOGGER.info(
                "Launching UI host=%s port=%s share=%s",
                args.host,
                args.port,
                args.share,
            )
            with prevent_system_sleep("multilang-pptx web UI is running"):
                launch_app(host=args.host, port=args.port, share=args.share)
            return 0

        preset = resolve_model_preset(args.model)

        settings = build_translator_settings(
            model=preset.hf_model,
            base_url=args.base_url,
            api_key=args.api_key,
            normal_extra_body=preset.normal_extra_body,
            high_extra_body=preset.high_extra_body,
            normal_generation_params=preset.normal_generation_params,
            high_generation_params=preset.high_generation_params,
            precise_coding_generation_params=preset.precise_coding_generation_params,
        )
        translator = OpenAICompatibleTranslator(settings)

        if args.command == "plan-glossary":
            input_path = Path(args.input)
            jp_texts = extract_jp_source_texts_from_pptx(input_path)
            LOGGER.info(
                "Starting glossary planning input=%s mode=%s model=%s base_url=%s source_blocks=%s",
                input_path,
                preset.mode.value,
                preset.key,
                args.base_url,
                len(jp_texts),
            )
            with prevent_system_sleep("multilang-pptx glossary planning is running"):
                entries = translator.propose_glossary_from_jp_texts(
                    jp_texts=jp_texts,
                    mode=preset.mode,
                    max_terms=args.max_terms,
                )
            output_text = format_glossary_text(entries)
            if output_text:
                print(output_text)
            if args.output:
                output_path = Path(args.output)
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(output_text + ("\n" if output_text else ""), encoding="utf-8")
                LOGGER.info("Saved glossary plan output=%s entries=%s", output_path, len(entries))
                print(f"Wrote glossary plan: {output_path}")
            else:
                LOGGER.info("Generated glossary plan entries=%s", len(entries))
            return 0

        input_path = Path(args.input)
        output_path = Path(args.output) if args.output else build_output_path(input_path, args.suffix)
        dictionary_text = _read_text_file(args.dictionary_file, "Dictionary")
        glossary_text = _read_text_file(args.glossary_file, "Glossary")
        dictionary_entries = parse_dictionary_text(dictionary_text)
        glossary_entries = parse_glossary_text(glossary_text)
        LOGGER.info(
            "Starting process input=%s output=%s mode=%s model=%s base_url=%s dictionary_entries=%s glossary_entries=%s parallel_workers=%s",
            input_path,
            output_path,
            preset.mode.value,
            preset.key,
            args.base_url,
            len(dictionary_entries),
            len(glossary_entries),
            args.parallel_workers,
        )

        parallel_workers = _parse_parallel_workers(args.parallel_workers)

        def _progress_log_callback(event: dict[str, object]) -> None:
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

            phase = str(event.get("phase", ""))
            if phase != "completed":
                return
            slide_index = _as_int(event.get("slide_index", 0))
            slide_count = _as_int(event.get("slide_count", 0))
            target_tag = str(event.get("target_tag", ""))
            completed_tasks = _as_int(event.get("completed_tasks", 0))
            total_tasks = _as_int(event.get("total_tasks", 0))
            percent = _as_float(event.get("percent", 0.0))
            last_tokens_per_sec = _as_float(event.get("last_tokens_per_sec", 0.0))
            average_tokens_per_sec = _as_float(event.get("average_tokens_per_sec", 0.0))
            eta_sec = _as_float(event.get("eta_sec", -1.0))
            has_exact_tokens = bool(event.get("has_exact_tokens", False))
            token_suffix = ""
            if not has_exact_tokens:
                token_suffix = "~"
            LOGGER.info(
                "Progress slide=%s/%s target=%s completed=%s/%s percent=%.1f%% tok%s=%.1f avg_tok=%.1f eta_sec=%.0f",
                slide_index,
                slide_count,
                target_tag,
                completed_tasks,
                total_tasks,
                percent,
                token_suffix,
                last_tokens_per_sec,
                average_tokens_per_sec,
                eta_sec,
            )

        with prevent_system_sleep("multilang-pptx translation is running"):
            result = process_pptx(
                input_path=input_path,
                output_path=output_path,
                translator=translator,
                mode=preset.mode,
                dictionary_entries=dictionary_entries,
                glossary_entries=glossary_entries,
                parallel_workers=parallel_workers,
                progress_callback=_progress_log_callback,
            )
        LOGGER.info("Completed process output=%s", result)
        print(f"Wrote output: {result}")
        return 0
    except ProcessingCancelledError as exc:
        LOGGER.warning("Cancelled: %s", exc)
        print(f"Cancelled: {exc}")
        return 130
    except KeyboardInterrupt:
        LOGGER.warning("Interrupted by Ctrl+C")
        print("Cancelled: interrupted by Ctrl+C")
        return 130
