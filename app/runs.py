"""Runs: one pipeline execution with a fixed (prompt version, provider, model), recorded on the session.

Start pipeline on a session with no completed run runs in place and records the run in session.json under
"run". On a session that already has a completed run it creates a new child session (a collection child;
the original becomes run 001 of an auto-created parent) and runs there. A run that did not finish
(some videos failed, or the server stopped) is resumed in place with the same prompt and model.

A child starts honest: it copies the dataset, clips, keyframes and transcripts, and the locked ground truth, but
no score caches, iterations, recaps, timings, review sheets or decisions. Vision features are reused only when
the new run's provider + model are the same as the run it branches from (vision does not depend on the prompt).
Views (video list, card, Evaluation) default to the session's own run prompt; the Dataset tab's prompt selector
only chooses the prompt of the NEXT run. A session saved before runs were recorded is inferred on read from its
score caches and never rewritten by that.

Passes and mixed runs (FEAT-019). Every run record keeps "passes": one entry per execution of that run
({provider, model, started_at, finished_at, videos, started_by}; videos = the ones whose answer this pass produced),
plus "video_provider" ({video_id: provider} of every video with an answer) and "mixed" (true when the passes used more
than one provider). A plain run has one pass per start/resume, all on one provider, mixed false. A mixed run comes only
from run_for_session(allow_switch=True): an unfinished run resumed with the same prompt (id + text SHA-256) and the
same model id on another provider (e.g. claude-opus-5-5 on claude_code and on anthropic) keeps its run number and gets a
pass on the new provider; only videos with no answer from any pass of the run call the new provider, and the finished
vision features are copied across provider slugs (vision does not depend on the prompt; score answers are never copied).
"provider" / "model" of such a record are the LATEST pass's, and the session's "llm" follows that pass; readers of a run's
caches must resolve each video through pipeline.video_choice / stage_path / load_run, never through "provider".
"""

import json
import shutil
import threading
import uuid
from datetime import datetime, timezone

from . import collection, config, dataset, ingest, jobs, pipeline
from . import prompt_versions as pv
from . import score_only as so


class Conflict(Exception):
    """The request is valid but the state refuses it (HTTP 409)."""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _session_file(sid):
    return config.UPLOADS / sid / dataset.SESSION_FILE


def _read(sid):
    return json.loads(_session_file(sid).read_text(encoding="utf-8"))


def _patch(sid, fn):
    """Atomic read-modify-write of one session.json."""
    p = _session_file(sid)
    s = json.loads(p.read_text(encoding="utf-8"))
    fn(s)
    tmp = p.with_name(f"{p.name}.{uuid.uuid4().hex[:8]}.tmp")        # unique per write: concurrent writers never share a temp file
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def infer():
    """A run read off the open session's score caches (the model it is set to): the prompt that scored the most
    videos, the active one on a tie. None when nothing was scored. Never written."""
    videos = list(ingest.load_inputs()[0])
    llm = config.llm_choice()
    best = None
    for v in pv.listing()["versions"]:
        if v["id"] == pv.BASELINE:
            continue
        n = sum(pipeline._exists(vid, pv.stage(v["id"])) for vid in videos)
        if n and (best is None or n > best[1] or (n == best[1] and v["id"] == pv.active())):
            best = (v["id"], n)
    if best is None:
        return None
    return {"n": 1, "prompt_id": best[0], "provider": llm["provider"], "model": llm["model"],
            "status": "done" if best[1] == len(videos) else "partial", "scored": best[1], "videos": len(videos),
            "errors": None, "inferred": True}


def current():
    """The open session's run: the recorded one, else an inferred one, else None."""
    if config.DATA is None:
        return None
    s = json.loads((config.DATA / dataset.SESSION_FILE).read_text(encoding="utf-8"))
    return s.get("run") or infer()


