"""FastAPI app: the pipeline as an API, plus the review-card UI at /.

Run:  uvicorn app.main:app --reload   (from full-workflow-api/)
"""

import io
import json
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.background import BackgroundTask
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import activity, auth, collection, config, dataset, evaluate, export, fetch, genmedia, guard, ingest, iterations, jobs, llm, pipeline, recap, report, runs, scoring, store, trash
from . import prompt_versions as pv
from . import score_only as so
from .config import STATIC


@asynccontextmanager
async def _lifespan(_app):
    auth.check_jwt_secret()            # Docker refuses to start on a missing or public secret (SEC-001)
    store.start()                      # Postgres + S3 sync (FEAT-025); does nothing without DATABASE_URL
    try:
        runs.recover_orphans()         # a run left "running" by a stopped server has no job any more: mark it partial
        jobs.recover_bulk_orphans()    # same for a bulk job's job.json (resumable with POST /api/bulk/{job_id}/resume)
        yield
    finally:
        store.stop()                   # sends what is left


# Every route needs a login unless it is listed here (SEC-005); tests/test_login_required_offline.py walks them all.
PUBLIC_ROUTES = frozenset({
    ("GET", "/"),                                             # the page itself; it holds no data
    ("POST", "/api/auth/login"), ("POST", "/api/auth/token"),
    ("GET", "/healthz"),                                      # container health check
    # the link's signed token is the key
    ("GET", "/review/blind/{token}"), ("GET", "/api/blind-review/{token}/videos"),
    ("GET", "/api/blind-review/{token}/videos/{video_id}/card"),
    ("POST", "/api/blind-review/{token}/videos/{video_id}/decision"),
    ("GET", "/api/blind-review/{token}/videos/{video_id}/clip"), ("GET", "/api/blind-review/{token}/videos/{video_id}/captions.vtt"),
    ("GET", "/api/blind-review/{token}/artifacts/{video_id}/frames/{file}"),
    # media: a signed link or a login, checked by _media_paths
    ("GET", "/api/videos/{video_id}/clip"), ("GET", "/api/videos/{video_id}/captions.vtt"), ("GET", "/artifacts/{path:path}"),
})


