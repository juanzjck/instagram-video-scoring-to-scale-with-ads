"""Durable storage for the Docker stack: text data in Postgres, media in S3, users in Postgres.

Off unless DATABASE_URL is set; then nothing here opens a connection and the app works on plain files as always.

When on, Postgres + S3 are the durable copy and config.UPLOADS is a working copy of it, because ffmpeg, Whisper and
~24 modules need real files:
  restore()  fills the working folder from the stores before the app starts (scripts/storage.py restore)
  Sync       a background thread that sends every local change back (file events, plus a full scan as safety net)

Every file has a row in `files`. Text (json, jsonl, csv, txt, log, ...) keeps its exact bytes in `documents.raw` plus a
queryable JSONB copy. Media goes to S3 as sha256/<2 hex>/<sha>, each content once.

The rule that matters most: a working folder that is empty, half restored or not ours must never delete rows. Deletions
are sent only when the marker file says this folder was fully restored from this database, the file is really gone
(ENOENT), and the number of files that vanished without going through the trash is small (see Sync._deletes_allowed).
"""

import csv
import hashlib
import io
import json
import logging
import os
import re
import shutil
import stat
import tempfile
import threading
import time
import uuid
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import config

log = logging.getLogger("partgram.store")

MARKER = ".partgram-store.json"
TEXT_SUFFIXES = {".json", ".jsonl", ".csv", ".txt", ".log", ".md", ".vtt", ".svg"}
MAX_TEXT_BYTES = 64 * 2**20          # a larger "text" file is stored like media
SCAN_EVERY_S = 120                   # safety scan while file events work
SCAN_FALLBACK_S = 8                  # ... and while they do not
MEDIA_SETTLE_S = 1.0                 # a clip still being written is not uploaded yet
DELETE_SETTLE_S = 2.0                # let an `rm -r` or a rename finish before judging it
DELETE_WINDOW_S = 600                # the delete guard counts files lost in this window
DELETE_MAX = 2000
STOP_FLUSH_S = 20
RETRY_WAIT_S = 1                     # restore / import / verify: 1, 2, 4, 8, 10 s between attempts
_READ = 1 << 20


class StoreDown(Exception):
    """Postgres or S3 cannot be reached (or refused); the work is kept and retried."""


def retry(call, tries=6):
    """One dropped connection must not abort a restore or an import of 160k files."""
    for i in range(tries):
        try:
            return call()
        except StoreDown:
            if i == tries - 1:
                raise
            time.sleep(min(10, RETRY_WAIT_S * 2 ** i))


def enabled():
    return bool((os.environ.get("DATABASE_URL") or "").strip())


# ------------------------------------------------------------------ paths and content (pure)
def skipped(rel):
    """Files that are never stored: our marker, OS noise and the app's own temporary names."""
    name = rel.rsplit("/", 1)[-1]
    return (name in (MARKER, ".DS_Store") or name.endswith(".tmp")
            or name.startswith(("upload_", "download_")))


def linkable(path):
    """Media that the app only ever replaces or unlinks, never rewrites in place, so equal files may be hard links."""
    parts = Path(path).parts
    name = parts[-1]
    if name == "clip.mp4":
        return "media" in parts or "runs" in parts
    return "runs" in parts and (name == "audio.wav" or (name.endswith(".jpg") and parts[-2] == "frames"))


def is_media(rel, size):
    return os.path.splitext(rel)[1].lower() not in TEXT_SUFFIXES or size > MAX_TEXT_BYTES


_SID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def classify(rel):
    """(session_id, kind, in_trash) of a path under uploads/."""
    p = rel.split("/")
    trashed = p[0] == "_trash"
    if trashed and len(p) > 4 and p[2] == "sessions":
        p = p[3:]
    elif trashed and len(p) > 4 and p[2] == "collection":
        p = ["_collections", *p[3:]]
    name, inner = p[-1], p[1:]
    sid = p[0] if len(p) > 1 and _SID.match(p[0]) else None
    if p[0] == "_bulk":
        sid = p[2] if len(p) > 3 else None
        kind = {"job.json": "bulk_job", "answers.jsonl": "bulk_answers"}.get(name, "bulk_other")
    elif p[0] == "_collections":
        kind = "collection" if name == "collection.json" else "collection_other"
    elif p[0] == "_prompts":
        kind = "prompt_library"
    elif p[0] == "_bias":
        kind = "bias"
    elif p[0] == "_trash":
        kind = {"manifest.json": "trash_manifest", "deletions.jsonl": "deletions"}.get(name, "trash_other")
    elif sid is None:
        kind = "other"
    elif "iterations" in inner:
        kind = "iteration"
    elif "recaps" in inner:
        kind = "recap"
    elif name.startswith("ground_truth"):
        kind = "ground_truth"
    elif name.startswith("score_") and name.endswith(".json"):
        kind = "score"
    elif len(p) > 2 and p[-2] == "frames":
        kind = "frame"
    else:
        kind = {"session.json": "session", "decisions.jsonl": "decisions", "audio.wav": "audio", "clip.mp4": "clip",
                "features.json": "features", "preprocess.json": "preprocess", "timing.json": "timing"}.get(name)
        kind = kind or ("dataset" if name.endswith(".csv") else "other")
    return sid, kind, trashed


def _jsonb(obj):
    """JSON text Postgres accepts as jsonb, or None (NUL characters, lone surrogates, NaN / Infinity)."""
    try:
        s = json.dumps(obj, ensure_ascii=False, allow_nan=False)
        s.encode("utf-8")
    except (ValueError, RecursionError):
        return None
    return None if "\\u0000" in s else s


