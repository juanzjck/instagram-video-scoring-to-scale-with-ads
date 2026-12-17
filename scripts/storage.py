#!/usr/bin/env python3
"""Move data between uploads/ and the Docker stores (Postgres + S3), see app/store.py.

  scripts/storage.py status [--json]   users and files in the database, and whether the import finished
  scripts/storage.py import            uploads/ and data/users.json -> Postgres + S3 (both are only read)
  scripts/storage.py verify            read everything back from both stores and compare it with the originals
  scripts/storage.py restore           stores -> working folder; run before the app starts

import is one database transaction after the uploads: if it dies, run it again. Exit codes: 0 ok, 1 failed or
mismatch, 2 usage, 3 import refused because the database already has data. Needs DATABASE_URL, S3_ENDPOINT,
S3_ACCESS_KEY, S3_SECRET_KEY (S3_BUCKET defaults to partgram). Never prints account data.
"""

import argparse
import hashlib
import json
import os
import stat
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import auth, config, store  # noqa: E402

WORKERS = 8


def say(msg):
    print(msg, flush=True)


def local_files(root):
    """({rel: lstat}, {reason: count}) of what belongs in the stores."""
    files, left_out = {}, Counter()
    for rel, st in store.walk(root):
        if stat.S_ISLNK(st.st_mode):
            left_out["symlinks"] += 1
        elif not stat.S_ISREG(st.st_mode):
            left_out["special files"] += 1
        elif store.skipped(rel):
            left_out["temporary or system files"] += 1
        else:
            files[rel] = st
    return files, left_out


def walk_strict(root):
    """local_files, but a folder that cannot be read is an error: nothing may be left out silently."""
    def fail(e):
        raise SystemExit(f"cannot read a folder under {root}: {e.strerror}")
    for _ in os.walk(root, onerror=fail):
        pass
    return local_files(root)


def hash_files(root, files):
    with ThreadPoolExecutor(WORKERS) as ex:
        return dict(zip(files, ex.map(lambda r: store.sha_file(root / r), files, chunksize=64)))


def read_users(path):
    """The accounts in users.json as the app reads them; the seed accounts only when there is no file at all."""
    if not path.exists():
        return [auth.UserInDB(**u).model_dump(mode="json") for u in auth._DEFAULT_SEED_USERS], True
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))["users"]
        return [auth.UserInDB(**u).model_dump(mode="json") for u in raw], False
    except Exception as e:                                   # its text could quote account data
        raise SystemExit(f"{path.name} cannot be read as a user list ({type(e).__name__}); nothing was imported") from None


def cmd_status(a, be):
    users, files = be.counts()
    out = {"users": users, "files": files, "imported": bool(be.meta().get("imported"))}
    print(json.dumps(out) if a.json else "\n".join(f"{k}: {v}" for k, v in out.items()))
    return 0


