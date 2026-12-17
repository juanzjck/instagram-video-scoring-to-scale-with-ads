"""The "Start pipeline" job: runs every video of the active dataset in a background thread
so the UI can poll progress instead of holding one request open for minutes.

The same runner does prompt-version iterations (app/iterations.py): kind "iteration" scores each
video with the chosen prompt and with the P5 baseline, then calls on_finish to freeze the results.
Only one job runs at a time, whichever kind. A job is pinned to the session it was started in: its
thread reads that session's folders (config.pinned) even if the user opens another session meanwhile.

Kind "bulk" (FEAT-018, admin only) walks several saved sessions one after the other with one (prompt P6.x, provider,
model, mode): mode "full" makes one run per session (runs.run_for_session, pinned: the open session is never switched),
mode "score_only" rescores cached inputs into uploads/_bulk/<job_id>/<session_id>/answers.jsonl (app/score_only.py).
Its state is persisted in uploads/_bulk/<job_id>/job.json so it can be resumed (only missing (session, video) pairs
are redone) after a cancel, a provider error or a server restart."""

import copy
import csv
import hashlib
import json
import logging
import math
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from functools import lru_cache

from . import config, evaluate, ingest, llm, pipeline, store
from . import prompt_versions as pv
from . import score_only as so

log = logging.getLogger("partgram.jobs")
_lock = threading.Lock()
_state = {"running": False, "total": 0, "done": 0, "videos": {}, "kind": "pipeline", "prompt_id": None,
          "iteration": None, "session_id": None, "started_at": None, "finished_at": None, "elapsed_s": None,
          "bulk": None, "stop_error": None, "resets_at": None}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def snapshot():
    with _lock:
        return copy.deepcopy(_state)


def running():
    with _lock:
        return _state["running"]


def reset():
    """Forget the last run; called when the dataset changes. No-op while a job runs."""
    with _lock:
        if not _state["running"]:
            _state.update(total=0, done=0, videos={}, kind="pipeline", prompt_id=None, iteration=None,
                          session_id=None, started_at=None, finished_at=None, elapsed_s=None, bulk=None,
                          stop_error=None, resets_at=None)


def _set(video_id, **fields):
    with _lock:
        _state["videos"][video_id].update(fields)


def _run(video_ids, force, prompt_id, baseline, on_finish, paths):
    with config.pinned(paths):               # every write of this job lands in its own session
        _run_pinned(video_ids, force, prompt_id, baseline, on_finish)


def _run_pinned(video_ids, force, prompt_id, baseline, on_finish):
    run_t0 = time.perf_counter()
    for i, vid in enumerate(video_ids):
        if _state["stop_error"]:                     # a STOP_ERRORS error: every further call would fail too
            for rest in video_ids[i:]:
                _set(rest, state="stopped", error=f"not started: the job stopped on {_state['stop_error']}")
            break
        t0 = time.perf_counter()
        try:
            card = pipeline.process(vid, force=force, progress=lambda step: _set(vid, state=step), prompt_id=prompt_id)
            if baseline:
                _set(vid, state="scoring P5 baseline")
                pipeline.run_p5(vid, force=force)
            # the answer process() just made or read is always in the current provider's slug, mixed run or not
            # (runs._start_job never hands this job a video another pass scored), so no video_choice lookup here
            verdict = (pipeline.load(vid, pipeline.pv.stage(prompt_id)) or {}).get("verdict") if prompt_id \
                else (card.get("score") or {}).get("verdict")
            _set(vid, state="done", verdict=verdict)
        except Exception as e:                       # one bad video must not stop the rest, unless it is a stop error
            _set(vid, state="error", error=f"{type(e).__name__}: {e}")
            if name := so.stop_error(e):
                with _lock:
                    _state.update(stop_error=name, resets_at=getattr(e, "resets_at", None))
        _set(vid, elapsed_s=round(time.perf_counter() - t0, 1))   # cached stages make this shorter than a fresh run
        with _lock:
            _state["done"] += 1
    if on_finish:
        try:
            on_finish(snapshot())
        except Exception as e:                       # recorded, never lost silently
            with _lock:
                _state["finish_error"] = f"{type(e).__name__}: {e}"
    with _lock:
        _state.update(running=False, finished_at=_now(), elapsed_s=round(time.perf_counter() - run_t0, 1))


def start(video_ids, force=False, prompt_id=None, baseline=False, on_finish=None, iteration=None):
    """Returns False when a job is already running.

    prompt_id scores with that prompt version instead of the active one; baseline also scores P5;
    on_finish(snapshot) runs in the job thread after the last video (an iteration freezes its results).
    A STOP_ERRORS error (score_only.stop_error) stops the job: no further video starts (they become state "stopped"),
    the snapshot carries stop_error (exception name) and resets_at (RateLimited epoch seconds, else None)."""
    paths = config.current_paths()
    with _lock:
        if _state["running"]:
            return False
        _state.update(running=True, session_id=paths["DATASET_ID"], total=len(video_ids), done=0, started_at=_now(),
                      finished_at=None, elapsed_s=None, videos={v: {"state": "queued"} for v in video_ids},
                      kind="iteration" if iteration else "pipeline", prompt_id=prompt_id, iteration=iteration, bulk=None,
                      stop_error=None, resets_at=None)
        _state.pop("finish_error", None)
    threading.Thread(target=_run, args=(list(video_ids), force, prompt_id, baseline, on_finish, paths), daemon=True).start()
    return True


# ---------------------------------------------------------------- bulk jobs (FEAT-018)
#
# uploads/_bulk/<job_id>/job.json:
#   {job_id, kind: "bulk", settings: {session_ids, prompt_id, prompt_sha256, provider, model, mode}, started_by,
#    created_at, started_at, finished_at, status: running|done|partial, cancelled, stop_error, resets_at (epoch s of a
#    RateLimited reset, else None), interrupted_at,
#    passes: [{started_at, started_by, provider, model}] (one per start / resume; older jobs lack provider / model),
#    mixed (true once a resume switched the provider, same model id), allow_switch (set by such a resume: full runs
#    resume a session's unfinished run on the new provider in place as a mixed run, score-only answers.jsonl lines
#    carry each call's provider), origin ("run_resume": the one-session job of POST /api/admin/runs/{sid}/resume),
#    settings.provider = the latest pass's provider,
#    sessions: {sid: {status: pending|running|done|partial|error, videos, done, errors, done_videos, error,
#                     target_session, created_child, run_n (full) | answers_path (score_only),
#                     run_at_start: {n, started_at} of the session's recorded run when the job started, or None,
#                     reconciled: {at, session_id, run_n, job_id} (full: done because its target run was finished
#                     another way, see _finished_for)}},
#    reconciled_at (set when reconciling made the whole job done)}

BULK = so.BULK
JOB_FILE = "job.json"
BULK_MODES = ("full", "score_only")
PAID_PROVIDERS = ("anthropic", "openai", "gemini")        # cloud APIs billed per call: a bulk start needs confirm
STOP_ERRORS = so.STOP_ERRORS                               # every further call would fail too: the job stops
_ctl = {"job": None, "cancel": False, "stop_error": None, "resets_at": None, "thread": None}


class BulkConflict(Exception):
    """The request is valid but the state refuses it (HTTP 409)."""


class BulkMissingFeatures(BulkConflict):
    """Score-only over sessions lacking cached features for the chosen provider + model. .missing: {sid: [video ids]}."""

    def __init__(self, missing):
        self.missing = missing
        super().__init__("no cached vision features for the chosen provider + model in "
                         + "; ".join(f"{sid}: {', '.join(v)}" for sid, v in missing.items())
                         + ". Run the full pipeline on them first (score-only never calls vision).")


def bulk_root():
    return config.UPLOADS / BULK


def job_path(job_id):
    if not config.DATASET_ID_RE.match(job_id or ""):
        raise KeyError(job_id)
    return bulk_root() / job_id / JOB_FILE


def read_job(job_id):
    """A bulk job's job.json. KeyError when there is none."""
    p = job_path(job_id)
    if not p.is_file():
        raise KeyError(job_id)
    return json.loads(p.read_text(encoding="utf-8"))


def _write_job(job):
    p = job_path(job["job_id"])
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def list_jobs():
    """Every persisted bulk job, newest first (unreadable files skipped)."""
    out = []
    for f in sorted(bulk_root().glob(f"*/{JOB_FILE}"), reverse=True) if bulk_root().is_dir() else []:
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


def _new_job_id():
    return "bulk-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")


def _session_videos(sid):
    """Video ids of a saved session, read without opening it and without creating anything."""
    with config.pinned(so.session_paths(sid)):
        return list(ingest.load_inputs()[0])


def check_bulk(session_ids, prompt_id, provider, model=None, mode="full"):
    """Validated bulk settings {session_ids, prompt_id, prompt_sha256, provider, model, mode, videos: {sid: n}}.
    ValueError (HTTP 422) for an empty or unknown session list, a session without videos, a bad mode, P5 / unknown /
    non-P6 prompt, an unknown or unconfigured provider, or no model. Reads only; no model call."""
    if mode not in BULK_MODES:
        raise ValueError(f"mode must be one of {', '.join(BULK_MODES)}")
    ids = list(dict.fromkeys(session_ids or []))            # order kept, duplicates dropped
    if not ids:
        raise ValueError("select at least one session")
    try:
        v = so.prompt_version(prompt_id)                    # P5, unknown or not P6-family -> PromptRefused
    except so.ScoreOnlyError as e:
        raise ValueError(str(e)) from None
    if provider not in config.LLM_PROVIDERS:
        raise ValueError(f"unknown provider {provider!r}")
    why = llm.unavailable_reason(provider)
    if why:
        raise ValueError(f"provider {provider} is not configured: {why}")
    model = model or config.DEFAULT_MODELS.get(provider)
    if not model:
        raise ValueError(f"choose a model for {provider}")
    videos = {}
    for sid in ids:
        if not (config.DATASET_ID_RE.match(sid or "") and (config.UPLOADS / sid / "session.json").is_file()):
            raise ValueError(f"unknown session {sid!r}")
        n = len(_session_videos(sid))
        if not n:
            raise ValueError(f"session {sid} has no videos")
        videos[sid] = n
    return {"session_ids": ids, "prompt_id": prompt_id, "prompt_sha256": v["sha256"], "provider": provider,
            "model": model, "mode": mode, "videos": videos}


def _missing_features(settings, sids=None):
    """{sid: [video ids]} of the sessions (default all) lacking cached features for the settings' provider + model."""
    out = {}
    for sid in sids if sids is not None else settings["session_ids"]:
        miss = so.missing_features(sid, settings["provider"], settings["model"])
        if miss:
            out[sid] = miss
    return out


def _disk_estimate(sid):
    """Bytes a new child run of `sid` copies (approximate: every file but the per-model answer caches)."""
    root = config.UPLOADS / sid
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file() and "llm" not in p.relative_to(root).parts)