def _parse(text):
    try:
        return _jsonb(json.loads(text))
    except (ValueError, RecursionError):
        return None


def document_json(rel, raw):
    """The queryable copy of a text file: parsed JSON, a CSV as a list of row objects (blank -> null, never 0), else
    None. Answer keys are stored as bytes only: evaluate.py stays the one place that opens them."""
    ext = os.path.splitext(rel)[1].lower()
    if ext not in (".json", ".csv") or classify(rel)[1] == "ground_truth":
        return None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    if ext == ".json":
        return _parse(text)
    try:
        rows = list(csv.DictReader(io.StringIO(text, newline=""), restkey="_extra"))
    except csv.Error:
        return None
    return _jsonb([{str(k): (None if v == "" else v) for k, v in r.items()} for r in rows])


def log_rows(rel, raw):
    """(line_no, ts, jsonb text or None) for each non-blank line of a .jsonl file; () for other files."""
    if not rel.lower().endswith(".jsonl"):
        return []
    out = []
    for n, line in enumerate(raw.split(b"\n"), 1):
        if not line.strip():
            continue
        data = _parse(line.decode("utf-8", errors="replace"))
        obj = json.loads(data) if data else None
        ts = (obj.get("ts") or obj.get("at")) if isinstance(obj, dict) else None
        out.append((n, ts if isinstance(ts, str) else None, data))
    return out


def walk(root, rel=""):
    """(rel, lstat) of every file and symlink under root/rel. A folder that cannot be read is skipped: callers confirm
    a missing file one by one (_gone) before believing it."""
    stack = [rel]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(os.path.join(root, d) if d else root) as it:
                entries = list(it)
        except OSError:
            continue
        for e in entries:
            r = f"{d}/{e.name}" if d else e.name
            try:
                if e.is_dir(follow_symlinks=False):
                    stack.append(r)
                else:
                    yield r, e.stat(follow_symlinks=False)
            except OSError:
                continue


def _lstat(p):
    """lstat, or None only when the file does not exist. Any other error is raised, never read as "deleted"."""
    try:
        return os.lstat(p)
    except (FileNotFoundError, NotADirectoryError):
        return None


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while b := f.read(_READ):
            h.update(b)
    return h.hexdigest()


def snapshot(p):
    """(sha, size, file object): a private copy, so what is uploaded is exactly what was hashed even if the original
    changes meanwhile. The caller closes it."""
    h, size = hashlib.sha256(), 0
    tmp = tempfile.SpooledTemporaryFile(max_size=32 * 2**20)
    try:
        with open(p, "rb") as f:
            while b := f.read(_READ):
                h.update(b)
                size += len(b)
                tmp.write(b)
        tmp.seek(0)
    except BaseException:
        tmp.close()
        raise
    return h.hexdigest(), size, tmp


@dataclass
class Rec:
    path: str
    sha: str
    size: int
    mtime_ns: int
    media: bool
    raw: Optional[bytes] = None          # text files only


