"""Score-only: re-run just the P6-family scoring on a session's cached inputs, with no session copies.

The prompt input is the pipeline's own: pipeline.summary() (flatten() + `=== CONTENT FEATURES ===` from the
session's cached features.json for this model — preferring the chosen provider's folder and falling back read-only
to another provider's folder with the same model id when `reuse_vision` is enabled; the injection guard redacts
inside flatten()), scored by scoring.score() (every call through app/llm.py, no sampling parameters, the rule guard
applied in code after the model answers with the model's verdict kept alongside).

Strict: nothing is computed but the scoring call. No fetch, preprocess, Whisper, ffmpeg or vision call is ever
made; a video without a cached preprocess.json or same-model features.json stops the whole session with
MissingFeatures (listing the videos) before any model call. P5 is refused (it is the fixed baseline).

A session is only read, pinned with config.pinned (the open session is never switched): its score caches and run
record are not touched, and nothing is copied across provider folders. Answers go to
uploads/_bulk/<job_id>/<session_id>/answers.jsonl, one line per call (with `features_provider` provenance); a
rerun skips the videos already answered and retries failed ones. Evaluation (evaluate_answers) measures the
final verdicts against the session's locked ground truth through evaluate.py, the only module that opens answer
keys. Used by the bulk job runner (app/jobs.py) and scripts/score_only.py.
"""

import hashlib
import json
from datetime import datetime, timezone

from . import config, evaluate, guard, llm, pipeline, scoring
from . import prompt_versions as pv

BULK = "_bulk"
ANSWERS = "answers.jsonl"
# Every further call would fail too: the runner stops starting new ones. llm maps Anthropic 401 / 403 / no credit
# to ProviderAuthError and 429 to RateLimited; the raw SDK names cover other providers (openai uses the same ones).
# A 529 overloaded (OverloadedError) or other 5xx is not here: it is a per-video error and the run goes on.
STOP_ERRORS = ("RateLimited", "RateLimitError", "ProviderUnavailable", "ProviderAuthError", "VisionUnsupported",
               "AuthenticationError", "PermissionDeniedError")
SETTINGS = ("prompt_id", "prompt_sha256", "provider", "model")
_FIELDS = ("score", "score_low", "score_high", "confidence", "rule_override", "rule_hits", "reasons", "usage",
           "raw_output")


def stop_error(e):
    """The STOP_ERRORS name of exception `e` (every further call would fail too), or None for a per-video error."""
    name = type(e).__name__
    if name in STOP_ERRORS or isinstance(e, (llm.ProviderUnavailable, llm.VisionUnsupported, llm.RateLimited)):
        return name
    return None


class ScoreOnlyError(ValueError):
    """A score-only request that cannot run as asked (bad prompt, provider, session, or answers file)."""


class PromptRefused(ScoreOnlyError):
    """P5, an unknown prompt id, or a prompt that is not P6-family."""


class MissingFeatures(ScoreOnlyError):
    """Some videos lack a cached preprocess.json or features.json for the chosen provider + model.
    .videos lists them; nothing was sent to a model."""

    def __init__(self, videos, choice, session_id=None):
        self.videos, self.choice, self.session_id = list(videos), dict(choice), session_id
        where = f" in session {session_id}" if session_id else ""
        super().__init__(f"no cached preprocess / vision features for {choice['provider']} / {choice['model']}{where} "
                         f"for {', '.join(self.videos)}: run the full pipeline on it first")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- settings

def prompt_version(prompt_id):
    """The library entry of a P6-family prompt. PromptRefused for P5, unknown ids and non-multimodal prompts."""
    if prompt_id == pv.BASELINE:
        raise PromptRefused("P5 is the baseline; pick a P6-family version")
    try:
        v = pv.get(prompt_id)
    except KeyError:
        raise PromptRefused(f"unknown prompt version {prompt_id!r}") from None
    if not v.get("multimodal"):
        raise PromptRefused(f"{prompt_id} is not a P6-family prompt")
    return v


def llm_choice(provider, model=None):
    """{"provider", "model"}; model defaults to the provider's default. ScoreOnlyError for an unknown provider."""
    if provider not in config.LLM_PROVIDERS:
        raise ScoreOnlyError(f"unknown provider {provider!r}")
    return {"provider": provider, "model": model or config.DEFAULT_MODELS.get(provider)}


