"""Who did what: read-only per-user activity across every session, for the admin (FEAT-014; reused by FEAT-012).

It walks uploads/<id>/session.json (owner, run record, manual-review sheets) and uploads/<id>/runs/decisions.jsonl
by path. It never opens a session (no config.activate / dataset._activate), never reads ground truth or any answer
key (evaluate.py is the only module that does), never touches users' password hashes or tokens, and never writes.

Attribution, computed at read time (old lines are never rewritten):
  - a decision / sheet / run with a user_id (started_by for runs) belongs to that user;
  - a blind-link decision (mode "blind_card", no user_id) belongs to the pseudo-user "link: <reviewer name>";
  - anything older, without a user id, belongs to the session's owner and is flagged inferred=True;
  - a session without an owner_id (admin-made / legacy) belongs to the pseudo-user "unowned".
A user id that is no longer in users.json is kept and shown with kind "deleted".

Blank is not zero: a value we do not have is None (the UI renders "not available"), never 0.

Public functions (return shapes documented on each): per_user_overview(), user_detail(user_id, session_id=None),
per_session_reviewer_inputs(session_id, user_id), session_tester_ids(session_id).
"""

import csv
import json
import threading

from . import auth, config, dataset, pipeline
from . import prompt_versions as pv

UNOWNED = "unowned"
LINK_PREFIX = "link: "
VERDICTS = ("SCALE", "DO_NOT_SCALE", "DEFER_TO_HUMAN", "FLAG_AUTHENTICITY")
RUN_FIELDS = ("n", "prompt_id", "provider", "model", "started_at", "finished_at", "status", "scored", "videos", "errors",
              "mixed")

_cache = {}                     # session id -> (mtime key, parsed session); one entry per folder
_cache_lock = threading.Lock()


# ---------------------------------------------------------------- reading one session by path

def _stat(p):
    try:
        st = p.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _folders():
    if not config.UPLOADS.is_dir():
        return []
    return sorted(f for f in config.UPLOADS.iterdir() if f.is_dir() and config.DATASET_ID_RE.match(f.name))


def _read_decisions(path):
    out = []
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                rec = json.loads(line)
            except ValueError:
                continue                         # a torn line is skipped, never repaired here
            if isinstance(rec, dict):
                out.append(rec)
    return out


def _video_ids(folder):
    """The session's video ids from its own videos.csv (not ingest.load_inputs: that cache follows the open session)."""
    p = folder / "videos.csv"
    if not p.is_file():
        return []
    with p.open(encoding="utf-8", newline="") as f:
        return [r["video_id"] for r in csv.DictReader(f) if (r.get("video_id") or "").strip()]


def _parse(folder):
    session = dataset._load_session(folder)
    summary = dataset._summary(session | {"id": folder.name}, details=True)   # counts by path only
    return {"id": folder.name, "session": session, "summary": summary,
            "decisions": _read_decisions(folder / "runs" / "decisions.jsonl")}


def _load(folder):
    """The parsed session, from the cache while session.json, decisions.jsonl, runs/ and videos.csv are unchanged
    (a finished run rewrites session.json, so its scored count follows)."""
    key = (_stat(folder / dataset.SESSION_FILE), _stat(folder / "runs" / "decisions.jsonl"), _stat(folder / "runs"),
           _stat(folder / "videos.csv"))
    with _cache_lock:
        hit = _cache.get(folder.name)
        if hit and hit[0] == key and hit[2] == folder:
            return hit[1]
    data = _parse(folder)
    with _cache_lock:
        _cache[folder.name] = (key, data, folder)
    return data


def _all_sessions():
    out = []
    for f in _folders():
        try:
            out.append(_load(f))
        except (OSError, ValueError):
            continue                             # an unreadable folder is left out, never fixed here
    return out


# ---------------------------------------------------------------- attribution

def _owner_key(s):
    return s["session"].get("owner_id") or UNOWNED


def _decision_owner(rec, s):
    """(user key, inferred) for one decisions.jsonl record."""
    if rec.get("user_id"):
        return rec["user_id"], False
    if rec.get("mode") == "blind_card":
        return f"{LINK_PREFIX}{rec.get('reviewer') or 'guest_tester'}", False
    return _owner_key(s), True


def _sheet_owner(sheet, s):
    if sheet.get("user_id"):
        return sheet["user_id"], False
    return _owner_key(s), True


def _run_owner(run, s):
    if run.get("started_by"):
        return run["started_by"], False
    return _owner_key(s), True


