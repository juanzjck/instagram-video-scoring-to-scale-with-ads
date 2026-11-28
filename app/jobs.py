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
import json
import threading
import time
import uuid
from datetime import datetime, timezone

from . import config, ingest, llm, pipeline
from . import prompt_versions as pv
from . import score_only as so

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
#    passes: [{started_at, started_by}],
#    sessions: {sid: {status: pending|running|done|partial|error, videos, done, errors, done_videos, error,
#                     target_session, created_child, run_n (full) | answers_path (score_only)}}}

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


def _plan_full(sid, settings):
    """What a full bulk run does to one session (mirrors runs.run_for_session): action, model calls, disk."""
    from . import runs                                       # local: runs imports this module
    choice = {"provider": settings["provider"], "model": settings["model"]}
    stage = pv.stage(settings["prompt_id"])
    with config.pinned(so.session_paths(sid)):
        s = json.loads((config.DATA / "session.json").read_text(encoding="utf-8"))
        run = s.get("run") or runs.infer()
        videos = list(ingest.load_inputs()[0])
        has = {v: (pipeline.stage_file(config.RUNS, v, "features", choice) is not None,
                   pipeline.stage_file(config.RUNS, v, stage, choice) is not None) for v in videos}
    out = {"session_id": sid, "name": s.get("name"), "videos": len(videos), "run": run}
    if run is None or (not runs._completed(run) and runs._same_setup(run, settings["prompt_id"], choice)):
        out |= {"action": "first" if run is None else "resume", "vision_reused": False, "disk_bytes": 0,
                "vision_calls": sum(not f for f, _ in has.values()), "scoring_calls": sum(not c for _, c in has.values())}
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
                               cancel=_should_stop, progress=progress, job_id=job["job_id"])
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
                           on_video=on_video)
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


def start_bulk(session_ids, prompt_id, provider, model=None, mode="full", started_by=None, background=True):
    """Start a bulk job. Returns its job.json dict; False when a job (any kind) is running.
    ValueError for invalid settings (check_bulk); BulkMissingFeatures (score_only) before anything is written.
    started_by: {"user_id", "role"} of the admin; recorded on the job and on each full run."""
    st = check_bulk(session_ids, prompt_id, provider, model, mode)
    settings = {k: st[k] for k in ("session_ids", "prompt_id", "prompt_sha256", "provider", "model", "mode")}
    _require_features(settings, settings["session_ids"])
    if running():
        return False
    now = _now()
    job = {"job_id": _new_job_id(), "kind": "bulk", "settings": settings, "started_by": started_by, "created_at": now,
           "started_at": now, "finished_at": None, "status": "running", "cancelled": False, "stop_error": None,
           "resets_at": None, "current_session": None, "passes": [{"started_at": now, "started_by": started_by}],
           "sessions": {sid: {"status": "pending", "videos": st["videos"][sid], "done": 0, "errors": 0, "done_videos": [],
                              "error": None, "target_session": None, "created_child": False, "run_n": None,
                              "answers_path": None} for sid in settings["session_ids"]}}
    return _launch(job, st["videos"], started_by, background)


def resume_bulk(job_id, started_by=None, background=True):
    """Run a stopped job again (partial: cancelled, provider error or server restart). Sessions already done are
    skipped; score-only skips answered videos; a full run resumes its own run (cached videos make no call).
    KeyError for an unknown job; BulkConflict when it is complete or running; ValueError when its prompt or provider
    is gone; BulkMissingFeatures as start. Returns the job dict, False when another job is running."""
    job = read_job(job_id)
    live = snapshot()
    if live["running"] and (live.get("bulk") or {}).get("job_id") == job_id:
        raise BulkConflict(f"{job_id} is running")
    if job["status"] == "done":
        raise BulkConflict(f"{job_id} is complete; start a new job")
    s = job["settings"]
    st = check_bulk(s["session_ids"], s["prompt_id"], s["provider"], s["model"], s["mode"])
    if st["prompt_sha256"] != s["prompt_sha256"]:
        raise ValueError(f"prompt {s['prompt_id']} changed since the job started")
    todo = [sid for sid in s["session_ids"] if job["sessions"][sid]["status"] != "done"]
    _require_features(s, todo)
    if running():
        return False
    now = _now()
    job.update(status="running", finished_at=None, cancelled=False, stop_error=None, resets_at=None)
    job.setdefault("passes", []).append({"started_at": now, "started_by": started_by})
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