def view_prompt():
    """The prompt the open session's views default to: its run's, if that version still exists; else None (active)."""
    try:
        r = current()
        if r and r.get("prompt_id"):
            pv.get(r["prompt_id"])
            return r["prompt_id"]
    except (KeyError, ValueError, OSError):
        pass
    return None


_start_lock = threading.Lock()         # one Start at a time: running check -> child creation -> job start


def _completed(run):
    return bool(run) and run.get("status") == "done"


def _same_setup(run, pid, llm):
    return bool(run) and (run.get("prompt_id"), run.get("provider"), run.get("model")) == (pid, llm["provider"], llm["model"])


def _label(pid, llm):
    return f"{pid} on {llm['provider']} / {llm['model']}"


def _siblings():
    """[(index, session id, run record)] of the open session's collection, recorded runs only."""
    s = json.loads((config.DATA / dataset.SESSION_FILE).read_text(encoding="utf-8"))
    mark = collection.live_mark(s)                             # an orphan marker (parent deleted) counts as no collection
    if not mark:
        return [(1, s["id"], s.get("run"))] if s.get("run") else []
    return collection.run_records(mark["id"])


def plan(prompt_id=None):
    """What Start pipeline would do, with the text of its confirm dialog. No model call, nothing written."""
    if config.DATA is None:
        raise ValueError("open a campaign first")
    if prompt_id == pv.BASELINE:
        raise ValueError("P5 is scored in an iteration, not in a pipeline run")
    pid = prompt_id or pv.active()
    pv.get(pid)                                                # KeyError for an unknown id
    llm = config.llm_choice()
    run = current()
    n_videos = len(ingest.load_inputs()[0])
    out = {"prompt_id": pid, "provider": llm["provider"], "model": llm["model"], "videos": n_videos, "run": run,
           "vision_reuse": False, "repeat_of": []}
    what = _label(pid, llm)
    if run is None:
        out |= {"action": "first", "next_n": 1, "button": "Start first run",
                "message": f"Start the first run of this session with {what}. This makes model calls for {n_videos} videos "
                           f"(vision and scoring)."}
    elif not _completed(run):
        old = _label(run["prompt_id"], run)
        if _same_setup(run, pid, llm):
            out |= {"action": "resume", "next_n": run.get("n", 1), "button": f"Resume run {run.get('n', 1):03d}",
                    "message": f"Run {run.get('n', 1):03d} ({old}) did not finish: {run.get('scored')} of {run.get('videos')} videos "
                               f"scored. Resume it in place? Videos already scored are reused; the rest make model calls."}
        else:
            nxt = collection_next(run)
            out |= {"action": "ask", "next_n": nxt, "button": "Start pipeline",
                    "message_resume": f"Run {run.get('n', 1):03d} ({old}) did not finish. Resume it with {old}? "
                                      f"(Cancel to see the other option.)",
                    "message_child": f"Create run {nxt:03d} with {what} instead, leaving the unfinished run as it is?"}
    else:
        nxt = collection_next(run)
        reuse = run.get("provider") == llm["provider"] and run.get("model") == llm["model"]
        same = [i for i, _, r in _siblings() if _same_setup(r, pid, llm)]
        out |= {"action": "child", "next_n": nxt, "vision_reuse": reuse, "repeat_of": same,
                "button": f"Create run {nxt:03d} and start",
                "message": f"This session already has a completed run ({_label(run['prompt_id'], run)}). Create run {nxt:03d} "
                           f"with {what}? It copies the dataset, clips and ground truth, not earlier scores or reviews. "
                           + ("Vision features are reused (same model): only scoring makes model calls."
                              if reuse else f"Vision is re-run on the new model: model calls for {n_videos} videos (vision and scoring).")
                           + (f" Same prompt and model as run {', '.join(f'{i:03d}' for i in same)}: a repeat run." if same else "")}
    return out