def _require_login(request: Request, current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    if current_user is None and (request.method, request.scope["route"].path) not in PUBLIC_ROUTES:
        raise HTTPException(401, "Please sign in", headers={"WWW-Authenticate": "Bearer"})


app = FastAPI(title="PartGram scale-worthiness review", version="1.0", lifespan=_lifespan,
              dependencies=[Depends(_require_login)])

Verdict = Literal["SCALE", "DO_NOT_SCALE", "DEFER_TO_HUMAN", "FLAG_AUTHENTICITY"]


class Decision(BaseModel):
    action: Literal["scale", "do_not_scale", "override"]
    override_verdict: Optional[Verdict] = None      # required when action == "override"
    note: str = ""
    reviewer: str = "anonymous"
    mode: Literal["card", "text"] = "card"          # which view the reviewer decided from
    elapsed_ms: Optional[int] = Field(default=None, ge=0)


class GroundTruthRows(BaseModel):
    rows: list[dict[str, Optional[str | int | float]]]   # one per video: video_id + the result columns


class ManualReviewRows(BaseModel):
    reviewer: str
    rows: list[dict[str, Optional[str | int | float]]]   # one per video: video_id + decision, reason, minutes_spent


class VideoUrl(BaseModel):
    url: str = ""                                   # blank clears it


class StartJob(BaseModel):
    force: bool = False                             # re-run videos that are already scored
    urls: dict[str, str] = Field(default_factory=dict)   # video_id -> URL, saved before the run
    prompt_id: Optional[str] = None                 # P6-family version to score with; default: the active one
    mode: str = "auto"                              # auto | resume | child (after the user confirmed the plan)


class PromptVersion(BaseModel):
    parent: str = "P6"                              # the version this one is derived from
    text: str                                       # the full template; {video_summary} exactly once
    note: str = ""                                  # what changed and why (from the error report)


class Adopt(BaseModel):
    id: str
    override_reason: str = ""                       # required when the version has not beaten P5


class SetProductionPrompt(BaseModel):
    id: str


class CreateReviewLink(BaseModel):
    reviewer_name: str = "guest_tester"
    expires_in_days: int = 7


class BlindDecision(BaseModel):
    verdict: Verdict
    note: str = ""
    elapsed_ms: Optional[int] = None


class AssignTester(BaseModel):
    user_id: str = Field(min_length=1, max_length=200)


class TesterSheet(BaseModel):
    rows: list[dict[str, Optional[str | int | float]]]   # one per video: video_id + decision, reason, minutes_spent



class StartIteration(BaseModel):
    prompt_id: str
    force: bool = False                             # re-score even when an answer for this exact prompt is cached
    note: str = ""


class BulkStart(BaseModel):
    session_ids: list[str] = Field(default_factory=list)
    prompt_id: str
    provider: str
    model: Optional[str] = None
    mode: str = "full"                 # "full" | "score_only"
    confirm: bool = False              # required for paid providers (anthropic, openai, gemini)


class BulkResume(BaseModel):
    confirm: bool = False
    provider: Optional[str] = None     # default: the job's; same model id on another provider -> mixed (FEAT-019)
    model: Optional[str] = None        # default: the job's (a resume cannot change the model id)


class RunResume(BaseModel):
    provider: Optional[str] = None     # default: the run's (latest pass); claude_code = this machine, anthropic = paid API
    model: Optional[str] = None        # default: the run's model id (same id on another provider -> mixed run)
    confirm: bool = False              # required for paid providers (anthropic, openai, gemini)


class NewCollection(BaseModel):
    source: str
    name: str = Field(min_length=1, max_length=100)
    children: int = Field(0, ge=0, le=collection.MAX_CHILDREN)


class MoreChildren(BaseModel):
    n: int = Field(ge=1, le=collection.MAX_CHILDREN)


class DeleteCollection(BaseModel):
    confirm_name: str = ""                          # the collection's name, typed by the admin


class RunIds(BaseModel):
    ids: list[str] = Field(default_factory=list)


class DeleteRuns(RunIds):
    confirm: str = ""                               # "delete N runs", typed by the admin
    reason: str = Field("", max_length=1000)        # why: removing runs changes the collection's evaluation


class TrashRestore(BaseModel):
    ids: Optional[list[str]] = None                 # session ids of the entry to restore; None = everything left
    standalone: bool = False                        # restore runs whose parent is missing without a collection


class TrashPurge(BaseModel):
    confirm: str = ""                               # the trash entry id, typed by the admin


class DatasetForm(BaseModel):
    tables: dict[str, list[dict[str, Optional[str | int | float]]]]   # file name -> rows from the form
    name: Optional[str] = None                      # the session's name


def _check(video_id):
    if video_id not in ingest.load_inputs()[0]:
        raise HTTPException(404, f"unknown video_id {video_id!r}")


def _set_url(video_id, url):
    _check(video_id)
    url = url.strip()
    if url:
        try:
            fetch.check_url(url)
        except ValueError as e:
            raise HTTPException(422, f"{video_id}: {e}") from e
    if url != (ingest.video_url(video_id) or ""):
        ingest.set_video_url(video_id, url)


def _not_while_running():
    if jobs.running():
        raise HTTPException(409, "the pipeline is running; wait for it to finish")


def _not_while_collection_test(cid):
    """scripts/run_collection_test.py runs in its own process; its test_summary.json says which runs are in progress."""
    t = collection._test_summary(cid) if collection._ID_RE.match(cid or "") else None
    if t and t["running"]:
        raise HTTPException(409, "a collection test is running on this collection; wait for it to finish")


def _deleted(m, before):
    """The response of a delete: the trash entry, what moved, what failed, and whether the open session was closed."""
    moved = [i["id"] for i in m["items"]]
    return {"trash_eid": m["eid"], "kind": m["kind"], "moved": moved, "failed": m["failed"],
            "collection_moved": m["collection_moved"], "complete": not m["failed"],
            "closed_open_session": before in moved and config.DATASET_ID is None}


def _check_session_access(session_id: str, current_user: Optional[auth.User]):
    """Ensure Brand users cannot access sessions owned by another brand, and testers reach only assigned sessions."""
    if not current_user or current_user.role == auth.Role.ADMIN:
        return
    if current_user.role == auth.Role.TESTER:
        if not dataset.is_assigned(session_id, current_user.id):
            raise HTTPException(403, f"Forbidden: session {session_id} is not assigned to you")
        return
    sess_file = config.UPLOADS / session_id / "session.json"
    if sess_file.exists():
        try:
            data = json.loads(sess_file.read_text(encoding="utf-8"))
            owner = data.get("owner_id")
            if owner and owner != current_user.id:
                raise HTTPException(403, f"Forbidden: session {session_id} belongs to another brand")
        except HTTPException:
            raise
        except Exception:
            pass


def _by(user: Optional[auth.User]):
    """Who made a write: {"user_id", "role"} of the logged-in user, or None without a login."""
    return {"user_id": user.id, "role": user.role.value} if user else None


def _deny_tester(current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """Testers see no AI output and change nothing outside their own blind review (FEAT-012): every route that shows
    scores, verdicts, prompts, ground truth or evaluation, or edits a dataset, refuses a tester login with 403.
    Testers use the session-scoped /api/tester/sessions/{id}/... routes instead."""
    if current_user and current_user.role == auth.Role.TESTER:
        raise HTTPException(403, "Forbidden: testers review blind through /api/tester/sessions/{id}/... only")


NO_TESTER = [Depends(_deny_tester)]


def _check_current_session_access(current_user: Optional[auth.User]):
    """Ensure Brand users cannot access or run pipeline on active session owned by another brand."""
    if not current_user or current_user.role == auth.Role.ADMIN:
        return
    cur = dataset.current_session()
    if current_user.role == auth.Role.TESTER:
        if not cur or not dataset.is_assigned(cur.get("id"), current_user.id):
            raise HTTPException(403, "Forbidden: the active session is not assigned to you")
        return
    if cur:
        owner = cur.get("owner_id")
        if owner and owner != current_user.id:
            raise HTTPException(403, "Forbidden: active session belongs to another brand")


def _own_open_session(current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """The open session is shared by the whole server: a brand may read or change it only when it owns it (or nobody does)."""
    _check_current_session_access(current_user)


OPEN_SESSION = [*NO_TESTER, Depends(_own_open_session)]      # every route that works on the open session


def _check_collection_access(rec, current_user: Optional[auth.User]):
    """A brand reaches a collection only when no source or run in it belongs to another brand."""
    for sid in {rec["source"], *collection.run_ids(rec)}:
        _check_session_access(sid, current_user)


def _collection_for(cid, current_user):
    try:
        _check_collection_access(collection._read(cid), current_user)
    except KeyError as e:
        raise HTTPException(404, f"unknown collection {cid!r}") from e



# --- Authentication & User Management Endpoints -----------------------------

@app.post("/api/auth/login", response_model=auth.Token)
def login_json(req: auth.LoginRequest):
    """Authenticate with JSON payload (email or username) and return JWT token."""
    user = auth.authenticate_user(req.identifier, req.password)
    if not user:
        raise HTTPException(401, "Invalid email or password")
    token = auth.create_access_token(user)
    return auth.Token(access_token=token, token_type="bearer", user=user)


@app.post("/api/auth/token", response_model=auth.Token)
async def login_token(request: Request):
    """OAuth2 compatible token endpoint supporting both form-data and JSON."""
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        body = await request.json()
        ident = body.get("username") or body.get("email", "")
        password = body.get("password", "")
    else:
        form = await request.form()
        ident = form.get("username") or form.get("email", "")
        password = form.get("password", "")

    user = auth.authenticate_user(str(ident or "").strip(), str(password or ""))
    if not user:
        raise HTTPException(401, "Invalid email or password")
    token = auth.create_access_token(user)
    return auth.Token(access_token=token, token_type="bearer", user=user)


@app.get("/api/auth/me", response_model=auth.User)
def get_me(current_user: auth.User = Depends(auth.get_current_user)):
    """Return profile of the currently authenticated user."""
    return current_user


# --- Admin User Management Endpoints (FEAT-009) ------------------------------

@app.get("/api/admin/users", response_model=list[auth.AdminUserResponse])
def admin_list_users(_user: auth.User = Depends(auth.require_admin)):
    """List all registered users. Admin-only."""
    return [
        auth.AdminUserResponse(
            id=u.id,
            email=u.email,
            name=u.name,
            role=u.role,
            brand_name=u.brand_name,
        )
        for u in auth.load_users()
    ]


@app.post("/api/admin/users", response_model=auth.AdminUserResponse, status_code=status.HTTP_201_CREATED)
def admin_create_user(body: auth.CreateUserRequest, _user: auth.User = Depends(auth.require_admin)):
    """Create a new user account with role assignment. Admin-only."""
    new_user = auth.create_user(body)
    return auth.AdminUserResponse(
        id=new_user.id,
        email=new_user.email,
        name=new_user.name,
        role=new_user.role,
        brand_name=new_user.brand_name,
    )


@app.put("/api/admin/users/{user_id}", response_model=auth.AdminUserResponse)
def admin_update_user(user_id: str, body: auth.UpdateUserRequest, current_admin: auth.User = Depends(auth.require_admin)):
    """Update user profile, role, or credentials. Blocks admin self-demotion."""
    updated = auth.update_user(user_id, body, current_admin=current_admin)
    return auth.AdminUserResponse(
        id=updated.id,
        email=updated.email,
        name=updated.name,
        role=updated.role,
        brand_name=updated.brand_name,
    )


@app.delete("/api/admin/users/{user_id}")
def admin_delete_user(user_id: str, current_admin: auth.User = Depends(auth.require_admin)):
    """Delete a user account. Blocks admin self-deletion."""
    auth.delete_user(user_id, current_admin=current_admin)
    return {"ok": True, "deleted": user_id}


@app.get("/api/admin/users/activity")
def admin_users_activity(_user: auth.User = Depends(auth.require_admin)):
    """Admin-only, read-only: every user with the sessions they own, decision counts by verdict, agreement with the AI,
    runs started and review sheets (app/activity.py). Never opens a session; no password hashes or tokens."""
    return activity.per_user_overview()


@app.get("/api/admin/users/{user_id}/activity")
def admin_user_activity(user_id: str, session_id: Optional[str] = None,
                        _user: auth.User = Depends(auth.require_admin)):
    """Admin-only, read-only: one user's sessions, run choices and per-video decisions next to the AI verdict.
    session_id narrows it to one session. 404 for an unknown user without activity or an unknown session."""
    if session_id is not None and (not config.DATASET_ID_RE.match(session_id) or not (config.UPLOADS / session_id).is_dir()):
        raise HTTPException(404, f"Session {session_id} not found")
    out = activity.user_detail(user_id, session_id)
    if out is None:
        raise HTTPException(404, f"no user or activity for {user_id!r}")
    return out


@app.get("/api/dataset", dependencies=OPEN_SESSION)
def get_dataset():
    return dataset.describe()


@app.get("/api/dataset/schema")
def get_schema():
    """The form's tables and columns, mirroring data-template/ (answer keys excluded)."""
    return dataset.schema()


@app.post("/api/dataset", dependencies=OPEN_SESSION)
def create_dataset(body: DatasetForm, current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """Build a dataset from the form rows. It becomes the active dataset, with a fresh runs/ folder."""
    _not_while_running()
    owner_id = current_user.id if current_user else None
    try:
        return dataset.create(body.tables, body.name, owner_id=owner_id)
    except dataset.DatasetError as e:
        raise HTTPException(422, {"message": str(e), "errors": e.errors}) from e


@app.post("/api/sessions/upload", dependencies=NO_TESTER)
@app.post("/api/dataset/upload", dependencies=NO_TESTER)
def upload_dataset(
    files: list[UploadFile] = File(...),
    name: Optional[str] = Form(None),
    brand_owner_id: Optional[str] = Form(None),
    current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)
):
    """Upload CSV files or a ZIP archive containing dataset CSVs (videos.csv, campaigns.csv, creators.csv, comments.csv).
    Validates schemas, auto-binds the Admin production prompt, and creates a new session."""
    _not_while_running()
    owner_id = current_user.id if current_user else None
    if current_user and current_user.role == auth.Role.ADMIN and brand_owner_id:
        owner_id = brand_owner_id

    files_dict = {}
    for f in files:
        fname = (f.filename or "").lower()
        content = f.file.read()
        if fname.endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(content)) as zf:
                    for zname in zf.namelist():
                        if zname.lower().endswith(".csv") and not zname.startswith("__MACOSX"):
                            files_dict[zname.split("/")[-1].lower()] = zf.read(zname)
            except zipfile.BadZipFile:
                raise HTTPException(422, "Malformed ZIP archive")
        elif fname.endswith(".csv"):
            files_dict[fname.split("/")[-1]] = content

    if not files_dict:
        raise HTTPException(422, "No CSV files found in upload")

    dataset.reset()
    tables = dataset.parse_csv_files(files_dict)
    try:
        desc = dataset.create(tables, name=name, owner_id=owner_id)
        cur = dataset.current_session() or {}
        return {
            "session_id": desc.get("id"),
            "name": cur.get("name"),
            "owner_id": cur.get("owner_id"),
            "prompts": cur.get("prompts"),
            "describe": desc,
        }
    except dataset.DatasetError as e:
        raise HTTPException(422, {"message": str(e), "errors": e.errors}) from e


@app.post("/api/dataset/reset", dependencies=NO_TESTER)
def reset_dataset():
    """New session: close the open one (it stays saved) and start from an empty form."""
    _not_while_running()
    return dataset.reset()


@app.get("/api/sessions")
def list_sessions(current_user: auth.User = Depends(auth.get_current_user)):
    """Saved sessions, most recently changed first. A brand sees the sessions it owns; a tester only the sessions
    assigned to them, reduced to what a blind reviewer may see (no counts of scores, decisions or ground truth)."""
    if current_user.role == auth.Role.TESTER:
        return [_tester_summary(x, current_user.id) for x in dataset.list_sessions(assignee_id=current_user.id)]
    owner_id = current_user.id if current_user.role == auth.Role.BRAND else None
    out = dataset.list_sessions(owner_id=owner_id)
    if current_user.role != auth.Role.ADMIN:
        for x in out:
            x.pop("assignees", None)                     # who reviews a session is the admin's business
    return out


@app.get("/api/sessions/verdicts", dependencies=NO_TESTER)
def session_verdicts(current_user: auth.User = Depends(auth.get_current_user)):
    """{session id: {prompt_id, videos: [{video_id, verdict, decided}]}} for the Sessions screen: every session the user
    may see that is on its own, plus the open one. Runs inside a collection are left out (there can be hundreds).
    Same verdicts as each session's own video list; null = not scored. Reads saved answers only, never a model."""
    owner_id = current_user.id if current_user.role == auth.Role.BRAND else None
    out = {}
    for sid in dataset.own_session_ids(owner_id):
        with config.pinned(config.session_paths(sid)):
            prompt = runs.view_prompt() or pipeline.pv.active()
            decided = {d["video_id"] for d in evaluate.read_decisions()}
            rec, stage = pipeline.recorded_run(), pipeline.pv.stage(prompt)
            out[sid] = {"prompt_id": prompt, "videos": [
                {"video_id": vid, "verdict": (pipeline.load_run(vid, stage, rec) or {}).get("verdict"), "decided": vid in decided}
                for vid in ingest.load_inputs()[0]]}
    return out


_TESTER_SUMMARY = ("id", "name", "created_at", "updated_at", "videos_in_form", "collection", "campaign")


def _tester_summary(x, user_id):
    """One session list entry for a tester: the campaign and their own sheet's state, nothing about the AI."""
    mine = (x.get("manual_review") or {}).get(user_id)
    return {k: x.get(k) for k in _TESTER_SUMMARY} | {"my_review": mine}


# --- Tester assignment (FEAT-012) ------------------------------------------------------------------------------

def _saved_session_or_404(session_id):
    if not config.DATASET_ID_RE.match(session_id or "") or not (config.UPLOADS / session_id / "session.json").is_file():
        raise HTTPException(404, f"Session {session_id} not found")


@app.post("/api/sessions/{session_id}/assignees")
def assign_tester(session_id: str, body: AssignTester, admin: auth.User = Depends(auth.require_admin)):
    """Admin-only: assign a tester account to a session. The user must exist with role tester (else 422).
    Assigning twice is a no-op. Child runs and copies of the session do not inherit assignees."""
    _saved_session_or_404(session_id)
    user = auth.get_user_by_id(body.user_id)
    if user is None or user.role != auth.Role.TESTER:
        raise HTTPException(422, f"{body.user_id!r} is not a tester account")
    return {"session_id": session_id, "assignees": dataset.assign(session_id, user.id, assigned_by=admin.id)}


@app.delete("/api/sessions/{session_id}/assignees/{user_id}")
def unassign_tester(session_id: str, user_id: str, _admin: auth.User = Depends(auth.require_admin)):
    """Admin-only: remove a tester's assignment. Their submitted inputs stay (GET .../tester-inputs); new writes 403."""
    _saved_session_or_404(session_id)
    try:
        return {"session_id": session_id, "assignees": dataset.unassign(session_id, user_id)}
    except KeyError:
        raise HTTPException(404, f"{user_id!r} is not assigned to session {session_id}") from None


@app.get("/api/sessions/{session_id}/tester-inputs")
def session_tester_inputs(session_id: str, user_id: Optional[str] = None,
                          _admin: auth.User = Depends(auth.require_admin)):
    """Admin-only, read-only: a tester's inputs in one session (sheet decision, reason, minutes, submitted status,
    blind decisions with note and elapsed time) per video, next to the AI verdict (app/activity.py). Still visible
    after the tester is unassigned. Without user_id: every tester assigned now or with inputs in the session."""
    _saved_session_or_404(session_id)
    assigned = {a.get("user_id") for a in dataset.assignees(session_id)}
    ids = [user_id] if user_id else activity.session_tester_ids(session_id) or []
    testers = [activity.per_session_reviewer_inputs(session_id, uid) | {"assigned": uid in assigned} for uid in ids]
    if user_id:
        return testers[0]
    return {"session_id": session_id, "testers": testers}


# Testers address a session by its id in the path, never through the server's single "open" session: a tester's
# review lands in the assigned session's folder (config.pinned(config.session_paths(id))) whatever an admin has open,
# and opening nothing means a tester never switches the session other users are looking at.

_AI_KEYS = frozenset({"score", "verdict", "model_verdict", "explanation", "prompt", "prompt_id", "active_prompt",
                      "prompt_sha256", "spoken_summary", "features", "ai_verdict", "ai_model_verdict", "ai_score",
                      "ai_prompt", "agrees_with_ai"})


def _strip_ai(x):
    """Server-side blinding for tester payloads: drop every AI field at any depth."""
    if isinstance(x, dict):
        return {k: _strip_ai(v) for k, v in x.items() if k not in _AI_KEYS}
    if isinstance(x, list):
        return [_strip_ai(v) for v in x]
    return x


def _tester_paths(session_id: str, user: auth.User):
    """The folders of a session a tester may review: 403 unless assigned (admins may preview any), 404 if unknown."""
    if user.role not in (auth.Role.TESTER, auth.Role.ADMIN):
        raise HTTPException(403, "Forbidden: blind review by login is for tester accounts")
    if user.role == auth.Role.TESTER and not dataset.is_assigned(session_id, user.id):
        raise HTTPException(403, f"Forbidden: session {session_id} is not assigned to you")
    _saved_session_or_404(session_id)
    return config.session_paths(session_id)


def _check_own_sheet(user: auth.User):
    """A tester's sheet is keyed by their user id; refuse one already written by someone else under that name."""
    sheet = ((dataset.current_session() or {}).get("manual_review") or {}).get(user.id) or {}
    if sheet.get("user_id") not in (None, user.id):
        raise HTTPException(409, "a review sheet with your user id already belongs to another user")


def _scan_notes(*texts):
    if any(t and guard.scan(str(t)) for t in texts):
        raise HTTPException(422, "Review note contains blocked injection patterns")


def _tester_sheet(m):
    m.pop("reviewers", None)                             # other reviewers' names and progress are not shown
    return _strip_ai(m)


def _scoped_media(c, base):
    """Point a blind card's media at the session-scoped routes under `base`, so they serve that session's files whatever
    session is open."""
    vid = c["video_id"]
    if c.get("video_url"):
        c["video_url"] = f"{base}/videos/{vid}/clip" + ("?" + c["video_url"].split("?", 1)[1] if "?" in c["video_url"] else "")
    if c.get("captions_url"):
        c["captions_url"] = f"{base}/videos/{vid}/captions.vtt"
    for f in c.get("frames") or []:
        if (f.get("url") or "").startswith("/artifacts/"):       # None: a dataset keyframe without an image
            f["url"] = f"{base}/artifacts/" + f["url"][len("/artifacts/"):]
    return c


def _clip_of(paths, video_id):
    with config.pinned(paths):
        _check(video_id)
        p = ingest.clip_path(video_id)
    if p is None:
        raise HTTPException(404, "no clip for this video")
    return FileResponse(p, media_type="video/mp4", headers={"Cache-Control": "no-cache"})


def _captions_of(paths, video_id):
    with config.pinned(paths):
        _check(video_id)
        return PlainTextResponse(pipeline.captions_vtt(video_id), media_type="text/vtt")


def _frame_of(paths, video_id, file):
    """One keyframe. Only frames: recaps (which show AI verdicts) are not reachable."""
    if "\0" in video_id + file:
        raise HTTPException(404, "not found")
    root = (paths["RUNS"] / video_id / "frames").resolve()
    p = (root / file).resolve()
    if not p.is_relative_to(paths["RUNS"].resolve()) or p.parent != root or not p.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


@app.get("/api/tester/sessions/{session_id}/videos")
def tester_videos(session_id: str, user: auth.User = Depends(auth.get_current_user)):
    """Tester: the assigned session's videos for blind review (no AI output), and which ones they decided."""
    with config.pinned(_tester_paths(session_id, user)):
        decided = {d.get("video_id") for d in evaluate.read_decisions() if d.get("user_id") == user.id}
        out = [{"video_id": vid, "brand": row.get("brand"), "creator": row.get("handle"), "caption": row.get("caption"),
                "decided": vid in decided, "hours_since_post": pipeline.num(row.get("hours_since_post")),
                "duration_s": pipeline.num(row.get("duration_s"))}
               for vid, row in ingest.load_inputs()[0].items()]
    return {"session_id": session_id, "reviewer": user.id, "videos": out}


@app.get("/api/tester/sessions/{session_id}/videos/{video_id}/card")
def tester_card(session_id: str, video_id: str, user: auth.User = Depends(auth.get_current_user)):
    """Tester: the blind review card (pipeline.blind_card, then every AI field stripped). Media URLs point at the
    session-scoped tester routes, so they serve this session's files whatever session is open."""
    with config.pinned(_tester_paths(session_id, user)):
        _check(video_id)
        c = _strip_ai(pipeline.blind_card(video_id))
    return _scoped_media(c, f"/api/tester/sessions/{session_id}")


@app.get("/api/tester/sessions/{session_id}/videos/{video_id}/clip")
def tester_clip(session_id: str, video_id: str, user: auth.User = Depends(auth.get_current_user)):
    return _clip_of(_tester_paths(session_id, user), video_id)


@app.get("/api/tester/sessions/{session_id}/videos/{video_id}/captions.vtt")
def tester_captions(session_id: str, video_id: str, user: auth.User = Depends(auth.get_current_user)):
    return _captions_of(_tester_paths(session_id, user), video_id)


@app.get("/api/tester/sessions/{session_id}/artifacts/{video_id}/frames/{file}")
def tester_frame(session_id: str, video_id: str, file: str, user: auth.User = Depends(auth.get_current_user)):
    return _frame_of(_tester_paths(session_id, user), video_id, file)


@app.get("/api/tester/sessions/{session_id}/manual-review")
def tester_manual_review(session_id: str, user: auth.User = Depends(auth.get_current_user)):
    """Tester: their own blind sheet in the assigned session (reviewer = their user id), videos.csv signals only."""
    with config.pinned(_tester_paths(session_id, user)):
        _check_own_sheet(user)
        return _tester_sheet(_gt(lambda: dataset.manual_review(user.id)))


@app.put("/api/tester/sessions/{session_id}/manual-review")
def tester_save_manual_review(session_id: str, body: TesterSheet, user: auth.User = Depends(auth.get_current_user)):
    """Tester: autosave their draft into the assigned session's session.json, attributed to their user id + role."""
    _scan_notes(*(r.get("reason") for r in body.rows))
    with config.pinned(_tester_paths(session_id, user)):
        _check_own_sheet(user)
        return _tester_sheet(_gt(lambda: dataset.save_manual_review_draft(user.id, body.rows, by=_by(user))))


@app.post("/api/tester/sessions/{session_id}/manual-review/submit")
def tester_submit_manual_review(session_id: str, body: TesterSheet, user: auth.User = Depends(auth.get_current_user)):
    """Tester: freeze their sheet in the assigned session and rewrite that session's manual_review.csv."""
    _scan_notes(*(r.get("reason") for r in body.rows))
    with config.pinned(_tester_paths(session_id, user)):
        _check_own_sheet(user)
        return _tester_sheet(_gt(lambda: dataset.submit_manual_review(user.id, body.rows, by=_by(user))))


@app.post("/api/tester/sessions/{session_id}/videos/{video_id}/decision")
def tester_decision(session_id: str, video_id: str, body: BlindDecision,
                    user: auth.User = Depends(auth.get_current_user)):
    """Tester: one blind decision, appended to the assigned session's runs/decisions.jsonl with their user id + role.
    The AI verdict is logged next to it for the admin's comparison but never returned to the tester."""
    _scan_notes(body.note)
    with config.pinned(_tester_paths(session_id, user)):
        _check(video_id)
        s = pipeline.load_run(video_id, pipeline.active_stage()) or {}   # a mixed run: from the provider that scored it
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "video_id": video_id,
            "reviewer": user.id,
            "user_id": user.id,
            "role": user.role.value,
            "action": body.verdict.lower(),
            "human_verdict": body.verdict,
            "ai_verdict": s.get("verdict"),
            "ai_model_verdict": s.get("model_verdict"),
            "ai_score": s.get("score"),
            "ai_prompt": s.get("prompt_id"),
            "agrees_with_ai": body.verdict == s.get("verdict") if s.get("verdict") else None,
            "note": body.note.strip(),
            "mode": "blind_card",
            "elapsed_ms": body.elapsed_ms,
        }
        with config.DECISIONS_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"status": "ok", "video_id": video_id, "human_verdict": body.verdict, "reviewer": user.id}


