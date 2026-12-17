"""Orchestrates steps 1-8 for one video and caches each stage as JSON under runs/<video_id>/.

Stages: preprocess.json -> features.json -> score_<prompt>.json for the active prompt version
(score_p6.json for the built-in P6, score_p6.2.json for version P6.2, ...; app/prompt_versions.py),
plus score_p5.json for evaluation.
A stage is recomputed only when its file is missing or force=True. The stages a model answers
(features and every score_*) live under runs/<video_id>/llm/<provider>--<model>/, so each model
keeps its own answers and switching models never reuses another model's output. timing.json keeps how many
seconds each stage took the last time it actually ran (a cached stage keeps its old time).
"""

import json
import re
import shutil
import time
from datetime import datetime, timezone

from . import flatten as fl
from . import auth, config, fetch, guard, ingest, media, scoring, vision
from . import prompt_versions as pv
from .config import NA
from .ingest import num, val


MODEL_STAGES = ("features", "score_p5", "score_p6")     # plus score_p6.<n> for prompt versions


def is_model_stage(stage):
    return stage == "features" or stage.startswith("score_")


def active_stage():
    """The score stage of the open session's active prompt version (what the review card shows)."""
    return pv.stage(pv.active())


def llm_slug(choice):
    """Folder name for one provider + model, e.g. "ollama--qwen2.5vl_7b"."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", f"{choice['provider']}--{choice['model'] or 'none'}")


def stage_file(runs, video_id, stage, choice):
    """Where a stage's JSON is read from, or None. Model stages look in the model's own folder;
    a file from before models were selectable (runs/<video_id>/<stage>.json) is still read when
    it was made by this same model - it is never written again."""
    if not is_model_stage(stage):
        p = runs / video_id / f"{stage}.json"
        return p if p.exists() else None
    p = runs / video_id / "llm" / llm_slug(choice) / f"{stage}.json"
    if p.exists():
        return p
    legacy = runs / video_id / f"{stage}.json"
    if legacy.exists() and _legacy_llm(legacy) == choice:
        return legacy
    return None


def _legacy_llm(p):
    try:
        data = json.loads(p.read_text(encoding="utf-8")) or {}
    except ValueError:
        return None
    u = data.get("usage") or data.get("_usage") or {}
    return {"provider": u.get("provider") or "anthropic", "model": u.get("model") or config.MODEL}


def _path(video_id, stage):
    """Where a stage is written for the current model."""
    if is_model_stage(stage):
        return config.RUNS / video_id / "llm" / llm_slug(config.llm_choice()) / f"{stage}.json"
    return config.RUNS / video_id / f"{stage}.json"


def _exists(video_id, stage):
    return stage_file(config.RUNS, video_id, stage, config.llm_choice()) is not None


def _recorded_run():
    """The current (pinned or open) session's recorded run, or None. Never inferred, never written."""
    if config.DATA is None:
        return None
    try:
        return json.loads((config.DATA / "session.json").read_text(encoding="utf-8")).get("run")
    except (OSError, ValueError):
        return None


def recorded_run():
    """The current (pinned or open) session's recorded run ({} when none). For readers that resolve many videos of one
    run through video_choice / load_run with the record read once."""
    return _recorded_run() or {}


def run_providers(run):
    """The providers whose answers a run's videos are read from: sorted, from run["video_provider"] of a mixed run,
    else [run["provider"]] ([] for no run)."""
    if not isinstance(run, dict):
        return []
    if run.get("mixed"):
        return sorted(set((run.get("video_provider") or {}).values()))
    return [run["provider"]] if run.get("provider") else []


def video_choice(video_id, run=None, stage=None, default=None):
    """{"provider", "model"} whose cached answers hold `video_id`'s result in `run` (a run record; default the current
    session's recorded run). A mixed run (app/runs.py, FEAT-019) answers per video from run["video_provider"] (the
    provider that scored it, with the run's model id) for its own score stage and for "features"; everything else,
    and every unmixed run, reads `default` (None: the session's model, config.llm_choice()), exactly as before.
    stage: the stage about to be read (None = the run's own score stage). A reader of another session's runs/ by
    path passes that session's run and its own default choice."""
    run = _recorded_run() if run is None else run
    if isinstance(run, dict) and run.get("mixed"):
        owner = (run.get("video_provider") or {}).get(video_id)
        own = run.get("prompt_id") and pv.stage(run["prompt_id"])
        if owner and (stage is None or stage in ("features", own)):
            return {"provider": owner, "model": run.get("model")}
    return default or config.llm_choice()


