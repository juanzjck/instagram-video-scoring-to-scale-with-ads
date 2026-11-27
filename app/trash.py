"""Trash: every user delete is a rename into uploads/_trash/, kept until an admin purges it by hand.

One folder per delete operation, uploads/_trash/<eid>/ with eid = "<timestamp>-<session id | collection id>":

    manifest.json          what was deleted, by whom, why, and where each item came from (see trash())
    sessions/<sid>/        each deleted session folder, moved as is (locked ground truth, decisions, iterations ...)
    collection/<cid>/      the parent collection folder, for a whole-collection delete

uploads/_trash/deletions.jsonl is the audit log: one line per operation. The leading underscore keeps the trash
out of the session list, the activity views and the collection list (DATASET_ID_RE and collection._ID_RE reject it).

Folders are only ever moved with os.rename inside uploads/, so every byte stays as it was and restore can rename
them back under their original ids. Nothing here removes user data.
"""

import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone

from . import config

MANIFEST = "manifest.json"
AUDIT = "deletions.jsonl"
KINDS = ("session", "runs", "collection")
EID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9]{6}-[A-Za-z0-9][A-Za-z0-9_-]{0,120}$")

_lock = threading.RLock()            # one trash operation at a time (moves, manifests and the audit log)


def root():
    return config.UPLOADS / "_trash"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _session_folder(sid):
    """The folder of a saved session, refused (ValueError) unless `sid` is a well-formed id directly under uploads/."""
    folder = config.UPLOADS / str(sid or "")
    if not config.DATASET_ID_RE.match(sid or "") or not folder.is_dir() \
            or folder.resolve().parent != config.UPLOADS.resolve():
        raise ValueError(f"unknown session {sid!r}")
    return folder


def _collection_folder(cid):
    from . import collection                                  # local: collection -> dataset -> trash
    d = collection.folder(cid)                                 # KeyError for a malformed or unknown id
    if d.resolve().parent != collection.root().resolve():
        raise KeyError(cid)
    return d


