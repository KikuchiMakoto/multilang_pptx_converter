# AGENTS.md
Guide for agentic coding tools working in this repository.

## Rule Priority
1) Active system/developer/user instructions.
2) This file.
3) Existing repo conventions and `README.md`.

## Cursor/Copilot Rules Check
Checked in this repository:
- `.cursor/rules/`: not present
- `.cursorrules`: not present
- `.github/copilot-instructions.md`: not present
If these files are added later, treat them as mandatory and merge guidance here.

## Project Snapshot
- Project: `multilang-pptx-converter`
- Python: `>=3.13`
- Tooling: `uv` + `hatchling`
- Runtime deps: `gradio`, `openai`, `python-pptx`
- Entry command: `multilang-pptx`
- Package path: `multilang_pptx_converter/`

## Setup
```bash
uv sync
```

## Build Commands
Build distributions:
```bash
uv build
```
Expected: `dist/*.tar.gz`, `dist/*.whl`.

Fast syntax sanity check:
```bash
uv run python -m compileall multilang_pptx_converter main.py
```

CLI sanity check:
```bash
uv run multilang-pptx --help
```

## Lint Commands
Current status: no linter configured in `pyproject.toml`; `ruff` is not installed by default.

If linting is required:
```bash
uv add --dev ruff
uv run python -m ruff check .
```

Optional autofix:
```bash
uv run python -m ruff check . --fix
```

Do not introduce or reconfigure lint tooling unless explicitly requested.

## Test Commands
Current status: no `tests/` directory and `pytest` is not installed by default.

If testing is required:
```bash
uv add --dev pytest
uv run python -m pytest -q
```

Run a single test file:
```bash
uv run python -m pytest tests/test_processor.py -q
```

Run a single test case (important for agent workflows):
```bash
uv run python -m pytest tests/test_processor.py::test_build_output_path -q
```

If node id is unknown, use `-k`:
```bash
uv run python -m pytest -k build_output_path -q
```

## Runtime/Manual Verification
Process one PPTX:
```bash
uv run multilang-pptx process --input "./input.pptx"
```

Plan glossary from PPTX:
```bash
uv run multilang-pptx plan-glossary --input "./input.pptx"
```

Launch Web UI:
```bash
uv run multilang-pptx ui
```

## Code Style Guidelines

### Imports
- Keep `from __future__ import annotations` at module top.
- Import order: stdlib, third-party, local package.
- Use explicit imports; avoid wildcard imports.

### Formatting
- Follow existing PEP8-like style (4 spaces, no tabs).
- Keep functions focused and short; extract helpers when logic repeats.
- Prefer readable multiline formatting over dense one-liners.

### Types
- Add type hints for public functions and non-trivial helpers.
- Prefer concrete built-in generics (`list[str]`, `dict[str, object]`).
- Use dataclasses for structured values/config (`@dataclass(frozen=True)`).
- Keep `Any` limited to unavoidable dynamic boundaries.

### Naming
- `snake_case`: files, functions, variables.
- `PascalCase`: classes/enums/dataclasses.
- `UPPER_SNAKE_CASE`: constants.
- Prefix internal helpers with `_`.

### Error Handling
- Raise user-facing failures via `multilang_pptx_converter.errors` classes.
- Include actionable context (slide index, target tag, file path, line number).
- Wrap SDK/network errors and chain causes (`raise ... from exc`).
- Avoid silent exception swallowing except explicit defensive fallback blocks.

### Logging
- Use per-module logger: `LOGGER = logging.getLogger(__name__)`.
- Use `INFO` for lifecycle, `DEBUG` for internals, `WARNING` for recoverable degradation.
- Never log API keys or unnecessary sensitive content.

### CLI/UI Consistency
- Keep CLI and UI behavior aligned with `README.md`.
- Update docs when defaults/options/UI controls change.
- Return clear user-facing validation errors.

### Translation/Model Rules
- Preserve fixed model preset architecture in `config.py`.
- Thinking switch must stay at `extra_body.chat_template_kwargs.enable_thinking`.
- Keep 2B/0.8B instruct parameter exceptions unless requirement changes.
- Keep precise-coding generation params present but inactive unless requested.

### Concurrency/Reliability
- Favor correctness/reliability over peak throughput.
- Preserve parallel fallback behavior on retryable failures.
- Preserve localhost single-worker behavior.
- Keep sleep guard acquire/release balanced.

### Files and Encoding
- Use UTF-8 for text files unless a format explicitly requires otherwise.
- Validate dictionary/glossary user input with precise errors.
- Avoid destructive edits to user-provided content.

## Change Checklist
For non-trivial changes:
1) Read impacted files completely.
2) Make focused minimal edits.
3) Run `compileall` sanity check.
4) Run relevant build/test commands when available.
5) Update `README.md` for behavior changes.
6) Report touched files and executed verification commands.

## Agent Guardrails
- Do not add dependencies unless explicitly requested.
- Do not perform broad refactors outside requested scope.
- Do not silently change public behavior.
- Prefer deterministic, explicit, maintainable implementations.