def collection_next(run):
    """The index the next child of this session's collection gets (2 when it is not in one yet)."""
    s = json.loads((config.DATA / dataset.SESSION_FILE).read_text(encoding="utf-8"))
    mark = collection.live_mark(s)                             # parent deleted: Start makes a new parent, this is run 001
    return collection.next_index(mark["id"]) if mark else 2


def _record(pid, llm, n_videos, extra, mode="full"):
    """A new run record (status running). extra: n, vision_reused, repeat_of, started_by ({"user_id", "role"} or None),
    job_id (the bulk job that ran it; recorded only when given)."""
    by = extra.get("started_by") or {}
    return {"n": extra["n"], "prompt_id": pid, "prompt_sha256": pv.get(pid)["sha256"], "provider": llm["provider"],
            "model": llm["model"], "mode": mode, "started_at": _now(), "finished_at": None, "status": "running", "scored": 0,
            "videos": n_videos, "errors": 0, "vision_reused": extra.get("vision_reused", False),
            "repeat_of": extra.get("repeat_of", []), "started_by": by.get("user_id"), "started_by_role": by.get("role"),
            **({"job_id": extra["job_id"]} if extra.get("job_id") else {})}


def _cached_score(vid, pid, choice):
    """choice's cached answer for (vid, pid) made from pid's current text and carrying a verdict, else None.
    Reads the current (pinned) session's runs/; no model call."""
    p = pipeline.stage_file(config.RUNS, vid, pv.stage(pid), choice)
    if p is None:
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return None
    if d.get("prompt_sha256") not in (None, pv.get(pid)["sha256"]) or not d.get("verdict"):
        return None
    return d


def _resumable(prev, pid, n):
    """prev (the session's recorded run) is the unfinished run being resumed in place as run n with pid."""
    return (isinstance(prev, dict) and not prev.get("inferred") and not _completed(prev)
            and prev.get("prompt_id") == pid and prev.get("n", 1) == n)


def _add_pass(rec, prev, videos, pid):
    """Give the new record `rec` its passes / video_provider / mixed. prev: the run resumed in place (its passes and
    provenance carry over), or None. A record from before passes were kept becomes one pass read off its caches."""
    passes, owner = [], {}
    if prev and prev.get("passes"):
        passes = [dict(x, videos=list(x.get("videos") or [])) for x in prev["passes"]]
        owner = dict(prev.get("video_provider") or {})
    elif prev and prev.get("provider"):
        ch = {"provider": prev["provider"], "model": prev.get("model")}
        vs = [v for v in videos if _cached_score(v, pid, ch)]
        passes = [{"provider": prev["provider"], "model": prev.get("model"), "started_at": prev.get("started_at"),
                   "finished_at": prev.get("finished_at"), "videos": vs, "started_by": prev.get("started_by")}]
        owner = {v: prev["provider"] for v in vs}
    passes.append({"provider": rec["provider"], "model": rec["model"], "started_at": rec["started_at"],
                   "finished_at": None, "videos": [], "started_by": rec.get("started_by")})
    rec.update(passes=passes, video_provider=owner, mixed=len({x["provider"] for x in passes}) > 1)
    return rec


def _prior(rec, pid, videos):
    """{video_id: choice} of videos this run already has an answer for from ANOTHER provider than its latest pass
    (the recorded owner first, then every earlier pass's provider): read from there, never sent to the new provider.
    Repairs rec["video_provider"] for answers a crashed pass left unrecorded."""
    new = rec["provider"]
    owner = rec["video_provider"]
    earlier = [x["provider"] for x in rec["passes"][:-1]]
    out = {}
    for vid in videos:
        if owner.get(vid, new) == new and _cached_score(vid, pid, {"provider": new, "model": rec["model"]}):
            continue                                       # its own cache: pipeline.process reads it, no call
        for prov in dict.fromkeys(([owner[vid]] if vid in owner else []) + earlier):
            ch = {"provider": prov, "model": rec["model"]}
            if prov != new and _cached_score(vid, pid, ch):
                out[vid] = ch
                owner[vid] = prov
                break
    return out