def _plan_full(sid, settings, allow_switch=False):
    """What a full bulk run does to one session (mirrors runs.run_for_session): action, model calls, disk.
    allow_switch: as run_for_session's; an unfinished run with the same prompt + model id on another provider is
    planned as action "mixed" (features copied across provider slugs, only videos no pass answered are scored)."""
    from . import runs                                       # local: runs imports this module
    choice = {"provider": settings["provider"], "model": settings["model"]}
    pid = settings["prompt_id"]
    stage = pv.stage(pid)
    with config.pinned(so.session_paths(sid)):
        s = json.loads((config.DATA / "session.json").read_text(encoding="utf-8"))
        run = s.get("run") or runs.infer()
        videos = list(ingest.load_inputs()[0])
        switch = allow_switch and runs._can_switch(run, pid, choice)
        in_place = run is None or switch or (not runs._completed(run) and runs._same_setup(run, pid, choice))
        provs = [choice["provider"]]                         # whose answers count for this run: every pass's provider
        if in_place and run:
            provs += [x.get("provider") for x in run.get("passes") or []] + [run.get("provider")]
        provs = [x for x in dict.fromkeys(provs) if x]

        def cached(v, st, every):
            return any(pipeline.stage_file(config.RUNS, v, st, {"provider": x, "model": choice["model"]}) is not None
                       for x in (provs if every else provs[:1]))
        has = {v: (cached(v, "features", switch), cached(v, stage, True)) for v in videos}
    out = {"session_id": sid, "name": s.get("name"), "videos": len(videos), "run": run}
    if in_place:
        out |= {"action": "first" if run is None else "mixed" if switch else "resume", "vision_reused": switch,
                "disk_bytes": 0, "vision_calls": sum(not f for f, c in has.values() if not (switch and c)),
                "scoring_calls": sum(not c for _, c in has.values())}
    else:
        keep = (run.get("provider"), run.get("model")) == (choice["provider"], choice["model"])
        out |= {"action": "child", "vision_reused": keep, "disk_bytes": _disk_estimate(sid),
                "vision_calls": sum(not f for f, _ in has.values()) if keep else len(videos), "scoring_calls": len(videos)}
    return out


def _confirm_text(settings, calls, disk, paid):
    n = len(settings["session_ids"])
    what = f"{settings['prompt_id']} on {settings['provider']} / {settings['model']}"
    mode = "Full runs (vision + scoring, one new run per session)" if settings["mode"] == "full" \
        else "Score-only (scoring on cached features, no session copies)"
    text = (f"{mode} over {n} session{'s' if n != 1 else ''} with {what}: about {calls['total']} model calls "
            f"({calls['vision']} vision, {calls['scoring']} scoring).")
    if disk:
        text += f" New child runs copy about {disk / 1e6:.1f} MB."
    if paid:
        text += f" {settings['provider']} is a paid API: these calls are billed. Confirm to start."
    return text


def bulk_plan(session_ids, prompt_id, provider, model=None, mode="full"):
    """What a bulk start would do, and the text to confirm. No model call, nothing written. ValueError as check_bulk."""
    st = check_bulk(session_ids, prompt_id, provider, model, mode)
    settings = {k: st[k] for k in ("session_ids", "prompt_id", "prompt_sha256", "provider", "model", "mode")}
    sessions, blocking = [], []
    if mode == "full":
        sessions = [_plan_full(sid, settings) for sid in settings["session_ids"]]
    else:
        missing = _missing_features(settings)
        for sid in settings["session_ids"]:
            n = st["videos"][sid]
            sessions.append({"session_id": sid, "videos": n, "action": "score_only", "vision_calls": 0,
                             "scoring_calls": n - len(missing.get(sid, [])), "vision_reused": True,
                             "disk_bytes": 0, "missing_features": missing.get(sid, [])})
            if sid in missing:
                blocking.append({"code": "missing_features", "session_id": sid, "videos": missing[sid],
                                 "message": f"{sid}: no cached vision features for {provider} / {settings['model']} "
                                            f"for {', '.join(missing[sid])}"})
    if running():
        blocking.append({"code": "busy", "message": "a job is running; wait for it to finish"})
    calls = {"vision": sum(x["vision_calls"] for x in sessions), "scoring": sum(x["scoring_calls"] for x in sessions)}
    calls["total"] = calls["vision"] + calls["scoring"]
    disk = sum(x["disk_bytes"] for x in sessions)
    paid = provider in PAID_PROVIDERS
    return {"settings": settings, "sessions": sessions, "calls": calls, "disk_bytes": disk, "paid": paid,
            "confirm_required": paid, "execution_mode": config.execution_mode(provider),
            "confirm_text": _confirm_text(settings, calls, disk, paid), "blocking": blocking, "can_start": not blocking}


# ---- resume previews and the stopped list (FEAT-019)

_RANK = {"first": 0, "resume": 0, "score_only": 0, "mixed": 1, "child": 2}


def _resume_shape(settings, sessions, blocking, kind, **extra):
    """The resume preview: {kind, action: resume|mixed|child, calls: {vision, scoring, total}, paid, confirm_required,
    execution_mode, confirm_text, blocking, can_start, settings, sessions, ...}. No model call, nothing written."""
    if running():
        blocking.append({"code": "busy", "message": "a job is running; wait for it to finish"})
    calls = {"vision": sum(x["vision_calls"] for x in sessions), "scoring": sum(x["scoring_calls"] for x in sessions)}
    calls["total"] = calls["vision"] + calls["scoring"]
    acts = [x["action"] for x in sessions] or ["resume"]
    action = max(acts, key=_RANK.get)
    action = "resume" if action in ("first", "score_only") else action
    paid = settings["provider"] in PAID_PROVIDERS
    disk = sum(x.get("disk_bytes") or 0 for x in sessions)
    text = (f"Resume ({action}) {settings['prompt_id']} on {settings['provider']} / {settings['model']}: about "
            f"{calls['total']} model calls ({calls['vision']} vision, {calls['scoring']} scoring).")
    if action == "mixed":
        text += " Same model id on another provider: the run is kept and marked mixed, each video keeps its provider."
    if action == "child":
        text += " Another model (or a completed run): a new child run scores every video again."
    if paid:
        text += f" {settings['provider']} is a paid API: these calls are billed. Confirm to resume."
    return {"kind": kind, **extra, "action": action, "settings": settings, "sessions": sessions, "calls": calls,
            "disk_bytes": disk, "paid": paid, "confirm_required": paid,
            "execution_mode": config.execution_mode(settings["provider"]), "confirm_text": text,
            "blocking": blocking, "can_start": not blocking}


def _settings(st):
    return {k: st[k] for k in ("session_ids", "prompt_id", "prompt_sha256", "provider", "model", "mode")}


def _finished_for(job, sid, ent):
    """The recorded run that finished full-mode session `sid` of `job` outside it (BUG-004), else None.
    The run looked at is the target session's (ent.target_session: the job's own child when it made one, else `sid`).
    It counts when all of these hold:
      - it is a recorded run (not inferred) with status "done";
      - same setup as the job: prompt id + prompt text SHA-256 and model id of job.settings, and at least one provider
        in common (the run's provider / pass providers vs the job's settings.provider / pass providers: a mixed run that
        resumed the job's run on another provider with the same model id counts, a run only ever on another provider
        does not);
      - it is not the run the session already had when the job started (that complete run is why the job planned a new
        child): the target is the job's own child, or run.job_id is this job, or the run differs from ent.run_at_start
        ({n, started_at} recorded by start_bulk; every resume in place writes a new started_at); a job from before
        run_at_start was recorded falls back to finished_at >= job.created_at (second precision).
    Reads session.json only; never vision / score caches."""
    s = job.get("settings") or {}
    target = ent.get("target_session") or sid
    if not config.DATASET_ID_RE.match(target or ""):
        return None
    run = (_session_json(target) or {}).get("run")
    if not isinstance(run, dict) or run.get("inferred") or run.get("status") != "done":
        return None
    if (run.get("prompt_id"), run.get("prompt_sha256"), run.get("model")) != (s.get("prompt_id"), s.get("prompt_sha256"),
                                                                               s.get("model")):
        return None
    mine = {s.get("provider")} | {x.get("provider") for x in job.get("passes") or []}
    theirs = {run.get("provider")} | {x.get("provider") for x in run.get("passes") or []}
    if not (mine - {None}) & (theirs - {None}):
        return None
    if target != sid or run.get("job_id") == job.get("job_id"):
        return run
    if "run_at_start" in ent:
        return run if _run_mark(run) != ent["run_at_start"] else None
    return run if (run.get("finished_at") or "") >= (job.get("created_at") or "") else None


def _run_mark(run):
    """What identifies one execution of a session's recorded run: {n, started_at}, or None (no recorded run)."""
    if not isinstance(run, dict) or run.get("inferred"):
        return None
    return {"n": run.get("n"), "started_at": run.get("started_at")}


def _reconcile(job):
    """Mark full-mode sessions of a stopped job done whose target run was finished another way (_finished_for: admin run
    resume, Start pipeline in that session, another bulk job); the job becomes "done" once every session is. Persisted
    to job.json when anything changed. The job running now and score-only jobs (their sessions count only from their
    own answers.jsonl) are returned unchanged. No model call, no cache is read or touched. Returns the job."""
    if (job.get("settings") or {}).get("mode") != "full" or job.get("status") not in ("partial", "done"):
        return job
    live = snapshot()
    if live["running"] and (live.get("bulk") or {}).get("job_id") == job.get("job_id"):
        return job
    changed = False
    for sid, ent in (job.get("sessions") or {}).items():
        if ent.get("status") == "done":
            continue
        run = _finished_for(job, sid, ent)
        if run is None:
            continue
        target = ent.get("target_session") or sid
        ent.update(status="done", target_session=target, created_child=bool(ent.get("created_child")),
                   run_n=run.get("n"), done=run.get("scored"), errors=0, error=None,
                   reconciled={"at": _now(), "session_id": target, "run_n": run.get("n"), "job_id": run.get("job_id")})
        changed = True
    if changed and job.get("status") != "done" and all(e.get("status") == "done" for e in job["sessions"].values()):
        job.update(status="done", reconciled_at=_now())
    if changed:
        _write_job(job)
    return job


def run_resume_plan(sid, provider=None, model=None):
    """What POST /api/admin/runs/{sid}/resume would do to session `sid`'s recorded run: resume (same provider),
    mixed (same prompt + model id, another provider: runs.run_for_session(allow_switch=True)) or child (another model
    id). provider / model default to the run's (a provider alone keeps the run's model id). KeyError for an unknown
    session; BulkConflict when it has no recorded run; ValueError (422) for an unusable prompt / provider.
    Blocking: complete, running, busy. A run whose run.job_id names a partial bulk job resumes normally here; that job
    is reconciled afterwards (_reconcile in stopped() / its resume plan / resume_bulk) once this run is done, so it is
    neither listed twice nor re-run."""
    if not (config.DATASET_ID_RE.match(sid or "") and (config.UPLOADS / sid / "session.json").is_file()):
        raise KeyError(sid)
    s = json.loads((config.UPLOADS / sid / "session.json").read_text(encoding="utf-8"))
    run = s.get("run") if isinstance(s.get("run"), dict) and not s["run"].get("inferred") else None
    if run is None:
        raise BulkConflict(f"session {sid} has no recorded run to resume")
    blocking = []
    provider = provider or run.get("provider")
    model = model or run.get("model")                        # a provider switch keeps the run's model id (mixed)
    st = check_bulk([sid], run.get("prompt_id"), provider, model, "full")
    settings = _settings(st)
    if run.get("status") == "done":
        blocking.append({"code": "complete", "message": f"run {run.get('n')} of {sid} is complete"})
    elif run.get("status") == "running":
        blocking.append({"code": "running", "message": f"run {run.get('n')} of {sid} is running"})
    plan = _plan_full(sid, settings, allow_switch=True)
    return _resume_shape(settings, [plan], blocking, "run", session_id=sid, run_n=run.get("n"),
                         run_status=run.get("status"))