def _read_json(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _snapshot(cid):
    """What restore needs to rebuild the parent exactly as it was before this delete."""
    from . import collection
    try:
        rec = collection._read(cid)
    except (KeyError, OSError, ValueError):
        return None
    return {k: rec.get(k) for k in ("id", "name", "source", "source_is_run", "created_at")} | {
        "children": list(rec.get("children") or []), "next_index": rec.get("next_index")}


def _item(sid, snap):
    """One manifest item, read before the move: original id, name, owner, and its place in the collection."""
    s = _read_json(config.UPLOADS / sid / "session.json")
    mark = s.get("collection") if isinstance(s.get("collection"), dict) else None
    where = None
    if mark:
        same = (snap or {}).get("id") == mark.get("id")
        children = ((snap or {}).get("children") or []) if same else []
        where = {"id": mark.get("id"), "name": mark.get("name"), "index": mark.get("index"),
                 "position": children.index(sid) if sid in children else None}    # place in the parent's children list
    return {"id": sid, "name": s.get("name"), "owner_id": s.get("owner_id"), "collection": where,
            "path": f"sessions/{sid}", "restored_at": None, "restored_by": None}


def _write_manifest(folder, m):
    tmp = folder / f"{MANIFEST}.{uuid.uuid4().hex[:8]}.tmp"
    tmp.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(folder / MANIFEST)


def audit(line):
    """Append one line to uploads/_trash/deletions.jsonl."""
    root().mkdir(parents=True, exist_ok=True)
    with (root() / AUDIT).open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def _new_entry_folder(label):
    root().mkdir(parents=True, exist_ok=True)
    while True:
        eid = f"{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}-{label}"
        d = root() / eid
        try:
            d.mkdir()
            return eid, d
        except FileExistsError:                                # same microsecond: take the next one
            continue


def trash(kind, ids, cid=None, by=None, reason=None, on_moved=None):
    """Move sessions (and, for kind="collection", the parent folder of `cid`) into one new trash entry.

    kind: "session" (a single delete), "runs" (selected runs of collection `cid`) or "collection" (a whole parent and
    its runs). ids are session ids; every one is validated before anything moves (ValueError: nothing moved). The open
    session is closed when it is moved. on_moved(sid, item, eid) runs after each successful move, so a caller can keep
    its own records consistent one move at a time. A move that fails is reported in "failed" and the rest go on;
    for kind="collection" the parent folder moves last and only when every member moved, so a retry can finish.

    Returns the manifest:
      {eid, kind, deleted_by {user_id, role} | None, deleted_at, reason, cid,
       collection_snapshot {id, name, source, source_is_run, created_at, children, next_index} | None,
       collection_moved, items [{id, name, owner_id, collection {id, name, index, position} | None, path,
       restored_at, restored_by}], failed [{id, error}], restored_at}
    """
    if kind not in KINDS:
        raise ValueError(f"unknown trash kind {kind!r}")
    ids = list(dict.fromkeys(ids or []))
    if kind == "session" and len(ids) != 1:
        raise ValueError("a session delete moves exactly one session")
    if kind in ("runs", "collection") and not cid:
        raise ValueError(f"a {kind} delete needs its collection")
    if kind == "runs" and not ids:
        raise ValueError("select at least one run")
    from . import dataset                                      # local: dataset imports this module
    with _lock:
        folders = {sid: _session_folder(sid) for sid in ids}   # all or nothing: a bad id moves nothing
        col = _collection_folder(cid) if kind == "collection" else None
        snap = _snapshot(cid) if cid else None
        eid, d = _new_entry_folder(cid if kind in ("runs", "collection") else ids[0])
        m = {"eid": eid, "kind": kind, "deleted_by": by, "deleted_at": _now(), "reason": reason, "cid": cid,
             "collection_snapshot": snap, "collection_moved": False, "items": [], "failed": [], "restored_at": None}
        _write_manifest(d, m)
        (d / "sessions").mkdir()
        for sid, folder in folders.items():
            item = _item(sid, snap)
            try:
                if config.DATA is not None and config.DATA.resolve() == folder.resolve():
                    dataset._activate(None)                     # deleting the open session closes it
                os.rename(folder, d / "sessions" / sid)
            except OSError as e:
                m["failed"].append({"id": sid, "error": f"{type(e).__name__}: {e}"})
                _write_manifest(d, m)
                continue
            m["items"].append(item)
            _write_manifest(d, m)                               # after each move: an interruption loses nothing
            if on_moved:
                on_moved(sid, item, eid)
        if col is not None and not m["failed"]:
            try:
                (d / "collection").mkdir()
                os.rename(col, d / "collection" / cid)
                m["collection_moved"] = True
            except OSError as e:
                m["failed"].append({"id": cid, "error": f"{type(e).__name__}: {e}"})
            _write_manifest(d, m)
        if not m["items"] and not m["collection_moved"]:      # nothing moved: drop the empty entry this call made
            os.remove(d / MANIFEST)
            for sub in ("sessions", "collection"):
                if (d / sub).is_dir():
                    (d / sub).rmdir()
            d.rmdir()
            m["eid"] = None
        audit({"action": "delete", "eid": m["eid"], "kind": kind, "at": m["deleted_at"], "by": by, "reason": reason,
               "cid": cid, "ids": [i["id"] for i in m["items"]], "collection_moved": m["collection_moved"],
               "failed": m["failed"], "path": f"_trash/{eid}" if m["eid"] else None})
        return m


def _entry_folder(eid):
    if not EID_RE.match(eid or ""):
        raise KeyError(eid)
    d = root() / eid
    if not (d / MANIFEST).is_file() or d.resolve().parent != root().resolve():
        raise KeyError(eid)
    return d


def entry(eid):
    """One trash entry's manifest (KeyError for a malformed or unknown id)."""
    return json.loads((_entry_folder(eid) / MANIFEST).read_text(encoding="utf-8"))


def entries():
    """Every trash entry's manifest, newest first. An unreadable manifest is left out, never fixed here."""
    if not root().is_dir():
        return []
    out = []
    for d in root().iterdir():
        if d.is_dir() and EID_RE.match(d.name) and (d / MANIFEST).is_file():
            m = _read_json(d / MANIFEST)
            if m:
                out.append(m)
    return sorted(out, key=lambda m: m.get("eid") or "", reverse=True)


# ---------------------------------------------------------------- restore and purge (admin only, app/main.py)

class Conflict(Exception):
    """A restore that cannot go ahead as asked (an id in use, a missing or full parent): nothing was changed (409)."""


def _bytes(path):
    """Disk usage of a folder in bytes (files only, symlinks not followed)."""
    total = 0
    for dirpath, _, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(dirpath, f)).st_size
            except OSError:
                continue
    return total


def disk_usage():
    """Bytes used by the whole trash (every entry and the audit log)."""
    return _bytes(root()) if root().is_dir() else 0


def entry_bytes(eid):
    return _bytes(_entry_folder(eid))


def _pending_collection(m, d):
    """The collection folder this entry still holds (kind "collection", moved, not restored yet), else None."""
    cid = m.get("cid")
    if m.get("kind") == "collection" and m.get("collection_moved") and cid and (d / "collection" / cid).is_dir():
        return cid
    return None


