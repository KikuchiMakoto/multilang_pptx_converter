# Multilang PPTX Converter

This project augments PPTX speaker notes with multilingual script blocks using an OpenAI-compatible endpoint (default: LM Studio at `http://localhost:1234/v1`).

## Features

- Reads source script from each slide's speaker notes.
- Parses language blocks in this format:
  - `[JP] ... [JP]` (primary source tag)
  - `[EN] ... [EN]`
  - Legacy marker style `[JP][JP] ...` is still accepted on input
  - `[ZH] ... [ZH]`
  - Block text continues until the next language tag or end of note.
- Requires a non-empty JP source block on every slide. Missing JP raises an error with the slide number.
- Existing `[EN] ... [EN]` is used as optional reference-only context (terminology/style hints) during translation.
- Existing `[JP] ... [JP]` is treated as the primary source block (not duplicate reference context).
- Normalizes saved source notes to wrapped tags `[JP] ... [JP]` and updates/creates target language blocks:
  - `EN-GB`, `ZH-Hans`, `ES`, `IT`, `FR`, `KO`, `DE`, `RU`, `PT`
- Empty non-JP blocks (for example `[EN]` with no body) are removed before translation and then regenerated from JP.
- Supports fixed model presets (Unsloth Qwen3.5 only), with mode encoded in model key suffix:
  - `*-instruct`: non-thinking (`enable_thinking=false`)
  - `*-thinking`: thinking (`enable_thinking=true`)
- Default model preset: `qwen3.5-4b-instruct`
- Supports JP reading dictionary preprocessing (`term=reading`), applied only to translation input context.
- Supports optional JP->EN glossary (`JP_TERM=EN_TERM`) used as preferred terminology during translation.
- Supports glossary planning from PPTX JP source notes using the same model.
- Prevents system sleep while Web UI is open or during LLM processing (Windows, Linux with `systemd-inhibit`).
- Progress is measured as `total_tasks = slide_count × target_language_count`, then displayed as `completed_tasks / total_tasks` and `%`.
- Supports language-level parallel execution per slide with `--parallel-workers auto|N`.
  - `auto` runs a lightweight probe at startup across worker levels `4/6/8` and picks the best based on failure rate and average time.
  - Runtime fallback automatically reduces concurrency on overload-like failures (e.g. `8 -> 6 -> 4 -> 2 -> 1`).
  - When API base URL points to localhost (`localhost`, `127.0.0.1`, `::1`, `0.0.0.0`), parallel translation is automatically disabled (`workers=1`).
- Saves output with a suffix (default `_multilang`): `file_multilang.pptx`.

## Setup (uv)

```bash
uv sync
```

## LM Studio setup

1. Start LM Studio local server.
2. Ensure OpenAI-compatible endpoint is available at `http://localhost:1234/v1`.
3. Load a chat model suitable for translation.
4. Use one model preset key with `--model`.

## CLI usage

Process a PPTX file:

```bash
uv run multilang-pptx process --input "./input.pptx"
```

Process with fixed parallel worker count:

```bash
uv run multilang-pptx process --input "./input.pptx" --model "qwen3.5-4b-instruct" --parallel-workers 6
```

Process with auto parallel worker tuning (default):

```bash
uv run multilang-pptx process --input "./input.pptx" --model "qwen3.5-4b-instruct" --parallel-workers auto
```

Verbose console logs:

```bash
uv run multilang-pptx --log-level DEBUG process --input "./input.pptx" --model "qwen3.5-4b-instruct"
```

Thinking mode:

```bash
uv run multilang-pptx process --input "./input.pptx" --model "qwen3.5-4b-thinking"
```

Available model presets (12):

- `qwen3.5-35b-a3b-instruct`
- `qwen3.5-35b-a3b-thinking`
- `qwen3.5-27b-instruct`
- `qwen3.5-27b-thinking`
- `qwen3.5-9b-instruct`
- `qwen3.5-9b-thinking`
- `qwen3.5-4b-instruct` (default)
- `qwen3.5-4b-thinking`
- `qwen3.5-2b-instruct`
- `qwen3.5-2b-thinking`
- `qwen3.5-0.8b-instruct`
- `qwen3.5-0.8b-thinking`

Preset mapping to model repositories:

- `qwen3.5-35b-a3b-*` -> `unsloth/Qwen3.5-35B-A3B-GGUF`
- `qwen3.5-27b-*` -> `unsloth/Qwen3.5-27B-GGUF`
- `qwen3.5-9b-*` -> `unsloth/Qwen3.5-9B-GGUF`
- `qwen3.5-4b-*` -> `unsloth/Qwen3.5-4B-GGUF`
- `qwen3.5-2b-*` -> `unsloth/Qwen3.5-2B-GGUF`
- `qwen3.5-0.8b-*` -> `unsloth/Qwen3.5-0.8B-GGUF`

With dictionary file:

```bash
uv run multilang-pptx process --input "./input.pptx" --model "qwen3.5-4b-instruct" --dictionary-file "./ja_dictionary.txt"
```

With optional glossary file:

```bash
uv run multilang-pptx process --input "./input.pptx" --model "qwen3.5-4b-instruct" --glossary-file "./jp_en_glossary.txt"
```

Plan glossary candidates from PPTX source notes:

```bash
uv run multilang-pptx plan-glossary --input "./input.pptx" --model "qwen3.5-4b-instruct"
```

Plan glossary and save to file:

```bash
uv run multilang-pptx plan-glossary --input "./input.pptx" --model "qwen3.5-4b-instruct" --output "./jp_en_glossary.txt"
```

Custom output path:

```bash
uv run multilang-pptx process --input "./input.pptx" --model "qwen3.5-4b-instruct" --output "./result.pptx"
```

Qwen3.5 generation defaults (text tasks):

- For `*-thinking`: `temperature=1.0`, `top_p=0.95`, `top_k=20`, `min_p=0.0`, `presence_penalty=1.5`, `repetition_penalty=1.0`
- For `*-instruct` on 35B/27B/9B/4B: `temperature=0.7`, `top_p=0.8`, `top_k=20`, `min_p=0.0`, `presence_penalty=1.5`, `repetition_penalty=1.0`
- For `*-instruct` on 2B/0.8B: `temperature=1.0`, `top_p=1.0`, `top_k=20`, `min_p=0.0`, `presence_penalty=2.0`, `repetition_penalty=1.0`

Thinking toggle is controlled internally via:

- `extra_body={"chat_template_kwargs": {"enable_thinking": false}}` for `*-instruct`
- `extra_body={"chat_template_kwargs": {"enable_thinking": true}}` for `*-thinking`

Reserved for future use (stored in code, not active by default):

- Thinking mode precise coding tasks: `temperature=0.6`, `top_p=0.95`, `top_k=20`, `min_p=0.0`, `presence_penalty=0.0`, `repetition_penalty=1.0`

## Gradio UI usage

Launch the UI:

```bash
uv run multilang-pptx ui
```

UI fields include:

- Input PPTX file
- Model preset key, base URL, API key
- Parallel workers are internally auto-tuned (`4/6/8` probe)
- Output suffix
- JP reading dictionary text (`term=reading` per line)
- Dictionary TSV import (`term<TAB>reading`, UTF-8)
- Glossary Plan section for JP->EN candidate generation from PPTX
- Editable JP->EN glossary text (`JP_TERM=EN_TERM` per line)

## Dictionary format

Dictionary entries use one line per term:

```text
proper_noun=proh-per nah-oon
tech_term=tehk turm
```

These readings are injected only into translation prompt context (for model guidance), not into the saved JP block.

UI also supports dictionary TSV import (`.tsv`, UTF-8):

```text
proper_noun	proh-per nah-oon
tech_term	tehk turm
```

## Glossary format

Glossary entries use one line per term:

```text
製品A=Product A
実験室安全基準=Laboratory Safety Standard
```

Glossary behavior:

- EN target (`[EN] ... [EN]`): strongly prefers exact EN term.
- Non-EN targets: EN term is used as a concept anchor, and translation uses standard equivalent in target language.
- Malformed lines are rejected for user-provided glossary text/files with clear line-numbered errors.

## Notes format example

```text
[JP]
Kyou wa seihin A no anzen kinou ni tsuite setsumei shimasu.
[JP]

[EN]
Today I will explain the safety features of Product A.
[EN]
```

When processing, source text is normalized to wrapped tags (`[JP] ... [JP]`) and target blocks are updated or appended. Existing EN blocks (and JP when not used as source) are treated as reference context only.