def _credit(rec, vid, force=False):
    """The latest pass produced vid's answer (unless an earlier pass of the same provider already had it)."""
    prov, owner = rec["provider"], rec["video_provider"]
    if force or owner.get(vid) != prov:
        owner[vid] = prov
        cur = rec["passes"][-1]["videos"]
        if vid not in cur:
            cur.append(vid)


def _close_pass(rec):
    rec["passes"][-1]["finished_at"] = _now()


def _copy_features(run, llm, videos):
    """Copy each video's finished vision features (features.json) from an earlier pass's provider slug of the same model
    id to llm's slug, where llm has none yet. Score answers are never copied. Returns the video ids copied."""
    sources = [x["provider"] for x in run.get("passes") or []] or [run.get("provider")]
    out = []
    for vid in videos:
        if pipeline.stage_file(config.RUNS, vid, "features", llm):
            continue
        for prov in dict.fromkeys(p for p in sources if p and p != llm["provider"]):
            f = pipeline.stage_file(config.RUNS, vid, "features", {"provider": prov, "model": llm["model"]})
            if f:
                dst = config.RUNS / vid / "llm" / pipeline.llm_slug(llm) / "features.json"
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dst)
                out.append(vid)
                break
    return out


def _start_job(pid, force, extra):
    """Record the run (status running) and start the job in the open session. False when a job is running.
    extra["started_by"] ({"user_id", "role"} or None) is who pressed Start; recorded as started_by / started_by_role."""
    sid, llm = config.DATASET_ID, config.llm_choice()
    videos = list(ingest.load_inputs()[0])
    rec = _record(pid, llm, len(videos), extra)
    prev = _read(sid).get("run")
    _add_pass(rec, prev if _resumable(prev, pid, extra["n"]) else None, videos, pid)
    prior = {} if force else _prior(rec, pid, videos)          # a mixed run's answers from another provider: no call
    todo = [v for v in videos if v not in prior]

    def finish(job):
        vs = job.get("videos") or {}
        ok = [vid for vid, v in vs.items() if v.get("state") == "done" and v.get("verdict")]
        for vid in ok:
            _credit(rec, vid, force)
        _close_pass(rec)
        scored = len(ok) + len(prior)
        errors = sum(1 for v in vs.values() if v.get("state") == "error")
        done = scored == len(videos) and errors == 0 and not job.get("finish_error") and not job.get("stop_error")
        final = dict(rec, finished_at=_now(), scored=scored, errors=errors, status="done" if done else "partial")
        if job.get("stop_error"):                              # the job stopped: no further video was started
            final.update(stop_error=job["stop_error"], resets_at=job.get("resets_at"))
        _patch(sid, lambda s: s.__setitem__("run", final))

    def restore(s):
        s.pop("run", None) if prev is None else s.__setitem__("run", prev)
    _patch(sid, lambda s: s.__setitem__("run", rec))
    try:
        started = jobs.start(todo, force=force, prompt_id=pid, on_finish=finish)
    except BaseException:
        _patch(sid, restore)
        raise
    if not started:
        _patch(sid, restore)                                   # no "running" record for a job that never began
        return False
    return rec


def start(prompt_id=None, force=False, mode="auto", started_by=None):
    """Start the pipeline per plan(). Returns {"session_id", "created_child", "run"} after the job has started.
    A second Start while one is in progress gets a Conflict (one lock covers the check, the child and the job start).
    started_by: {"user_id", "role"} of the logged-in user, recorded on the run (None: no login)."""
    if not _start_lock.acquire(blocking=False):
        raise Conflict("a start is already in progress")
    try:
        return _start(prompt_id, force, mode, started_by)
    finally:
        _start_lock.release()