# ------------------------------------------------------------------ the marker in the working folder
def read_marker(root):
    try:
        m = json.loads((Path(root) / MARKER).read_text(encoding="utf-8"))
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def write_marker(root, **values):
    """{store_id, state: restoring | ready | blocked, synced_ns, recheck}. synced_ns: every local change with an older
    ctime is in the stores."""
    p = Path(root) / MARKER
    tmp = p.with_name(MARKER + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(values, f)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(p)


# ------------------------------------------------------------------ Postgres + S3
_SCHEMA = """
create table if not exists meta (key text primary key, value text not null);
create table if not exists users (
  id text primary key, pos integer not null, email text not null, name text not null default '', role text not null,
  brand_name text, password_hash text not null);
create table if not exists files (
  path text primary key, session_id text, kind text not null, in_trash boolean not null, sha256 text not null,
  size bigint not null, mtime_ns bigint not null, media boolean not null);
create index if not exists files_session on files (session_id);
create index if not exists files_kind on files (kind);
create index if not exists files_sha on files (sha256) where media;
create table if not exists documents (
  path text primary key references files on delete cascade, raw bytea not null, data jsonb);
create table if not exists log_entries (
  path text not null references files on delete cascade, line_no integer not null, session_id text, ts text, data jsonb,
  primary key (path, line_no));
-- derived, safe to empty: evaluation results keyed by a signature of everything they were computed from (app/jobs.py)
create table if not exists eval_cache (key text primary key, sig text not null, entry text not null);
create or replace view sessions as
  select f.session_id, d.data->>'name' as name, d.data->>'owner_id' as owner_id, d.data->>'created_at' as created_at,
         d.data->>'updated_at' as updated_at, d.data#>>'{run,n}' as run_n, d.data#>>'{run,status}' as run_status,
         d.data#>>'{run,prompt_id}' as prompt_id, d.data#>>'{run,provider}' as provider, d.data#>>'{run,model}' as model,
         d.data#>>'{run,scored}' as scored, d.data#>>'{run,videos}' as videos, d.data#>>'{run,errors}' as errors,
         d.data#>>'{collection,id}' as collection_id, f.in_trash, f.path
  from files f join documents d using (path) where f.kind = 'session';
create or replace view session_scores as
  select f.session_id, substring(f.path from '/runs/([^/]+)/') as video_id,
         coalesce(d.data->>'prompt_id', upper(substring(f.path from '/score_([^/]+)[.]json$'))) as prompt_id,
         substring(f.path from '/llm/([^/]+)/') as llm, d.data->>'verdict' as verdict,
         d.data->>'model_verdict' as model_verdict, d.data->>'score' as score, f.in_trash, f.path
  from files f join documents d using (path) where f.kind = 'score';
create or replace view bulk_jobs as
  select d.data->>'job_id' as job_id, d.data->>'status' as status, d.data#>>'{settings,prompt_id}' as prompt_id,
         d.data#>>'{settings,provider}' as provider, d.data#>>'{settings,model}' as model,
         d.data#>>'{settings,mode}' as mode, d.data->>'started_at' as started_at, d.data->>'finished_at' as finished_at,
         case when jsonb_typeof(d.data#>'{settings,session_ids}') = 'array'
              then jsonb_array_length(d.data#>'{settings,session_ids}') end as sessions, f.path
  from files f join documents d using (path) where f.kind = 'bulk_job';
create or replace view collections as
  select d.data->>'id' as id, d.data->>'name' as name, d.data->>'source' as source, d.data->>'created_at' as created_at,
         case when jsonb_typeof(d.data->'children') = 'array' then jsonb_array_length(d.data->'children') end as children,
         f.in_trash, f.path
  from files f join documents d using (path) where f.kind = 'collection';
create or replace view decisions as
  select l.session_id, l.ts, l.data->>'video_id' as video_id, l.data->>'reviewer' as reviewer, l.data->>'action' as action,
         l.data->>'human_verdict' as human_verdict, l.data->>'ai_verdict' as ai_verdict,
         l.data->>'agrees_with_ai' as agrees_with_ai, l.data->>'note' as note, f.in_trash, l.path, l.line_no
  from log_entries l join files f using (path) where f.kind = 'decisions';
create or replace view deletions as
  select l.ts, l.data->>'action' as action, l.data->>'kind' as kind, l.data->>'eid' as eid,
         l.data#>>'{by,user_id}' as by_user, l.data->>'reason' as reason, l.data->'ids' as ids, l.line_no
  from log_entries l join files f using (path) where f.kind = 'deletions';
"""
_USER_COLS = ("id", "email", "name", "role", "brand_name", "password_hash")
_LOCK_KEY = 7241300                                            # advisory lock: one schema change / import at a time


class Backend:
    """Everything that talks to Postgres and S3. Connection problems are raised as StoreDown."""

    def __init__(self):
        import boto3
        import botocore.config
        import botocore.exceptions
        import psycopg
        import psycopg_pool

        self._pg = psycopg
        self._down = (psycopg.OperationalError, psycopg.InterfaceError, botocore.exceptions.BotoCoreError,
                      botocore.exceptions.ClientError)
        self._client_error = botocore.exceptions.ClientError
        env = os.environ
        self.bucket = env.get("S3_BUCKET") or "partgram"
        missing = [k for k in ("S3_ENDPOINT", "S3_ACCESS_KEY", "S3_SECRET_KEY") if not env.get(k)]
        if missing:
            raise RuntimeError(f"DATABASE_URL is set but {', '.join(missing)} is not")

        def client(read_timeout, attempts):
            return boto3.client(
                "s3", endpoint_url=env["S3_ENDPOINT"], aws_access_key_id=env["S3_ACCESS_KEY"],
                aws_secret_access_key=env["S3_SECRET_KEY"], region_name=env.get("S3_REGION") or "us-east-1",
                config=botocore.config.Config(
                    s3={"addressing_style": "path"}, connect_timeout=min(5, read_timeout), read_timeout=read_timeout,
                    retries={"total_max_attempts": attempts}, max_pool_connections=16,
                    request_checksum_calculation="when_required", response_checksum_validation="when_required"))
        self.s3, self._s3_ping = client(120, 2), client(2, 1)
        self.pool = psycopg_pool.ConnectionPool(
            env["DATABASE_URL"], min_size=1, max_size=8, timeout=5, open=True, reconnect_timeout=5,
            check=psycopg_pool.ConnectionPool.check_connection,
            kwargs={"connect_timeout": 5, "keepalives_idle": 10, "keepalives_interval": 5, "keepalives_count": 3,
                    "tcp_user_timeout": 15000})

    def close(self):
        self.pool.close()

    def _tx(self):
        return _Guarded(self.pool.connection(), self._down)

    # ---- schema, meta
    def ensure(self):
        """Create what is missing: tables, views, store id, bucket."""
        with self._tx() as c:
            c.execute("select pg_advisory_xact_lock(%s)", (_LOCK_KEY + 1,))
            c.execute(_SCHEMA)
            c.execute("insert into meta values ('store_id', %s) on conflict do nothing", (uuid.uuid4().hex,))
        try:
            self.s3.head_bucket(Bucket=self.bucket)
        except self._client_error as e:
            if e.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
                raise StoreDown("s3") from e
            self._s3(self.s3.create_bucket, Bucket=self.bucket)
        except self._down as e:
            raise StoreDown("s3") from e

    def meta(self):
        with self._tx() as c:
            if c.execute("select to_regclass('public.meta')").fetchone()[0] is None:
                return {}
            return dict(c.execute("select key, value from meta").fetchall())

    def counts(self):
        with self._tx() as c:
            if c.execute("select to_regclass('public.files')").fetchone()[0] is None:
                return 0, 0
            return c.execute("select (select count(*) from users), (select count(*) from files)").fetchone()

    def ping(self):
        """(db ok, s3 ok), each within a few seconds."""
        try:
            with self.pool.connection(timeout=2) as c:
                c.execute("select 1")
            db = True
        except self._down:
            db = False
        try:
            self._s3_ping.head_bucket(Bucket=self.bucket)
            s3 = True
        except self._down:
            s3 = False
        return db, s3

    # ---- files
    def manifest(self):
        """{path: (sha, size, mtime_ns, media)}"""
        with self._tx() as c:
            return {r[0]: r[1:] for r in c.execute("select path, sha256, size, mtime_ns, media from files")}

    def apply(self, upserts, deletes):
        """One transaction: rows of changed files in, rows of deleted files out."""
        paths = [r.path for r in upserts]
        with self._tx() as c, c.cursor() as cur:
            if paths:
                cur.executemany(
                    "insert into files values (%s,%s,%s,%s,%s,%s,%s,%s) on conflict (path) do update set "
                    "session_id=excluded.session_id, kind=excluded.kind, in_trash=excluded.in_trash, "
                    "sha256=excluded.sha256, size=excluded.size, mtime_ns=excluded.mtime_ns, media=excluded.media",
                    [_file_row(r) for r in upserts])
                cur.execute("delete from log_entries where path = any(%s)", (paths,))
                cur.execute("delete from documents where path = any(%s)", (paths,))
                self._copy_text(cur, upserts)
            if deletes:
                cur.execute("delete from files where path = any(%s)", (list(deletes),))

    def _copy_text(self, cur, recs):
        docs = [r for r in recs if not r.media]
        if not docs:
            return
        with cur.copy("copy documents (path, raw, data) from stdin") as cp:
            for r in docs:
                cp.write_row((r.path, r.raw, document_json(r.path, r.raw)))
        logs = [(r.path, n, classify(r.path)[0], ts, data) for r in docs for n, ts, data in log_rows(r.path, r.raw)]
        if logs:
            with cur.copy("copy log_entries (path, line_no, session_id, ts, data) from stdin") as cp:
                for row in logs:
                    cp.write_row(row)

    def load_all(self, recs, read, users, final_check):
        """The import: one transaction, so a database is either untouched or complete. read(rec) -> its raw bytes."""
        with self._tx() as c, c.cursor() as cur:
            if not cur.execute("select pg_try_advisory_xact_lock(%s)", (_LOCK_KEY,)).fetchone()[0]:
                raise RuntimeError("another import is running")
            if cur.execute("select 1 from meta where key='imported'").fetchone():
                raise RuntimeError("the database already has data")
            cur.execute("truncate users, files, documents, log_entries")
            with cur.copy("copy files from stdin") as cp:
                for r in recs:
                    cp.write_row(_file_row(r))
            docs = [r for r in recs if not r.media]
            for i in range(0, len(docs), 500):
                self._copy_text(cur, [Rec(r.path, r.sha, r.size, r.mtime_ns, False, read(r)) for r in docs[i:i + 500]])
            self._put_users(cur, users)
            final_check()
            cur.execute("insert into meta values ('imported', now()::text)")
        with self._tx() as c:
            c.execute("analyze")

    def iter_documents(self, size=200):
        """(path, raw, mtime_ns) of every text file, streamed."""
        with self._tx() as c, c.cursor(name="docs") as cur:
            cur.itersize = size
            cur.execute("select path, raw, mtime_ns from documents join files using (path) order by path")
            for path, raw, mtime in cur:
                yield path, bytes(raw), mtime

    def log_counts(self):
        with self._tx() as c:
            return dict(c.execute("select path, count(*) from log_entries group by path").fetchall())

    def unreferenced(self, sha):
        with self._tx() as c:
            return c.execute("select 1 from files where media and sha256=%s limit 1", (sha,)).fetchone() is None

    # ---- objects
    @staticmethod
    def key(sha):
        return f"sha256/{sha[:2]}/{sha}"

    def _s3(self, call, **kw):
        try:
            return call(**kw)
        except self._down as e:
            raise StoreDown("s3") from e

    def has_object(self, sha, size):
        try:
            return self.s3.head_object(Bucket=self.bucket, Key=self.key(sha))["ContentLength"] == size
        except self._client_error as e:
            if e.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
                return False
            raise StoreDown("s3") from e
        except self._down as e:
            raise StoreDown("s3") from e

    def put_object(self, sha, f):
        self._s3(self.s3.put_object, Bucket=self.bucket, Key=self.key(sha), Body=f)

    def get_object(self, sha, out):
        """Write the object to the file object `out` (from its start) and return the SHA-256 of what arrived."""
        if out is not None:
            out.seek(0)
            out.truncate()
        h = hashlib.sha256()
        try:
            body = self._s3(self.s3.get_object, Bucket=self.bucket, Key=self.key(sha))["Body"]
        except StoreDown as e:
            if isinstance(e.__cause__, self._client_error) \
                    and e.__cause__.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
                raise RuntimeError(f"object {sha[:12]} is missing from the object store") from e
            raise
        try:
            for b in body.iter_chunks(_READ):
                h.update(b)
                if out is not None:
                    out.write(b)
        except self._down as e:
            raise StoreDown("s3") from e
        return h.hexdigest()

    def delete_object(self, sha):
        self._s3(self.s3.delete_object, Bucket=self.bucket, Key=self.key(sha))

    # ---- users
    def users(self):
        with self._tx() as c:
            rows = c.execute(f"select {', '.join(_USER_COLS)} from users order by pos, id").fetchall()
        return [dict(zip(_USER_COLS, r)) for r in rows]

    def save_users(self, users):
        with self._tx() as c, c.cursor() as cur:
            cur.execute("select pg_advisory_xact_lock(%s)", (_LOCK_KEY + 2,))
            cur.execute("delete from users where not (id = any(%s))", ([u["id"] for u in users],))
            self._put_users(cur, users)

    @staticmethod
    def _put_users(cur, users):
        if users:
            cur.executemany(
                "insert into users (pos, id, email, name, role, brand_name, password_hash) values (%s,%s,%s,%s,%s,%s,%s) "
                "on conflict (id) do update set pos=excluded.pos, email=excluded.email, name=excluded.name, "
                "role=excluded.role, brand_name=excluded.brand_name, password_hash=excluded.password_hash",
                [(i, *(u.get(k) for k in _USER_COLS)) for i, u in enumerate(users)])


def _file_row(r):
    return (r.path, *classify(r.path), r.sha, r.size, r.mtime_ns, r.media)


class _Guarded:
    """A pool connection (one transaction) whose connection errors come out as StoreDown."""

    def __init__(self, cm, down):
        self.cm, self.down = cm, down

    def __enter__(self):
        try:
            return self.cm.__enter__()
        except self.down as e:
            raise StoreDown("db") from e

    def __exit__(self, et, ev, tb):
        try:
            swallowed = self.cm.__exit__(et, ev, tb)
        except self.down as e:
            raise StoreDown("db") from e
        if ev is not None and isinstance(ev, self.down):
            raise StoreDown("db") from ev
        return swallowed


_backend = None
_backend_lock = threading.Lock()


def backend():
    global _backend
    with _backend_lock:
        if _backend is None:
            _backend = Backend()
        return _backend


# ------------------------------------------------------------------ restore
def _mtime(p, ns):
    os.utime(p, ns=(ns, ns))


def restore(root, be, say=lambda _m: None):
    """Fill the working folder from the stores. Returns counts. Only ever writes local files, never the stores.

    Skipped when the marker says the folder is already a complete working copy of this store: then local changes and
    deletions made while the app was down are real and Sync sends them. Otherwise every stored file is put back; a file
    already there with the right content is left alone (so an interrupted restore continues), and a different one is
    replaced unless it is newer than the stored one. Nothing is marked ready unless every file arrived intact."""
    root = Path(root)
    meta = be.meta()
    if not meta.get("imported"):
        raise RuntimeError("the database has no imported data yet: run `python scripts/storage.py import` first")
    root.mkdir(parents=True, exist_ok=True)
    m = read_marker(root)
    if m.get("store_id") == meta["store_id"] and m.get("state") == "ready":
        return {"skipped": True}
    write_marker(root, store_id=meta["store_id"], state="restoring")
    manifest = be.manifest()
    done, recheck, seen, lock = Counter(), [], {}, threading.Lock()
    for rel, _ in walk(root):                                # leftovers of an interrupted restore
        if rel.rsplit("/", 1)[-1].startswith(".restore-") and rel.endswith(".tmp"):
            (root / rel).unlink()

    def count(k):
        with lock:
            done[k] += 1

    def content(p, st):                                     # one read per inode: hard links share it
        k = (st.st_dev, st.st_ino)
        if k not in seen:
            seen[k] = sha_file(p)
        return seen[k]

    def needed(rel):
        sha, size, mtime, _ = manifest[rel]
        p = root / rel
        st = _lstat(p)
        if st is None:
            p.parent.mkdir(parents=True, exist_ok=True)
            return True
        if not stat.S_ISREG(st.st_mode):
            raise RuntimeError(f"{rel}: not a regular file in the working folder")
        if st.st_size == size and content(p, st) == sha:
            count("kept")
            return False
        if st.st_mtime_ns > mtime:
            with lock:
                recheck.append(rel)
            count("newer_local")
            return False
        return True

    for rel, raw, mtime in be.iter_documents():
        if rel not in manifest or not needed(rel):
            continue
        if hashlib.sha256(raw).hexdigest() != manifest[rel][0]:
            raise RuntimeError(f"{rel}: the stored bytes do not match their SHA-256")
        tmp = (root / rel).with_name(f".restore-{uuid.uuid4().hex}.tmp")
        tmp.write_bytes(raw)
        _mtime(tmp, mtime)
        tmp.replace(root / rel)
        count("documents")
    say(f"documents: {done['documents']} written")

    by_sha = {}
    for rel, (sha, _size, _m, media) in manifest.items():
        if media:
            by_sha.setdefault(sha, []).append(rel)

    def place(item):
        sha, rels = item
        todo = [r for r in sorted(rels) if needed(r)]
        if not todo:
            return
        fd, name = tempfile.mkstemp(prefix=".restore-", suffix=".tmp", dir=root)
        src = Path(name)
        try:
            with os.fdopen(fd, "wb") as f:
                if retry(lambda: be.get_object(sha, f)) != sha:
                    raise RuntimeError(f"object {sha[:12]}: the stored content does not match its SHA-256")
            os.chmod(src, 0o644)
            for r in todo:
                tmp = (root / r).with_name(f".restore-{uuid.uuid4().hex}.tmp")
                if linkable(r):
                    _link(src, tmp)
                else:
                    shutil.copyfile(src, tmp)
                _mtime(tmp, manifest[r][2])                  # links share one mtime: the last one set
                tmp.replace(root / r)
                count("media")
        finally:
            src.unlink(missing_ok=True)

    with ThreadPoolExecutor(8) as ex:
        for i, _ in enumerate(ex.map(place, by_sha.items()), 1):
            if i % 200 == 0:
                say(f"media: {i}/{len(by_sha)} objects")
    write_marker(root, store_id=meta["store_id"], state="ready", synced_ns=time.time_ns(), recheck=recheck)
    return dict(done)


def _link(src, dst):
    try:
        os.link(src, dst)
    except OSError:                                          # other filesystem, too many links: copy
        shutil.copy2(src, dst)


def link_or_copy(src, dst):
    """copy_function for shutil.copytree: a hard link for the media names linkable() allows, else a normal copy."""
    if linkable(dst) and not os.path.islink(src):
        _link(src, dst)
    else:
        shutil.copy2(src, dst)
    return dst


# ------------------------------------------------------------------ sync
class Sync:
    """Sends local changes to the stores. `pending` maps a path to the number of its latest change and loses it only
    after the change is committed, so an outage or a crash never drops work (a crash is caught by the next scan)."""

    def __init__(self, root, be):
        self.root, self.be = Path(root), be
        self.lock = threading.Lock()
        self.pending, self.seq, self.defer = {}, 0, {}
        self.blocked = set()                                 # vanished files the delete guard refused to delete
        self.is_blocked = False
        self.last_error, self.watching = None, False
        self.orphans, self.inodes, self.lost = set(), {}, deque()
        self._gone_rows, self.last_gone = None, 0.0
        self.rescan = False                                  # set by the watch thread
        self.scan_due, self.scanned = 0.0, None              # scanned: (seq, time_ns) of a scan not yet fully sent
        self.stop_event, self.wake = threading.Event(), threading.Event()
        self.threads = []
        meta = be.meta()
        m = read_marker(root)
        if not meta.get("imported") or m.get("store_id") != meta["store_id"] or m.get("state") != "ready":
            raise RuntimeError(f"{root} is not a restored working copy of this database: "
                               "run `python scripts/storage.py restore` before starting the app")
        self.store_id, self.synced_ns = meta["store_id"], int(m.get("synced_ns") or 0)
        self.manifest = be.manifest()
        self.refs = Counter(v[0] for v in self.manifest.values() if v[3])
        for rel in m.get("recheck") or []:
            self.add(rel)

    # ---- input
    def add(self, rel):
        if rel and not skipped(rel):
            with self.lock:
                self.seq += 1
                self.pending[rel] = self.seq

    def _done(self, rel, seq):
        with self.lock:
            if rel in self.pending and self.pending[rel] == seq:
                del self.pending[rel]
        self.defer.pop(rel, None)

    def _suspect(self, rel, st):
        known = self.manifest.get(rel)
        return known is None or known[1] != st.st_size or st.st_ctime_ns > self.synced_ns

    def scan(self):
        """Full walk: queue what is new, resized or touched since the last clean point, and what is missing."""
        t0, seen = time.time_ns(), set()
        for rel, st in walk(self.root):
            seen.add(rel)
            if stat.S_ISREG(st.st_mode) and self._suspect(rel, st):
                self.add(rel)
        for rel in [r for r in self.manifest if r not in seen and r not in self.blocked]:
            self.add(rel)
        with self.lock:
            self.scanned = (self.seq, t0 - 2_000_000_000)
        self.scan_due = time.monotonic() + (SCAN_EVERY_S if self.watching else SCAN_FALLBACK_S)

    # ---- output
    def round(self, final=False):
        """Send the current pending set once. Raises StoreDown when a store is unreachable (pending is untouched)."""
        with self.lock:
            items = dict(self.pending)
        now, files, gone, expanded = time.monotonic(), [], [], False
        for rel, seq in items.items():
            if not final and self.defer.get(rel, 0) > now:
                continue
            try:
                st = _lstat(self.root / rel)
            except OSError as e:
                self._fail(rel, e)
                continue
            if st is None:
                gone.append((rel, seq))
            elif stat.S_ISDIR(st.st_mode):
                expanded = True
                for r, s in walk(self.root, rel):
                    if stat.S_ISREG(s.st_mode) and self._suspect(r, s):
                        self.add(r)
                if rel in self.manifest:                     # a file became a folder
                    self._send([], [rel])
                self._done(rel, seq)
            elif not stat.S_ISREG(st.st_mode):
                self._done(rel, seq)                         # symlinks and devices are not stored
            elif final or not is_media(rel, st.st_size) or not 0 <= time.time() - st.st_mtime < MEDIA_SETTLE_S:
                files.append((rel, seq))
        batch, size = [], 0
        for rel, seq in files:
            try:
                rec = self._read(rel)
            except OSError as e:
                self._fail(rel, e)
                continue
            if rec is None:
                continue                                     # vanished just now: the next round sees it as gone
            batch.append((rec, seq))
            size += len(rec.raw or b"")
            if len(batch) >= 300 or size > 8 * 2**20:
                self._flush(batch)
                batch, size = [], 0
        self._flush(batch)
        if gone and not expanded:                            # new places first, so a move is never seen as a loss
            self._deletes(gone, final)
        self._collect_garbage()
        self._stamp()

    def _fail(self, rel, e):
        """This one file cannot be stored now: keep it, try again in a minute, let the others through."""
        self.last_error = f"file: {type(e).__name__}"
        self.defer[rel] = time.monotonic() + 60
        log.warning("not stored yet: %s (%s)", rel, type(e).__name__)

    def _read(self, rel):
        """The Rec of a local file, its media content already in S3. None when the file is gone."""
        p = self.root / rel
        st = _lstat(p)
        if st is None:
            return None
        if is_media(rel, st.st_size):
            k = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
            sha = self.inodes.get(k)
            if sha is None or not self.refs[sha]:
                try:
                    sha, size, f = snapshot(p)
                except FileNotFoundError:
                    return None
                with f:
                    if not self.refs[sha] and not self.be.has_object(sha, size):
                        self.be.put_object(sha, f)
                if time.time_ns() - st.st_mtime_ns > 2_000_000_000 and size == st.st_size:
                    if len(self.inodes) > 100_000:
                        self.inodes.clear()
                    self.inodes[k] = sha                     # only settled files: a same-tick rewrite must be re-read
            else:
                size = st.st_size
            return Rec(rel, sha, size, st.st_mtime_ns, True)
        try:
            raw = p.read_bytes()
        except FileNotFoundError:
            return None
        return Rec(rel, hashlib.sha256(raw).hexdigest(), len(raw), st.st_mtime_ns, False, raw)

    def _flush(self, batch):
        if not batch:
            return
        changed = []
        for rec, seq in batch:
            old = self.manifest.get(rec.path)
            new = (rec.sha, rec.size, rec.mtime_ns, rec.media)
            # A hard link's mtime is shared, so for media only the content counts.
            if old is None or (old[:2] + old[3:] != new[:2] + new[3:]) or (not rec.media and old != new):
                changed.append((rec, seq))
            else:
                self._done(rec.path, seq)
        if not changed:
            return
        try:
            self._send([r for r, _ in changed], [])
        except StoreDown:
            raise
        except Exception as e:                               # one bad file must not hold back the others
            if len(changed) == 1:
                self._fail(changed[0][0].path, e)
                return
            for one in changed:
                self._flush([one])
            return
        for rec, seq in changed:
            self._done(rec.path, seq)

    def _send(self, recs, deletes):
        self.be.apply(recs, deletes)
        for rel in [r.path for r in recs] + list(deletes):
            old = self.manifest.pop(rel, None)
            if old and old[3]:
                self.refs[old[0]] -= 1
                self.orphans.add(old[0])
        for r in recs:
            self.manifest[r.path] = (r.sha, r.size, r.mtime_ns, r.media)
            if r.media:
                self.refs[r.sha] += 1

    # ---- deletions
    def _deletes(self, gone, final):
        now = time.monotonic()
        known = {r for r, _ in gone}
        rows = {r for r in known if r in self.manifest}
        folders = known - rows
        if folders:
            for r in self.manifest:
                i = r.find("/")
                while i > 0:
                    if r[:i] in folders:
                        rows.add(r)
                        break
                    i = r.find("/", i + 1)
        rows -= self.blocked
        if rows:
            if rows != self._gone_rows:    # still growing: wait until the delete has finished
                self._gone_rows, self.last_gone = rows, now
            if not final and now - self.last_gone < DELETE_SETTLE_S:
                return
            rows = {r for r in rows if _lstat(self.root / r) is None}
            if not self._deletes_allowed(rows):
                self._block(rows)
            else:
                rows = sorted(rows)
                for i in range(0, len(rows), 5000):
                    self._send([], rows[i:i + 5000])
        self._gone_rows = None
        for r, seq in gone:
            self._done(r, seq)

    def _unexplained(self, rows):
        """Vanished files that neither moved to the trash (and are stored there) nor were purged from it."""
        audit = (self.root / "_trash" / "deletions.jsonl").is_file()
        moved = set()
        for r in self.manifest:
            p = r.split("/", 3)
            if p[0] == "_trash" and len(p) == 4:
                if p[2] == "sessions":
                    moved.add(p[3])
                elif p[2] == "collection":
                    moved.add("_collections/" + p[3])
        return [r for r in rows if not (audit and r.startswith("_trash/")) and r not in moved]

    def _deletes_allowed(self, rows):
        """The guard: an emptied or foreign working folder must never empty the database."""
        if not rows:
            return True
        if self.is_blocked:
            return False
        m = read_marker(self.root)
        if m.get("store_id") != self.store_id or m.get("state") != "ready":
            return False
        if not any(stat.S_ISREG(st.st_mode) and not skipped(r) for r, st in walk(self.root)):
            return False
        now, lost = time.monotonic(), self._unexplained(rows)
        if not lost:
            return True
        while self.lost and now - self.lost[0][0] > DELETE_WINDOW_S:
            self.lost.popleft()
        live = sum(1 for r in self.manifest if not r.startswith("_trash/"))
        before = sum(n for _, n in self.lost)
        if before + len(lost) > min(DELETE_MAX, max(50, (live + before) // 2)):
            # A move whose new place we have not seen yet looks the same: look once more before refusing.
            fresh = [r for r, st in walk(self.root, "_trash") if stat.S_ISREG(st.st_mode) and r not in self.manifest
                     and not skipped(r)]
            if fresh:
                self._flush([(rec, None) for rec in map(self._read, fresh) if rec])
                lost = self._unexplained(rows)
            if before + len(lost) > min(DELETE_MAX, max(50, (live + before) // 2)):
                return False
        self.lost.append((now, len(lost)))
        return True

    def _block(self, rows):
        self.is_blocked = True
        self.blocked |= rows
        self.last_error = (f"delete guard: {len(self.blocked)} files are missing from the working folder; nothing was "
                           "deleted from the database. Restart the app to restore them")
        log.error(self.last_error)
        try:
            write_marker(self.root, store_id=self.store_id, state="blocked")
        except OSError:
            pass                                             # no folder, no marker: the next start restores anyway

    def _collect_garbage(self):
        """Delete objects no file uses any more, only when nothing is waiting (a move reuses its object)."""
        with self.lock:
            if self.pending:
                return
        for sha in list(self.orphans):
            if self.refs[sha] <= 0 and self.be.unreferenced(sha):
                self.be.delete_object(sha)
                del self.refs[sha]
            self.orphans.discard(sha)

    def _stamp(self):
        """After a scan is fully sent, move the clean point forward."""
        with self.lock:
            if self.scanned is None or self.is_blocked or any(s <= self.scanned[0] for s in self.pending.values()):
                return
            (_, at), self.scanned = self.scanned, None
        m = read_marker(self.root)
        if m.get("store_id") == self.store_id and m.get("state") == "ready":
            self.synced_ns = at
            write_marker(self.root, store_id=self.store_id, state="ready", synced_ns=at)

    # ---- threads
    def start(self):
        for target in (self._watch, self._work):
            t = threading.Thread(target=target, name=f"store-{target.__name__[1:]}", daemon=True)
            t.start()
            self.threads.append(t)
        return self

    def stop(self):
        """Send everything that is left (bounded), then end. What could not be sent is found by the next start's scan."""
        self.stop_event.set()
        self.wake.set()
        end = time.monotonic() + STOP_FLUSH_S + 10            # below the container's 45 s stop_grace_period
        for t in self.threads:
            t.join(max(0, end - time.monotonic()))

    def alive(self):
        return any(t.name == "store-work" and t.is_alive() for t in self.threads)

    def _watch(self):
        root = os.path.realpath(self.root)
        while not self.stop_event.is_set():
            try:
                import watchfiles
                for changes in watchfiles.watch(root, watch_filter=None, debounce=400, step=50, rust_timeout=1000,
                                                yield_on_timeout=True, stop_event=self.stop_event, raise_interrupt=False):
                    if not self.watching:                    # events flow from here on: catch what came before
                        self.watching = self.rescan = True
                    for _, p in changes:
                        rel = os.path.relpath(p, root).replace(os.sep, "/")
                        if rel == ".":
                            self.rescan = True
                        elif not rel.startswith("../"):
                            self.add(rel)
                    if changes:
                        self.wake.set()
            except Exception as e:
                log.warning("file events are not available (%s); scanning every %ss", type(e).__name__, SCAN_FALLBACK_S)
            self.watching = False
            self.scan_due = min(self.scan_due, time.monotonic() + SCAN_FALLBACK_S)
            self.stop_event.wait(60)

    def _work(self):
        failures = 0
        while not self.stop_event.is_set():
            try:
                if self.rescan or time.monotonic() >= self.scan_due:
                    self.rescan = False
                    self.scan()
                if self.pending or self.orphans or self.scanned:
                    self.round()
                if failures:
                    failures, self.last_error = 0, None
                elif not self.is_blocked and not self.defer:
                    self.last_error = None
                delay = 0.5
            except Exception as e:
                failures += 1
                self.last_error = f"store unreachable: {e}" if isinstance(e, StoreDown) else f"sync: {type(e).__name__}"
                log.warning("sync failed (%s), %d waiting", self.last_error, len(self.pending),
                            exc_info=None if isinstance(e, StoreDown) else e)
                delay = min(30, 2 ** min(failures, 5))
                self.stop_event.wait(delay)
                continue
            self.wake.wait(delay)
            self.wake.clear()
        deadline = time.monotonic() + STOP_FLUSH_S
        try:
            self.scan()
            while (self.pending or self.scanned) and time.monotonic() < deadline:
                self.round(final=True)
                if self.is_blocked or (self.pending and all(r in self.defer for r in self.pending)):
                    break
        except Exception as e:
            log.warning("final flush incomplete (%s); the next start sends the rest", type(e).__name__)


# ------------------------------------------------------------------ used by the app
_sync = None


def start():
    """App startup: begin syncing. Refuses to run on a folder that was not restored."""
    global _sync
    if enabled() and _sync is None:
        _sync = Sync(config.UPLOADS, backend()).start()


def stop():
    global _sync, _backend
    if _sync is not None:
        _sync.stop()
        _sync = None
    with _backend_lock:
        if _backend is not None:
            _backend.close()
            _backend = None


def health():
    """(http status, body) for /healthz. No addresses, paths or secrets: it is public."""
    if not enabled():
        return 200, {"status": "ok", "db": "disabled", "s3": "disabled", "pending": 0, "last_error": None}
    try:
        db, s3 = backend().ping()
    except Exception:
        db = s3 = False
    s = _sync
    ok = db and s3 and s is not None and s.alive()
    return (200 if ok else 503), {
        "status": "ok" if ok else "error", "db": "ok" if db else "down", "s3": "ok" if s3 else "down",
        "pending": len(s.pending) + len(s.blocked) if s else 0, "last_error": s.last_error if s else "sync not running"}


def eval_cache_load():
    """Every saved evaluation result as (key, signature, JSON text)."""
    with backend()._tx() as c:
        return c.execute("select key, sig, entry from eval_cache").fetchall()


def eval_cache_put(key, sig, entry):
    with backend()._tx() as c:
        c.execute("insert into eval_cache values (%s, %s, %s) on conflict (key) do update "
                  "set sig = excluded.sig, entry = excluded.entry", (key, sig, entry))


def load_users():
    """The user rows as dicts, in list order. Raises StoreDown; there is no fallback."""
    return backend().users()


def save_users(users):
    backend().save_users(users)