def session_paths(session_id):
    """A session's folders as a config.pinned() dict, without activating it and without creating anything."""
    if not config.DATASET_ID_RE.match(session_id or "") or not (config.UPLOADS / session_id).is_dir():
        raise ScoreOnlyError(f"unknown session {session_id!r}")
    data = (config.UPLOADS / session_id).resolve()
    runs = data / "runs"
    return dict(DATASET_ID=session_id, DATA=data, MEDIA=data / "media", RUNS=runs, DECISIONS_LOG=runs / "decisions.jsonl")


def answers_path(job_id, session_id):
    """uploads/_bulk/<job_id>/<session_id>/answers.jsonl (not created)."""
    for name, x in (("job id", job_id), ("session id", session_id)):
        if not config.DATASET_ID_RE.match(x or ""):
            raise ScoreOnlyError(f"bad {name} {x!r}")
    return config.UPLOADS / BULK / job_id / session_id / ANSWERS


def _videos():
    return list(pipeline.ingest.load_inputs()[0])


# ---------------------------------------------------------------- inputs (under the caller's pinned session)

def _feature_providers(video_id, choice, prefer=()):
    """Candidate providers for same-model features of `choice`: choice's provider first, then `prefer`, then sorted
    known providers and any `<provider>--*` folder under runs/<video_id>/llm/."""
    seen = []

    def add(p):
        if p and p not in seen:
            seen.append(p)

    add(choice.get("provider"))
    if not choice.get("model"):
        return seen
    for p in prefer or ():
        add(p)
    for p in sorted(config.LLM_PROVIDERS):
        add(p)
    llm_dir = config.RUNS / video_id / "llm" if config.RUNS is not None else None
    if llm_dir is not None and llm_dir.is_dir():
        for d in sorted(llm_dir.iterdir()):
            if d.is_dir() and "--" in d.name:
                add(d.name.split("--", 1)[0])
    return seen


def features_for(video_id, choice, prefer=(), reuse_vision=True):
    """(features_dict, source_provider) for `video_id` and `choice`'s model under the current pinned session,
    or (None, None). Reads `choice["provider"]`'s folder first; when `reuse_vision` is True, falls back read-only
    to another provider's folder with the SAME model id (`prefer`, then sorted). Never copies or writes anything."""
    if config.RUNS is None:
        return None, None
    cands = _feature_providers(video_id, choice, prefer) if reuse_vision else [choice.get("provider")]
    for prov in cands:
        if not prov:
            continue
        p = pipeline.stage_file(config.RUNS, video_id, "features", {"provider": prov, "model": choice.get("model")})
        if p is not None:
            data = json.loads(p.read_text(encoding="utf-8"))
            if data is not None:
                return data, prov
    return None, None


def _missing(videos, choice, prefer=(), reuse_vision=True):
    return [v for v in videos if pipeline.load(v, "preprocess") is None
            or features_for(v, choice, prefer=prefer, reuse_vision=reuse_vision)[0] is None]


def missing_features(session_id, provider, model=None, prefer=(), reuse_vision=True):
    """Video ids of a session that lack a cached preprocess.json or same-model features.json (under any provider
    when `reuse_vision` is True), so score-only cannot run them. Reads only; for the bulk plan."""
    choice = llm_choice(provider, model)
    with config.pinned(session_paths(session_id)):
        return _missing(_videos(), choice, prefer=prefer, reuse_vision=reuse_vision)


def inspect_features(session_id, provider, model=None, video_ids=None, prefer=(), reuse_vision=True):
    """Read-only feature availability for one session: {"missing": [video ids], "reused_from": [providers]}.
    `reused_from` lists sorted providers != `provider` whose same-model features are read for non-missing videos."""
    choice = llm_choice(provider, model)
    with config.pinned(session_paths(session_id)):
        vids = _videos() if video_ids is None else list(video_ids)
        missing, reused = [], set()
        for v in vids:
            pre = pipeline.load(v, "preprocess")
            feats, src = features_for(v, choice, prefer=prefer, reuse_vision=reuse_vision)
            if pre is None or feats is None:
                missing.append(v)
            elif src and src != choice["provider"]:
                reused.add(src)
    return {"missing": missing, "reused_from": sorted(reused)}