def _start(prompt_id, force, mode, started_by=None):
    p = plan(prompt_id)
    if jobs.running():
        raise Conflict("the pipeline is already running")
    pid, run, act = p["prompt_id"], p["run"], p["action"]
    if act == "ask" and mode == "auto":
        raise Conflict("this session has an unfinished run with another prompt or model: choose to resume it or create a new run")
    if mode == "child" and run is None:
        raise Conflict("there is no run to branch from yet")
    if mode == "resume" and (run is None or _completed(run)):
        raise Conflict("there is no unfinished run to resume")
    if mode == "child" or (mode == "auto" and act == "child"):
        return _start_child(p, force, started_by)
    if mode == "resume" and act == "ask":                      # resume with the unfinished run's own prompt and model
        pid = run["prompt_id"]
        dataset.set_llm({"provider": run["provider"], "model": run["model"]})
    n = (run or {}).get("n", 1) if act in ("resume", "ask") else 1
    rec = _start_job(pid, force, {"n": n, "started_by": started_by})
    if not rec:
        raise Conflict("the pipeline is already running")
    return {"session_id": config.DATASET_ID, "created_child": False, "run": rec}


def _start_child(p, force, started_by=None):
    src = config.DATASET_ID
    llm = config.llm_choice()
    run = p["run"]
    cid, made = collection.ensure_for(src)
    child = None
    prev_llm = _read(src).get("llm")
    try:
        keep = llm if (run.get("provider"), run.get("model")) == (llm["provider"], llm["model"]) else None
        child, index = collection.add_run(cid, src, keep)
        if run.get("provider") and not run.get("inferred"):    # the source stays on the model its run used
            _patch(src, lambda s: s.__setitem__("llm", {"provider": run["provider"], "model": run["model"]}))
        dataset._activate(child)
        rec = _start_job(p["prompt_id"], force, {"n": index, "vision_reused": bool(keep), "repeat_of": p["repeat_of"],
                                                    "started_by": started_by})
        if not rec:
            raise Conflict("the pipeline is already running")
    except BaseException:
        dataset._activate(src)
        _patch(src, lambda s: s.pop("llm", None) if prev_llm is None else s.__setitem__("llm", prev_llm))   # undo the model reset
        if child:
            collection.remove_run(cid, child)
        if made:
            collection.discard_if_empty(cid)
        raise
    return {"session_id": child, "created_child": True, "run": rec}


# ---------------------------------------------------------------- session-pinned runs (bulk jobs, FEAT-018)
#
# run_for_session() runs a full pipeline run for any saved session without opening it: every read and write goes
# through config.pinned(<that session's paths>) the way a jobs.py thread does, and dataset._activate is never called,
# so the open session (and whoever is looking at it) is untouched. It runs synchronously in the caller's thread;
# the caller (the bulk job runner) must already own the one-job slot (jobs.running() is True for its own job), so
# no Start pipeline / iteration can run beside it. It does not touch jobs._state: progress goes to `progress`.

MODES = ("full",)                      # score-only runs live in app/score_only.py and write no run record


def _session_run(sid):
    """(session.json, its run: recorded, else inferred, else None) of `sid`. Call inside pinned(sid's paths)."""
    s = _read(sid)
    return s, (s.get("run") or infer())


def _set_session_llm(sid, llm):
    _patch(sid, lambda s: s.__setitem__("llm", {"provider": llm["provider"], "model": llm["model"]}))


def _can_switch(run, pid, llm):
    """An unfinished recorded run with the same prompt (id + text SHA-256) and the same model id on another provider:
    run_for_session(allow_switch=True) resumes it in place as a mixed run."""
    return (bool(run) and not run.get("inferred") and not _completed(run) and run.get("prompt_id") == pid
            and run.get("prompt_sha256") == pv.get(pid)["sha256"] and run.get("model") == llm["model"]
            and run.get("provider") != llm["provider"])