def _parent_holder(cid, skip=None):
    """The trash entry that still holds the parent folder of collection `cid`, or None."""
    for m in entries():
        if m.get("eid") != skip and m.get("cid") == cid and _pending_collection(m, root() / m["eid"]):
            return m["eid"]
    return None


def _parent_live(cid):
    from . import collection
    try:
        collection.folder(cid)
        return True
    except KeyError:
        return False


def _warnings(sid, s):
    """What an admin should know before/after restoring session `sid` (its session.json dict `s`)."""
    from . import auth, prompt_versions
    out = []
    owner = s.get("owner_id")
    if owner:
        try:
            missing = auth.get_user_by_id(owner) is None
        except Exception:                                      # unreadable users file: say nothing rather than guess
            missing = False
        if missing:
            out.append({"id": sid, "code": "owner_missing",
                        "message": f"owner {owner} no longer exists; the session is restored without a live owner"})
    st = s.get("prompts") or {}
    active = st.get("active")
    if active and st.get("adoptions") and not any(v["id"] == active for v in prompt_versions._all()):
        out.append({"id": sid, "code": "prompt_missing",
                    "message": f"adopted prompt {active} is no longer in the library; the session falls back to the "
                               f"production prompt ({prompt_versions.system_default()})"})
    return out


def plan(eid, ids=None, standalone=False):
    """What restore(eid, ids, standalone) would do, read only.

    ids: session ids of the entry to restore (None = every item not restored yet; [] = only the parent of a collection
    entry). A collection entry always restores its parent folder first when it still holds it. Returns
      {eid, kind, cid, collection {id, action: "restore" | None, conflict}, items [{id, name, index, action, conflict,
       parent {id, status: "restored_with_entry" | "live" | "missing" | None, held_by, full}}],
       other_trash [{id, eid}], blocked [message], warnings [{id, code, message}]}
    blocked lists every reason restore would refuse with 409 (nothing is moved while any remains).
    ValueError for ids that are not pending items of this entry; KeyError for an unknown entry."""
    from . import collection
    d = _entry_folder(eid)
    m = entry(eid)
    pending = {i["id"]: i for i in m.get("items") or []
               if not i.get("restored_at") and (d / "sessions" / i["id"]).is_dir()}
    if ids is None:
        chosen = list(pending)
    else:
        chosen = list(dict.fromkeys(ids))
        bad = [i for i in chosen if i not in pending]
        if bad:
            raise ValueError(f"not restorable items of {eid}: {', '.join(map(str, bad[:5]))}")
    col = _pending_collection(m, d)
    if not chosen and not col:
        raise ValueError("nothing left to restore in this entry")
    blocked, warnings = [], []
    out = {"eid": eid, "kind": m.get("kind"), "cid": m.get("cid"), "standalone": bool(standalone),
           "collection": {"id": col, "action": "restore" if col else None, "conflict": False},
           "items": [], "other_trash": [], "blocked": blocked, "warnings": warnings}
    if col and (collection.root() / col).exists():
        out["collection"]["conflict"] = True
        blocked.append(f"collection id {col} is already in use")
    adding = {}                                                # live parent id -> runs this restore appends
    for sid in chosen:
        it = pending[sid]
        s = _read_json(d / "sessions" / sid / "session.json")
        mark = s.get("collection") if isinstance(s.get("collection"), dict) else None
        row = {"id": sid, "name": it.get("name"), "index": (mark or {}).get("index"), "action": "restore",
               "conflict": (config.UPLOADS / sid).exists(), "parent": None}
        if row["conflict"]:
            blocked.append(f"session id {sid} is already in use")
        if mark:
            pid = mark.get("id")
            p = {"id": pid, "status": None, "held_by": None, "full": False}
            if col and pid == col:
                p["status"] = "restored_with_entry"
            elif _parent_live(pid):
                p["status"] = "live"
                rec = collection._read(pid)
                if sid not in collection.run_ids(rec) and sid != rec.get("source"):
                    adding[pid] = adding.get(pid, 0) + 1
                    if len(collection.run_ids(rec)) + adding[pid] > collection.MAX_CHILDREN:
                        p["full"] = True
                        blocked.append(f"collection {pid} already holds {collection.MAX_CHILDREN} runs")
            else:
                p["status"] = "missing"
                p["held_by"] = _parent_holder(pid, skip=eid)
                if standalone:
                    row["action"] = "restore_standalone"
                else:
                    where = (f"trash entry {p['held_by']} holds it: restore that entry first" if p["held_by"]
                             else "it is not in the trash any more (purged)")
                    blocked.append(f"the parent collection {pid} of {sid} is missing; {where}, "
                                   f"or restore the run standalone")
            row["parent"] = p
        warnings.extend(_warnings(sid, s))
        out["items"].append(row)
    if col:                                                   # runs of this collection held elsewhere stay out
        snap = m.get("collection_snapshot") or {}
        mine = {i["id"] for i in m.get("items") or []}
        held_rec = _read_json(d / "collection" / col / collection.FILE)   # runs removed before this delete too
        removed = [r.get("session_id") for r in held_rec.get("removed_runs") or []
                   if isinstance(r, dict) and not r.get("restored_at")]
        for c in dict.fromkeys(([snap.get("source")] if snap.get("source_is_run") else [])
                               + list(snap.get("children") or []) + removed):
            if c and c not in mine and not (config.UPLOADS / c).is_dir():
                held = next((e["eid"] for e in entries() for i in e.get("items") or []
                             if i["id"] == c and not i.get("restored_at") and e["eid"] != eid), None)
                out["other_trash"].append({"id": c, "eid": held})
    return out