@app.get("/api/collections", dependencies=NO_TESTER)
def list_collections(current_user: auth.User = Depends(auth.get_current_user)):
    """Parent collections of sessions (runs of one source session), newest first, with a summary each. A brand sees
    only those made of its own sessions."""
    out = []
    for c in collection.listing():
        try:
            _check_collection_access(collection._read(c["id"]), current_user)
        except HTTPException:
            continue
        out.append(c)
    return out


@app.post("/api/collections", dependencies=NO_TESTER)
def create_collection(body: NewCollection, _admin: auth.User = Depends(auth.require_admin)):
    """New collection of a saved session, with `children` copies of it ("<name> · run 001", ...).
    The source is only read. Copies are APFS clones on macOS, plain copies elsewhere. Admin only."""
    _not_while_running()
    try:
        return collection.create(body.source, body.name, body.children)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/collections/{cid}", dependencies=NO_TESTER)
def get_collection(cid: str, current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """One collection: its runs' session ids and, once a batch has run, its test summary and report."""
    _collection_for(cid, current_user)
    try:
        return collection.get(cid)
    except KeyError as e:
        raise HTTPException(404, f"unknown collection {cid!r}") from e


@app.get("/api/collections/{cid}/evaluation", dependencies=NO_TESTER)
def evaluate_collection(cid: str, current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """The evaluation of every run (child session) of a collection, plus the mean across runs.
    Reads cached scores only: no model call. Whichever session was open stays open."""
    _collection_for(cid, current_user)
    _not_while_running()
    try:
        return collection.evaluations(cid)
    except KeyError as e:
        raise HTTPException(404, f"unknown collection {cid!r}") from e


@app.get("/api/collections/{cid}/reviews", dependencies=NO_TESTER)
def collection_reviews(cid: str, unique: bool = False,
                       current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """Submitted manual reviews of every run of a collection, per video; identical calls merged."""
    _collection_for(cid, current_user)
    _not_while_running()
    try:
        return collection.reviews(cid, unique)
    except KeyError as e:
        raise HTTPException(404, f"unknown collection {cid!r}") from e


@app.post("/api/collections/{cid}/children", dependencies=NO_TESTER)
def add_collection_children(cid: str, body: MoreChildren, _admin: auth.User = Depends(auth.require_admin)):
    """Add n more runs to a collection. Admin only."""
    _not_while_running()
    try:
        collection.add_children(cid, body.n)
        return collection.get(cid)
    except KeyError as e:
        raise HTTPException(404, f"unknown collection {cid!r}") from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/collections/{cid}/delete-preview")
def collection_delete_preview(cid: str, _admin: auth.User = Depends(auth.require_admin)):
    """What deleting the whole collection would move (every run; run 001 too when the parent was auto-created, the
    source of an explicit parent stays), per run its owner, assignees, locked ground truth, decision and iteration
    counts, open-now and running flags. Admin only; changes nothing."""
    try:
        return collection.delete_preview(cid)
    except KeyError as e:
        raise HTTPException(404, f"unknown collection {cid!r}") from e


@app.delete("/api/collections/{cid}")
def delete_collection(cid: str, body: DeleteCollection, admin: auth.User = Depends(auth.require_admin)):
    """Delete a whole collection: the parent and its runs move to the trash (uploads/_trash/), restorable by an admin.
    Needs confirm_name equal to the collection's name. Closes the open session if it is one of the runs. Admin only;
    409 while the pipeline or a collection test runs."""
    try:
        name = collection._read(cid)["name"]
    except KeyError as e:
        raise HTTPException(404, f"unknown collection {cid!r}") from e
    _not_while_running()
    _not_while_collection_test(cid)
    if body.confirm_name.strip() != name:
        raise HTTPException(422, "type the collection's name to confirm")
    before = config.DATASET_ID
    try:
        return _deleted(collection.delete(cid, by=_by(admin)), before)
    except KeyError as e:
        raise HTTPException(404, f"unknown collection {cid!r}") from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/api/collections/{cid}/runs/delete-preview")
def collection_runs_delete_preview(cid: str, body: RunIds, _admin: auth.User = Depends(auth.require_admin)):
    """What deleting the selected runs would move, and which ids it would refuse (not a run of this collection, run 001
    of an auto-created parent). Admin only; changes nothing."""
    if not body.ids:
        raise HTTPException(422, "select at least one run")
    try:
        return collection.runs_delete_preview(cid, body.ids)
    except KeyError as e:
        raise HTTPException(404, f"unknown collection {cid!r}") from e


@app.post("/api/collections/{cid}/runs/delete")
def delete_collection_runs(cid: str, body: DeleteRuns, admin: auth.User = Depends(auth.require_admin)):
    """Delete selected runs of a collection: they move to the trash and leave its run list; the parent stays and each
    removal is recorded with its reason (removed_runs). Needs confirm "delete N runs" (N = distinct ids) and a reason.
    Admin only; 409 while the pipeline or a collection test runs; 422 and nothing moved for any id outside the
    collection, run 001 of an auto-created parent, an empty list, a wrong confirm or a missing reason."""
    try:
        collection._read(cid)
    except KeyError as e:
        raise HTTPException(404, f"unknown collection {cid!r}") from e
    _not_while_running()
    _not_while_collection_test(cid)
    n = len(dict.fromkeys(body.ids))
    if body.confirm.strip() not in {f"delete {n} runs"} | ({"delete 1 run"} if n == 1 else set()):
        raise HTTPException(422, f"type 'delete {n} runs' to confirm")
    before = config.DATASET_ID
    try:
        return _deleted(collection.delete_runs(cid, body.ids, by=_by(admin), reason=body.reason), before)
    except KeyError as e:
        raise HTTPException(404, f"unknown collection {cid!r}") from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


def _trash_entry(eid):
    try:
        return trash.entry(eid)
    except (KeyError, OSError, ValueError) as e:
        raise HTTPException(404, f"unknown trash entry {eid!r}") from e


def _trash_not_busy(m):
    """409 while the pipeline runs, or a collection test runs on the entry's collection or a parent of its items."""
    _not_while_running()
    for cid in dict.fromkeys([m.get("cid")] + [(i.get("collection") or {}).get("id") for i in m.get("items") or []]):
        if cid:
            _not_while_collection_test(cid)


@app.get("/api/admin/trash")
def admin_trash(_admin: auth.User = Depends(auth.require_admin)):
    """Every trash entry (newest first) with its size, how many items are still in it, and the trash's total disk
    usage. Entries are kept until an admin purges them. Admin only."""
    out = []
    for m in trash.entries():
        try:
            size = trash.entry_bytes(m["eid"])
        except KeyError:
            continue
        pending = [i["id"] for i in m.get("items") or [] if not i.get("restored_at")]
        out.append(m | {"bytes": size, "pending_ids": pending, "pending": len(pending)})
    return {"entries": out, "count": len(out), "total_bytes": trash.disk_usage()}


@app.get("/api/admin/trash/{eid}")
def admin_trash_entry(eid: str, _admin: auth.User = Depends(auth.require_admin)):
    """One trash entry and a preview of restoring everything left in it: id conflicts, each run's parent status (live,
    restored with this entry, or missing and which trash entry holds it), runs of the collection held in other
    entries, warnings (owner missing, adopted prompt gone) and what would block the restore. Admin only."""
    m = _trash_entry(eid)
    try:
        preview = trash.plan(eid)
    except ValueError as e:
        preview = {"blocked": [str(e)], "items": [], "warnings": [], "other_trash": [], "collection": None}
    return {"entry": m, "bytes": trash.entry_bytes(eid), "preview": preview}


@app.post("/api/admin/trash/{eid}/restore")
def admin_trash_restore(eid: str, body: TrashRestore, admin: auth.User = Depends(auth.require_admin)):
    """Restore items of a trash entry under their original ids (all, or `ids`). 409 and nothing moved when an id is in
    use, a parent is full, or a run's parent is missing (the message names the trash entry holding it) unless
    standalone=true. Never opens the restored session. Admin only; 409 while the pipeline or a collection test runs."""
    m = _trash_entry(eid)
    _trash_not_busy(m)
    try:
        return trash.restore(eid, ids=body.ids, standalone=body.standalone, by=_by(admin))
    except trash.Conflict as e:
        raise HTTPException(409, str(e)) from e
    except KeyError as e:
        raise HTTPException(404, f"unknown trash entry {eid!r}") from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.delete("/api/admin/trash/{eid}")
def admin_trash_purge(eid: str, body: TrashPurge, admin: auth.User = Depends(auth.require_admin)):
    """Remove a trash entry for good. Needs confirm equal to the entry id (422 otherwise); audited. Admin only; 409
    while the pipeline or a collection test runs."""
    m = _trash_entry(eid)
    _trash_not_busy(m)
    if body.confirm.strip() != eid:
        raise HTTPException(422, "type the trash entry id to confirm")
    try:
        return trash.purge(eid, by=_by(admin))
    except KeyError as e:
        raise HTTPException(404, f"unknown trash entry {eid!r}") from e


@app.get("/api/session", dependencies=OPEN_SESSION)
def get_session():
    """The open session's memory (name, timestamps, form rows), or null."""
    return dataset.current_session()


@app.api_route("/api/session", methods=["PUT", "POST"], dependencies=OPEN_SESSION)
def save_session(body: DatasetForm, current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """Autosave the form. Opens a new session, owned by the logged-in user, when none is open. POST is for sendBeacon
    on page close. An open session never changes owner here."""
    owner_id = None
    if dataset.current_session() is None:
        _not_while_running()
        owner_id = current_user.id if current_user else None
    return dataset.save_draft(body.tables, body.name, owner_id=owner_id)


@app.post("/api/sessions/{session_id}/copy", dependencies=NO_TESTER)
def copy_session(session_id: str, current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """Duplicate a saved session, results included. The open session stays open."""
    _not_while_running()
    _check_session_access(session_id, current_user)
    try:
        return dataset.copy_session(session_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@app.delete("/api/sessions/{session_id}", dependencies=NO_TESTER)
def delete_session(session_id: str, current_user: auth.User = Depends(auth.get_current_user)):
    """Delete a saved session: its folder moves to the trash (uploads/_trash/), restorable by an admin. A run of a
    collection leaves its parent's run list. Closes it if it is open. Login required: admin, or the brand that owns it."""
    _not_while_running()
    _check_session_access(session_id, current_user)
    try:
        mark = collection.live_mark(dataset._saved_session(session_id))
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    if mark:
        _not_while_collection_test(mark["id"])
    try:
        return dataset.delete_session(session_id, by=_by(current_user))
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@app.get("/api/sessions/{session_id}/export", dependencies=NO_TESTER)
def export_session(session_id: str, media: bool = False, current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """Download a session's results as a ZIP: results.csv (one row per video), the decision log,
    every stage's JSON, the dataset, and - once locked - ground truth and the evaluation report.
    media=true also packs clips, audio, keyframes and recap videos (can be large)."""
    _check_session_access(session_id, current_user)
    try:
        path, name = export.build(session_id, media=media)
    except export.ExportError as e:
        raise HTTPException(404, str(e)) from e
    return FileResponse(path, media_type="application/zip", filename=name,
                        background=BackgroundTask(path.unlink, missing_ok=True))


@app.post("/api/sessions/{session_id}/review-links")
def create_session_review_link(
    session_id: str,
    body: CreateReviewLink,
    _user: auth.User = Depends(auth.require_admin),
):
    """Admin-only: Generate a signed shareable review link for blind tester evaluation."""
    sess_folder = config.UPLOADS / session_id
    if not sess_folder.is_dir():
        raise HTTPException(404, f"Session {session_id} not found")

    token = auth.create_review_token(
        session_id=session_id,
        reviewer_name=body.reviewer_name,
        expires_in_seconds=body.expires_in_days * 86400,
    )
    rec = {
        "token": token,
        "session_id": session_id,
        "reviewer_name": body.reviewer_name,
        "expires_in_days": body.expires_in_days,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "review_url": f"/review/blind/{token}",
    }
    links_file = sess_folder / "review_links.json"
    links = []
    if links_file.is_file():
        try:
            links = json.loads(links_file.read_text(encoding="utf-8"))
        except Exception:
            links = []
    links.append(rec)
    links_file.write_text(json.dumps(links, indent=2), encoding="utf-8")
    return rec


@app.get("/api/sessions/{session_id}/review-links")
def list_session_review_links(
    session_id: str,
    _user: auth.User = Depends(auth.require_admin),
):
    """Admin-only: List all generated review links for a session with completion counts."""
    sess_folder = config.UPLOADS / session_id
    if not sess_folder.is_dir():
        raise HTTPException(404, f"Session {session_id} not found")

    links_file = sess_folder / "review_links.json"
    links = []
    if links_file.is_file():
        try:
            links = json.loads(links_file.read_text(encoding="utf-8"))
        except Exception:
            links = []

    dec_log = sess_folder / "runs" / "decisions.jsonl"
    decisions = []
    if dec_log.is_file():
        for l in dec_log.read_text(encoding="utf-8").splitlines():
            if l.strip():
                try:
                    decisions.append(json.loads(l))
                except Exception:
                    pass

    for lk in links:
        rev = lk.get("reviewer_name")
        lk["completed_decisions"] = sum(1 for d in decisions if d.get("reviewer") == rev)
    return links


def _get_tester_session(token: str) -> tuple[dict, dict]:
    """(the link's payload, the folders of its session). The session is read pinned, never opened: a reviewer's visit
    must not switch the session other users are working in."""
    try:
        payload = auth.decode_review_token(token)
    except Exception as e:
        raise HTTPException(401, f"Invalid or expired review token: {e}") from e

    session_id = payload.get("session_id")
    sess_folder = config.UPLOADS / session_id
    if not sess_folder.is_dir() or not (sess_folder / "session.json").is_file():
        raise HTTPException(404, f"Session {session_id} not found")

    return payload, config.session_paths(session_id)


@app.get("/api/blind-review/{token}/videos")
def get_blind_review_videos(token: str):
    """Public / Tester: List videos for blind manual review without any AI scoring outputs."""
    token_data, paths = _get_tester_session(token)
    rev_name = token_data.get("name") or "guest_tester"
    with config.pinned(paths):
        decided = {d["video_id"] for d in evaluate.read_decisions() if d.get("reviewer") == rev_name}
        out = [{"video_id": vid, "brand": row.get("brand"), "creator": row.get("handle"), "caption": row.get("caption"),
                "decided": vid in decided, "hours_since_post": pipeline.num(row.get("hours_since_post")),
                "duration_s": pipeline.num(row.get("duration_s"))}
               for vid, row in ingest.load_inputs()[0].items()]
    return {"session_id": token_data.get("session_id"), "reviewer": rev_name, "videos": out}


@app.get("/api/blind-review/{token}/videos/{video_id}/card")
def get_blind_review_card(token: str, video_id: str):
    """Public / Tester: View video review card stripped of all AI outputs."""
    _, paths = _get_tester_session(token)
    with config.pinned(paths):
        _check(video_id)
        c = pipeline.blind_card(video_id)
    return _scoped_media(c, f"/api/blind-review/{token}")


@app.get("/api/blind-review/{token}/videos/{video_id}/clip")
def blind_clip(token: str, video_id: str):
    return _clip_of(_get_tester_session(token)[1], video_id)


@app.get("/api/blind-review/{token}/videos/{video_id}/captions.vtt")
def blind_captions(token: str, video_id: str):
    return _captions_of(_get_tester_session(token)[1], video_id)


@app.get("/api/blind-review/{token}/artifacts/{video_id}/frames/{file}")
def blind_frame(token: str, video_id: str, file: str):
    return _frame_of(_get_tester_session(token)[1], video_id, file)


@app.post("/api/blind-review/{token}/videos/{video_id}/decision")
def submit_blind_decision(token: str, video_id: str, body: BlindDecision):
    """Public / Tester: Submit independent human decision without exposure to AI results."""
    token_data, paths = _get_tester_session(token)
    _scan_notes(body.note)
    with config.pinned(paths):
        _check(video_id)
        s = pipeline.load_run(video_id, pipeline.active_stage()) or {}   # a mixed run: from the provider that scored it
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "video_id": video_id,
            "reviewer": token_data.get("name") or "guest_tester",
            "action": body.verdict.lower(),
            "human_verdict": body.verdict,
            "ai_verdict": s.get("verdict"),
            "ai_model_verdict": s.get("model_verdict"),
            "ai_score": s.get("score"),
            "ai_prompt": s.get("prompt_id"),
            "agrees_with_ai": body.verdict == s.get("verdict") if s.get("verdict") else None,
            "note": body.note.strip(),
            "mode": "blind_card",
            "elapsed_ms": body.elapsed_ms,
        }
        with config.DECISIONS_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"status": "ok", "video_id": video_id, "verdict": body.verdict, "reviewer": record["reviewer"]}


@app.get("/api/sessions/{session_id}/prompt-pack", response_class=PlainTextResponse, dependencies=NO_TESTER)
def prompt_pack(session_id: str, current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """One Markdown file to hand another AI for tuning P6: the brief and constraints, the current P6,
    the evaluation, and per video the exact input, the model's answer, human decisions and the real
    CAC outcome (misses first). The session must be open; outcomes appear once ground truth is locked."""
    _check_session_access(session_id, current_user)
    try:
        text, name = export.prompt_pack(session_id)
    except export.NotOpen as e:
        raise HTTPException(409, str(e)) from e
    except export.ExportError as e:
        raise HTTPException(404, str(e)) from e
    return PlainTextResponse(text, media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/api/sessions/{session_id}/open", dependencies=NO_TESTER)
def open_session(session_id: str, current_user: auth.User = Depends(auth.get_current_user)):
    # Allowed while a job runs: the job is pinned to its own session (app/jobs.py), so switching the
    # open session only changes what this user views. Mutating routes stay locked (409).
    _check_session_access(session_id, current_user)
    try:
        return dataset.open_session(session_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


def _read_upload(f, limit):
    data = f.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"{f.filename} is larger than {limit // 2**20} MB")
    return f.filename, data


def _gt(call):
    try:
        return call()
    except dataset.GroundTruthLocked as e:
        raise HTTPException(409, str(e)) from e
    except dataset.DatasetError as e:
        raise HTTPException(422, {"message": str(e), "errors": e.errors}) from e
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@app.get("/api/ground-truth", dependencies=OPEN_SESSION)
def get_ground_truth():
    """The open campaign's real results per video: draft, or locked with its SHA-256."""
    return _gt(dataset.ground_truth)


@app.put("/api/ground-truth")
def save_ground_truth(body: GroundTruthRows, _user: auth.User = Depends(auth.require_admin)):
    """Autosave the draft. Refused (409) once locked."""
    return _gt(lambda: dataset.save_ground_truth_draft(body.rows))


@app.post("/api/ground-truth/lock")
def lock_ground_truth(body: GroundTruthRows, _user: auth.User = Depends(auth.require_admin)):
    """Write ground_truth.csv and lock it for good. Evaluation measures against it."""
    return _gt(lambda: dataset.lock_ground_truth(body.rows))


@app.get("/api/manual-review", dependencies=OPEN_SESSION)
def get_manual_review(reviewer: str):
    """One reviewer's blind sheet: each video's videos.csv signals (no AI output) and their decisions."""
    return _gt(lambda: dataset.manual_review(reviewer))


@app.get("/api/reviews", dependencies=OPEN_SESSION)
def get_reviews():
    """Every reviewer of the open campaign, with their submitted decisions per video."""
    return _gt(dataset.reviews)


@app.delete("/api/manual-review", dependencies=OPEN_SESSION)
def delete_manual_review(reviewer: str):
    """Delete one reviewer's sheet (draft or submitted); manual_review.csv is rewritten without it."""
    return _gt(lambda: dataset.delete_manual_review(reviewer))


@app.put("/api/manual-review", dependencies=OPEN_SESSION)
def save_manual_review(body: ManualReviewRows,
                       current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """Autosave the reviewer's draft. Refused (409) once submitted. The sheet records the logged-in user's id + role."""
    with config.pinned(config.current_paths()):          # the whole write lands in the session open at the request
        return _gt(lambda: dataset.save_manual_review_draft(body.reviewer, body.rows, by=_by(current_user)))


@app.post("/api/manual-review/submit", dependencies=OPEN_SESSION)
def submit_manual_review(body: ManualReviewRows,
                         current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """Freeze the reviewer's sheet and rewrite manual_review.csv. Evaluation compares it with the AI.
    The sheet records the logged-in user's id + role (submitted_by)."""
    with config.pinned(config.current_paths()):
        return _gt(lambda: dataset.submit_manual_review(body.reviewer, body.rows, by=_by(current_user)))


@app.post("/api/dataset/answer-keys")
def upload_answer_keys(files: list[UploadFile] = File(...), _user: auth.User = Depends(auth.require_admin)):
    """ground_truth.csv and/or ground_truth_media.csv for the Evaluation tab."""
    try:
        return dataset.save_answer_keys([_read_upload(f, dataset.MAX_FILE_BYTES) for f in files])
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/api/videos/{video_id}/clip", dependencies=OPEN_SESSION)
def upload_clip(video_id: str, file: UploadFile = File(...)):
    """Upload the video file itself, instead of giving a URL. Re-scores the video on the next run."""
    _check(video_id)
    _not_while_running()
    try:
        dataset.save_clip(video_id, file.file)
    except ValueError as e:
        raise HTTPException(422, f"{video_id}: {e}") from e
    pipeline.invalidate(video_id)
    return pipeline.status(video_id)


@app.post("/api/video-files", dependencies=NO_TESTER)
def upload_video_file(file: UploadFile = File(...)):
    """Upload a video to this machine instead of linking it. Returns a file:// URL for the
    form's Video URL column; the pipeline reads the file from there like any other URL."""
    try:
        return {"url": dataset.save_video_file(file.file, file.filename)}
    except ValueError as e:
        raise HTTPException(422, f"{file.filename}: {e}") from e


@app.put("/api/videos/{video_id}/url", dependencies=OPEN_SESSION)
def set_url(video_id: str, body: VideoUrl):
    """The URL this video is downloaded from when the pipeline runs."""
    _set_url(video_id, body.url)
    return pipeline.status(video_id)


def _run_prompt(prompt_id):
    """A prompt id chosen for a run (not adopted by choosing it). None means the active one."""
    if not prompt_id:
        return None
    if prompt_id == pv.BASELINE:
        raise HTTPException(422, "P5 is scored in an iteration (POST /api/iterations), not in a pipeline run")
    try:
        pv.get(prompt_id)
    except KeyError:
        raise HTTPException(422, f"unknown prompt {prompt_id!r}") from None
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return prompt_id


def _admin_only_prompt(prompt_id, user):
    """Only admins choose a run's prompt; everyone else runs the effective one (adoption, else production)."""
    if prompt_id and (user is None or user.role != auth.Role.ADMIN):
        raise HTTPException(403, "Forbidden: Non-admin users cannot override the prompt version")


@app.get("/api/pipeline/plan", dependencies=NO_TESTER)
def pipeline_plan(prompt_id: Optional[str] = None,
                  current_user: auth.User = Depends(auth.get_current_user)):
    """What Start pipeline would do now (first run, resume, or a new child run) and the text to confirm. No model call.
    Login required; a brand only on a session it owns."""
    _check_current_session_access(current_user)
    _admin_only_prompt(prompt_id, current_user)
    prompt_id = _run_prompt(prompt_id) if prompt_id else None
    try:
        return runs.plan(prompt_id)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


@app.post("/api/pipeline/start", dependencies=NO_TESTER)
def start_pipeline(body: StartJob, current_user: auth.User = Depends(auth.get_current_user)):
    """Start a run (see app/runs.py): the first run in place, a resume of an unfinished one, or a new child run when
    the session already has a completed run (the response names the session to open). Poll /api/pipeline/status.
    The provider + model are the session's admin-set choice (PUT /api/llm), else the server default.
    Login required; a brand only on a session it owns."""
    _check_current_session_access(current_user)
    _admin_only_prompt(body.prompt_id, current_user)
    prompt_id = _run_prompt(body.prompt_id)
    if body.mode not in ("auto", "resume", "child"):
        raise HTTPException(422, "mode must be auto, resume or child")
    for vid, url in body.urls.items():
        _set_url(vid, url)
    try:
        started = runs.start(prompt_id, force=body.force, mode=body.mode, started_by=_by(current_user))
    except runs.Conflict as e:
        raise HTTPException(409, str(e)) from e
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return jobs.snapshot() | {"session_id": started["session_id"], "created_child": started["created_child"], "run": started["run"]}


@app.get("/api/pipeline/status", dependencies=NO_TESTER)       # the snapshot carries per-video verdicts
def pipeline_status(current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """The job's progress; session_id names the session it runs in (it may differ from the open one).
    "bulk" (an admin bulk job, kind "bulk"): {job_id, mode, prompt_id, provider, model, status, runs_total, runs_done,
    current_session, current_target, cancel_requested, stop_error, sessions: {sid: {status, videos, done, errors, error,
    target_session, created_child, run_n, answers_path}}}; non-admins get only {job_id, mode, status, runs_total,
    runs_done} (no other sessions' ids). A brand gets no per-video states of another brand's job."""
    snap = jobs.snapshot()
    b = snap.get("bulk")
    if b and (current_user is None or current_user.role != auth.Role.ADMIN):
        snap["bulk"] = {k: b[k] for k in ("job_id", "mode", "status", "runs_total", "runs_done")}
        snap["videos"], snap["session_id"] = {}, None
    elif snap.get("session_id"):
        try:
            _check_session_access(snap["session_id"], current_user)
        except HTTPException:
            snap["videos"] = {}                      # another brand's verdicts and errors; the progress counts stay
    return snap


# ---------------------------------------------------------------- bulk runs (FEAT-018, admin only; app/jobs.py)

def _bulk_ids(session_ids):
    """?session_ids=a&session_ids=b or ?session_ids=a,b"""
    return [x.strip() for v in session_ids or [] for x in v.split(",") if x.strip()]


def _bulk_plan(session_ids, prompt_id, provider, model, mode):
    try:
        return jobs.bulk_plan(session_ids, prompt_id, provider, model, mode)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


def _bulk_gate(plan, confirm, what="start"):
    """409 unless the plan may run now: no job running, no missing features (score_only), confirm for a paid provider."""
    if jobs.running():
        raise HTTPException(409, {"message": "a job is running; wait for it to finish", "code": "busy"})
    missing = {b["session_id"]: b["videos"] for b in plan["blocking"] if b["code"] == "missing_features"}
    if missing:
        raise HTTPException(409, {"message": "score-only needs cached vision features for the chosen provider + model; "
                                             "run the full pipeline on these first", "code": "missing_features",
                                  "missing": missing})
    if plan["confirm_required"] and not confirm:
        raise HTTPException(409, {"message": f"{plan['settings']['provider']} is a paid API: {what} again with "
                                             f"confirm=true", "code": "confirm_required", "preview": plan})


def _key_gate(plan):
    """The free key check (llm.check_key: Models API, no model call; a no-op for claude_code / ollama /
    openai_compatible) BEFORE a job takes the one-job slot: 422 key_rejected with the reason and the plan."""
    why = llm.check_key(plan["settings"]["provider"], plan["settings"]["model"])
    if why:
        raise HTTPException(422, {"message": why, "code": "key_rejected", "preview": plan})


@app.get("/api/bulk/plan")
def bulk_plan(session_ids: list[str] = Query(default=[]), prompt_id: str = "", provider: str = "",
              model: Optional[str] = None, mode: str = "full", _admin: auth.User = Depends(auth.require_admin)):
    """What a bulk job would do: per session the action (first / resume / child, or score_only), model calls (vision
    unless reused + one scoring per video), missing features (score_only), disk for new child runs; totals, paid flag,
    confirm text and blocking issues. No model call, nothing written. 422 for invalid settings."""
    return _bulk_plan(_bulk_ids(session_ids), prompt_id, provider, model, mode)


@app.get("/api/bulk")
def bulk_jobs(_admin: auth.User = Depends(auth.require_admin)):
    """Every bulk job, newest first: {job_id, status, settings, created_at, finished_at, cancelled, stop_error,
    resets_at (epoch s of a RateLimited reset, else None), interrupted_at, mixed, origin, runs_total, runs_done}."""
    return [{"job_id": j["job_id"], "status": j.get("status"), "settings": j.get("settings"),
             "created_at": j.get("created_at"), "finished_at": j.get("finished_at"),
             "cancelled": j.get("cancelled"), "stop_error": j.get("stop_error"), "resets_at": j.get("resets_at"),
             "interrupted_at": j.get("interrupted_at"), "mixed": bool(j.get("mixed")), "origin": j.get("origin"),
             "runs_total": len(j.get("sessions") or {}),
             "runs_done": sum(1 for e in (j.get("sessions") or {}).values() if e.get("status") == "done")}
            for j in jobs.list_jobs()]


@app.post("/api/bulk")
def bulk_start(body: BulkStart, admin: auth.User = Depends(auth.require_admin)):
    """Start one bulk job over body.session_ids (sequential, in the background; poll GET /api/pipeline/status).
    422: invalid settings (no / unknown session, bad mode, P5 / unknown prompt, unknown or unconfigured provider).
    409: a job is running; score_only with missing features ({missing: {session: [videos]}}); a paid provider without
    confirm ({preview: <plan>}). 422 key_rejected: a paid provider's key fails the free check (llm.check_key) before
    the job takes the slot. Returns {job_id, job (job.json), status (the snapshot)}."""
    plan = _bulk_plan(body.session_ids, body.prompt_id, body.provider, body.model, body.mode)
    _bulk_gate(plan, body.confirm)
    _key_gate(plan)
    try:
        job = jobs.start_bulk(body.session_ids, body.prompt_id, body.provider, body.model, body.mode,
                              started_by=_by(admin))
    except jobs.BulkMissingFeatures as e:
        raise HTTPException(409, {"message": str(e), "code": "missing_features", "missing": e.missing}) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if job is False:
        raise HTTPException(409, {"message": "a job is running; wait for it to finish", "code": "busy"})
    return {"job_id": job["job_id"], "job": job, "status": jobs.snapshot()}


@app.post("/api/bulk/cancel")
def bulk_cancel(_admin: auth.User = Depends(auth.require_admin)):
    """Stop the running bulk job after the video in progress (it ends partial, resumable). 409 when none runs."""
    if not jobs.cancel_bulk():
        raise HTTPException(409, "no bulk job is running")
    return {"cancelled": True, "status": jobs.snapshot()}


@app.get("/api/bulk/{job_id}")
def bulk_job(job_id: str, _admin: auth.User = Depends(auth.require_admin)):
    """A job's job.json plus "running", job-level "aggregate" KPIs, and per session "evaluation" (score_only:
    score_only.evaluate_answers on the session's locked ground truth; full: evaluate.run(run_missing=False) on
    the target session, metrics None when not available) and "run" (full: the run record of the session that ran).
    404 for an unknown job."""
    try:
        return jobs.evaluate_bulk_job(job_id)
    except KeyError:
        raise HTTPException(404, f"unknown bulk job {job_id!r}") from None


def _resume_plan(call):
    """A resume preview, HTTP-mapped: 404 unknown job / session, 409 no recorded run, 422 unusable settings."""
    try:
        return call()
    except KeyError as e:
        raise HTTPException(404, f"unknown job or session {e.args[0]!r}") from None
    except jobs.BulkConflict as e:
        raise HTTPException(409, {"message": str(e), "code": "no_run"}) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


def _resume_gate(plan, confirm):
    """409 unless the resume may start now (complete, running, busy, model_changed, missing features, paid without
    confirm: _bulk_gate), then the free key check (llm.check_key) BEFORE the job takes the one-job slot: 422
    key_rejected with the reason. No model call is made by any refusal."""
    codes = {b["code"]: b for b in plan["blocking"]}
    for code in ("complete", "running", "busy", "model_changed"):
        if code in codes:
            raise HTTPException(409, {"message": codes[code]["message"], "code": code, "preview": plan})
    _bulk_gate(plan, confirm, "resume")
    _key_gate(plan)


@app.get("/api/bulk/{job_id}/resume/plan")
def bulk_resume_plan(job_id: str, provider: Optional[str] = None, model: Optional[str] = None,
                     _admin: auth.User = Depends(auth.require_admin)):
    """What POST /api/bulk/{job_id}/resume would do with provider / model (default the job's): {kind: "bulk", job_id,
    action: resume|mixed|child, calls: {vision, scoring, total}, paid, confirm_required, execution_mode, confirm_text,
    blocking: [{code, message, ...}], can_start, settings, sessions}. No model call; the only write is job.json when a
    session is reconciled with a run finished elsewhere (BUG-004). 404 / 422."""
    return _resume_plan(lambda: jobs.bulk_resume_plan(job_id, provider, model))


@app.post("/api/bulk/{job_id}/resume")
def bulk_resume(job_id: str, body: Optional[BulkResume] = None, admin: auth.User = Depends(auth.require_admin)):
    """Run a partial job again: done sessions are skipped, score_only skips answered videos, a full run resumes its own
    run (cached videos make no call). body.provider / model (default the job's) switch the provider for the same model
    id: full runs become mixed runs, score-only lines record their provider. 404 unknown job; 422 its prompt / provider
    is no longer usable or the key is rejected (code key_rejected, checked before the slot is taken); 409 complete,
    running, a job is running, model_changed, missing features, or a paid provider without confirm (with preview).
    Nothing ever resumes on its own."""
    body = body or BulkResume()
    try:
        job = jobs.read_job(job_id)
    except KeyError:
        raise HTTPException(404, f"unknown bulk job {job_id!r}") from None
    if job.get("status") == "done":
        raise HTTPException(409, {"message": f"{job_id} is complete; start a new job", "code": "complete"})
    plan = _resume_plan(lambda: jobs.bulk_resume_plan(job_id, body.provider, body.model))
    _resume_gate(plan, body.confirm)
    try:
        out = jobs.resume_bulk(job_id, started_by=_by(admin), provider=body.provider, model=body.model)
    except jobs.BulkMissingFeatures as e:
        raise HTTPException(409, {"message": str(e), "code": "missing_features", "missing": e.missing}) from e
    except jobs.BulkConflict as e:
        raise HTTPException(409, {"message": str(e), "code": "conflict"}) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if out is False:
        raise HTTPException(409, {"message": "a job is running; wait for it to finish", "code": "busy"})
    return {"job_id": job_id, "job": out, "status": jobs.snapshot()}


# ---------------------------------------------------------------- stopped runs (FEAT-019, admin only)

@app.get("/api/admin/stopped")
def admin_stopped(_admin: auth.User = Depends(auth.require_admin)):
    """Every stopped run, newest first (resumes nothing; the only write is job.json when a bulk session is reconciled
    with a run finished elsewhere, BUG-004): partial bulk jobs and partial
    recorded session runs incl. collection runs. [{kind: "bulk"|"run", id, session_id, job_id, name, collection
    ({id, name, index} | null), prompt_id, provider, model, mixed, scored, videos, reason: cancelled|interrupted|
    stop_error|errors, stop_error, resets_at (epoch s | null), updated_at, mode, origin, run_n (run) | session_ids
    (bulk)}]"""
    return jobs.stopped()


@app.get("/api/admin/evaluations")
def admin_evaluations(
    campaign: Optional[str] = None,
    collection_id: Optional[str] = None,
    prompt_id: Optional[str] = None,
    model: Optional[str] = None,
    mode: str = "all",
    status: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=25, ge=1, le=200),
    _admin: auth.User = Depends(auth.require_admin),
):
    """Read-only all-runs evaluation metrics across full pipeline sessions/collections and score_only bulk jobs,
    grouped by campaign with summary KPIs, provider/model breakdown (excluding mixed=True), and pagination."""
    try:
        return jobs.all_evaluations(
            campaign=campaign,
            collection_id=collection_id,
            prompt_id=prompt_id,
            model=model,
            mode=mode,
            status=status,
            page=page,
            limit=limit,
        )
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/admin/runs/{session_id}/resume/plan")
def admin_run_resume_plan(session_id: str, provider: Optional[str] = None, model: Optional[str] = None,
                          _admin: auth.User = Depends(auth.require_admin)):
    """What POST /api/admin/runs/{session_id}/resume would do: {kind: "run", session_id, run_n, run_status, action:
    resume|mixed|child, calls: {vision, scoring, total}, paid, confirm_required, execution_mode, confirm_text, blocking,
    can_start, settings, sessions}. No model call, nothing written. 404 unknown session, 409 no recorded run, 422."""
    return _resume_plan(lambda: jobs.run_resume_plan(session_id, provider, model))


@app.post("/api/admin/runs/{session_id}/resume")
def admin_run_resume(session_id: str, body: Optional[RunResume] = None, admin: auth.User = Depends(auth.require_admin)):
    """Resume a session's stopped run (manual only) inside a one-session bulk-style job (origin "run_resume") in the
    one-job slot, in the background; poll GET /api/pipeline/status. The run is resumed pinned to its session
    (runs.run_for_session(allow_switch=True)): same provider -> resume, same model id on another provider -> the same
    run marked mixed, another model id -> a new child run. The open session is never changed.
    404 unknown session; 409 no_run / complete / running / busy / paid without confirm (confirm_required, preview);
    422 bad settings or key_rejected (free key check before the slot is taken). Returns {job_id, job, plan, status}."""
    body = body or RunResume()
    plan = _resume_plan(lambda: jobs.run_resume_plan(session_id, body.provider, body.model))
    _resume_gate(plan, body.confirm)
    st = plan["settings"]
    try:
        job = jobs.start_bulk([session_id], st["prompt_id"], st["provider"], st["model"], "full",
                              started_by=_by(admin), allow_switch=True, origin="run_resume")
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if job is False:
        raise HTTPException(409, {"message": "a job is running; wait for it to finish", "code": "busy"})
    return {"job_id": job["job_id"], "job": job, "plan": plan, "status": jobs.snapshot()}


_REPORT_FORMATS = ("markdown", "json", "csv")
_REPORT_MEDIA = {
    "markdown": ("text/markdown; charset=utf-8", "md"),
    "json": ("application/json", "json"),
    "csv": ("text/csv; charset=utf-8", "csv"),
}


def _validate_report_params(report_type: str, report_format: str, prompt_id: Optional[str]) -> Optional[str]:
    if report_type not in report.VALID_REPORT_TYPES:
        raise HTTPException(
            422,
            f"unknown report type {report_type!r}: expected one of {', '.join(report.VALID_REPORT_TYPES)}",
        )
    if report_format not in _REPORT_FORMATS:
        raise HTTPException(
            422,
            f"unknown format {report_format!r}: expected one of {', '.join(_REPORT_FORMATS)}",
        )
    return _run_prompt(prompt_id)


def _report_response(content: str, report_format: str, stem: str, download: bool) -> Response:
    media_type, ext = _REPORT_MEDIA[report_format]
    headers = {"Content-Disposition": f'attachment; filename="{stem}.{ext}"'} if download else {}
    return Response(content=content, media_type=media_type, headers=headers)


@app.get("/api/reports/session/{sid}")
def report_session(
    sid: str,
    prompt_id: Optional[str] = None,
    report_type: str = Query(default="all", alias="type"),
    report_format: str = Query(default="markdown", alias="format"),
    download: bool = False,
    _admin: auth.User = Depends(auth.require_admin),
):
    """Read-only evaluation report for a single session (Markdown, JSON, or CSV). Admin only."""
    prompt_id = _validate_report_params(report_type, report_format, prompt_id)
    try:
        report._session_paths(sid)
    except ValueError as e:
        raise HTTPException(404, str(e)) from None
    out = report.generate_session_report(
        sid,
        prompt_id=prompt_id,
        report_type=report_type,
        format_type=report_format,
        na=config.NA,
    )
    return _report_response(out, report_format, f"report-{sid}", download)


@app.get("/api/reports/sessions")
def report_sessions(
    ids: Optional[str] = None,
    limit: int = Query(default=20, ge=0, le=500),
    prompt_id: Optional[str] = None,
    report_type: str = Query(default="all", alias="type"),
    report_format: str = Query(default="markdown", alias="format"),
    download: bool = False,
    _admin: auth.User = Depends(auth.require_admin),
):
    """Read-only comparative evaluation report across multiple sessions (Markdown, JSON, or CSV). Admin only."""
    prompt_id = _validate_report_params(report_type, report_format, prompt_id)
    session_ids: Optional[list[str]] = None
    if ids is not None:
        parsed = [s.strip() for s in ids.split(",") if s.strip()]
        if parsed:
            for sid in parsed:
                try:
                    report._session_paths(sid)
                except ValueError as e:
                    raise HTTPException(404, str(e)) from None
            session_ids = parsed
    out = report.generate_sessions_report(
        session_ids=session_ids,
        prompt_id=prompt_id,
        limit=limit,
        format_type=report_format,
        na=config.NA,
    )
    return _report_response(out, report_format, "report-sessions", download)


@app.get("/api/reports/collection/{cid}")
def report_collection(
    cid: str,
    prompt_id: Optional[str] = None,
    report_type: str = Query(default="all", alias="type"),
    report_format: str = Query(default="markdown", alias="format"),
    download: bool = False,
    _admin: auth.User = Depends(auth.require_admin),
):
    """Read-only evaluation report for a collection across all its runs (Markdown, JSON, or CSV). Admin only."""
    _validate_report_params(report_type, report_format, prompt_id)
    try:
        out = report.generate_collection_report(cid, format_type=report_format, na=config.NA)
    except KeyError:
        raise HTTPException(404, f"unknown collection {cid!r}") from None
    return _report_response(out, report_format, f"report-{cid}", download)


@app.get("/healthz")
def healthz():
    """Container health check, public: database, object store and changes still waiting to be stored."""
    code, body = store.health()
    return JSONResponse(body, status_code=code)


@app.get("/api/health")
def health():
    return {"ok": True, "llm": config.llm_choice(), "model": config.llm_choice()["model"], "videos": len(ingest.load_inputs()[0]),
            "tts": genmedia.tts_engine(), "image_generation": genmedia.available()}


@app.get("/api/videos", dependencies=NO_TESTER)
def list_videos(prompt: Optional[str] = None,
                current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """Step 1 - what was ingested, and how far each video is through the pipeline. `prompt` lists the
    answers of that version (as chosen for a run); default: the active one. Unknown id or P5: 422."""
    _check_current_session_access(current_user)
    if current_user and current_user.role != auth.Role.ADMIN:
        prompt = runs.view_prompt() or pipeline.pv.active()   # its run's answers; else what the next run uses
    else:
        prompt = _run_prompt(prompt) or runs.view_prompt()
    decided = {d["video_id"] for d in evaluate.read_decisions()}
    stage = pipeline.pv.stage(prompt) if prompt else pipeline.active_stage()
    rec = pipeline.recorded_run()            # a mixed run (FEAT-019): each video from the provider that scored it
    out = []
    for vid, row in ingest.load_inputs()[0].items():
        choice = pipeline.video_choice(vid, rec, stage)
        s = pipeline.load(vid, stage, choice) or {}
        out.append({"video_id": vid, "brand": row.get("brand"), "creator": row.get("handle"),
                    "caption": row.get("caption"), "verdict": s.get("verdict"),
                    "score": s.get("score"), "decided": vid in decided,
                    "provider": choice["provider"] if s else None, "mixed": bool(rec.get("mixed")),
                    "prompt_id": prompt or pipeline.pv.active(), "active_prompt": pipeline.pv.active(),
                    **pipeline.status(vid, prompt)})
    return out


@app.post("/api/videos/{video_id}/process", dependencies=NO_TESTER)
def process(video_id: str, force: bool = False, prompt: Optional[str] = None,
            current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """Steps 2-7 for one video: preprocess, visual analysis, merge, P6 (or the chosen version), rule guard."""
    _check(video_id)
    _check_current_session_access(current_user)
    if prompt is not None and current_user and current_user.role != auth.Role.ADMIN:
        active_p = pipeline.pv.active()
        if prompt != active_p:
            raise HTTPException(403, "Forbidden: Non-admin users cannot override the prompt version")

    if current_user and current_user.role != auth.Role.ADMIN:
        prompt = pipeline.pv.active()
    else:
        prompt = _run_prompt(prompt) or runs.view_prompt()
    try:
        return pipeline.process(video_id, force=force, prompt_id=prompt)
    except Exception as e:                                   # surface the cause to the UI
        raise HTTPException(502, f"{type(e).__name__}: {e}") from e


@app.post("/api/process-all", dependencies=NO_TESTER)
def process_all(force: bool = False, prompt: Optional[str] = None,
                current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    _check_current_session_access(current_user)
    if prompt is not None and current_user and current_user.role != auth.Role.ADMIN:
        active_p = pipeline.pv.active()
        if prompt != active_p:
            raise HTTPException(403, "Forbidden: Non-admin users cannot override the prompt version")

    prompt_id = pipeline.pv.active() if (current_user and current_user.role != auth.Role.ADMIN) else (_run_prompt(prompt) or runs.view_prompt())
    results = {}
    for vid in ingest.load_inputs()[0]:
        try:
            results[vid] = pipeline.process(vid, force=force, prompt_id=prompt_id)["score"]["verdict"]
        except Exception as e:
            results[vid] = f"error: {type(e).__name__}: {e}"
    return results


@app.get("/api/videos/{video_id}/card", dependencies=NO_TESTER)
def get_card(video_id: str, prompt: Optional[str] = None,
             current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """Step 8 - the review card payload (the answer of `prompt`, default the active version)."""
    _check(video_id)
    _check_current_session_access(current_user)
    if current_user and current_user.role != auth.Role.ADMIN:
        prompt = runs.view_prompt() or pipeline.pv.active()
    else:
        prompt = _run_prompt(prompt) or runs.view_prompt()
    return pipeline.card(video_id, prompt)


@app.get("/api/videos/{video_id}/summary", response_class=PlainTextResponse, dependencies=OPEN_SESSION)
def get_summary(video_id: str, multimodal: bool = True):
    """Step 4 - the flatten() text: 6 sections, or 7 with CONTENT FEATURES."""
    _check(video_id)
    return pipeline.summary(video_id, multimodal)


def _recap_payload(campaign_id, language=None):
    """A recap's metadata plus the URLs of its files, or None when it has not been generated.
    language=None: the first recap that exists, Spanish first (recap.LANGUAGES_ORDER)."""
    for lang in ([language] if language else recap.LANGUAGES_ORDER):
        meta, d = recap.located(campaign_id, lang)
        if not meta:
            continue
        mp4 = d / "recap.mp4"
        base, v = f"/artifacts/{d.relative_to(config.RUNS).as_posix()}", int(mp4.stat().st_mtime)
        return dict(meta, language=meta.get("language") or lang,
                    **{k: auth.sign_media_url(f"{base}/{name}?v={v}", config.DATASET_ID) for k, name in
                       (("video_url", "recap.mp4"), ("captions_url", "recap.vtt"), ("chart_url", "chart.png"))})
    return None


def _check_campaign(campaign_id):
    # the id becomes a folder name, and uploaded datasets choose their own ids
    if not recap.campaign_videos(campaign_id) or not config.DATASET_ID_RE.match(campaign_id):
        raise HTTPException(404, f"unknown campaign_id {campaign_id!r}")


@app.get("/api/campaigns", dependencies=OPEN_SESSION)
def list_campaigns(prompt_id: Optional[str] = None):
    """Step 10 - campaigns, how many of their videos are scored, and their recap if generated."""
    out = {}
    from . import prompt_versions as pv
    r = runs.current()
    run_pid = r.get("prompt_id") if (r and isinstance(r, dict)) else None
    view_pid = prompt_id or runs.view_prompt() or run_pid or pv.active()
    for vid, row in ingest.load_inputs()[0].items():
        cid = row.get("campaign_id")
        if cid is None:
            continue
        c = out.setdefault(cid, {"campaign_id": cid, "brand": row.get("brand"),
                                 "brand_category": row.get("brand_category"), "videos": 0, "scored": 0,
                                 "prompt_id": view_pid})
        c["videos"] += 1
        c["scored"] += int(pipeline.status(vid, prompt_id=view_pid)["scored"])
    for cid, c in out.items():
        ok = config.DATASET_ID_RE.match(cid)
        c["recap"] = _recap_payload(cid) if ok else None
        c["recaps"] = {lang: _recap_payload(cid, lang) for lang in recap.LANGUAGES_ORDER} if ok else {}
    return list(out.values())


@app.post("/api/campaigns/{campaign_id}/recap", dependencies=OPEN_SESSION)
def make_recap(campaign_id: str, force: bool = False, language: Optional[Literal["en", "es"]] = None,
               prompt_id: Optional[str] = None):
    """Step 10 - build the ~45 s recap video for a campaign (script, voice, overlays, captions).
    Without `language` it is narrated in the campaign's own language, in the videos' voice. Each language
    is kept on its own, so an English recap does not replace the Spanish one."""
    _check_campaign(campaign_id)
    try:
        meta = recap.build(campaign_id, language=language, force=force, prompt_id=prompt_id)
    except recap.NotReady as e:
        raise HTTPException(409, str(e)) from e
    except Exception as e:
        raise HTTPException(502, f"{type(e).__name__}: {e}") from e
    return _recap_payload(campaign_id, meta.get("language"))


@app.get("/api/campaigns/{campaign_id}/recap", dependencies=OPEN_SESSION)
def get_recap(campaign_id: str, language: Optional[Literal["en", "es"]] = None):
    """The campaign's recap in `language`, or without it the first one made (Spanish first)."""
    _check_campaign(campaign_id)
    payload = _recap_payload(campaign_id, language)
    if payload is None:
        raise HTTPException(404, "no recap generated for this campaign yet")
    return payload


def _media_paths(request: Request, sid: Optional[str] = None, exp: int = 0, sig: str = "",
                 current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """The folders a media request may read: those of the session a signed link names, whatever session is open now;
    without a signature, the open session's, for a logged-in admin or the brand that owns it."""
    if sig:
        if not sid or not auth.media_signature_ok(request.scope["path"], sid, exp, sig):
            raise HTTPException(403, "this media link is not valid or has expired; reload the page")
        _saved_session_or_404(sid)
        return config.session_paths(sid)
    if current_user is None:
        raise HTTPException(401, "Please sign in", headers={"WWW-Authenticate": "Bearer"})
    _deny_tester(current_user)
    _check_current_session_access(current_user)
    return config.current_paths()


@app.get("/api/videos/{video_id}/clip")
def clip(video_id: str, paths: dict = Depends(_media_paths)):
    with config.pinned(paths):
        _check(video_id)
        p = ingest.clip_path(video_id)
    if p is None:
        raise HTTPException(404, "no clip for this video")
    return FileResponse(p, media_type="video/mp4", headers={"Cache-Control": "no-cache"})


@app.get("/api/videos/{video_id}/captions.vtt")
def captions(video_id: str, paths: dict = Depends(_media_paths)):
    with config.pinned(paths):
        _check(video_id)
        return PlainTextResponse(pipeline.captions_vtt(video_id), media_type="text/vtt")


@app.post("/api/videos/{video_id}/decision", dependencies=NO_TESTER)
def decide(video_id: str, body: Decision,
           current_user: Optional[auth.User] = Depends(auth.get_current_user_optional)):
    """Step 9 - the human decision, appended to runs/decisions.jsonl with the logged-in user's id + role
    (the free-text reviewer stays for display). Append-only: earlier lines are never rewritten."""
    with config.pinned(config.current_paths()):          # check and write in the same session, whatever opens meanwhile
        return _decide(video_id, body, current_user)


def _decide(video_id: str, body: Decision, current_user: Optional[auth.User]):
    _check(video_id)
    _check_current_session_access(current_user)
    if body.action == "override" and not body.override_verdict:
        raise HTTPException(422, "override needs override_verdict")
    if body.action == "override" and not body.note.strip():
        raise HTTPException(422, "override needs a note explaining why")

    s = pipeline.load_run(video_id, pipeline.active_stage()) or {}   # a mixed run: from the provider that scored it
    human = {"scale": "SCALE", "do_not_scale": "DO_NOT_SCALE"}.get(body.action, body.override_verdict)
    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "video_id": video_id,
        "reviewer": body.reviewer.strip() or "anonymous",
        "user_id": current_user.id if current_user else None,
        "role": current_user.role.value if current_user else None,
        "action": body.action,
        "human_verdict": human,
        "ai_verdict": s.get("verdict"),
        "ai_model_verdict": s.get("model_verdict"),
        "ai_score": s.get("score"),
        "ai_prompt": s.get("prompt_id"),
        "agrees_with_ai": human == s.get("verdict"),
        "note": body.note.strip(),
        "mode": body.mode,
        "elapsed_ms": body.elapsed_ms,
    }
    with config.DECISIONS_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


@app.get("/api/decisions", dependencies=OPEN_SESSION)
def decisions():
    return evaluate.read_decisions()


@app.get("/api/thresholds")
def get_thresholds():
    """The rule guard thresholds of the open session, and their defaults."""
    return dataset.get_thresholds()


@app.put("/api/thresholds", dependencies=OPEN_SESSION)
def put_thresholds(body: dict):
    """Change the rule guard thresholds; cached P5/P6 verdicts follow at once, no model call."""
    try:
        return dataset.set_thresholds(body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/llm")
def get_llm(_user: auth.User = Depends(auth.require_admin)):
    """The provider + model the open session runs on, the env default, and which providers are set up (admin only:
    it names env variables and local server URLs; other roles read GET /api/llm/status)."""
    return dataset.get_llm()


@app.get("/api/llm/status")
def llm_status(user: auth.User = Depends(auth.get_current_user)):
    """Read-only, any role: the provider + model the open session's next run uses and where it runs
    ("cloud_api" | "local_machine", see config.execution_mode). No keys, env names or base URLs."""
    _check_current_session_access(user)
    cur = config.llm_choice()
    return {"provider": cur["provider"], "model": cur["model"],
            "execution_mode": config.execution_mode(cur["provider"])}


@app.get("/api/llm/models")
def llm_models(provider: str, _user: auth.User = Depends(auth.require_admin)):
    """The models one provider offers now (Anthropic / OpenAI / Gemini list calls are free; local
    servers are asked directly). vision: true, false, or null when the provider does not say."""
    try:
        return llm.list_models(provider)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


@app.put("/api/llm")
def put_llm(body: dict, _user: auth.User = Depends(auth.require_admin)):
    """Admin only: choose the provider + model for the open session (brand runs use it). Cached answers of each
    model are kept apart, so the Review and Evaluation tabs show the chosen model's results."""
    _not_while_running()
    try:
        return dataset.set_llm(body)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/evaluate")
def get_evaluation(run_missing: bool = False, reviewer: Optional[list[str]] = Query(None), prompt: Optional[str] = None, _user: auth.User = Depends(auth.require_admin)):
    """P5 vs P6 vs the blind manual review against ground truth, feature accuracy, reviewer timing.
    run_missing=true scores any video that has not been processed yet (API calls).
    reviewer (repeatable) limits the human side to those reviewers; omitted = everyone.
    prompt: the version whose answers are evaluated as "P6" (default: the active one); unknown id or P5: 422."""
    prompt = _run_prompt(prompt) or runs.view_prompt()
    try:
        return evaluate.run(run_missing=run_missing, reviewers=reviewer, prompt_id=prompt)
    except Exception as e:
        raise HTTPException(502, f"{type(e).__name__}: {e}") from e


# --- Prompt versions and iterations (the Section 6 tuning loop) -----------------------------------

def _pv(call):
    try:
        return call()
    except KeyError as e:
        raise HTTPException(404, f"unknown {e.args[0]!r}") from e
    except pv.Conflict as e:
        raise HTTPException(409, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/prompts")
def list_prompts(_user: auth.User = Depends(auth.require_admin)):
    """Every prompt version (P5 baseline, built-in P6, P6.2, ...), the active one and the adoption log."""
    return _pv(pv.listing)


@app.post("/api/prompts/production")
@app.post("/api/prompt-versions/set-production")
def set_production_prompt(body: SetProductionPrompt, _user: auth.User = Depends(auth.require_admin)):
    """Set the system-wide production prompt version that non-admins will strictly use."""
    return _pv(lambda: pv.set_system_default(body.id))


@app.get("/api/prompts/production", dependencies=NO_TESTER)
@app.get("/api/prompt-versions/production", dependencies=NO_TESTER)
def get_production_prompt(_user: auth.User = Depends(auth.get_current_user)):
    """Get the current system-wide production prompt version."""
    return {"system_default_prompt": pv.system_default()}


@app.get("/api/prompts/effective", dependencies=NO_TESTER)
def get_effective_prompt(user: auth.User = Depends(auth.get_current_user)):
    """The prompt the open session's next run uses, ids only (no text), for any role:
    {effective_prompt_id, source: "session" (logged admin adoption) | "production", production_prompt_id}."""
    _check_current_session_access(user)
    return _pv(pv.effective)


@app.get("/api/prompts/{prompt_id}")
def get_prompt(prompt_id: str, _user: auth.User = Depends(auth.require_admin)):
    return _pv(lambda: pv.get(prompt_id))


@app.get("/api/prompts/{prompt_id}/diff", response_class=PlainTextResponse)
def diff_prompt(prompt_id: str, against: Optional[str] = None, _user: auth.User = Depends(auth.require_admin)):
    """Unified diff of a version against its parent, or against ?against=<id>."""
    return _pv(lambda: pv.diff(prompt_id, against))


@app.post("/api/prompts", status_code=201)
def create_prompt(body: PromptVersion, _user: auth.User = Depends(auth.require_admin)):
    """Save a new, immutable version derived from body.parent, in the global library (no campaign needed)."""
    return _pv(lambda: pv.create(body.parent, body.text, body.note))


@app.delete("/api/prompts/{prompt_id}")
def delete_prompt(prompt_id: str, _user: auth.User = Depends(auth.require_admin)):
    """Remove a version from the library. 409 while a run is in progress, a queued / running bulk job scores with it,
    or a session has it active."""
    using = jobs.bulk_using_prompt(prompt_id)
    if using:
        raise HTTPException(409, f"bulk job {', '.join(using)} uses {prompt_id}; wait for it to finish")
    _pv(lambda: pv.delete(prompt_id))
    return pv.listing()


@app.put("/api/prompts/active")
def adopt_prompt(body: Adopt, _user: auth.User = Depends(auth.require_admin)):
    """Adopt a version for the review card. Refused (409) unless its latest iteration on the current
    model beats P5, or a written override reason is given (logged). P6 can always be restored."""
    _not_while_running()

    def go():
        check = None if body.id in (pv.DEFAULT_ACTIVE, pv.BASELINE) else iterations.adoption_check(body.id)
        return pv.set_active(body.id, check, body.override_reason, (check or {}).get("iteration"))
    return _pv(go)


@app.get("/api/prompts/{prompt_id}/adoption")
def adoption_check(prompt_id: str, _user: auth.User = Depends(auth.require_admin)):
    """What the gate would say for this version right now, without adopting it."""
    return _pv(lambda: iterations.adoption_check(prompt_id))


@app.get("/api/iterations")
def list_iterations(_user: auth.User = Depends(auth.require_admin)):
    """Every iteration, newest first, each compared with P5 against the ground truth."""
    return _pv(iterations.listing)


@app.get("/api/iterations/{n}")
def get_iteration(n: int, _user: auth.User = Depends(auth.require_admin)):
    return _pv(lambda: iterations.get(n))


@app.post("/api/iterations")
def start_iteration(body: StartIteration, _user: auth.User = Depends(auth.require_admin)):
    """Score every video with body.prompt_id and with P5 in the background (poll /api/pipeline/status),
    then freeze the verdicts as a new iteration."""
    started = _pv(lambda: iterations.start(body.prompt_id, force=body.force, note=body.note))
    if started is False:
        raise HTTPException(409, "the pipeline is already running")
    return started


# Prompt-versions route aliases
@app.get("/api/prompt-versions")
def list_prompt_versions(_user: auth.User = Depends(auth.require_admin)):
    return list_prompts(_user)


@app.post("/api/prompt-versions", status_code=201)
def create_prompt_version(body: PromptVersion, _user: auth.User = Depends(auth.require_admin)):
    return create_prompt(body, _user)


@app.post("/api/prompt-versions/adopt")
def adopt_prompt_version(body: Adopt, _user: auth.User = Depends(auth.require_admin)):
    return adopt_prompt(body, _user)


@app.post("/api/prompt-versions/iterate")
def iterate_prompt_version(body: StartIteration, _user: auth.User = Depends(auth.require_admin)):
    return start_iteration(body, _user)


@app.get("/api/verdicts")
def verdicts():
    return scoring.VERDICTS


# The pages load only these from /artifacts (keyframes, recap video / captions / chart); the cached model answers and
# decisions.jsonl in the same folder are never served.
_ARTIFACT_SUFFIXES = {".jpg", ".jpeg", ".png", ".mp4", ".vtt"}


@app.get("/artifacts/{path:path}")
def artifact(path: str, paths: dict = Depends(_media_paths)):
    """Pipeline artifacts (keyframes and recap media) of one session, see _media_paths."""
    if paths["RUNS"] is None or "\0" in path:
        raise HTTPException(404, "not found")
    root = paths["RUNS"].resolve()
    p = (root / path).resolve()
    if not p.is_relative_to(root) or p.suffix.lower() not in _ARTIFACT_SUFFIXES or not p.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(p, headers={"Cache-Control": "no-cache"})     # revalidate, see _frame_url


class _RevalidatedStatic(StaticFiles):
    """Static files the browser must revalidate (ETag -> 304), so an edited app.js is never served stale."""
    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


app.mount("/static", _RevalidatedStatic(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/review/blind/{token}")
def blind_review_page(token: str):
    """Serve the standalone blind review web interface."""
    _get_tester_session(token)
    return FileResponse(STATIC / "blind_review.html", headers={"Cache-Control": "no-cache"})
