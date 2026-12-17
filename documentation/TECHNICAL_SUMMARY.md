# PartGram Scale Review — Technical & Code Summary

**Purpose:** FastAPI + vanilla JS application that evaluates creator Instagram Reels before paid ad spend (`SCALE`, `DO_NOT_SCALE`, `DEFER_TO_HUMAN`) and benchmarks AI and human verdicts against real campaign outcomes (`CAC` vs. `target_CAC`).

**Stack:** Python 3.14 (`.venv`), FastAPI + Uvicorn ([`app/main.py`](../app/main.py), 110 routes), `pandas`, `anthropic` (default LLM), optional `openai` / `google-genai`, `faster-whisper` (local ASR), `imageio-ffmpeg` (bundled `ffmpeg`), `pillow`, `yt-dlp`. Frontend SPA: [`app/static/index.html`](../app/static/index.html), [`app/static/blind_review.html`](../app/static/blind_review.html), [`app/static/app.js`](../app/static/app.js).

## 1. Repository Layout

| Path | Role |
| :--- | :--- |
| `app/` (26 modules) | FastAPI routes, multimodal pipeline, auth/RBAC, prompt governance, evaluation, recap video |
| `scripts/` (10 scripts) | CLIs for video scoring, collection/score-only tests, bias evaluation, codemap, backlog/sprints |
| `tests/` (35 test files) | Offline `pytest` suite with fake LLM clients (no API key or network required) |
| `uploads/` | Per-campaign session state (`session.json`, CSVs, `runs/`), `_prompts/`, `_collections/`, `_trash/` |
| `documentation/` | Auto-generated [`CODEBASE_MAP.md`](CODEBASE_MAP.md), system diagrams, evaluation CSVs |
| `old/` | Legacy stages (`FirstTest-prompts`, `bias-fairness-module9`, `data-template`, `data-example`, `instagram-video-downloader`) |

## 2. End-to-End Scoring Pipeline ([`app/pipeline.py`](../app/pipeline.py))

1. **Ingest & Fetch** ([`ingest.py`](../app/ingest.py), [`fetch.py`](../app/fetch.py)): Joins campaign, creator, video, and comment CSVs; keeps missing metrics as `None` (rendered `not available`, never `0`). Downloads media URLs via HTTP or `yt-dlp`.
2. **Preprocess** ([`media.py`](../app/media.py)): Extracts keyframes (`0, 1, 2, 3 s`, then every `3 s` via `ffmpeg`) and timestamped transcripts via local Whisper.
3. **Visual Analysis** ([`vision.py`](../app/vision.py)): Single multimodal LLM call over keyframes producing schema-validated JSON (hook, product timing, brand match, CTA, safety issues, per-frame OCR).
4. **Merge & Injection Guard** ([`flatten.py`](../app/flatten.py), [`guard.py`](../app/guard.py)): Renders 6 metric/comment sections plus section 7 (`=== CONTENT FEATURES ===`); defuses delimiters and redacts prompt-injection patterns in transcript, OCR, and comments.
5. **Score & Rule Guard** ([`prompts.py`](../app/prompts.py), [`scoring.py`](../app/scoring.py), [`llm.py`](../app/llm.py)): Runs **P5** (text baseline, [`p5_template.txt`](../app/p5_template.txt)) and **P6** (multimodal, derived from P5) through `complete()` (`anthropic`, `openai`, `gemini`, `ollama`, `openai_compatible`, `claude_code`). Code-level rule guard forces `DEFER_TO_HUMAN` if `hours_since_post < 48`, `reach < 1000`, or any core metric (`reach`, `views`, `total_interactions`, `saved`, `shares`) is missing. Responses cache under `runs/<video_id>/llm/<provider>--<model>/`.
6. **Review, Recap & Evaluation** ([`recap.py`](../app/recap.py), [`genmedia.py`](../app/genmedia.py), [`evaluate.py`](../app/evaluate.py)): Logs human decisions (`runs/decisions.jsonl`), renders ~45 s campaign recap MP4s (Pillow overlays, OpenAI TTS or macOS `say`, `.vtt`), and compares P5/P6/manual reviews against SHA-256-locked `ground_truth.csv` (`evaluate.py` is the only module reading answer keys).

## 3. Governance, Experiments & Lifecycle

* **Auth & Blinding** ([`auth.py`](../app/auth.py), [`activity.py`](../app/activity.py)): JWT + RBAC (`admin`, `brand`, `tester`); brand session isolation; server-side AI-field stripping (`_strip_ai`) for blind tester assignments and review links.
* **Prompt & Run Control** ([`prompt_versions.py`](../app/prompt_versions.py), [`iterations.py`](../app/iterations.py), [`runs.py`](../app/runs.py)): Immutable prompt versions (`P6.2`, ...); adoption requires beating P5 (fewer false `SCALE`, then accuracy) or a written override; re-running completed sessions auto-branches child runs.
* **Collections & Storage** ([`collection.py`](../app/collection.py), [`dataset.py`](../app/dataset.py), [`trash.py`](../app/trash.py), [`export.py`](../app/export.py)): Multi-run stability collections, soft-delete trash with restore/audited purge, and ZIP export.

## 4. Essential Commands & Invariants

```bash
.venv/bin/uvicorn app.main:app --reload               # Web UI (:8000) & OpenAPI (/docs)
.venv/bin/python -m pytest -q tests                   # Full offline test suite
.venv/bin/python scripts/codemap.py --check           # Check CODEBASE_MAP.md freshness
.venv/bin/python scripts/score_video.py <id> --all    # CLI pipeline execution
.venv/bin/python scripts/bias_evaluation.py           # Counterfactual bias evaluation
```

**Invariants:** Never edit the P5 baseline; send no sampling parameters to LLMs; ground truth is read-only once locked (`409`); develop on branches off `develop` and never merge directly to `main`/`master`; never modify `data/users.json`.