def _insert_run(rec, sid, index, position):
    """Put run `sid` back into rec["children"] in run-number order (the original position when the number is unknown)."""
    from . import collection
    kids = [c for c in rec["children"] if c != sid]
    if index is not None:
        at = next((k for k, c in enumerate(kids) if collection._index_of(c) > int(index)), len(kids))
    else:
        at = min(int(position), len(kids)) if position is not None else len(kids)
    kids.insert(at, sid)
    rec["children"] = kids
    if index is not None:
        rec["next_index"] = max(int(rec.get("next_index") or 1), int(index) + 1)


def _mark_removed(rec, sid, eid, by, at, strict=False):
    """Mark the removed_runs entry of this delete restored (never erased: the evaluation's audit trail). Not strict:
    without an entry naming this trash eid, the latest open entry of the run is marked."""
    rows = [r for r in rec.get("removed_runs") or [] if isinstance(r, dict) and r.get("session_id") == sid
            and not r.get("restored_at")]
    for r in [r for r in rows if r.get("trash_eid") == eid] or ([] if strict else rows[-1:]):
        r["restored_at"], r["restored_by"] = at, by


def _reattach(sid, mark, m, eid, by, at):
    """A restored run back in its live parent: in children at its run number, or source_is_run again for run 001."""
    from . import collection
    rec = collection._read(mark["id"])
    snap = m.get("collection_snapshot") if (m.get("collection_snapshot") or {}).get("id") == rec["id"] else {}
    if sid == rec.get("source"):
        if rec.get("source_removed") or (snap or {}).get("source_is_run"):
            rec["source_is_run"] = True
            rec.pop("source_removed", None)
    else:
        item = next((i for i in m.get("items") or [] if i["id"] == sid), {})
        _insert_run(rec, sid, mark.get("index"), (item.get("collection") or {}).get("position"))
    _mark_removed(rec, sid, eid, by, at)
    collection._write(rec)


def _rebuild_parent(cid, m, eid, by, at):
    """A collection restored with its entry: children and source_is_run from the snapshot, limited to the runs that
    are live now and still point at this parent (runs held in other trash entries stay out until restored)."""
    from . import collection, dataset
    rec = collection._read(cid)
    snap = m.get("collection_snapshot") or {}

    def member(c):
        f = config.UPLOADS / c
        return f.is_dir() and ((dataset._load_session(f).get("collection") or {}).get("id") == cid)
    rec["children"] = [c for c in (snap.get("children") or rec.get("children") or []) if member(c)]
    if snap.get("source_is_run"):
        live = member(snap.get("source") or "")
        rec["source_is_run"] = live
        if live:
            rec.pop("source_removed", None)
        else:
            rec["source_removed"] = True
    rec["next_index"] = max(int(rec.get("next_index") or 1), int(snap.get("next_index") or 1))
    for c in rec["children"] + ([rec["source"]] if rec.get("source_is_run") else []):
        _mark_removed(rec, c, eid, by, at, strict=True)
    collection._write(rec)


def _gt(sid):
    """Locked ground truth of a restored session: the recorded SHA-256 and the file's now (they must match)."""
    import hashlib
    from . import dataset
    folder = config.UPLOADS / sid
    gt = (dataset._load_session(folder).get("ground_truth") or {})
    if not gt.get("locked_at"):
        return None
    p = folder / "ground_truth.csv"
    now = hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
    return {"locked_at": gt.get("locked_at"), "sha256": now, "recorded_sha256": gt.get("sha256"),
            "match": now is not None and now == gt.get("sha256")}