def run_for_session(sid, prompt_id, provider, model, started_by=None, force=False, mode="full", cancel=None,
                    progress=None, job_id=None, allow_switch=False):
    """One full pipeline run of session `sid` with (prompt_id, provider, model), pinned to that session.
    Returns {"session_id", "created_child", "run"}: the session that was run (sid, or the new child) and its final
    run record (status "done", or "partial" when a video failed or the run was cancelled).

    Same choice as Start pipeline, without asking:
      - no run yet                          -> runs in place, run 001;
      - unfinished run, same prompt + model -> resumes it in place (scored videos come from the cache);
      - unfinished run, same prompt + model id, other provider, allow_switch=True
                                            -> resumes it in place as a MIXED run (same n, a new pass on `provider`,
                                               features copied across provider slugs, scores never copied; only
                                               videos with no answer from any pass of the run call `provider`);
      - unfinished run, other prompt/model  -> a new child run (the unfinished run is left as it is); also the
                                               same-model provider switch when allow_switch is False (the default);
      - completed run                       -> a new child run (collection.ensure_for / add_run); vision features are
                                               copied only when provider + model equal those of the run it branches from.
    The run record carries mode and started_by / started_by_role ({"user_id", "role"} of who started the bulk job).
    The session that runs is switched to (provider, model) in its session.json "llm" (for a mixed run: the latest
    pass's); the source of a child is not. The open session (config.DATASET_ID, its session.json) is never changed.
    Every record gets passes / video_provider / mixed (module docstring); a resume in place carries them over.

    cancel: optional zero-argument callable, checked before the run starts and before each video. Once it returns
    true no further video is started (the one in progress always finishes, its caches are kept); the record is
    written with status "partial" and cancelled=True, so the next run_for_session with the same setup resumes it.
    Cancelled before anything was written: returns None and creates nothing.
    A STOP_ERRORS error (score_only.stop_error: dead key, no permission / credit, rate or usage limit, provider
    unavailable) stops the run the same way: no further video starts, the record is "partial" with stop_error (the
    exception name) and resets_at (RateLimited epoch seconds, else None). A 529 overloaded stays a per-video error.
    progress: optional callable(video_id, fields) with fields like {"state": "scoring"} / {"state": "done",
    "verdict": ...} / {"state": "error", "error": ...[, "stop_error", "resets_at"]}, for the caller's own status (e.g. a bulk job's snapshot).
    It is called pinned to the session that runs, so config.DATASET_ID there names it (sid or the new child).
    job_id: the bulk job running it, recorded on the run record as "job_id".
    """
    if mode not in MODES:
        raise ValueError(f"mode {mode!r}: a pinned run is one of {', '.join(MODES)}")
    if prompt_id == pv.BASELINE:
        raise ValueError("P5 is scored in an iteration, not in a pipeline run")
    pv.get(prompt_id)                                          # KeyError for an unknown id
    if provider not in config.LLM_PROVIDERS:
        raise ValueError(f"unknown provider {provider!r}")
    llm = config.resolve_llm({"provider": provider, "model": model})
    if cancel and cancel():
        return None
    with config.pinned(config.session_paths(sid)):            # ValueError for an unknown session
        _, run = _session_run(sid)
    switch = allow_switch and _can_switch(run, prompt_id, llm)
    if run is None or switch or (not _completed(run) and _same_setup(run, prompt_id, llm)):
        n = (run or {}).get("n", 1)
        target, created, extra = sid, False, {"n": n, "started_by": started_by}
        with config.pinned(config.session_paths(sid)):
            if switch:
                videos = list(ingest.load_inputs()[0])
                extra["vision_reused"] = bool(_copy_features(run, llm, videos))
            if _resumable(run, prompt_id, n):
                extra["prev"] = run
            _set_session_llm(sid, llm)
    else:
        target, extra = _pinned_child(sid, run, prompt_id, llm, started_by)
        created = True
    extra["job_id"] = job_id
    with config.pinned(config.session_paths(target)):
        rec = _run_pinned(target, prompt_id, llm, force, mode, extra, cancel, progress)
    return {"session_id": target, "created_child": created, "run": rec}