def build_inputs(videos, choice, with_p5=False, session_id=None, prefer=(), reuse_vision=True):
    """Per video, under the current (pinned) session: the row (for the rule guard), the exact P6 (and P5) prompt
    input, the injection guard's flag count and `features_provider`. MissingFeatures before anything else when a
    cache is missing."""
    missing = _missing(videos, choice, prefer=prefer, reuse_vision=reuse_vision)
    if missing:
        raise MissingFeatures(missing, choice, session_id)
    out = {}
    for vid in videos:
        row, comments = pipeline._row(vid)
        pre = pipeline.load(vid, "preprocess")
        feats, feat_prov = features_for(vid, choice, prefer=prefer, reuse_vision=reuse_vision)
        feat_choice = {"provider": feat_prov, "model": choice.get("model")}
        texts = [] if comments is None else [str(t) for t in comments["text"].tolist()]
        out[vid] = {"row": row, "p6": pipeline.summary(vid, True, choice=feat_choice),
                    "p5": pipeline.summary(vid, False) if with_p5 else None,
                    "injection_flags": len(guard.find_flags(pre.get("transcript"), feats.get("frames") or pre.get("frames"), texts)),
                    "features_provider": feat_prov}
    return out


def score_input(prompt_id, v, inp, choice, kind="p6"):
    """One scoring call on a build_inputs() entry: scoring.score (llm.py, rule guard). kind "p5" scores the baseline
    (scripts/score_only.py --with-p5 only)."""
    if kind == "p6":
        return scoring.score(prompt_id, inp["p6"], inp["row"], template=None if v["builtin"] else v["text"], choice=choice)
    return scoring.score(pv.BASELINE, inp["p5"], inp["row"], choice=choice)


# ---------------------------------------------------------------- answers.jsonl

def read_answers(path):
    """Every record of an answers.jsonl ([] when missing); a line cut by a crash is skipped (that call is redone)."""
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _append(path, rec):
    path.parent.mkdir(parents=True, exist_ok=True)
    cut = path.is_file() and path.stat().st_size and not path.read_bytes().endswith(b"\n")
    with path.open("a", encoding="utf-8") as f:   # a line cut by a crash must not swallow this record
        f.write(("\n" if cut else "") + json.dumps(rec, ensure_ascii=False) + "\n")


def latest(answers):
    """video_id -> its done record when there is one, else its last attempt."""
    out = {}
    for a in answers:
        vid = a.get("video_id")
        if out.get(vid, {}).get("status") != "done":
            out[vid] = a
    return out


def done_videos(job_id, session_id):
    """Video ids already answered (status done) in this job for this session."""
    return {v for v, a in latest(read_answers(answers_path(job_id, session_id))).items() if a.get("status") == "done"}


