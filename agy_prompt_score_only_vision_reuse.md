# Task: score-only may reuse same-model vision features made on another provider

Repo: `/Users/juansalzar/Documents/git/capstone-partgram-ai-practice` (PartGram capstone, FastAPI + multi-provider LLM pipeline).
Read `CLAUDE.md`, `AGENTS.md` and `documentation/CODEBASE_MAP.md` first. Work on a new branch off `develop`
(`git checkout develop && git checkout -b fix/score-only-vision-reuse`). Never merge into `main`/`master`.

## Problem

A score-only bulk job (`app/score_only.py`, run by `app/jobs.py` bulk) needs cached vision `features.json` for the
EXACT provider + model (`runs/<video_id>/llm/<provider>--<model>/features.json`). Real case: job
`bulk-20261128-024341-134633` (P6.4, `anthropic` / `claude-sonnet-4-6`, 100 sessions, 1,000 videos) stopped on
`ProviderAuthError` (Anthropic credit balance too low). Resuming it on `claude_code` ("this machine", the
subscription) with the same model id is refused with 409 `missing_features` (10 videos per session), because the
features exist only under `anthropic--claude-sonnet-4-6/`. Vision features depend on the model, not on the provider
that served it, so they can be reused.

## Required behaviour

1. Score-only reads vision features for `(provider, model)` from that provider's folder if present; otherwise from
   another provider's folder with the SAME model id (prefer a deterministic order, e.g. the job's earlier pass
   providers first, then sorted). Different model id: never reused; still `missing_features`.
2. Nothing is copied or written under the session folder (score-only's rule: it never writes there). Read only.
3. Record provenance: each `answers.jsonl` line gets `features_provider` (the folder the features were read from);
   job.json session entries / the bulk resume plan report `vision_reused_from` per session when reuse happened.
4. `missing_features()` (app/score_only.py:122), its use in `build_inputs` (:130/:139) and the private helper at
   :119, plus `jobs._missing_features` (app/jobs.py:241), `bulk_plan` blocking (:314-321), `bulk_resume_plan`
   (:469-510) and `_require_features` (:749, used by start :765 and `resume_bulk` :812) must all agree: a video
   counts as missing only if no same-model features exist under ANY provider (and preprocess.json is missing as now).
5. Applies to new score-only bulk starts and to resume with a provider switch (`allow_switch`, FEAT-019). The CLI
   `scripts/score_only.py` keeps its current strict behaviour unless a flag `--reuse-vision` is passed (default off),
   so its existing outputs don't change.
6. Plan / preview text says when vision is reused from another provider (e.g. "vision reused from anthropic").

Suggested shape: one helper in `app/score_only.py`, e.g.
`features_for(video_id, choice, prefer=()) -> (features | None, source_provider | None)`, built on
`pipeline.stage_file` / `pipeline.llm_slug` (app/pipeline.py:37-42), used everywhere above.

## Invariants (do not break)

- P5 is the fixed baseline: never edit `app/p5_template.txt` or `app/flatten.py`.
- Blank is not zero: missing metrics stay `None`, UI shows "not available".
- Rule guard runs in code after the model answer; the model verdict is kept.
- Ground truth stays locked (409 on change); `app/evaluate.py` is the only module that opens answer keys.
- `app/llm.py` is the only module that talks to an LLM; no sampling parameters.
- All `/api/bulk*` and `/api/admin/*` routes stay admin only.
- Score caches are never copied across providers.

## Tests (offline only; the suite uses a fake LLM, no key, no network)

New file `tests/test_score_only_vision_reuse.py`, reusing the fixtures/fakes in `tests/test_bulk_runs_offline.py`
and `tests/test_score_only_core.py`:
- `test_score_only_reuses_same_model_features_from_other_provider` (zero vision calls, answers carry `features_provider`)
- `test_score_only_other_model_features_not_reused` (still 409 `missing_features`)
- `test_score_only_reuse_writes_nothing_in_session` (session folder bytes unchanged)
- `test_bulk_resume_switch_to_claude_code_uses_anthropic_features` (plan has no `missing_features` blocking,
  only missing videos are scored, adapter called is claude_code)
- `test_cli_score_only_strict_without_flag`
- `test_plan_reports_vision_reused_from`

Run `.venv/bin/python -m pytest -q tests` (must stay green; currently 563 passed, 3 xfailed) and
`.venv/bin/python scripts/codemap.py --check` (regenerate with `.venv/bin/python scripts/codemap.py` if stale).
Update the README section "Stopped runs and resume (admin)" (score-only switch paragraph).

## Hard rules

- Never create, delete or edit user accounts; never touch `data/users.json` in any way (no edit, stash,
  checkout/restore, copy-over or commit). Tests never read it.
- Do not run `git stash`, `git checkout -- <file>`, `git restore` or `git reset`; the working tree has the user's
  own uncommitted changes (e.g. CLAUDE.md, AGENTS.md, backlog files) — leave them alone and never commit them.
- Commit only your files, by explicit path (never `git add -A` / `git add .`).
- Do not start, stop or call the server on port 8000, and do not touch the real `uploads/` (tests run on a temp
  uploads folder enforced by `tests/conftest.py`). No real LLM calls (no Anthropic API, no `claude` CLI).
- Do not resume or modify the real job `bulk-20261128-024341-134633`; the user will do that from the UI.

## Done when

Tests above pass, full suite green, codemap up to date, README updated, committed on
`fix/score-only-vision-reuse`. Report: files changed, test counts, commit hash, and anything you could not verify.