def _pinned_child(src, run, pid, llm, started_by):
    """A new child run of `src` (pinned: never opened). Returns (child id, run-record extra). Undone on failure."""
    cid, made = collection.ensure_for(src)
    child = None
    try:
        keep = llm if (run.get("provider"), run.get("model")) == (llm["provider"], llm["model"]) else None
        child, index = collection.add_run(cid, src, keep)
        repeat = [i for i, c, r in collection.run_records(cid) if c != child and _same_setup(r, pid, llm)]
        with config.pinned(config.session_paths(child)):
            _set_session_llm(child, llm)
    except BaseException:
        if child:
            collection.remove_run(cid, child)
        if made:
            collection.discard_if_empty(cid)
        raise
    return child, {"n": index, "vision_reused": bool(keep), "repeat_of": repeat, "started_by": started_by}


def _run_pinned(sid, pid, llm, force, mode, extra, cancel, progress):
    """Record the run, process every video in this thread, then write the final record (always: never left running)."""
    note = progress or (lambda vid, fields: None)
    videos = list(ingest.load_inputs()[0])
    rec = _add_pass(_record(pid, llm, len(videos), extra, mode), extra.get("prev"), videos, pid)
    prior = {} if force else _prior(rec, pid, videos)          # answered on another provider of this run: no call
    _patch(sid, lambda s: s.__setitem__("run", rec))
    scored = errors = 0
    cancelled = False
    stop = None                                                # (name, resets_at) of a STOP_ERRORS error
    try:
        for vid in videos:
            if cancel and cancel():
                cancelled = True
                break
            try:
                if vid in prior:                               # read from the provider that scored it
                    verdict = (pipeline.load(vid, pv.stage(pid), prior[vid]) or {}).get("verdict")
                else:
                    pipeline.process(vid, force=force, progress=lambda step, vid=vid: note(vid, {"state": step}),
                                     prompt_id=pid)
                    verdict = (pipeline.load(vid, pv.stage(pid)) or {}).get("verdict")
                    if verdict:
                        _credit(rec, vid, force)
                scored += bool(verdict)
                note(vid, {"state": "done", "verdict": verdict})
            except Exception as e:                             # one bad video must not stop the rest...
                errors += 1
                name = so.stop_error(e)
                fields = {"state": "error", "error": f"{type(e).__name__}: {e}"}
                if name:                                       # ...unless every further call would fail too
                    stop = (name, getattr(e, "resets_at", None))
                    fields.update(stop_error=name, resets_at=stop[1])
                note(vid, fields)
                if stop:
                    break
    finally:
        _close_pass(rec)
        done = scored == len(videos) and errors == 0 and not cancelled and not stop
        final = dict(rec, finished_at=_now(), scored=scored, errors=errors, status="done" if done else "partial")
        if cancelled:
            final["cancelled"] = True
        if stop:
            final.update(stop_error=stop[0], resets_at=stop[1])
        _patch(sid, lambda s: s.__setitem__("run", final))
    return final


def recover_orphans():
    """Server startup: a run record still "running" has no job behind it any more (the process stopped mid-run), so it
    becomes "partial" (resumable by Start pipeline or a bulk job). The session of a job alive in this process is
    skipped. Returns the session ids changed."""
    live = jobs.snapshot()
    busy = live.get("session_id") if live.get("running") else None
    out = []
    for f in sorted(config.UPLOADS.iterdir()) if config.UPLOADS.is_dir() else []:
        if not (f.is_dir() and config.DATASET_ID_RE.match(f.name) and (f / dataset.SESSION_FILE).is_file()) or f.name == busy:
            continue
        try:
            run = _read(f.name).get("run")
        except (OSError, ValueError):
            continue
        if isinstance(run, dict) and run.get("status") == "running":
            _patch(f.name, lambda s: s.__setitem__("run", dict(s["run"], status="partial", interrupted_at=_now())))
            out.append(f.name)
    return out