def score_session(job_id, session_id, prompt_id, provider, model=None, video_ids=None, should_stop=None, on_video=None,
                  allow_switch=False, prefer=()):
    """Score one session's videos with one P6-family prompt on (provider, model), appending to its answers.jsonl.

    Never switches the open session (config.pinned) and never writes under the session folder. Videos already
    answered in this job are skipped. Before any model call: PromptRefused, ScoreOnlyError (unknown provider /
    session, no videos, answers file made with other settings) or MissingFeatures. A failed call is recorded and
    the next video goes on; an error named in STOP_ERRORS (rate / usage limit, provider unavailable) stops new
    calls. should_stop() is checked between videos (cancel); on_video(video_id, record) after each call.
    allow_switch (a bulk job resumed on another provider, FEAT-019): the answers file may hold lines of another
    provider with the same prompt (id + text) and model id; every line records its own provider. Same-model vision
    features may be read from another provider's folder (`features_for`, `prefer` first then sorted) without copying;
    every line records `features_provider` (the folder the features were read from).

    Returns {"session_id", "path", "planned", "made", "done", "errors", "skipped", "stopped", "stop_error",
    "resets_at", "cancelled", "vision_reused_from"}; "stopped" is True when a STOP_ERRORS error or a cancel ended it
    early; resets_at is the RateLimited reset time (epoch seconds) when known, else None.
    """
    v = prompt_version(prompt_id)
    choice = llm_choice(provider, model)
    path = answers_path(job_id, session_id)
    settings = {"prompt_id": prompt_id, "prompt_sha256": v["sha256"], **choice}
    old = read_answers(path)
    other = sorted({k for a in old for k in SETTINGS if a.get(k) != settings[k] and not (allow_switch and k == "provider")})
    if other:
        raise ScoreOnlyError(f"{path} was scored with another {', '.join(other)}; use another job")
    pref = tuple(dict.fromkeys([*(prefer or ()), *(a.get("provider") for a in old if a.get("provider"))]))
    with config.pinned(session_paths(session_id)):
        videos = _videos()
        if not videos:
            raise ScoreOnlyError(f"session {session_id} has no videos")
        if video_ids is not None:
            unknown = [x for x in video_ids if x not in videos]
            if unknown:
                raise ScoreOnlyError(f"session {session_id} has no video(s) {', '.join(unknown)}")
            wanted = set(video_ids)
            videos = [x for x in videos if x in wanted]
        done = {x for x, a in latest(old).items() if a.get("status") == "done"}
        todo = [x for x in videos if x not in done]
        inputs = build_inputs(todo, choice, session_id=session_id, prefer=pref, reuse_vision=True)
        res = {"session_id": session_id, "path": str(path), "planned": len(todo), "made": 0, "done": 0, "errors": 0,
               "skipped": len(videos) - len(todo), "stopped": False, "stop_error": None, "resets_at": None,
               "cancelled": False, "vision_reused_from": []}
        reused_from = set()
        for vid in todo:
            if should_stop and should_stop():
                res.update(stopped=True, cancelled=True)
                break
            feat_prov = inputs[vid]["features_provider"]
            if feat_prov and feat_prov != choice["provider"]:
                reused_from.add(feat_prov)
            rec = {"session_id": session_id, "video_id": vid, "at": _now(), **settings,
                   "features_provider": feat_prov,
                   "input_sha256": _sha(inputs[vid]["p6"]), "injection_flags": inputs[vid]["injection_flags"]}
            try:
                out = score_input(prompt_id, v, inputs[vid], choice)
                rec.update(status="done", error=None, model_verdict=out.get("model_verdict"),
                           final_verdict=out.get("verdict"), **{k: out.get(k) for k in _FIELDS},
                           scored_prompt_sha256=out.get("prompt_sha256"))
                res["done"] += 1
            except Exception as e:                    # recorded; retried by the next run of this job
                name = type(e).__name__
                rec.update(status="error", error=f"{name}: {e}", model_verdict=None, final_verdict=None)
                res["errors"] += 1
                if stop_error(e):
                    res.update(stopped=True, stop_error=name, resets_at=getattr(e, "resets_at", None))
            _append(path, rec)
            res["made"] += 1
            if on_video:
                on_video(vid, rec)
            if res["stop_error"]:
                break
        res["vision_reused_from"] = sorted(reused_from)
    return res


# ---------------------------------------------------------------- evaluation

def _gt_locked(session_id):
    p = session_paths(session_id)["DATA"] / "session.json"
    try:
        s = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except ValueError:
        s = {}
    return bool((s.get("ground_truth") or {}).get("locked_at"))


def evaluate_answers(job_id, session_id):
    """The job's final verdicts for one session against its locked ground truth (evaluate.truth /
    verdict_metrics on the multimodal key). Metrics are None (not available) when the ground truth is not locked or
    no answered video has a key; missing values stay None."""
    answers = {x: a for x, a in latest(read_answers(answers_path(job_id, session_id))).items() if a.get("status") == "done"}
    verdicts = {x: a.get("final_verdict") for x, a in answers.items()}
    providers = sorted({a.get("provider") for a in answers.values() if a.get("provider")})
    out = {"session_id": session_id, "answered": len(answers), "ground_truth_locked": _gt_locked(session_id),
           "metrics": None, "why": None, "mixed": len(providers) > 1, "providers": providers,
           "video_provider": {x: a.get("provider") for x, a in answers.items()},     # who answered each video
           "videos": {x: {"model_verdict": a.get("model_verdict"), "final_verdict": a.get("final_verdict"),
                          "score": a.get("score"), "rule_override": a.get("rule_override")} for x, a in answers.items()}}
    if not out["ground_truth_locked"]:
        out["why"] = "ground truth not locked"
        return out
    keys = evaluate.truth(session_paths(session_id)["DATA"])
    if not any(x in keys for x in verdicts):
        out["why"] = "no answered video has ground truth"
        return out
    out["metrics"] = evaluate.verdict_metrics(verdicts, keys, multimodal=True)
    return out
