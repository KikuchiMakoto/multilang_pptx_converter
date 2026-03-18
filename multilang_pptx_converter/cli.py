from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any

from .config import (
    DEFAULT_BASE_URL,
    DEFAULT_HIGH_EXTRA_BODY,
    DEFAULT_NORMAL_EXTRA_BODY,
    DEFAULT_SUFFIX,
    GenerationMode,
)
from .dictionary import parse_dictionary_text
from .errors import PptxProcessingError
from .processor import build_output_path, process_pptx
from .translator import OpenAICompatibleTranslator, build_translator_settings
from .ui import launch_app


LOGGER = logging.getLogger(__name__)


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _parse_json_object(raw: str, label: str) -> dict[str, Any]:
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PptxProcessingError(f"Invalid JSON for {label}: {exc}") from exc
    if not isinstance(loaded, dict):
        raise PptxProcessingError(f"{label} must be a JSON object.")
    return loaded


def _read_dictionary_text(path: str | None) -> str:
    if not path:
        return ""
    dictionary_path = Path(path)
    if not dictionary_path.exists():
        raise PptxProcessingError(f"Dictionary file not found: {dictionary_path}")
    return dictionary_path.read_text(encoding="utf-8")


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
    process_parser.add_argument("--model", required=True, help="Model name")
    process_parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="API base URL")
    process_parser.add_argument("--api-key", default="lm-studio", help="API key")
    process_parser.add_argument(
        "--mode",
        choices=[GenerationMode.NORMAL.value, GenerationMode.HIGH.value],
        default=GenerationMode.NORMAL.value,
        help="Generation precision mode",
    )
    process_parser.add_argument(
        "--dictionary-file",
        help="Path to dictionary file with lines in term=reading format",
    )
    process_parser.add_argument(
        "--extra-body-normal-json",
        default=json.dumps(DEFAULT_NORMAL_EXTRA_BODY, ensure_ascii=True),
        help="JSON object passed as extra_body in normal mode",
    )
    process_parser.add_argument(
        "--extra-body-high-json",
        default=json.dumps(DEFAULT_HIGH_EXTRA_BODY, ensure_ascii=True),
        help="JSON object passed as extra_body in high mode",
    )

    ui_parser = subparsers.add_parser("ui", help="Launch Gradio UI")
    ui_parser.add_argument("--host", default="127.0.0.1", help="Gradio host")
    ui_parser.add_argument("--port", default=7860, type=int, help="Gradio port")
    ui_parser.add_argument("--share", action="store_true", help="Enable Gradio share URL")

    return parser


def run_cli(argv: list[str] | None = None) -> int:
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
        launch_app(host=args.host, port=args.port, share=args.share)
        return 0

    input_path = Path(args.input)
    output_path = Path(args.output) if args.output else build_output_path(input_path, args.suffix)
    dictionary_text = _read_dictionary_text(args.dictionary_file)
    dictionary_entries = parse_dictionary_text(dictionary_text)
    LOGGER.info(
        "Starting process input=%s output=%s mode=%s model=%s base_url=%s dictionary_entries=%s",
        input_path,
        output_path,
        args.mode,
        args.model,
        args.base_url,
        len(dictionary_entries),
    )

    normal_extra = _parse_json_object(args.extra_body_normal_json, "extra-body-normal-json")
    high_extra = _parse_json_object(args.extra_body_high_json, "extra-body-high-json")
    LOGGER.debug(
        "Extra body keys normal=%s high=%s",
        sorted(normal_extra.keys()),
        sorted(high_extra.keys()),
    )

    settings = build_translator_settings(
        model=args.model,
        base_url=args.base_url,
        api_key=args.api_key,
        normal_extra_body=normal_extra,
        high_extra_body=high_extra,
    )
    translator = OpenAICompatibleTranslator(settings)

    result = process_pptx(
        input_path=input_path,
        output_path=output_path,
        translator=translator,
        mode=GenerationMode(args.mode),
        dictionary_entries=dictionary_entries,
    )
    LOGGER.info("Completed process output=%s", result)
    print(f"Wrote output: {result}")
    return 0