def restore(eid, ids=None, standalone=False, by=None):
    """Move items of a trash entry back under their original ids (os.rename), all checks first.

    Conflict (409, nothing moved) when a target id is taken, a parent is full, or a run's parent is missing and
    standalone is False (the message names the trash entry holding the parent). A collection entry restores its
    parent folder first, then the chosen members, then rebuilds children from the snapshot. A run whose parent is live
    goes back at its run number and its removed_runs entry is marked restored; standalone drops the session's
    "collection" marker (kept as "former_collection"). The restored session is never opened.

    When every item (and the parent) is back, the empty entry folder is removed; the audit line keeps the final
    manifest. Returns {eid, restored [ids], collection_restored, results [{id, ok, error, standalone}],
    ground_truth {sid: {locked_at, sha256, recorded_sha256, match}}, warnings, entry_removed, manifest}."""
    from . import collection, dataset
    with collection._eval_lock, _lock:                        # same order as collection.delete: no deadlock
        p = plan(eid, ids, standalone)
        if p["blocked"]:
            raise Conflict("; ".join(p["blocked"]))
        d = _entry_folder(eid)
        m = entry(eid)
        at = _now()
        out = {"eid": eid, "restored": [], "collection_restored": False, "results": [], "ground_truth": {},
               "warnings": p["warnings"], "other_trash": p["other_trash"], "entry_removed": False}
        col = p["collection"]["id"]
        if col:
            collection.root().mkdir(parents=True, exist_ok=True)
            os.rename(d / "collection" / col, collection.root() / col)   # parent first: members find it live
            m["collection_restored_at"], m["collection_restored_by"] = at, by
            out["collection_restored"] = True
            _write_manifest(d, m)
        for row in p["items"]:
            sid = row["id"]
            res = {"id": sid, "ok": False, "error": None, "standalone": row["action"] == "restore_standalone"}
            try:
                os.rename(d / "sessions" / sid, config.UPLOADS / sid)
            except OSError as e:
                res["error"] = f"{type(e).__name__}: {e}"
                out["results"].append(res)
                continue
            s = dataset._load_session(config.UPLOADS / sid)
            mark = s.get("collection") if isinstance(s.get("collection"), dict) else None
            if mark and res["standalone"]:
                s["former_collection"] = s.pop("collection")
                dataset._save_session(s)
            elif mark and (row["parent"] or {}).get("status") == "live":
                _reattach(sid, mark, m, eid, by, at)
            for i in m["items"]:
                if i["id"] == sid:
                    i["restored_at"], i["restored_by"] = at, by
            _write_manifest(d, m)
            res["ok"] = True
            out["restored"].append(sid)
            gt = _gt(sid)
            if gt:
                out["ground_truth"][sid] = gt
            out["results"].append(res)
        if col:
            _rebuild_parent(col, m, eid, by, at)
        done = all(i.get("restored_at") for i in m["items"]) and not _pending_collection(m, d)
        if done:
            m["restored_at"], m["restored_by"] = at, by
        _write_manifest(d, m)
        if done:                                               # only the manifest and empty folders are left
            os.remove(d / MANIFEST)
            for sub in ("sessions", "collection"):
                if (d / sub).is_dir():
                    (d / sub).rmdir()
            d.rmdir()
            out["entry_removed"] = True
        out["manifest"] = m
        audit({"action": "restore", "eid": eid, "at": at, "by": by, "ids": out["restored"],
               "collection_restored": out["collection_restored"], "standalone": bool(standalone),
               "failed": [r for r in out["results"] if not r["ok"]], "entry_removed": out["entry_removed"],
               "manifest": m if out["entry_removed"] else None})
        return out


def purge(eid, by=None):
    """Remove a trash entry for good (manual only; nothing is ever purged automatically). The folder is resolved and
    must sit directly under the trash root before anything is removed. Returns {eid, bytes, ids}."""
    import shutil
    with _lock:
        d = _entry_folder(eid)                                 # KeyError for a malformed, unknown or traversal id
        m = entry(eid)
        real, top = d.resolve(), root().resolve()
        if d.is_symlink() or real.parent != top or real == top or real.name != eid:
            raise KeyError(eid)
        size = _bytes(real)
        ids = [i["id"] for i in m.get("items") or [] if not i.get("restored_at")]
        col = _pending_collection(m, real)
        shutil.rmtree(real)
        audit({"action": "purge", "eid": eid, "at": _now(), "by": by, "kind": m.get("kind"), "cid": m.get("cid"),
               "ids": ids, "collection": col, "bytes": size})
        return {"eid": eid, "bytes": size, "ids": ids}
