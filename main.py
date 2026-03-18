from __future__ import annotations

from multilang_pptx_converter.cli import run_cli


def main() -> None:
    try:
        raise SystemExit(run_cli())
    except Exception as exc:
        raise SystemExit(f"Error: {exc}") from exc


if __name__ == "__main__":
    main()