def stage_path(video_id, stage, run=None):
    """stage_file() of the current session's runs/ through video_choice(): where a run's cached stage for this video
    is read from, or None."""
    return stage_file(config.RUNS, video_id, stage, video_choice(video_id, run, stage))


def load_run(video_id, stage, run=None):
    """load() through video_choice(): a run's cached stage for this video, from the provider that scored it."""
    return load(video_id, stage, video_choice(video_id, run, stage))


def load(video_id, stage, choice=None):
    """A cached stage, or None. choice: whose model answers to read (default: the open session's model)."""
    p = stage_file(config.RUNS, video_id, stage, choice or config.llm_choice())
    if p is None:
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    if stage.startswith("score_"):           # verdicts follow the session's current thresholds
        try:
            data = scoring.reguard(data, _row(video_id)[0])
        except KeyError:
            pass
    return data


def _save(video_id, stage, data):
    p = _path(video_id, stage)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


TIMED_STAGES = ("download", "preprocess", "analyse", "score_p6", "score_p5")


def _timed(video_id, stage, fn):
    """Run one stage and record its wall-clock seconds in timing.json."""
    t0 = time.perf_counter()
    out = fn()
    t = load(video_id, "timing") or {}
    t[stage] = round(time.perf_counter() - t0, 2)
    t["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _save(video_id, "timing", t)
    return out


def invalidate(video_id):
    """Drop every cached stage of one video, e.g. after a new clip is uploaded."""
    for stage in ("preprocess", "features", "score_p6", "score_p5", "timing"):
        (config.RUNS / video_id / f"{stage}.json").unlink(missing_ok=True)
    shutil.rmtree(config.RUNS / video_id / "llm", ignore_errors=True)    # every model's answers


def _row(video_id):
    videos, comments = ingest.load_inputs()
    if video_id not in videos:
        raise KeyError(video_id)
    return videos[video_id], comments.get(video_id)


def summary(video_id, multimodal, choice=None):
    """flatten() output: six sections for P5, seven for P6 (with choice's vision features, default the session's model)."""
    row, comments = _row(video_id)
    content = None
    if multimodal:
        content = {"preprocess": load(video_id, "preprocess"), "features": load(video_id, "features", choice)}
    return fl.flatten(row, comments, content)


def run_p5(video_id, force=False):
    row, _ = _row(video_id)
    cached = None if force else load(video_id, "score_p5")
    return cached or _save(video_id, "score_p5", _timed(video_id, "score_p5",
                                                        lambda: scoring.score("P5", summary(video_id, False), row)))


def fetch_clip(video_id):
    """Download the video from its URL when it is not on disk yet. True if it downloaded."""
    url = ingest.video_url(video_id)
    if not url or ingest.clip_path(video_id):
        return False
    _timed(video_id, "download", lambda: fetch.download(url, ingest.downloaded_clip(video_id)))
    ingest.mark_downloaded(video_id, url)
    return True


def run_prompt(video_id, prompt_id, force=False):
    """Score one video with one P6-family prompt version (multimodal summary). A cached answer is
    reused only when it was made from this exact prompt text (its SHA-256 matches)."""
    row, _ = _row(video_id)
    v = pv.get(prompt_id)
    st = pv.stage(prompt_id)
    cached = None if force else load(video_id, st)
    if cached and cached.get("prompt_sha256") not in (None, v["sha256"]):
        cached = None
    if cached:
        return cached
    out = _timed(video_id, "score_p6", lambda: scoring.score(
        prompt_id, summary(video_id, True), row, template=None if v["builtin"] else v["text"]))
    pv.get(prompt_id)                    # KeyError when the version was deleted mid-run: leave no orphan cache
    return _save(video_id, st, out)


def analyse(video_id, force=False, progress=None):
    """Step 3 on its own: the vision features for the current model, from the cached preprocess.
    Raises KeyError when the video has not been preprocessed (this never runs Whisper)."""
    feats = None if force else load(video_id, "features")
    if feats is None:
        row, _ = _row(video_id)
        pre = load(video_id, "preprocess")
        if pre is None:
            raise KeyError(f"{video_id} has no preprocess.json yet")
        (progress or (lambda name: None))("analysing")
        feats = _save(video_id, "features", _timed(video_id, "analyse", lambda: vision.analyse(video_id, row, pre)) or {})
    return feats


def process(video_id, force=False, progress=None, prompt_id=None):
    """Fetch -> preprocess -> visual analysis -> merge -> P6 (the active version, or prompt_id) -> rule guard.
    Returns the card.

    `progress` is called with the name of each step as it starts.
    """
    step = progress or (lambda name: None)
    row, _ = _row(video_id)

    step("downloading")
    if fetch_clip(video_id):
        force = True                # a new video makes every cached stage stale

    pre = None if force else load(video_id, "preprocess")
    if pre is None:
        step("preprocessing")
        pre = _save(video_id, "preprocess", _timed(video_id, "preprocess", lambda: media.preprocess(video_id, row)))

    analyse(video_id, force=force, progress=step)

    step("scoring")
    run_prompt(video_id, prompt_id or pv.active(), force=force)
    return card(video_id, prompt_id)


def status(video_id, prompt_id=None):
    """Where a video stands. `scored` is about prompt_id's answer (default: the active version)."""
    from . import runs
    r = runs.current()
    run_pid = r.get("prompt_id") if (r and isinstance(r, dict)) else None
    view_pid = prompt_id or runs.view_prompt() or run_pid
    st = pv.stage(view_pid) if view_pid else active_stage()
    rec = r if isinstance(r, dict) and not r.get("inferred") else {}
    is_scored = (stage_path(video_id, st, rec) is not None
                 or stage_path(video_id, active_stage(), rec) is not None)
    return {
        "has_clip": ingest.clip_path(video_id) is not None,
        "source_url": ingest.video_url(video_id),
        "preprocessed": _exists(video_id, "preprocess"),
        "analysed": stage_path(video_id, "features", rec) is not None,
        "scored": is_scored,
        "seconds": seconds(video_id),
    }


def seconds(video_id):
    """End-to-end seconds the last full run of this video took (download + preprocess + analyse + P6), or None."""
    t = load(video_id, "timing") or {}
    if any(t.get(s) is None for s in ("preprocess", "analyse", "score_p6")):
        return None
    return round(sum(t.get(s) or 0 for s in ("download", "preprocess", "analyse", "score_p6")), 1)


def _spoken_summary(row, s):
    """Plain sentences for text-to-speech: no symbols, no markup."""
    if not s:
        return ""
    parts = [f"Video {row['video_id']} for {row.get('brand') or 'the brand'}.",
             f"Recommendation: {s['verdict'].replace('_', ' ').lower()}."]
    if s.get("score") is not None:
        parts.append(f"Score {s['score']} out of 100, plausible range {s['score_low']} to "
                     f"{s['score_high']}, confidence {(s.get('confidence') or 'unknown').lower()}.")
    if s.get("rule_override"):
        parts.append("A data rule overrode the model: " + "; ".join(s["rule_hits"]) + ".")
    for i, r in enumerate(s.get("reasons", []), 1):
        parts.append(f"Reason {i}. {r}")
    return " ".join(parts)


def _frame_url(video_id, file):
    """Frame files keep their names when a video is replaced, so the URL carries the file's
    mtime: otherwise the browser shows the previous video's frames from its cache."""
    if not file:
        return None
    p = config.RUNS / video_id / "frames" / file
    v = int(p.stat().st_mtime) if p.exists() else 0
    return auth.sign_media_url(f"/artifacts/{video_id}/frames/{file}?v={v}", config.DATASET_ID)


def card(video_id, prompt_id=None):
    """Everything the review card renders, in one payload. prompt_id shows that version's answer (default: the active one)."""
    row, comments = _row(video_id)
    pre = load(video_id, "preprocess") or {}
    run = _recorded_run() or {}                   # a mixed run reads each video from the provider that scored it
    feats = load_run(video_id, "features", run) or {}
    pid = prompt_id or pv.active()
    s = load_run(video_id, pv.stage(pid), run)
    if s and s.get("prompt_sha256") not in (None, pv.get(pid)["sha256"]):
        s = None                             # an answer made from another text under this id is not this version's
    d = fl.derived_metrics(row)

    clip = ingest.clip_path(video_id)
    comment_texts = [] if comments is None else [str(t) for t in comments["text"].tolist()]
    frames = feats.get("frames") or pre.get("frames") or []
    flags = guard.find_flags(pre.get("transcript"), frames, comment_texts)

    return {
        "video_id": video_id,
        "status": status(video_id),
        "caption": row.get("caption"),
        "brand": row.get("brand"),
        "brand_category": row.get("brand_category"),
        "creator": row.get("handle"),
        "hours_since_post": num(row.get("hours_since_post")),
        # ?v= so the browser does not replay a cached clip after the URL changes
        "video_url": auth.sign_media_url(f"/api/videos/{video_id}/clip?v={int(clip.stat().st_mtime)}", config.DATASET_ID)
                     if clip else None,
        "captions_url": auth.sign_media_url(f"/api/videos/{video_id}/captions.vtt", config.DATASET_ID)
                        if pre.get("transcript") else None,
        "media_source": pre.get("source"),
        "duration_s": pre.get("duration_s"),
        "language": pre.get("language"),
        "frames": [
            {"t_s": f.get("t_s"), "frame_id": f.get("frame_id"),
             "note": val(f.get("note")) or val(f.get("scene_description")),
             "on_screen_text": val(f.get("on_screen_text")),
             "flagged": guard.scan(f.get("on_screen_text")),
             "url": _frame_url(video_id, f.get("file"))}
            for f in frames
        ],
        "transcript": pre.get("transcript"),
        "features": {k: v for k, v in feats.items() if k not in ("frames", "_usage")} or None,
        "metrics": {
            "raw": {k: num(row.get(k)) for k in
                    ("reach", "views", "likes", "comments", "shares", "saved", "total_interactions")},
            "rates": d,
            "skip_rate_pct": num(row.get("skip_rate_pct")),
            "avg_watch_time_s": None if num(row.get("avg_watch_time_ms")) is None
                                else num(row.get("avg_watch_time_ms")) / 1000,
        },
        "score": s,
        "provider": video_choice(video_id, run, pv.stage(pid))["provider"] if s else None,   # who scored this answer
        "mixed": bool(run.get("mixed")),
        "prompt_id": prompt_id or pv.active(),
        "active_prompt": pv.active(),
        "injection_flags": flags,
        "spoken_summary": _spoken_summary(row, s),
        "text_summary": summary(video_id, False),      # the "without the card" view
        "na": NA,
    }


# What the blind card may carry: facts about the post, never anything a model wrote. An allow-list, so a field added to
# card() stays hidden until it is listed here. `status` is left out: it tells whether the AI has scored the video.
BLIND_CARD_FIELDS = ("video_id", "caption", "brand", "brand_category", "creator", "hours_since_post", "video_url",
                     "captions_url", "media_source", "duration_s", "language", "transcript", "metrics",
                     "text_summary", "na")
BLIND_FRAME_FIELDS = ("t_s", "frame_id", "url")           # not note / on_screen_text / flagged: the vision model's reading


def blind_card(video_id):
    """The review card for blind manual review: only the allow-listed facts of card(). The AI keys older readers of
    this payload look up are present and always None."""
    c = card(video_id)
    return {**{k: c.get(k) for k in BLIND_CARD_FIELDS},
            "frames": [{k: f.get(k) for k in BLIND_FRAME_FIELDS} for f in c.get("frames") or []],
            **dict.fromkeys(("score", "prompt_id", "active_prompt", "spoken_summary", "features")),
            "mode": "blind"}


def captions_vtt(video_id):
    """The transcript as WebVTT, for the player's captions track."""
    def ts(t):
        return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{t % 60:06.3f}"

    pre = load(video_id, "preprocess") or {}
    out = ["WEBVTT", ""]
    for s in pre.get("transcript") or []:
        out += [f"{ts(s['start_s'])} --> {ts(max(s['end_s'], s['start_s'] + 0.5))}", s["text"], ""]
    return "\n".join(out)