def _agrees(human, ai):
    """True / False, or None when there is no AI verdict to compare with (blank is not a disagreement)."""
    if not human or not ai:
        return None
    return human == ai


def _identity(key, users):
    """{"user_id", "name", "email", "role", "brand_name", "kind"}; kind: user | deleted | unowned | link."""
    if key == UNOWNED:
        return {"user_id": key, "name": "Unowned sessions", "email": None, "role": None, "brand_name": None, "kind": "unowned"}
    if key.startswith(LINK_PREFIX):
        return {"user_id": key, "name": key, "email": None, "role": "tester", "brand_name": None, "kind": "link"}
    u = users.get(key)
    if u is None:
        return {"user_id": key, "name": None, "email": None, "role": None, "brand_name": None, "kind": "deleted"}
    return {"user_id": u.id, "name": u.name, "email": u.email, "role": u.role.value, "brand_name": u.brand_name,
            "kind": "user"}


def _users():
    return {u.id: u for u in auth.load_users()}           # only id/name/email/role/brand are ever read


def _session_row(s):
    """What a session list shows: {"id", "name", "owner_id", "updated_at", "videos", "scored", "run_status",
    "collection"}. run_status is None when the session has no recorded run."""
    sm, run = s["summary"], s["session"].get("run") or None
    return {"id": s["id"], "name": sm.get("name"), "owner_id": sm.get("owner_id"), "updated_at": sm.get("updated_at"),
            "videos": sm.get("videos_in_form"), "scored": sm.get("scored"),
            "run_status": (run or {}).get("status"), "collection": sm.get("collection")}


def _sort_sessions(rows):
    """Collection children grouped under their parent (by parent name, then run index), then loose sessions, newest first."""
    kids = sorted((r for r in rows if r.get("collection")),
                  key=lambda r: (r["collection"].get("name") or "", r["collection"].get("id") or "", r["collection"].get("index") or 0))
    loose = sorted((r for r in rows if not r.get("collection")), key=lambda r: r.get("updated_at") or "", reverse=True)
    return kids + loose


def _decision_row(rec, inferred):
    human, ai = rec.get("human_verdict"), rec.get("ai_verdict")
    return {"ts": rec.get("ts"), "video_id": rec.get("video_id"), "reviewer": rec.get("reviewer"),
            "action": rec.get("action"), "human_verdict": human, "ai_verdict": ai, "ai_score": rec.get("ai_score"),
            "ai_prompt": rec.get("ai_prompt"), "agrees_with_ai": _agrees(human, ai), "note": rec.get("note") or "",
            "mode": rec.get("mode"), "elapsed_ms": rec.get("elapsed_ms"), "role": rec.get("role"), "inferred": inferred}


def _sheet_row(name, sheet, inferred):
    rows = {vid: r for vid, r in (sheet.get("rows") or {}).items() if isinstance(r, dict)}
    return {"reviewer": name, "submitted_at": sheet.get("submitted_at"), "submitted": bool(sheet.get("submitted_at")),
            "rows": dataset._filled(rows.values()), "role": sheet.get("role"), "inferred": inferred}


def _run_row(run, s, inferred):
    return {"session_id": s["id"], "session_name": s["summary"].get("name"), **{k: run.get(k) for k in RUN_FIELDS},
            "started_by": run.get("started_by"), "inferred": inferred}


def _counts(decisions):
    """{"total", "by_verdict": {SCALE, DO_NOT_SCALE, DEFER_TO_HUMAN, FLAG_AUTHENTICITY}, "inferred",
    "agreement": {"agree", "compared", "rate"}}; rate is None when nothing could be compared."""
    by = dict.fromkeys(VERDICTS, 0)
    for d in decisions:
        if d["human_verdict"] in by:
            by[d["human_verdict"]] += 1
    compared = [d for d in decisions if d["agrees_with_ai"] is not None]
    agree = sum(1 for d in compared if d["agrees_with_ai"])
    return {"total": len(decisions), "by_verdict": by, "inferred": sum(1 for d in decisions if d["inferred"]),
            "agreement": {"agree": agree, "compared": len(compared),
                          "rate": round(agree / len(compared), 4) if compared else None}}