def bulk_resume_plan(job_id, provider=None, model=None):
    """What POST /api/bulk/{job_id}/resume would do with provider / model (default the job's): per session not done
    yet, full mode as _plan_full(allow_switch) on the session that runs (its child when one was made), score-only the
    unanswered videos (missing same-model features for the provider: blocking missing_features). KeyError for an
    unknown job; ValueError (422) for an unusable prompt / provider or a changed prompt text. Blocking: complete,
    running, model_changed, missing_features, busy.
    Full mode: sessions whose target run was finished another way are reconciled first (_reconcile, written to
    job.json): they are not planned, and a job reconciled to done is blocking complete with 0 calls. No model call."""
    job = _reconcile(read_job(job_id))
    s = job["settings"]
    provider, model = provider or s["provider"], model or s["model"]
    st = check_bulk(s["session_ids"], s["prompt_id"], provider, model, s["mode"])
    if st["prompt_sha256"] != s["prompt_sha256"]:
        raise ValueError(f"prompt {s['prompt_id']} changed since the job started")
    settings = _settings(st)
    blocking = []
    if job.get("status") == "done":
        blocking.append({"code": "complete", "message": f"{job_id} is complete; start a new job"})
    live = snapshot()
    if live["running"] and (live.get("bulk") or {}).get("job_id") == job_id:
        blocking.append({"code": "running", "message": f"{job_id} is running"})
    if st["model"] != s["model"]:
        blocking.append({"code": "model_changed", "message": f"{job_id} runs {s['model']}; a resume can switch the "
                                                             f"provider, not the model id (start a new job)"})
    todo = [sid for sid in s["session_ids"] if (job["sessions"].get(sid) or {}).get("status") != "done"]
    switch = provider != s["provider"] or bool(job.get("allow_switch"))
    sessions = []
    if s["mode"] == "full":
        for sid in todo:
            target = (job["sessions"].get(sid) or {}).get("target_session") or sid
            sessions.append(_plan_full(target, settings, allow_switch=switch) | {"session_id": sid,
                                                                                  "target_session": target})
    else:
        missing = _missing_features(settings, todo)
        for sid in todo:
            n = st["videos"][sid]
            done = so.done_videos(job_id, sid)
            sessions.append({"session_id": sid, "videos": n, "action": "mixed" if provider != s["provider"] else "resume",
                             "vision_calls": 0, "scoring_calls": n - len(done) - len(set(missing.get(sid, [])) - done),
                             "vision_reused": True, "disk_bytes": 0, "missing_features": missing.get(sid, [])})
            if sid in missing:
                blocking.append({"code": "missing_features", "session_id": sid, "videos": missing[sid],
                                 "message": f"{sid}: no cached vision features for {provider} / {settings['model']} "
                                            f"for {', '.join(missing[sid])} (score-only never calls vision or copies "
                                            f"features; resume a full run on it first)"})
    return _resume_shape(settings, sessions, blocking, "bulk", job_id=job_id)


def _reason(rec, last_start=None):
    """Why a job / run stopped: stop_error, cancelled, interrupted (server restart) or errors (a video failed)."""
    if rec.get("stop_error"):
        return "stop_error"
    if rec.get("cancelled"):
        return "cancelled"
    if rec.get("interrupted_at") and (last_start is None or rec["interrupted_at"] >= last_start):
        return "interrupted"
    return "errors"


