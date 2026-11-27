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