def cmd_import(a, be):
    if be.meta().get("imported"):
        say("the database already has data; nothing was imported")
        return 3
    t = time.monotonic()
    users, seeded = read_users(a.users)
    be.ensure()
    files, left_out = walk_strict(a.uploads)
    say(f"{len(files)} files to import" + "".join(f", {n} {k} left out" for k, n in left_out.items()))
    sums = hash_files(a.uploads, files)
    recs = [store.Rec(r, sums[r], st.st_size, st.st_mtime_ns, store.is_media(r, st.st_size)) for r, st in files.items()]
    unique = {r.sha: r for r in recs if r.media}
    say(f"hashed in {time.monotonic() - t:.0f}s; {len(unique)} unique media objects, "
        f"{sum(r.size for r in unique.values()) / 1e6:.0f} MB")

    def upload(r):
        if store.retry(lambda: be.has_object(r.sha, r.size)):
            return
        sha, _, f = store.snapshot(a.uploads / r.path)
        with f:
            if sha != r.sha:
                raise RuntimeError(f"{r.path} changed during the import; stop the app and run it again")
            store.retry(lambda: (f.seek(0), be.put_object(sha, f)))

    with ThreadPoolExecutor(WORKERS) as ex:
        for _ in ex.map(upload, unique.values()):
            pass

    def read(r):
        raw = (a.uploads / r.path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != r.sha:
            raise RuntimeError(f"{r.path} changed during the import; stop the app and run it again")
        return raw

    def final_check():
        def sig(m):
            return {k: (s.st_size, s.st_mtime_ns) for k, s in m.items()}
        if sig(walk_strict(a.uploads)[0]) != sig(files) or read_users(a.users)[0] != users:
            raise RuntimeError("uploads/ or the user list changed during the import; stop the app and run it again")

    be.load_all(recs, read, users, final_check)
    say(f"imported {len(recs)} files and {len(users)} users{' (built-in demo accounts: no users file)' if seeded else ''} "
        f"in {time.monotonic() - t:.0f}s")
    return 0


def cmd_verify(a, be):
    """Compare the originals on this machine with bytes read back from the stores, not with the import's records."""
    if not be.meta().get("imported"):
        say("the database has no finished import")
        return 1
    files, left_out = walk_strict(a.uploads)
    local = hash_files(a.uploads, files)
    rows, stored, bad_rows = be.manifest(), {}, set()
    lines, logs = be.log_counts(), 0
    for rel, raw, _ in be.iter_documents():
        stored[rel] = hashlib.sha256(raw).hexdigest()
        n = len(store.log_rows(rel, raw))
        logs += n
        if rel not in rows or rows[rel][3] or len(raw) != rows[rel][1] or lines.get(rel, 0) != n:
            bad_rows.add(rel)

    def fetch(sha):
        try:
            return sha, store.retry(lambda: be.get_object(sha, None))
        except RuntimeError:                                 # not there: counts as different
            return sha, None
    with ThreadPoolExecutor(WORKERS) as ex:
        objects = dict(ex.map(fetch, {v[0] for v in rows.values() if v[3]}))
    for rel, (sha, _size, _m, media) in rows.items():
        if media:
            stored[rel] = objects[sha]
    missing = [r for r in local if r not in stored]
    extra = [r for r in stored if r not in local]
    different = [r for r in local if r in stored and (stored[r] != local[r] or r in bad_rows)]
    say(f"files: {len(local)} originals, {len(stored)} stored ({len(objects)} media objects, {logs} log lines)"
        + "".join(f", {n} {k} left out" for k, n in left_out.items()))
    say(f"missing: {len(missing)}, different: {len(different)}, only in the stores: {len(extra)}")
    for kind, paths in (("missing", missing), ("different", different), ("only in the stores", extra)):
        for r in sorted(paths)[:5]:
            say(f"  {kind}: {r}")
    users, _ = read_users(a.users)
    have = be.users()
    wrong = sum(1 for x, y in zip(users, have) if x != y)
    say(f"users: {len(users)} originals, {len(have)} stored, {wrong} with different fields or order")
    ok = not (missing or different or extra or wrong) and len(users) == len(have)
    say("VERIFIED" if ok else "VERIFY FAILED")
    return 0 if ok else 1


def cmd_restore(a, be):
    t = time.monotonic()
    if be.meta().get("imported"):
        be.ensure()                                          # tables and views of a newer app version
    out = store.restore(a.uploads, be, say)
    say("working folder is already complete" if out.get("skipped") else
        f"restored in {time.monotonic() - t:.0f}s: " + (", ".join(f"{k} {v}" for k, v in out.items()) or "no files"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("status", "import", "verify", "restore"))
    ap.add_argument("--json", action="store_true", help="status as one JSON object")
    ap.add_argument("--uploads", type=Path, default=config.UPLOADS)
    ap.add_argument("--users", type=Path, default=auth.USERS_FILE)
    a = ap.parse_args(argv)
    if not store.enabled():
        print("DATABASE_URL is not set", file=sys.stderr)
        return 2
    try:
        be = store.backend()
        return {"status": cmd_status, "import": cmd_import, "verify": cmd_verify, "restore": cmd_restore}[a.command](a, be)
    except store.StoreDown as e:
        print(f"cannot reach the {'database' if str(e) == 'db' else 'object store'}", file=sys.stderr)
        return 1
    except RuntimeError as e:
        print(str(e), file=sys.stderr)
        return 1
    finally:
        store.stop()


if __name__ == "__main__":
    sys.exit(main())