def _session_json(sid):
    try:
        return json.loads((config.UPLOADS / sid / "session.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _collection_mark(s):
    from . import collection                                 # local: collection imports dataset, which is heavy
    mark = collection.live_mark(s or {})
    return {k: mark.get(k) for k in ("id", "name", "index")} if mark else None


def stopped():
    """Every stopped run, newest first (nothing resumes; the only write is _reconcile's job.json update):
    partial bulk jobs (uploads/_bulk/*/job.json) and partial recorded session runs (uploads/<id>/session.json,
    collection runs included; the _bulk / _collections / _prompts / ... internals are not sessions). A full-mode job
    whose every session's target run was finished another way is reconciled to done and not listed (BUG-004). A
    session run whose record names a listed partial bulk job (run.job_id) is resumed through that job and not listed
    twice; the job or session running now is left out.
    [{kind: "bulk"|"run", id, session_id, job_id, name, collection, prompt_id, provider, model, mixed, scored, videos,
      reason: cancelled|interrupted|stop_error|errors, stop_error, resets_at, updated_at, mode, origin}]"""
    live = snapshot()
    live_job = (live.get("bulk") or {}).get("job_id") if live["running"] else None
    live_sid = live.get("session_id") if live["running"] else None
    out, listed = [], set()
    for j in list_jobs():
        if j.get("status") != "partial" or j.get("job_id") == live_job or _reconcile(j).get("status") != "partial":
            continue
        st, ss = j.get("settings") or {}, j.get("sessions") or {}
        ids = st.get("session_ids") or list(ss)
        one = ids[0] if len(ids) == 1 else None
        sj = _session_json(one) if one else None
        passes = j.get("passes") or []
        listed.add(j["job_id"])
        out.append({"kind": "bulk", "id": j["job_id"], "session_id": one, "job_id": j["job_id"],
                    "name": (sj or {}).get("name") or one if one else f"Bulk {st.get('mode')} · {len(ids)} sessions",
                    "collection": _collection_mark(sj) if sj else None, "prompt_id": st.get("prompt_id"),
                    "provider": st.get("provider"), "model": st.get("model"), "mixed": bool(j.get("mixed")),
                    "scored": sum(e.get("done") or 0 for e in ss.values()),
                    "videos": sum(e.get("videos") or 0 for e in ss.values()),
                    "reason": _reason(j, (passes[-1] if passes else {}).get("started_at")),
                    "stop_error": j.get("stop_error"), "resets_at": j.get("resets_at"),
                    "updated_at": j.get("finished_at") or j.get("interrupted_at") or j.get("started_at"),
                    "mode": st.get("mode"), "origin": j.get("origin"), "session_ids": ids})
    for f in sorted(config.UPLOADS.iterdir()) if config.UPLOADS.is_dir() else []:
        if not (f.is_dir() and config.DATASET_ID_RE.match(f.name)) or f.name == live_sid:
            continue
        sj = _session_json(f.name)
        run = (sj or {}).get("run")
        if not isinstance(run, dict) or run.get("inferred") or run.get("status") != "partial" \
                or run.get("job_id") in listed:
            continue
        out.append({"kind": "run", "id": f.name, "session_id": f.name, "job_id": run.get("job_id"),
                    "name": sj.get("name") or f.name, "collection": _collection_mark(sj), "run_n": run.get("n"),
                    "prompt_id": run.get("prompt_id"), "provider": run.get("provider"), "model": run.get("model"),
                    "mixed": bool(run.get("mixed")), "scored": run.get("scored"), "videos": run.get("videos"),
                    "reason": _reason(run), "stop_error": run.get("stop_error"), "resets_at": run.get("resets_at"),
                    "updated_at": run.get("interrupted_at") or run.get("finished_at") or run.get("started_at"),
                    "mode": run.get("mode") or "full", "origin": None})
    return sorted(out, key=lambda x: x["updated_at"] or "", reverse=True)


# ---- runner

def _block(job):
    """The "bulk" block of the status snapshot: a projection of job.json."""
    ss = job["sessions"]
    cur = job.get("current_session")
    return {"job_id": job["job_id"], "mode": job["settings"]["mode"], "prompt_id": job["settings"]["prompt_id"],
            "provider": job["settings"]["provider"], "model": job["settings"]["model"], "status": job["status"],
            "runs_total": len(ss), "runs_done": sum(1 for e in ss.values() if e["status"] in ("done", "partial", "error")),
            "current_session": cur, "current_target": (ss.get(cur) or {}).get("target_session") if cur else None,
            "cancel_requested": _ctl["cancel"], "stop_error": job.get("stop_error"), "resets_at": job.get("resets_at"),
            "sessions": {sid: {k: e.get(k) for k in ("status", "videos", "done", "errors", "error", "target_session",
                                                       "created_child", "run_n", "answers_path")}
                         for sid, e in ss.items()}}


def _sync(persist=True):
    """Publish the job to the status snapshot (and job.json)."""
    job = _ctl["job"]
    with _lock:
        _state["bulk"] = _block(job)
        _state["done"] = sum(e.get("done") or 0 for e in job["sessions"].values())
        cur = job.get("current_session")
        _state["session_id"] = (job["sessions"].get(cur) or {}).get("target_session") or cur
    if persist:
        _write_job(job)


def _should_stop():
    return bool(_ctl["cancel"] or _ctl["stop_error"])


def _on_video(ent, vid, state, error=None, verdict=None, stop_error=None, resets_at=None):
    """One video event of the running session: snapshot row, per-session counts, and stop on a STOP_ERRORS error
    (stop_error given by the caller, else the exception name at the start of `error`)."""
    row = {"state": state} | ({"verdict": verdict} if state == "done" else {}) | ({"error": error} if error else {})
    with _lock:
        _state["videos"].setdefault(vid, {}).update(row)
    if state == "done":
        if vid not in ent["done_videos"]:
            ent["done_videos"].append(vid)
        ent["done"] = len(ent["done_videos"])
    elif state == "error":
        ent["errors"] = (ent.get("errors") or 0) + 1
        name = stop_error or (error or "").split(":", 1)[0]
        if name in STOP_ERRORS or stop_error:
            _ctl.update(stop_error=name, resets_at=resets_at)
    if state in ("done", "error"):
        _sync()


def _bulk_full(job, sid, ent, started_by):
    from . import runs                                       # local: runs imports this module
    s = job["settings"]
    target = ent.get("target_session") or sid
    prev = ((runs._read(target) if (config.UPLOADS / target / "session.json").is_file() else {}) or {}).get("run")
    if ent.get("target_session") and prev and prev.get("job_id") == job["job_id"] and prev.get("status") == "done":
        ent.update(status="done", run_n=prev.get("n"), done=prev.get("scored"), errors=0)   # finished before a restart
        return
    ent["errors"] = 0

    def progress(vid, fields):
        if not ent.get("target_session"):                    # called pinned: DATASET_ID is the session that runs
            ent.update(target_session=config.DATASET_ID, created_child=config.DATASET_ID != sid)
            _sync()
        _on_video(ent, vid, fields.get("state"), fields.get("error"), fields.get("verdict"), fields.get("stop_error"),
                  fields.get("resets_at"))
    res = runs.run_for_session(target, s["prompt_id"], s["provider"], s["model"], started_by=started_by,
                               cancel=_should_stop, progress=progress, job_id=job["job_id"],
                               allow_switch=bool(job.get("allow_switch")))
    if res is None:                                          # cancelled before anything was written
        ent["status"] = "pending"
        return
    run = res["run"]
    ent.update(target_session=res["session_id"], created_child=res["session_id"] != sid, run_n=run["n"],
               videos=run["videos"], errors=run["errors"], status="done" if run["status"] == "done" else "partial")


def _bulk_score(job, sid, ent):
    s = job["settings"]
    ent["errors"] = 0

    def on_video(vid, rec):
        _on_video(ent, vid, rec.get("status"), rec.get("error"), rec.get("final_verdict"))
    res = so.score_session(job["job_id"], sid, s["prompt_id"], s["provider"], s["model"], should_stop=_should_stop,
                           on_video=on_video, allow_switch=bool(job.get("allow_switch")))
    if res["stop_error"]:
        _ctl.update(stop_error=res["stop_error"], resets_at=res.get("resets_at"))
    done = so.done_videos(job["job_id"], sid)
    n = res["planned"] + res["skipped"]
    ent.update(target_session=sid, created_child=False, videos=n, done=len(done), done_videos=sorted(done),
               answers_path=str(so.answers_path(job["job_id"], sid).relative_to(config.UPLOADS)),
               status="done" if len(done) == n else "partial")


def _bulk_run(started_by):
    job = _ctl["job"]
    t0 = time.perf_counter()
    try:
        for sid in job["settings"]["session_ids"]:
            ent = job["sessions"][sid]
            if ent["status"] == "done":
                continue
            if _should_stop():
                break
            job["current_session"] = sid
            ent.update(status="running", error=None)
            with _lock:
                _state["videos"] = {}
            _sync()
            try:
                if job["settings"]["mode"] == "full":
                    _bulk_full(job, sid, ent, started_by)
                else:
                    _bulk_score(job, sid, ent)
            except Exception as e:                           # one bad session must not stop the rest
                ent.update(status="error", error=f"{type(e).__name__}: {e}")
            _sync()
    finally:
        done = all(e["status"] == "done" for e in job["sessions"].values())
        for e in job["sessions"].values():
            if e["status"] == "running":                     # only on an unexpected crash of the runner itself
                e["status"] = "partial"
        job.update(status="done" if done else "partial", finished_at=_now(), current_session=None,
                   cancelled=bool(_ctl["cancel"]), stop_error=_ctl["stop_error"],
                   resets_at=_ctl["resets_at"] if _ctl["stop_error"] else None)
        try:
            _sync()
        finally:
            with _lock:
                _state.update(running=False, finished_at=_now(), elapsed_s=round(time.perf_counter() - t0, 1))


def _launch(job, settings_videos, started_by, background):
    """Take the one-job slot for `job` (False when a job runs), persist it and run it (thread or this call)."""
    with _lock:
        if _state["running"]:
            return False
        _state.update(running=True, kind="bulk", session_id=None, prompt_id=job["settings"]["prompt_id"], iteration=None,
                      total=sum(settings_videos.values()), done=0, videos={}, started_at=_now(), finished_at=None,
                      elapsed_s=None, stop_error=None, resets_at=None)
        _state.pop("finish_error", None)
    _ctl.update(job=job, cancel=False, stop_error=None, resets_at=None)
    try:
        _sync()
    except BaseException:
        with _lock:
            _state.update(running=False, bulk=None)
        raise
    if background:
        t = threading.Thread(target=_bulk_run, args=(started_by,), daemon=True)
        _ctl["thread"] = t
        t.start()
    else:
        _bulk_run(started_by)
    return copy.deepcopy(job)


def _require_features(settings, sids):
    if settings["mode"] == "score_only":
        missing = _missing_features(settings, sids)
        if missing:
            raise BulkMissingFeatures(missing)


def start_bulk(session_ids, prompt_id, provider, model=None, mode="full", started_by=None, background=True,
               allow_switch=False, origin=None):
    """Start a bulk job. Returns its job.json dict; False when a job (any kind) is running.
    ValueError for invalid settings (check_bulk); BulkMissingFeatures (score_only) before anything is written.
    started_by: {"user_id", "role"} of the admin; recorded on the job and on each full run.
    allow_switch: full runs resume an unfinished run on another provider with the same model id in place (mixed run,
    runs.run_for_session); origin: recorded on the job ("run_resume" for an admin session-run resume)."""
    st = check_bulk(session_ids, prompt_id, provider, model, mode)
    settings = {k: st[k] for k in ("session_ids", "prompt_id", "prompt_sha256", "provider", "model", "mode")}
    _require_features(settings, settings["session_ids"])
    if running():
        return False
    now = _now()
    job = {"job_id": _new_job_id(), "kind": "bulk", "settings": settings, "started_by": started_by, "created_at": now,
           "started_at": now, "finished_at": None, "status": "running", "cancelled": False, "stop_error": None,
           "resets_at": None, "current_session": None, "allow_switch": bool(allow_switch), "origin": origin,
           "mixed": False,
           "passes": [{"started_at": now, "started_by": started_by, "provider": settings["provider"],
                       "model": settings["model"]}],
           "sessions": {sid: {"status": "pending", "videos": st["videos"][sid], "done": 0, "errors": 0, "done_videos": [],
                              "error": None, "target_session": None, "created_child": False, "run_n": None,
                              "answers_path": None,
                              "run_at_start": _run_mark((_session_json(sid) or {}).get("run"))}
                        for sid in settings["session_ids"]}}
    return _launch(job, st["videos"], started_by, background)


def resume_bulk(job_id, started_by=None, background=True, provider=None, model=None):
    """Run a stopped job again (partial: cancelled, provider error or server restart). Sessions already done are
    skipped; score-only skips answered videos; a full run resumes its own run (cached videos make no call).
    provider / model (default: the job's): another provider with the same model id switches the job (allow_switch,
    mixed once its passes span providers; settings.provider becomes the new one): full runs resume each session's
    unfinished run in place as a mixed run, score-only answers.jsonl lines carry the provider of each call (videos
    without same-model features for the new provider: BulkMissingFeatures, nothing is copied). Another model id:
    BulkConflict (a job is one model; start a new job).
    KeyError for an unknown job; BulkConflict when it is complete or running; ValueError when its prompt or provider
    is gone; BulkMissingFeatures as start. Returns the job dict, False when another job is running.
    Full mode reconciles first (_reconcile): sessions whose target run was finished another way are skipped, and a job
    reconciled to done is BulkConflict complete (no model call, no child)."""
    job = read_job(job_id)
    live = snapshot()
    if live["running"] and (live.get("bulk") or {}).get("job_id") == job_id:
        raise BulkConflict(f"{job_id} is running")
    job = _reconcile(job)
    if job["status"] == "done":
        raise BulkConflict(f"{job_id} is complete; start a new job")
    s = job["settings"]
    provider, model = provider or s["provider"], model or s["model"]
    if model != s["model"]:
        raise BulkConflict(f"{job_id} runs {s['model']}; a resume can switch the provider, not the model id "
                           f"(start a new job for {model})")
    st = check_bulk(s["session_ids"], s["prompt_id"], provider, model, s["mode"])
    if st["prompt_sha256"] != s["prompt_sha256"]:
        raise ValueError(f"prompt {s['prompt_id']} changed since the job started")
    new = dict(s, provider=provider, model=st["model"])
    todo = [sid for sid in s["session_ids"] if job["sessions"][sid]["status"] != "done"]
    _require_features(new, todo)
    if running():
        return False
    now = _now()
    passes = job.setdefault("passes", [])
    for x in passes:                                         # a pass from before providers were recorded
        x.setdefault("provider", s["provider"])
        x.setdefault("model", s["model"])
    if provider != s["provider"]:
        job["allow_switch"] = True
    job["settings"] = new
    job.update(status="running", finished_at=None, cancelled=False, stop_error=None, resets_at=None)
    passes.append({"started_at": now, "started_by": started_by, "provider": provider, "model": new["model"]})
    job["mixed"] = len({x["provider"] for x in passes}) > 1
    for sid in todo:
        job["sessions"][sid]["status"] = "pending"
    return _launch(job, st["videos"], started_by, background)


def cancel_bulk():
    """Ask the running bulk job to stop after the video in progress. False when no bulk job runs."""
    with _lock:
        if not (_state["running"] and _state["kind"] == "bulk"):
            return False
    _ctl["cancel"] = True
    _sync(persist=False)
    return True


def wait_bulk(timeout=None):
    """Join the bulk job's thread (tests, scripts). True when it is finished."""
    t = _ctl.get("thread")
    if t is not None:
        t.join(timeout)
        return not t.is_alive()
    return True


def bulk_using_prompt(pid):
    """Ids of queued / running bulk jobs that score with prompt `pid` (its version cannot be deleted meanwhile)."""
    out = []
    live = snapshot()
    if live["running"] and live["kind"] == "bulk" and (live.get("bulk") or {}).get("prompt_id") == pid:
        out.append(live["bulk"]["job_id"])
    for j in list_jobs():
        if j.get("status") in ("queued", "running") and (j.get("settings") or {}).get("prompt_id") == pid \
                and j["job_id"] not in out:
            out.append(j["job_id"])
    return out


def recover_bulk_orphans():
    """Server startup: a job.json still "running" (or "queued") has no thread behind it any more, so it becomes
    "partial" (resumable); its running session too. The job alive in this process is skipped. Returns job ids."""
    live = snapshot()
    busy = (live.get("bulk") or {}).get("job_id") if live["running"] else None
    out = []
    for j in list_jobs():
        if j.get("job_id") == busy or j.get("status") not in ("queued", "running"):
            continue
        for e in (j.get("sessions") or {}).values():
            if e.get("status") == "running":
                e["status"] = "partial"
        j.update(status="partial", interrupted_at=_now(), current_session=None)
        _write_job(j)
        out.append(j["job_id"])
    return out


# ---------------------------------------------------------------- read-only job KPI evaluation (FEAT-020)

def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 3) if xs else None


def _kpi_summary(tp, fp, fn, tn, runs=0, accs=None, recalls=None, exact_correct=None, exact_n=None):
    """Pooled confusion KPIs plus per-session summary stats. Blank is not zero: None when denominator is 0."""
    n = tp + fp + fn + tn
    if n == 0:
        out = {
            "n": 0, "runs": 0,
            "tp": None, "fp": None, "fn": None, "tn": None,
            "accuracy": None, "precision": None, "recall": None, "f1": None,
            "false_scale": None, "false_scale_rate": None,
            "winners_caught": None, "winners": None, "winners_caught_rate": None,
            "mean_accuracy": None, "min_accuracy": None, "max_accuracy": None, "mean_recall": None,
        }
    else:
        winners = tp + fn
        negatives = fp + tn
        ratio = lambda a, b: round(a / b, 3) if b else None
        recall = ratio(tp, winners)
        accs = [x for x in (accs or []) if x is not None]
        recalls = [x for x in (recalls or []) if x is not None]
        acc = ratio(tp + tn, n)
        out = {
            "n": n, "runs": runs,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "accuracy": acc,
            "precision": ratio(tp, tp + fp),
            "recall": recall,
            "f1": ratio(2 * tp, 2 * tp + fp + fn),
            "false_scale": fp,
            "false_scale_rate": ratio(fp, negatives),
            "winners_caught": tp,
            "winners": winners,
            "winners_caught_rate": recall,
            "mean_accuracy": _mean(accs) if accs else acc,
            "min_accuracy": min(accs) if accs else acc,
            "max_accuracy": max(accs) if accs else acc,
            "mean_recall": _mean(recalls) if recalls else recall,
        }
    if exact_n is not None:
        if exact_n > 0:
            out.update(exact_correct=exact_correct, exact_n=exact_n,
                       exact_accuracy=round(exact_correct / exact_n, 3))
        else:
            out.update(exact_correct=None, exact_n=0, exact_accuracy=None)
    return out


def _empty_session_eval(sid, why, target_session=None, answered=0, locked=False, run=None):
    run = run if isinstance(run, dict) else {}
    return {
        "session_id": sid,
        "target_session": target_session,
        "answered": answered,
        "ground_truth_locked": locked,
        "metrics": None,
        "why": why,
        "mixed": bool(run.get("mixed")),
        "providers": pipeline.run_providers(run) if run else [],
        "models": [run["model"]] if run.get("model") else [],
        "video_provider": dict(run.get("video_provider") or {}),
        "videos": {},
    }


def _evaluate_score_only_session(job_id, sid):
    try:
        ev = so.evaluate_answers(job_id, sid)
    except (so.ScoreOnlyError, OSError, ValueError) as err:
        return {"session_id": sid, "answered": 0, "ground_truth_locked": False, "metrics": None,
                "why": str(err), "mixed": False, "providers": [], "models": [], "video_provider": {}, "videos": {}}, None
    human = None
    if ev.get("ground_truth_locked") and ev.get("metrics") is not None:
        try:
            human = so.human_baseline(sid)
        except (so.ScoreOnlyError, OSError, ValueError):
            human = None
    return ev, human


def _evaluate_full_session(job, sid, ent):
    """Evaluate one full-mode bulk session read-only using config.pinned + evaluate.run(run_missing=False)."""
    target = ent.get("target_session") or (sid if ent.get("status") in ("done", "partial") else None)
    if not target or not config.DATASET_ID_RE.match(target):
        return _empty_session_eval(sid, "session not run yet", target_session=target), None, None
    sj = _session_json(target)
    if sj is None:
        return _empty_session_eval(sid, f"unknown session {target!r}", target_session=target), None, None
    run_rec = sj.get("run")
    prompt_id = (job.get("settings") or {}).get("prompt_id")
    locked = bool((sj.get("ground_truth") or {}).get("locked_at"))
    if not locked:
        answered = ent.get("done") or 0
        if not answered and prompt_id:
            try:
                stage = pv.stage(prompt_id)
                with config.pinned(so.session_paths(target)):
                    answered = sum(pipeline.stage_path(v, stage, run_rec) is not None for v in ingest.load_inputs()[0])
            except (KeyError, ValueError, OSError, so.ScoreOnlyError):
                pass
        return _empty_session_eval(sid, "ground truth not locked", target_session=target,
                                   answered=answered, locked=False, run=run_rec), run_rec, None
    try:
        with config.pinned(so.session_paths(target)):
            ev = evaluate.run(run_missing=False, prompt_id=prompt_id)
            manual_rows = evaluate._manual()
    except (so.ScoreOnlyError, KeyError, OSError, ValueError) as err:
        return _empty_session_eval(sid, str(err), target_session=target, locked=True, run=run_rec), run_rec, None

    scored = ev["prompt_info"]["scored"]
    providers = list(ev.get("providers") or [])
    models = sorted({r["model"] for r in ev["videos"] if r.get("model")})
    video_provider = {r["video_id"]: r["provider"] for r in ev["videos"] if r.get("provider")}
    videos = {
        r["video_id"]: {
            "model_verdict": r["p6_model"],
            "final_verdict": r["p6_final"],
            "score": r["p6_score"],
            "rule_override": r["p6_rule_override"],
        }
        for r in ev["videos"] if r["p6_final"] is not None
    }
    va = ev["verdict_accuracy"]["P6 multimodal, after rule guard"]
    clf = ev["classification"]
    exp_scale = clf["expected_verdict"]["all"]["P6 multimodal"]
    cac_out = clf["cac_outcome"]["all"]["P6 multimodal"]
    if scored == 0 or (exp_scale["n"] == 0 and cac_out["n"] == 0):
        metrics, why = None, ("no videos scored" if scored == 0 else "no answered video has ground truth")
    else:
        metrics = {
            "expected_verdict": {"correct": va["correct"], "n": va["n"], "accuracy": va["accuracy"]},
            "expected_scale": exp_scale,
            "cac_outcome": cac_out,
        }
        why = None

    human = None
    h_exp = clf["expected_verdict"]["all"]["Human (blind)"]
    h_cac = clf["cac_outcome"]["all"]["Human (blind)"]
    if metrics is not None and (h_exp["n"] > 0 or h_cac["n"] > 0):
        vids = {r["video_id"] for r in ev["videos"]}
        mins = [x for x in (evaluate.num(m.get("minutes_spent")) for m in manual_rows
                            if m.get("video_id") in vids and m.get("decision")) if x is not None]
        human = {
            "reviewers": list((ev.get("reviewers") or {}).get("selected") or []),
            "minutes": mins,
            "expected_scale": h_exp,
            "cac_outcome": h_cac,
        }

    out = {
        "session_id": sid,
        "target_session": target,
        "answered": scored,
        "ground_truth_locked": True,
        "metrics": metrics,
        "why": why,
        "mixed": bool(ev.get("mixed")),
        "providers": providers,
        "models": models,
        "video_provider": video_provider,
        "videos": videos,
    }
    return out, run_rec, human


def _aggregate_human(human_sessions, primary_source):
    items = [h for h in (human_sessions or []) if h]
    if not items:
        return None
    cac_tp = cac_fp = cac_fn = cac_tn = cac_runs = 0
    exp_tp = exp_fp = exp_fn = exp_tn = exp_runs = 0
    cac_accs, cac_recalls, exp_accs, exp_recalls = [], [], [], []
    reviewers, mins = set(), []
    for h in items:
        reviewers.update(h.get("reviewers") or [])
        mins.extend(h.get("minutes") or [])
        c = h.get("cac_outcome") or {}
        if c.get("n"):
            cac_tp += c.get("tp") or 0
            cac_fp += c.get("fp") or 0
            cac_fn += c.get("fn") or 0
            cac_tn += c.get("tn") or 0
            cac_runs += 1
            cac_accs.append(c.get("accuracy"))
            cac_recalls.append(c.get("recall"))
        x = h.get("expected_scale") or {}
        if x.get("n"):
            exp_tp += x.get("tp") or 0
            exp_fp += x.get("fp") or 0
            exp_fn += x.get("fn") or 0
            exp_tn += x.get("tn") or 0
            exp_runs += 1
            exp_accs.append(x.get("accuracy"))
            exp_recalls.append(x.get("recall"))
    cac_kpis = _kpi_summary(cac_tp, cac_fp, cac_fn, cac_tn, runs=cac_runs, accs=cac_accs, recalls=cac_recalls)
    exp_kpis = _kpi_summary(exp_tp, exp_fp, exp_fn, exp_tn, runs=exp_runs, accs=exp_accs, recalls=exp_recalls)
    if cac_kpis["n"] == 0 and exp_kpis["n"] == 0:
        return None
    if primary_source == "cac_outcome" and cac_kpis["n"] > 0:
        h_source = "cac_outcome"
    elif primary_source == "expected_verdict" and exp_kpis["n"] > 0:
        h_source = "expected_verdict"
    else:
        h_source = "cac_outcome" if cac_kpis["n"] > 0 else "expected_verdict"
    primary = cac_kpis if h_source == "cac_outcome" else exp_kpis
    mean_minutes = round(sum(mins) / len(mins), 1) if mins else None
    mean_s = (
        items[0]["mean_s"]
        if (len(items) == 1 and items[0].get("mean_s") is not None)
        else (round(mean_minutes * 60, 1) if mean_minutes is not None else None)
    )
    return {
        "metric_source": h_source,
        "n": primary["n"],
        "reviewers": sorted(reviewers),
        "mean_minutes": mean_minutes,
        "mean_s": mean_s,
        "tp": primary["tp"], "fp": primary["fp"], "fn": primary["fn"], "tn": primary["tn"],
        "accuracy": primary["accuracy"],
        "precision": primary["precision"],
        "recall": primary["recall"],
        "f1": primary["f1"],
        "false_scale": primary["false_scale"],
        "false_scale_rate": primary["false_scale_rate"],
        "winners_caught": primary["winners_caught"],
        "winners": primary["winners"],
        "winners_caught_rate": primary["winners_caught_rate"],
        "cac_outcome": cac_kpis,
        "expected_verdict": exp_kpis,
    }


def aggregate_bulk_kpis(job, human_sessions=None):
    """Aggregate read-only KPIs across all sessions of a bulk job dict.

    Uses cac_outcome when real CAC samples > 0, otherwise falls back automatically to expected_verdict/expected_scale.
    Blank is not zero: missing metrics, zero-denominator precision/recall/F1, unscored sessions, and unlocked ground
    truth remain None (never 0). Never writes to uploads/ or job.json and never calls a model.
    """
    settings = job.get("settings") or {}
    mode = settings.get("mode") or "full"
    sessions = job.get("sessions") or {}
    job_id = job.get("job_id")

    evals = []
    collected_human = [] if human_sessions is None else None
    for sid, ent in sessions.items():
        ev = ent.get("evaluation")
        h = None
        if ev is None:
            if mode == "score_only":
                ev, h = _evaluate_score_only_session(job_id, sid)
            else:
                ev, _, h = _evaluate_full_session(job, sid, ent)
        evals.append(ev)
        if collected_human is not None and h is not None:
            collected_human.append(h)

    sessions_total = len(sessions)
    sessions_evaluated = 0
    videos_scored = 0
    scored_providers, scored_models = set(), set()
    any_mixed = False

    cac_tp = cac_fp = cac_fn = cac_tn = cac_runs = 0
    exp_tp = exp_fp = exp_fn = exp_tn = exp_runs = 0
    exact_correct = exact_n = 0
    cac_accs, cac_recalls, exp_accs, exp_recalls = [], [], [], []

    for ev in evals:
        videos_scored += ev.get("answered") or 0
        scored_providers.update(ev.get("providers") or [])
        scored_models.update(ev.get("models") or [])
        if ev.get("mixed"):
            any_mixed = True
        m = ev.get("metrics")
        if not m:
            continue
        sessions_evaluated += 1
        c = m.get("cac_outcome") or {}
        if c.get("n"):
            cac_tp += c.get("tp") or 0
            cac_fp += c.get("fp") or 0
            cac_fn += c.get("fn") or 0
            cac_tn += c.get("tn") or 0
            cac_runs += 1
            cac_accs.append(c.get("accuracy"))
            cac_recalls.append(c.get("recall"))
        x = m.get("expected_scale") or {}
        if x.get("n"):
            exp_tp += x.get("tp") or 0
            exp_fp += x.get("fp") or 0
            exp_fn += x.get("fn") or 0
            exp_tn += x.get("tn") or 0
            exp_runs += 1
            exp_accs.append(x.get("accuracy"))
            exp_recalls.append(x.get("recall"))
        exv = m.get("expected_verdict") or {}
        if exv.get("n"):
            exact_correct += exv.get("correct") or 0
            exact_n += exv.get("n") or 0

    cac_kpis = _kpi_summary(cac_tp, cac_fp, cac_fn, cac_tn, runs=cac_runs, accs=cac_accs, recalls=cac_recalls)
    exp_kpis = _kpi_summary(exp_tp, exp_fp, exp_fn, exp_tn, runs=exp_runs, accs=exp_accs, recalls=exp_recalls,
                            exact_correct=exact_correct, exact_n=exact_n)
    metric_source = "cac_outcome" if cac_kpis["n"] > 0 else ("expected_verdict" if exp_kpis["n"] > 0 else None)
    primary = cac_kpis if metric_source == "cac_outcome" else (
        exp_kpis if metric_source == "expected_verdict" else _kpi_summary(0, 0, 0, 0)
    )

    providers = sorted(scored_providers)
    models = sorted(scored_models)
    mixed = bool(job.get("mixed")) or any_mixed or len(providers) > 1
    human_list = human_sessions if human_sessions is not None else collected_human

    return {
        "metric_source": metric_source,
        "sessions_total": sessions_total,
        "sessions_evaluated": sessions_evaluated,
        "videos_scored": videos_scored,
        "n": primary["n"],
        "tp": primary["tp"],
        "fp": primary["fp"],
        "fn": primary["fn"],
        "tn": primary["tn"],
        "accuracy": primary["accuracy"],
        "precision": primary["precision"],
        "recall": primary["recall"],
        "f1": primary["f1"],
        "false_scale": primary["false_scale"],
        "false_scale_rate": primary["false_scale_rate"],
        "winners_caught": primary["winners_caught"],
        "winners": primary["winners"],
        "winners_caught_rate": primary["winners_caught_rate"],
        "mean_accuracy": primary["mean_accuracy"],
        "min_accuracy": primary["min_accuracy"],
        "max_accuracy": primary["max_accuracy"],
        "mean_recall": primary["mean_recall"],
        "cac_outcome": cac_kpis,
        "expected_verdict": exp_kpis,
        "human": _aggregate_human(human_list, metric_source),
        "mixed": mixed,
        "providers": providers,
        "models": models,
    }


def evaluate_bulk_job(job_id):
    """Read-only view of one bulk job: job.json plus "running", per-session "evaluation" (and "run" for full),
    and job-level "aggregate" KPIs. KeyError when the job does not exist. Never writes or calls a model."""
    job = read_job(job_id)
    live = snapshot()
    job["running"] = bool(live["running"] and (live.get("bulk") or {}).get("job_id") == job_id)
    mode = (job.get("settings") or {}).get("mode") or "full"
    human_sessions = []
    for sid, ent in (job.get("sessions") or {}).items():
        if mode == "score_only":
            ent["evaluation"], h = _evaluate_score_only_session(job_id, sid)
        else:
            ent["evaluation"], ent["run"], h = _evaluate_full_session(job, sid, ent)
        if h is not None:
            human_sessions.append(h)
    job["aggregate"] = aggregate_bulk_kpis(job, human_sessions=human_sessions)
    return job


# ---------------------------------------------------------------- read-only all-runs evaluation aggregator (FEAT-021)

_eval_cache_lock = threading.Lock()
_eval_cache = {}          # (uploads_root_str, kind, *ids) -> {"sig": str, "entry": (run_row, raw_human)}
_eval_saved_loaded = False
_EVAL_CACHE_MAX = 5000


def clear_evaluations_cache():
    """Forget the evaluation results held in memory; saved ones are read again (their signature decides)."""
    global _eval_saved_loaded
    with _eval_cache_lock:
        _eval_cache.clear()
        _eval_saved_loaded = False


def _stat_sig(path):
    try:
        st = path.stat()
        return (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(path), None, None)


def _prompt_lib_sig():
    try:
        return _stat_sig(pv._lib_path())
    except Exception:
        return ("_prompts", None, None)


def _is_soft_deleted(rec):
    if not isinstance(rec, dict):
        return False
    return bool(rec.get("deleted_at") or rec.get("trashed") or rec.get("trashed_at") or rec.get("deleted"))


def _live_collection_meta(sj):
    """Return (col_meta_dict_or_None, col_file_or_None, collection_soft_deleted_bool)."""
    mark = sj.get("collection") if isinstance(sj.get("collection"), dict) else None
    cid = mark.get("id") if mark else None
    if not cid:
        return None, None, False
    col_file = config.UPLOADS / "_collections" / cid / "collection.json"
    if not col_file.is_file():
        return None, None, False
    try:
        col_rec = json.loads(col_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, col_file, False
    if _is_soft_deleted(col_rec):
        return None, col_file, True
    return {"id": col_rec.get("id") or cid, "name": col_rec.get("name") or mark.get("name"),
            "index": mark.get("index")}, col_file, False


def _campaign_info(sid, sj, col_meta):
    """Resolve campaign grouping key and display metadata without mutating active session."""
    folder = config.UPLOADS / sid
    brand = cid_csv = None
    cp = folder / "campaigns.csv"
    if cp.is_file():
        try:
            with cp.open("r", encoding="utf-8", newline="") as f:
                row = next(csv.DictReader(f), None)
                if row:
                    brand = (row.get("brand") or "").strip() or None
                    cid_csv = (row.get("campaign_id") or "").strip() or None
        except (OSError, ValueError):
            pass
    if not (brand or cid_csv):
        form_rows = ((sj.get("form") or {}).get("campaigns.csv") or [])
        if form_rows and isinstance(form_rows[0], dict):
            brand = (str(form_rows[0].get("brand") or "").strip()) or None
            cid_csv = (str(form_rows[0].get("campaign_id") or "").strip()) or None
    col_id = col_meta.get("id") if col_meta else None
    col_name = col_meta.get("name") if col_meta else None
    session_name = (sj.get("name") or "").strip() or sid
    if brand and cid_csv:
        key = f"brand_campaign::{brand.lower()}::{cid_csv.lower()}"
        label = f"{brand} · {cid_csv}"
    elif brand:
        key = f"brand::{brand.lower()}"
        label = brand
    elif col_id:
        key = f"collection::{col_id}"
        label = col_name or col_id
    elif cid_csv:
        key = f"campaign::{cid_csv.lower()}"
        label = cid_csv
    else:
        key = f"session::{sid}"
        label = session_name
    return {"campaign_key": key, "campaign_id": cid_csv, "brand": brand, "campaign_name": label}


def _parse_iso(ts):
    if not ts or not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _elapsed_s(start_ts, end_ts):
    t0, t1 = _parse_iso(start_ts), _parse_iso(end_ts)
    if t0 is None or t1 is None:
        return None
    sec = (t1 - t0).total_seconds()
    return round(sec, 1) if sec >= 0 else None


def _confusion_to_kpi(c, exact=None):
    if not c or not c.get("n"):
        return _kpi_summary(0, 0, 0, 0,
                            exact_correct=(exact or {}).get("correct") if exact else None,
                            exact_n=(exact or {}).get("n") if exact else None)
    return _kpi_summary(
        c.get("tp") or 0, c.get("fp") or 0, c.get("fn") or 0, c.get("tn") or 0,
        runs=1,
        accs=[c.get("accuracy")] if c.get("accuracy") is not None else [],
        recalls=[c.get("recall")] if c.get("recall") is not None else [],
        exact_correct=(exact or {}).get("correct") if exact else None,
        exact_n=(exact or {}).get("n") if exact else None,
    )


def _run_metrics_payload(raw_metrics):
    """Normalize per-run confusion metrics with cac_outcome -> expected_verdict fallback and blank-is-not-zero."""
    if not raw_metrics:
        return None
    cac_kpis = _confusion_to_kpi(raw_metrics.get("cac_outcome"))
    exp_kpis = _confusion_to_kpi(raw_metrics.get("expected_scale"), exact=raw_metrics.get("expected_verdict"))
    metric_source = "cac_outcome" if cac_kpis["n"] > 0 else ("expected_verdict" if exp_kpis["n"] > 0 else None)
    if metric_source is None:
        return None
    primary = cac_kpis if metric_source == "cac_outcome" else exp_kpis
    return {
        "metric_source": metric_source,
        "n": primary["n"],
        "tp": primary["tp"], "fp": primary["fp"], "fn": primary["fn"], "tn": primary["tn"],
        "accuracy": primary["accuracy"],
        "precision": primary["precision"],
        "recall": primary["recall"],
        "f1": primary["f1"],
        "false_scale": primary["false_scale"],
        "false_scale_rate": primary["false_scale_rate"],
        "winners_caught": primary["winners_caught"],
        "winners": primary["winners"],
        "winners_caught_rate": primary["winners_caught_rate"],
        "cac_outcome": cac_kpis,
        "expected_verdict": exp_kpis,
        "expected_scale": raw_metrics.get("expected_scale"),
    }


def _spread_stats(vals):
    xs = [x for x in vals if x is not None]
    if not xs:
        return None, None, None
    return _mean(xs), min(xs), max(xs)


def _extend_kpi_spread(base, per_run):
    """Add mean/min/max across eligible runs for Accuracy, Recall, Precision, F1, False SCALE, Winners Caught."""
    fields = (
        ("accuracy", "accuracy"),
        ("recall", "recall"),
        ("precision", "precision"),
        ("f1", "f1"),
        ("false_scale", "false_scale"),
        ("winners_caught", "winners_caught"),
    )
    out = dict(base)
    for src_key, dst_key in fields:
        m, lo, hi = _spread_stats([r.get(src_key) for r in per_run])
        out[f"mean_{dst_key}"] = m
        out[f"min_{dst_key}"] = lo
        out[f"max_{dst_key}"] = hi
    return out


def _run_mean_per_video_s(timing):
    e2e = (timing or {}).get("end_to_end")
    return e2e.get("mean_s") if isinstance(e2e, dict) else None


def _duration_summary(runs):
    """Null-safe AI execution duration aggregates across run rows (blank is not zero)."""
    ds = [r["duration_s"] for r in runs if r.get("duration_s") is not None]
    pvs = [r["mean_per_video_s"] for r in runs if r.get("mean_per_video_s") is not None]
    return {
        "timed_runs": len(ds),
        "mean_duration_s": round(sum(ds) / len(ds), 1) if ds else None,
        "min_duration_s": round(min(ds), 1) if ds else None,
        "max_duration_s": round(max(ds), 1) if ds else None,
        "mean_per_video_s": round(sum(pvs) / len(pvs), 1) if pvs else None,
    }


def _aggregate_eval_rows(run_entries):
    """Aggregate summary KPIs, AI duration stats, and human baseline across [(run_row, raw_human), ...]."""
    runs_total = len(run_entries)
    runs_evaluated = 0
    videos_scored = 0
    mixed_runs = 0

    cac_tp = cac_fp = cac_fn = cac_tn = cac_runs = 0
    exp_tp = exp_fp = exp_fn = exp_tn = exp_runs = 0
    exact_correct = exact_n = 0
    cac_per_run, exp_per_run = [], []
    human_by_sid = {}

    for r, raw_h in run_entries:
        videos_scored += r.get("videos_scored") or 0
        if r.get("mixed"):
            mixed_runs += 1
        m = r.get("metrics")
        if not m:
            continue
        runs_evaluated += 1
        if raw_h is not None and r["session_id"] not in human_by_sid:
            human_by_sid[r["session_id"]] = raw_h
        c = m.get("cac_outcome") or {}
        if c.get("n"):
            cac_tp += c.get("tp") or 0
            cac_fp += c.get("fp") or 0
            cac_fn += c.get("fn") or 0
            cac_tn += c.get("tn") or 0
            cac_runs += 1
            cac_per_run.append(c)
        x = m.get("expected_verdict") or {}
        if x.get("n"):
            exp_tp += x.get("tp") or 0
            exp_fp += x.get("fp") or 0
            exp_fn += x.get("fn") or 0
            exp_tn += x.get("tn") or 0
            exp_runs += 1
            exp_per_run.append(x)
            if x.get("exact_n"):
                exact_correct += x.get("exact_correct") or 0
                exact_n += x.get("exact_n") or 0

    cac_kpis = _extend_kpi_spread(
        _kpi_summary(cac_tp, cac_fp, cac_fn, cac_tn, runs=cac_runs,
                     accs=[c.get("accuracy") for c in cac_per_run],
                     recalls=[c.get("recall") for c in cac_per_run]),
        cac_per_run,
    )
    exp_kpis = _extend_kpi_spread(
        _kpi_summary(exp_tp, exp_fp, exp_fn, exp_tn, runs=exp_runs,
                     accs=[x.get("accuracy") for x in exp_per_run],
                     recalls=[x.get("recall") for x in exp_per_run],
                     exact_correct=exact_correct, exact_n=exact_n),
        exp_per_run,
    )
    metric_source = "cac_outcome" if cac_kpis["n"] > 0 else ("expected_verdict" if exp_kpis["n"] > 0 else None)
    primary = cac_kpis if metric_source == "cac_outcome" else (
        exp_kpis if metric_source == "expected_verdict" else _extend_kpi_spread(_kpi_summary(0, 0, 0, 0), [])
    )
    dur_stats = _duration_summary([r for r, _ in run_entries])
    return {
        "metric_source": metric_source,
        "runs_total": runs_total,
        "runs_evaluated": runs_evaluated,
        "videos_scored": videos_scored,
        "mixed_runs": mixed_runs,
        **dur_stats,
        "n": primary["n"],
        "runs": primary["runs"],
        "tp": primary["tp"], "fp": primary["fp"], "fn": primary["fn"], "tn": primary["tn"],
        "accuracy": primary["accuracy"],
        "precision": primary["precision"],
        "recall": primary["recall"],
        "f1": primary["f1"],
        "false_scale": primary["false_scale"],
        "false_scale_rate": primary["false_scale_rate"],
        "winners_caught": primary["winners_caught"],
        "winners": primary["winners"],
        "winners_caught_rate": primary["winners_caught_rate"],
        "mean_accuracy": primary["mean_accuracy"],
        "min_accuracy": primary["min_accuracy"],
        "max_accuracy": primary["max_accuracy"],
        "mean_recall": primary["mean_recall"],
        "min_recall": primary["min_recall"],
        "max_recall": primary["max_recall"],
        "mean_precision": primary["mean_precision"],
        "min_precision": primary["min_precision"],
        "max_precision": primary["max_precision"],
        "mean_f1": primary["mean_f1"],
        "min_f1": primary["min_f1"],
        "max_f1": primary["max_f1"],
        "mean_false_scale": primary["mean_false_scale"],
        "min_false_scale": primary["min_false_scale"],
        "max_false_scale": primary["max_false_scale"],
        "mean_winners_caught": primary["mean_winners_caught"],
        "min_winners_caught": primary["min_winners_caught"],
        "max_winners_caught": primary["max_winners_caught"],
        "cac_outcome": cac_kpis,
        "expected_verdict": exp_kpis,
        "human": _aggregate_human(list(human_by_sid.values()), metric_source),
    }


def _cache_load_saved():
    """Once per process: the results saved in Postgres (Docker stack). Without a database the cache is memory only."""
    global _eval_saved_loaded
    with _eval_cache_lock:
        if _eval_saved_loaded:
            return
        _eval_saved_loaded = True
        if not store.enabled():
            return
        try:
            for key, sig, entry in store.eval_cache_load():
                _eval_cache.setdefault(tuple(json.loads(key)), {"sig": sig, "entry": json.loads(entry)})
        except Exception as e:                               # only a cache: compute instead
            log.warning("saved evaluations not loaded (%s)", type(e).__name__)


def _cache_get(key, sig):
    _cache_load_saved()
    with _eval_cache_lock:
        hit = _eval_cache.get(key)
        if hit is not None and hit["sig"] == sig:
            return copy.deepcopy(hit["entry"])
    return None


def _cache_put(key, sig, entry):
    with _eval_cache_lock:
        if len(_eval_cache) >= _EVAL_CACHE_MAX and key not in _eval_cache:
            _eval_cache.pop(next(iter(_eval_cache)), None)
        _eval_cache[key] = {"sig": sig, "entry": copy.deepcopy(entry)}
    if store.enabled():
        try:
            store.eval_cache_put(json.dumps(key), sig, json.dumps(entry, ensure_ascii=False))
        except Exception as e:
            log.warning("evaluation not saved (%s)", type(e).__name__)


@lru_cache(maxsize=1)
def _code_sig():
    """Changes with the app's code, so a result computed by older code is never reused."""
    h = hashlib.sha256()
    for p in sorted((config.ROOT / "app").glob("*.py")):
        h.update(p.name.encode() + p.read_bytes())
    return h.hexdigest()


def session_sig(folder, *more):
    """Signature of everything an evaluation of this session can depend on: every file in its folder except the
    extracted frames (name, size, and mtime for data files), the files in `more`, the prompt library, the default
    model and the app's code. Media mtimes are left out: a restore changes them (app/store.py)."""
    found, todo = [], [str(folder)]
    while todo:
        try:
            with os.scandir(todo.pop()) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        if e.name != "frames":
                            todo.append(e.path)
                    elif not e.name.endswith(".tmp"):
                        st = e.stat()
                        media = e.name.endswith((".mp4", ".wav", ".jpg", ".png"))
                        found.append((e.path, st.st_size, None if media else st.st_mtime_ns))
        except FileNotFoundError:                            # changed while listing: the next call sees the new state
            continue
    found.sort(key=lambda x: x[0])
    parts = (found, [_stat_sig(p) if p is not None else None for p in more], _prompt_lib_sig(),
             config.default_llm(), _code_sig())
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def _eval_full_session_entry(sid, live):
    """Read-only evaluation of one full session/collection run under uploads/<sid>/, using mtime cache.

    Returns a list of (run_row, raw_human) entries, one per prompt that has answers in the session: the run's own
    prompt first (run_id "full:<sid>:<n>"), then the P5 baseline scored alongside it and any other P6-family version
    cached on the session's model (run_id "full:<sid>:<n>:<prompt_id>", "companion": true, no timing of its own).
    None when the session has no run."""
    folder = config.UPLOADS / sid
    sj = _session_json(sid) or {}
    if _is_soft_deleted(sj):
        return None
    col_meta, col_file, col_deleted = _live_collection_meta(sj)
    if col_deleted:
        return None

    is_live = bool(live["running"] and live.get("session_id") == sid)
    cache_key = (str(config.UPLOADS.resolve()), "full", sid)
    sig = session_sig(folder, col_file)
    if not is_live:
        cached = _cache_get(cache_key, sig)
        if cached is not None:
            return cached or None                            # []: looked at before, nothing to evaluate

    rec = sj.get("run") if isinstance(sj.get("run"), dict) else None
    if rec is None:
        runs_dir = folder / "runs"
        has_scores = (folder / "videos.csv").is_file() and runs_dir.is_dir() and (
            any(runs_dir.glob("*/score_p6*.json")) or any(runs_dir.glob("*/llm/*/score_p6*.json"))
        )
        if not has_scores:
            return None
        from . import runs as runs_mod
        ingest.load_inputs.cache_clear()
        with config.pinned(so.session_paths(sid)):
            rec = runs_mod.infer()
        if rec is None:
            if not is_live:
                _cache_put(cache_key, sig, [])
            return None

    ingest.load_inputs.cache_clear()
    camp = _campaign_info(sid, sj, col_meta)
    prompt_id = rec.get("prompt_id") or pv.active()
    locked = evaluate.is_ground_truth_locked(folder)
    choice = config.resolve_llm(sj.get("llm"))
    default_provider = rec.get("provider") or choice.get("provider")
    default_model = rec.get("model") or choice.get("model")
    rec_mixed = bool(rec.get("mixed"))
    rec_providers = pipeline.run_providers(rec)

    raw_metrics = None
    raw_human = None
    why = None
    pt = None
    scored = rec.get("scored")
    providers = list(rec_providers)
    models = [default_model] if default_model else []
    mixed = rec_mixed or len(providers) > 1
    extras = []

    with config.pinned(so.session_paths(sid)):
        videos_list = list(ingest.load_inputs()[0])
        videos_total = rec.get("videos") if rec.get("videos") is not None else len(videos_list)
        if locked:
            try:
                ev = evaluate.run(run_missing=False, prompt_id=prompt_id)
                scored = ev["prompt_info"]["scored"]
                providers = list(ev.get("providers") or []) or list(rec_providers)
                models = sorted({r["model"] for r in ev["videos"] if r.get("model")}) or models
                mixed = bool(ev.get("mixed")) or rec_mixed or len(providers) > 1
                va = ev["verdict_accuracy"]["P6 multimodal, after rule guard"]
                clf = ev["classification"]
                exp_scale = clf["expected_verdict"]["all"]["P6 multimodal"]
                cac_out = clf["cac_outcome"]["all"]["P6 multimodal"]
                if scored == 0 or (exp_scale["n"] == 0 and cac_out["n"] == 0):
                    why = "no videos scored" if scored == 0 else "no answered video has ground truth"
                else:
                    raw_metrics = {
                        "expected_verdict": {"correct": va["correct"], "n": va["n"], "accuracy": va["accuracy"]},
                        "expected_scale": exp_scale,
                        "cac_outcome": cac_out,
                    }
                    raw_human = so.human_baseline(sid)
                pt = ev.get("pipeline_timing")
                extras = _companion_variants(ev, prompt_id, videos_list, locked=True)
            except (KeyError, ValueError, OSError, so.ScoreOnlyError) as err:
                scored = scored or 0
                why = str(err)
                pt = evaluate.pipeline_timing(videos_list, [])
        else:
            if scored is None:
                try:
                    stage = pv.stage(prompt_id)
                    scored = sum(pipeline.stage_path(v, stage, rec) is not None for v in videos_list)
                except (KeyError, ValueError, OSError):
                    scored = 0
            why = "ground truth not locked"
            pt = evaluate.pipeline_timing(videos_list, [])
            extras = _companion_variants(None, prompt_id, videos_list, locked=False)

    wall_s = _elapsed_s(rec.get("started_at"), rec.get("finished_at"))
    e2e_total = ((pt or {}).get("end_to_end") or {}).get("total_s")
    duration_s = wall_s if wall_s is not None else e2e_total
    timing = (
        {"wall_s": wall_s, "end_to_end": (pt or {}).get("end_to_end"), "stages": (pt or {}).get("stages")}
        if (pt is not None or wall_s is not None) else None
    )
    status = "running" if is_live else (rec.get("status") or "done")
    stop_reason = _reason(rec) if status in ("partial", "stopped") else None
    run_n = rec.get("n") or 1
    metrics = _run_metrics_payload(raw_metrics)
    human_summary = _aggregate_human([raw_human], metrics["metric_source"] if metrics else None) if raw_human else None

    run_row = {
        "run_id": f"full:{sid}:{run_n}",
        "session_id": sid,
        "session_name": sj.get("name") or sid,
        "collection_id": col_meta["id"] if col_meta else None,
        "collection_name": col_meta["name"] if col_meta else None,
        "run_index": (col_meta or {}).get("index") or run_n,
        "run_n": run_n,
        "bulk_job_id": rec.get("job_id"),
        "mode": "full",
        "inferred": bool(rec.get("inferred")),
        "prompt_id": prompt_id,
        "provider": default_provider,
        "model": default_model,
        "mixed": bool(mixed),
        "providers": sorted(set(providers)),
        "models": sorted(set(models)),
        "status": status,
        "stop_reason": stop_reason,
        "started_at": rec.get("started_at"),
        "finished_at": rec.get("finished_at"),
        "updated_at": rec.get("finished_at") or rec.get("interrupted_at") or rec.get("started_at") or sj.get("updated_at"),
        "duration_s": duration_s,
        "mean_per_video_s": _run_mean_per_video_s(timing),
        "timing": timing,
        "videos_total": videos_total,
        "videos_scored": scored or 0,
        "ground_truth_locked": locked,
        "metrics": metrics,
        "human": human_summary,
        "why": why,
        **camp,
    }
    entries = [(run_row, raw_human)]
    for x in extras:
        x_metrics = _run_metrics_payload(x["raw_metrics"])
        x_human = raw_human if x["raw_metrics"] else None
        entries.append((dict(
            run_row,
            run_id=f"{run_row['run_id']}:{x['prompt_id']}",
            companion=True,
            prompt_id=x["prompt_id"],
            provider=x["provider"],
            model=x["model"],
            mixed=False,
            providers=[x["provider"]] if x["provider"] else [],
            models=[x["model"]] if x["model"] else [],
            status="done" if x["scored"] >= (videos_total or 0) else "partial",
            stop_reason=None,
            duration_s=None,
            mean_per_video_s=None,
            timing=None,
            videos_scored=x["scored"],
            metrics=x_metrics,
            human=_aggregate_human([x_human], x_metrics["metric_source"] if x_metrics else None) if x_human else None,
            why=x["why"],
        ), x_human))
    if not is_live:
        _cache_put(cache_key, sig, entries)
    return entries


def _companion_variants(ev, run_prompt, videos, locked):
    """The other prompts with answers in the pinned session, besides the run's own: the P5 baseline (read from the
    run prompt's evaluation `ev`, it is scored next to every run) and each other P6-family version cached on the
    session's model. [{prompt_id, scored, raw_metrics, why, provider, model}]. Read only, never calls a model."""
    llm = config.llm_choice()
    out = []
    if locked and ev is not None:
        p5_scored = sum(1 for r in ev["videos"] if r.get("p5_final") is not None)
        if p5_scored:
            out.append(_variant_from_eval(ev, pv.BASELINE, p5_scored, "P5 text-only, after rule guard",
                                          "P5 text-only", llm))
    else:
        p5_scored = sum(pipeline.load(v, pv.stage(pv.BASELINE)) is not None for v in videos)
        if p5_scored:
            out.append({"prompt_id": pv.BASELINE, "scored": p5_scored, "raw_metrics": None,
                        "why": "ground truth not locked", "provider": llm["provider"], "model": llm["model"]})
    for v in pv.listing()["versions"]:
        pid = v["id"]
        if pid in (pv.BASELINE, run_prompt):
            continue
        n = sum(pipeline._exists(vid, pv.stage(pid)) for vid in videos)
        if not n:
            continue
        if not locked:
            out.append({"prompt_id": pid, "scored": n, "raw_metrics": None, "why": "ground truth not locked",
                        "provider": llm["provider"], "model": llm["model"]})
            continue
        try:
            ev2 = evaluate.run(run_missing=False, prompt_id=pid)
        except (KeyError, ValueError, OSError) as err:
            out.append({"prompt_id": pid, "scored": n, "raw_metrics": None, "why": str(err),
                        "provider": llm["provider"], "model": llm["model"]})
            continue
        out.append(_variant_from_eval(ev2, pid, ev2["prompt_info"]["scored"], "P6 multimodal, after rule guard",
                                      "P6 multimodal", llm))
    return out


def _variant_from_eval(ev, pid, scored, va_key, clf_key, llm):
    va = ev["verdict_accuracy"][va_key]
    clf = ev["classification"]
    exp_scale = clf["expected_verdict"]["all"][clf_key]
    cac_out = clf["cac_outcome"]["all"][clf_key]
    raw = why = None
    if scored == 0 or (exp_scale["n"] == 0 and cac_out["n"] == 0):
        why = "no videos scored" if scored == 0 else "no answered video has ground truth"
    else:
        raw = {"expected_verdict": {"correct": va["correct"], "n": va["n"], "accuracy": va["accuracy"]},
               "expected_scale": exp_scale, "cac_outcome": cac_out}
    return {"prompt_id": pid, "scored": scored, "raw_metrics": raw, "why": why,
            "provider": llm["provider"], "model": llm["model"]}


def _eval_score_only_entry(job, job_file, sid, ent, live):
    """Read-only evaluation of one session inside a score_only bulk job, using mtime cache."""
    folder = config.UPLOADS / sid
    if not (config.DATASET_ID_RE.match(sid or "") and folder.is_dir()):
        return None
    sj = _session_json(sid) or {}
    if _is_soft_deleted(sj):
        return None
    col_meta, col_file, col_deleted = _live_collection_meta(sj)
    if col_deleted:
        return None

    job_id = job.get("job_id")
    if not config.DATASET_ID_RE.match(job_id or ""):
        return None
    is_live = bool(live["running"] and (live.get("bulk") or {}).get("job_id") == job_id)
    ans_path = so.answers_path(job_id, sid)
    cache_key = (str(config.UPLOADS.resolve()), "score_only", job_id, sid)
    sig = session_sig(folder, col_file, job_file, ans_path)
    if not is_live:
        cached = _cache_get(cache_key, sig)
        if cached is not None:
            return cached

    ingest.load_inputs.cache_clear()
    camp = _campaign_info(sid, sj, col_meta)
    settings = job.get("settings") or {}
    ev, raw_human = _evaluate_score_only_session(job_id, sid)
    metrics = _run_metrics_payload(ev.get("metrics"))
    human_summary = _aggregate_human([raw_human], metrics["metric_source"] if metrics else None) if raw_human else None
    providers = list(ev.get("providers") or []) or ([settings["provider"]] if settings.get("provider") else [])
    models = list(ev.get("models") or []) or ([settings["model"]] if settings.get("model") else [])
    mixed = bool(ev.get("mixed")) or len(providers) > 1

    answers = so.read_answers(ans_path)
    ans_times = [a.get("at") for a in answers if a.get("at")]
    first_at = min(ans_times) if ans_times else job.get("started_at")
    last_at = max(ans_times) if ans_times else job.get("finished_at")
    wall_s = (
        _elapsed_s(first_at, last_at) if len(ans_times) >= 2
        else (_elapsed_s(job.get("started_at"), job.get("finished_at")) if len(job.get("sessions") or {}) == 1 else None)
    )
    timing = {"wall_s": wall_s, "end_to_end": {"n": ev.get("answered") or 0, "total_s": wall_s}} if wall_s is not None else None

    ent_status = ent.get("status") or job.get("status") or "done"
    if is_live and job.get("current_session") == sid:
        ent_status = "running"
    passes = job.get("passes") or []
    stop_reason = _reason(job, (passes[-1] if passes else {}).get("started_at")) if ent_status in ("partial", "stopped") else None

    videos_total = ent.get("videos")
    if videos_total is None:
        try:
            videos_total = len(_session_videos(sid))
        except Exception:
            videos_total = ev.get("answered") or 0

    run_row = {
        "run_id": f"score_only:{job_id}:{sid}",
        "session_id": sid,
        "session_name": sj.get("name") or sid,
        "collection_id": col_meta["id"] if col_meta else None,
        "collection_name": col_meta["name"] if col_meta else None,
        "run_index": (col_meta or {}).get("index"),
        "run_n": None,
        "bulk_job_id": job_id,
        "mode": "score_only",
        "inferred": False,
        "prompt_id": settings.get("prompt_id"),
        "provider": settings.get("provider") or (providers[0] if providers else None),
        "model": settings.get("model") or (models[0] if models else None),
        "mixed": bool(mixed),
        "providers": sorted(set(providers)),
        "models": sorted(set(models)),
        "status": ent_status,
        "stop_reason": stop_reason,
        "started_at": first_at,
        "finished_at": last_at,
        "updated_at": last_at or job.get("finished_at") or job.get("interrupted_at") or job.get("started_at") or job.get("created_at"),
        "duration_s": wall_s,
        "mean_per_video_s": _run_mean_per_video_s(timing),
        "timing": timing,
        "videos_total": videos_total,
        "videos_scored": ev.get("answered") or 0,
        "ground_truth_locked": bool(ev.get("ground_truth_locked")),
        "metrics": metrics,
        "human": human_summary,
        "why": ev.get("why"),
        **camp,
    }
    entry = (run_row, raw_human)
    if not is_live:
        _cache_put(cache_key, sig, entry)
    return entry


def _matches_eval_filters(r, campaign, collection_id, prompt_id, model, mode, status):
    if mode and mode != "all" and r.get("mode") != mode:
        return False
    if collection_id:
        if r.get("collection_id") != collection_id.strip():
            return False
    if prompt_id:
        if r.get("prompt_id") != prompt_id.strip():
            return False
    if status:
        sq = status.strip().lower()
        rs = (r.get("status") or "").lower()
        if sq == "stopped":
            if rs not in ("stopped", "partial"):
                return False
        elif rs != sq:
            return False
    if campaign:
        cq = campaign.strip().lower()
        hay = [r.get("campaign_name"), r.get("campaign_id"), r.get("brand"), r.get("collection_id"),
               r.get("collection_name"), r.get("session_id"), r.get("session_name")]
        if not any(cq in str(x).lower() for x in hay if x):
            return False
    if model:
        mq = model.strip().lower()
        hay = [r.get("provider"), *(r.get("providers") or []), r.get("model"), *(r.get("models") or []),
               f"{r.get('provider') or ''} / {r.get('model') or ''}"]
        if not any(mq in str(x).lower() for x in hay if x):
            return False
    return True


def all_evaluations(campaign=None, collection_id=None, prompt_id=None, model=None, mode="all", status=None,
                    page=1, limit=25):
    """Strictly read-only aggregator of all full pipeline sessions/collection runs and score_only bulk job runs,
    grouped by campaign with summary KPIs, provider/model breakdown (excluding mixed=True runs), filters,
    mtime-checked in-memory summary caching, and campaign pagination. Never writes or calls a model."""
    mode = (mode or "all").strip()
    if mode not in ("all", "full", "score_only"):
        raise ValueError(f"mode must be one of all, full, score_only (got {mode!r})")
    page = int(page)
    limit = int(limit)
    if page < 1:
        raise ValueError("page must be >= 1")
    if limit < 1 or limit > 200:
        raise ValueError("limit must be between 1 and 200")

    live = snapshot()
    all_entries = []

    if config.UPLOADS.is_dir():
        for d in sorted(config.UPLOADS.iterdir()):
            if not (d.is_dir() and config.DATASET_ID_RE.match(d.name)):
                continue
            entries = _eval_full_session_entry(d.name, live)
            if entries:
                all_entries.extend(entries)

    broot = bulk_root()
    if broot.is_dir():
        for jf in sorted(broot.glob(f"*/{JOB_FILE}"), reverse=True):
            try:
                job = json.loads(jf.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if (job.get("settings") or {}).get("mode") != "score_only":
                continue
            for sid, ent in (job.get("sessions") or {}).items():
                entry = _eval_score_only_entry(job, jf, sid, ent or {}, live)
                if entry is not None:
                    all_entries.append(entry)

    col_map = {}
    for r, _ in all_entries:
        if r.get("collection_id"):
            col_map.setdefault(r["collection_id"], r.get("collection_name") or r["collection_id"])
    available_filters = {
        "prompts": sorted({r["prompt_id"] for r, _ in all_entries if r.get("prompt_id")}),
        "providers": sorted({p for r, _ in all_entries for p in ([r.get("provider")] + (r.get("providers") or [])) if p}),
        "models": sorted({m for r, _ in all_entries for m in ([r.get("model")] + (r.get("models") or [])) if m}),
        "collections": [{"id": k, "name": v} for k, v in sorted(col_map.items(), key=lambda kv: (kv[1].lower(), kv[0]))],
        "statuses": sorted({r["status"] for r, _ in all_entries if r.get("status")}),
        "modes": ["full", "score_only"],
    }

    filtered = [
        (r, h) for r, h in all_entries
        if _matches_eval_filters(r, campaign, collection_id, prompt_id, model, mode, status)
    ]

    grouped = {}
    for r, h in filtered:
        grouped.setdefault(r["campaign_key"], []).append((r, h))

    campaigns_list = []
    for key, entries in grouped.items():
        entries.sort(
            key=lambda e: (e[0].get("updated_at") or "", e[0].get("started_at") or "",
                           e[0].get("run_index") or 0, e[0].get("run_id") or ""),
            reverse=True,
        )
        first = entries[0][0]
        camp_summary = _aggregate_eval_rows(entries)
        campaigns_list.append({
            "campaign_key": key,
            "campaign_id": first["campaign_id"],
            "brand": first["brand"],
            "campaign_name": first["campaign_name"],
            "collection_ids": sorted({r["collection_id"] for r, _ in entries if r.get("collection_id")}),
            "session_ids": sorted({r["session_id"] for r, _ in entries}),
            "runs_total": len(entries),
            "runs_evaluated": camp_summary["runs_evaluated"],
            "videos_scored": camp_summary["videos_scored"],
            "mixed_runs": camp_summary["mixed_runs"],
            "providers": sorted({p for r, _ in entries for p in (r.get("providers") or []) if p}),
            "models": sorted({m for r, _ in entries for m in (r.get("models") or []) if m}),
            "prompts": sorted({r["prompt_id"] for r, _ in entries if r.get("prompt_id")}),
            "modes": sorted({r["mode"] for r, _ in entries if r.get("mode")}),
            "statuses": sorted({r["status"] for r, _ in entries if r.get("status")}),
            "latest_at": max((r.get("updated_at") or "" for r, _ in entries), default=""),
            "summary": camp_summary,
            "runs": [r for r, _ in entries],
        })

    campaigns_list.sort(key=lambda c: c["campaign_name"].lower())
    campaigns_list.sort(key=lambda c: c["latest_at"], reverse=True)

    summary = _aggregate_eval_rows(filtered)
    by_llm_groups = {}
    for r, h in filtered:
        if r.get("mixed"):
            continue
        prov = r.get("provider") or (r["providers"][0] if len(r.get("providers") or []) == 1 else None)
        mod = r.get("model") or (r["models"][0] if len(r.get("models") or []) == 1 else None)
        if prov and mod:
            by_llm_groups.setdefault((prov, mod), []).append((r, h))
    by_llm = {
        f"{prov} / {mod}": {"provider": prov, "model": mod, **_aggregate_eval_rows(ents)}
        for (prov, mod), ents in sorted(by_llm_groups.items())
    }
    mixed_runs = [r["run_id"] for r, _ in filtered if r.get("mixed")]

    total_campaigns = len(campaigns_list)
    total_runs = len(filtered)
    total_pages = math.ceil(total_campaigns / limit) if total_campaigns else 0
    start = (page - 1) * limit
    paged = campaigns_list[start:start + limit]

    return {
        "campaigns": paged,
        "summary": summary,
        "by_llm": by_llm,
        "mixed_runs": mixed_runs,
        "filters": {
            "campaign": campaign,
            "collection_id": collection_id,
            "prompt_id": prompt_id,
            "model": model,
            "mode": mode,
            "status": status,
        },
        "available_filters": available_filters,
        "pagination": {
            "page": page,
            "limit": limit,
            "total_campaigns": total_campaigns,
            "total_pages": total_pages,
            "total_runs": total_runs,
            "has_next": page < total_pages,
            "has_prev": page > 1 and total_pages > 0,
        },
        "page": page,
        "limit": limit,
        "total_campaigns": total_campaigns,
        "total_pages": total_pages,
        "total_runs": total_runs,
    }
