# Multilang PPTX Converter

This project augments PPTX speaker notes with multilingual script blocks using an OpenAI-compatible endpoint (default: LM Studio at `http://localhost:1234/v1`).

## Features

- Reads source script from each slide's speaker notes.
- Parses language blocks in this format:
  - `[JP][JP] ...` (primary source tag)
  - Fallback: wrapped pairs like `[JP] ... [JP]`, `[EN] ... [EN]` when start markers are not present
  - `[EN][EN] ...`
  - `[ZH][ZH] ...`
  - Block text continues until the next language tag or end of note.
- Requires a non-empty JP source block on every slide. Missing JP raises an error with the slide number.
- Existing `[EN][EN]` is used as optional reference-only context (terminology/style hints) during translation.
- Existing `[JP][JP]` is treated as the primary source block (not duplicate reference context).
- Normalizes saved source notes to `[JP][JP]` and updates/creates target language blocks:
  - `EN-GB`, `ZH-Hans`, `ES`, `IT`, `FR`, `KO`, `DE`, `RU`, `PT`
- Empty non-JP blocks (for example `[EN][EN]` with no body) are removed before translation and then regenerated from JP.
- Supports two generation modes:
  - `normal`: Instruct (`thinking_enable=false`)
  - `high`: Thinking/Reasoning (`thinking_enable=true`)
- Supports configurable `extra_body` JSON per mode for provider compatibility.
- Supports JP reading dictionary preprocessing (`term=reading`), applied only to translation input context.
- Saves output with a suffix (default `_multilang`): `file_multilang.pptx`.

## Setup (uv)

```bash
uv sync
```

## LM Studio setup

1. Start LM Studio local server.
2. Ensure OpenAI-compatible endpoint is available at `http://localhost:1234/v1`.
3. Load a chat model suitable for translation.
4. Use that model name with `--model`.

## CLI usage

Process a PPTX file:

```bash
uv run multilang-pptx process --input "./input.pptx" --model "unsloth/Qwen3.5-2B-Instruct"
```

Verbose console logs:

```bash
uv run multilang-pptx --log-level DEBUG process --input "./input.pptx" --model "unsloth/Qwen3.5-2B-Instruct"
```

High precision mode:

```bash
uv run multilang-pptx process --input "./input.pptx" --model "unsloth/Qwen3.5-4B-Thinking" --mode high
```

Recommended model mapping:

- `normal`: Unsloth Qwen3.5 2B Instruct (`thinking_enable=false`)
- `high`: Unsloth Qwen3.5 4B Thinking/Reasoning (`thinking_enable=true`)

With dictionary file:

```bash
uv run multilang-pptx process --input "./input.pptx" --model "unsloth/Qwen3.5-2B-Instruct" --dictionary-file "./ja_dictionary.txt"
```

Custom output path:

```bash
uv run multilang-pptx process --input "./input.pptx" --model "unsloth/Qwen3.5-2B-Instruct" --output "./result.pptx"
```

Custom extra body JSON:

```bash
uv run multilang-pptx process \
  --input "./input.pptx" \
  --model "unsloth/Qwen3.5-2B-Instruct" \
  --extra-body-normal-json '{"chat_template_kwargs":{"thinking_enable":false}}' \
  --extra-body-high-json '{"chat_template_kwargs":{"thinking_enable":true}}'
```

## Gradio UI usage

Launch the UI:

```bash
uv run multilang-pptx ui
```

UI fields include:

- Input PPTX file
- Model, base URL, API key
- Precision mode (`normal` or `high`)
- Output suffix
- JP reading dictionary text (`term=reading` per line)
- Extra body JSON for normal/high modes

## Dictionary format

Dictionary entries use one line per term:

```text
proper_noun=proh-per nah-oon
tech_term=tehk turm
```

These readings are injected only into translation prompt context (for model guidance), not into the saved JP block.

## Notes format example

```text
[JP][JP]
Kyou wa seihin A no anzen kinou ni tsuite setsumei shimasu.

[EN][EN]
Today I will explain the safety features of Product A.
```

When processing, source text is normalized to `[JP][JP]` and target blocks are updated or appended. Existing EN blocks (and JP when not used as source) are treated as reference context only.