def _collect():
    """Everything per user key: {key: {"owned": [s], "decisions": [(s, row)], "sheets": [(s, row)], "runs": [(s, row)]}}."""
    acts = {}

    def slot(key):
        return acts.setdefault(key, {"owned": [], "decisions": [], "sheets": [], "runs": []})

    sessions = _all_sessions()
    for s in sessions:
        slot(_owner_key(s))["owned"].append(s)
        for rec in s["decisions"]:
            key, inferred = _decision_owner(rec, s)
            slot(key)["decisions"].append((s, _decision_row(rec, inferred)))
        for name, sheet in (s["session"].get("manual_review") or {}).items():
            if isinstance(sheet, dict):
                key, inferred = _sheet_owner(sheet, s)
                slot(key)["sheets"].append((s, _sheet_row(name, sheet, inferred)))
        run = s["session"].get("run")
        if isinstance(run, dict) and run:
            key, inferred = _run_owner(run, s)
            slot(key)["runs"].append((s, _run_row(run, s, inferred)))
    return acts, sessions


# ---------------------------------------------------------------- public API

def per_user_overview():
    """Every user (all of users.json, plus deleted / unowned / link pseudo-users that have activity).

    Returns {"users": [
      {"user_id", "name", "email", "role", "brand_name", "kind",          # kind: user | deleted | unowned | link
       "sessions": [{"id", "name", "owner_id", "updated_at", "videos", "scored", "run_status", "collection"}],   # owned
       "sessions_owned": int,
       "decisions": {"total", "by_verdict": {verdict: int}, "inferred", "agreement": {"agree", "compared", "rate"|None}},
       "runs_started": int, "sheets": int, "sheets_submitted": int}]}
    Ordered: real users by role then name, then deleted, link and unowned entries.
    """
    users = _users()
    acts, _ = _collect()
    keys = list(users) + [k for k in acts if k not in users]
    out = []
    for key in keys:
        a = acts.get(key) or {"owned": [], "decisions": [], "sheets": [], "runs": []}
        sheets = [r for _, r in a["sheets"]]
        out.append(_identity(key, users) | {
            "sessions": _sort_sessions([_session_row(s) for s in a["owned"]]),
            "sessions_owned": len(a["owned"]),
            "decisions": _counts([r for _, r in a["decisions"]]),
            "runs_started": len(a["runs"]),
            "sheets": len(sheets), "sheets_submitted": sum(1 for r in sheets if r["submitted"])})
    order = {"user": 0, "deleted": 1, "link": 2, "unowned": 3}
    out.sort(key=lambda u: (order[u["kind"]], u["role"] or "", (u["name"] or u["user_id"]).lower()))
    return {"users": out}


def user_detail(user_id, session_id=None):
    """One user's sessions and choices; session_id narrows it to that session. None when the user is unknown and has
    no activity (the route answers 404).

    Returns {"user": identity (as in per_user_overview),
             "sessions": [{"id", "name", "owner_id", "updated_at", "videos", "scored", "run_status", "collection",
                           "owned": bool,
                           "run": {"session_id", "session_name", n, prompt_id, provider, model, started_at, finished_at,
                                   status, scored, videos, errors, "started_by", "inferred"} | None,   # if this user's
                           "decisions": [{"ts", "video_id", "reviewer", "action", "human_verdict", "ai_verdict", "ai_score",
                                          "ai_prompt", "agrees_with_ai" (bool|None), "note", "mode", "elapsed_ms", "role",
                                          "inferred"}],                                         # oldest first
                           "sheets": [{"reviewer", "submitted_at", "submitted", "rows", "role", "inferred"}],
                           "counts": as "decisions" in per_user_overview}],
             "runs": [run rows of every session above],
             "counts": totals over the sessions above}
    """
    users = _users()
    acts, _ = _collect()
    if user_id not in users and user_id not in acts:
        return None
    a = acts.get(user_id) or {"owned": [], "decisions": [], "sheets": [], "runs": []}
    by_sid = {}

    def entry(s):
        if s["id"] not in by_sid:
            by_sid[s["id"]] = _session_row(s) | {"owned": _owner_key(s) == user_id, "run": None, "decisions": [], "sheets": []}
        return by_sid[s["id"]]

    for s in a["owned"]:
        entry(s)
    for s, r in a["decisions"]:
        entry(s)["decisions"].append(r)
    for s, r in a["sheets"]:
        entry(s)["sheets"].append(r)
    for s, r in a["runs"]:
        entry(s)["run"] = r
    rows = [v for v in by_sid.values() if session_id is None or v["id"] == session_id]
    for v in rows:
        v["decisions"].sort(key=lambda d: d["ts"] or "")
        v["counts"] = _counts(v["decisions"])
    rows = _sort_sessions(rows)
    return {"user": _identity(user_id, users), "sessions": rows,
            "runs": [v["run"] for v in rows if v["run"]],
            "counts": _counts([d for v in rows for d in v["decisions"]])}


def _ai_verdicts(s, vids):
    """Per video the AI verdict cached for the session's run (its prompt + model; else the session's effective prompt and
    model), read by path. None where it was not scored. The raw cached verdict (rule guard at scoring time).
    A mixed run (FEAT-019) reads each video from the provider that scored it."""
    session = s["session"]
    run = session.get("run") or {}
    pid = run.get("prompt_id") or pv.active_in(session)
    choice = ({"provider": run["provider"], "model": run.get("model")} if run.get("provider")
              else config.resolve_llm(session.get("llm")))
    runs_dir = config.UPLOADS / s["id"] / "runs"
    out = {}
    for vid in vids:
        p = pipeline.stage_file(runs_dir, vid, pv.stage(pid), pipeline.video_choice(vid, run, pv.stage(pid), choice))
        try:
            out[vid] = (json.loads(p.read_text(encoding="utf-8")) or {}).get("verdict") if p else None
        except (OSError, ValueError):
            out[vid] = None
    return out


def per_session_reviewer_inputs(session_id, user_id):
    """One reviewer's inputs in one session, next to the AI verdict per video. None when the session does not exist.
    Inputs stay visible after the reviewer loses access (they are read from the files, not the assignment).

    Returns {"session_id", "session_name", "user": identity,
             "sheets": [{"reviewer", "submitted_at", "submitted", "rows", "role", "inferred"}],
             "videos": [{"video_id", "ai_verdict" (str|None),
                         "sheet": {"reviewer", "decision", "reason", "minutes_spent", "submitted"} | None,   # latest sheet
                         "decisions": [decision rows as in user_detail, oldest first],
                         "elapsed_ms": int|None}]}   # of the latest decision
    """
    folder = config.UPLOADS / session_id
    if not config.DATASET_ID_RE.match(session_id or "") or not folder.is_dir():
        return None
    s = _load(folder)
    users = _users()
    vids = _video_ids(folder)
    decisions = [_decision_row(rec, inf) for rec in s["decisions"]
                 for key, inf in [_decision_owner(rec, s)] if key == user_id]
    decisions.sort(key=lambda d: d["ts"] or "")
    sheets = [(name, sheet) for name, sheet in (s["session"].get("manual_review") or {}).items()
              if isinstance(sheet, dict) and _sheet_owner(sheet, s)[0] == user_id]
    for d in decisions:
        if d["video_id"] not in vids:
            vids.append(d["video_id"])
    ai = _ai_verdicts(s, vids)
    videos = []
    for vid in vids:
        mine = [d for d in decisions if d["video_id"] == vid]
        sheet = None
        for name, sh in sheets:
            r = (sh.get("rows") or {}).get(vid)
            if isinstance(r, dict) and any(str(v).strip() for v in r.values()):
                sheet = {"reviewer": name, "decision": (r.get("decision") or "").upper() or None,
                         "reason": r.get("reason") or "", "minutes_spent": r.get("minutes_spent") or None,
                         "submitted": bool(sh.get("submitted_at"))}
        ai_v = ai.get(vid) or (mine[-1]["ai_verdict"] if mine else None)
        videos.append({"video_id": vid, "ai_verdict": ai_v, "sheet": sheet, "decisions": mine,
                       "elapsed_ms": mine[-1]["elapsed_ms"] if mine else None})
    return {"session_id": session_id, "session_name": s["summary"].get("name"), "user": _identity(user_id, users),
            "sheets": [_sheet_row(n, sh, _sheet_owner(sh, s)[1]) for n, sh in sheets], "videos": videos}


def session_tester_ids(session_id):
    """Every tester who is assigned to a session now or left inputs in it (a sheet or a decision written under a
    tester login), assigned ones first. Unassigned testers stay listed: their inputs are the audit trail.
    None when the session does not exist."""
    folder = config.UPLOADS / str(session_id or "")
    if not config.DATASET_ID_RE.match(session_id or "") or not folder.is_dir():
        return None
    s = _load(folder)
    ids = [a.get("user_id") for a in s["session"].get("assignees") or [] if isinstance(a, dict)]
    ids += [sh.get("user_id") for sh in (s["session"].get("manual_review") or {}).values()
            if isinstance(sh, dict) and sh.get("role") == "tester"]
    ids += [d.get("user_id") for d in s["decisions"] if d.get("role") == "tester"]
    return list(dict.fromkeys(i for i in ids if i))
