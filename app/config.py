"""Paths, environment and the thresholds the rule guard enforces."""

import copy
import json
import os
import re
import shutil
import sys
import threading
import types
from contextlib import contextmanager
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

ROOT = Path(__file__).resolve().parent.parent

# Local .env wins; the first-test project's .env is the fallback so the key lives in one place.
load_dotenv(ROOT / ".env")
_FALLBACK = dotenv_values(ROOT / "old" / "FirstTest-prompts" / ".env")


def _env(name, fallback=True):
    """A setting from the environment, else from the fallback .env.

    Blank counts as unset, and so does a value that is only a comment: dotenv reads
    `KEY=    # note` as the string "# note", which is what a copied .env.example contains.
    """
    sources = (os.environ.get(name), _FALLBACK.get(name)) if fallback else (os.environ.get(name),)
    for v in sources:
        v = (v or "").strip()
        if v and not v.startswith("#"):
            return v
    return None


if _env("ANTHROPIC_API_KEY"):
    os.environ["ANTHROPIC_API_KEY"] = _env("ANTHROPIC_API_KEY")   # the SDK reads it from here
else:
    os.environ.pop("ANTHROPIC_API_KEY", None)

# When the redesigned review card went live (ISO time with offset); None = not yet. Decision times measured before it
# were made with another layout, so evaluate.reviewer_timing reports them as a separate group.
CARD_REDESIGN_AT = "2026-12-17T08:13:03+00:00"

STATIC = ROOT / "app" / "static"
UPLOADS = ROOT / "uploads"                  # one folder per dataset built in the Dataset form
DATASET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")

# The active dataset. Set by activate(); read these as config.DATA etc. so a dataset
# switch is seen everywhere (do not `from .config import DATA`). Every server start is a
# clean session: no dataset until the user builds one in the form.
#
# DATASET_ID, DATA, MEDIA, RUNS and DECISIONS_LOG are properties of this module (see _ConfigModule
# below): a background job pins the session it was started in (pinned()), and inside that thread
# they keep returning the pinned folders even when the user opens another session meanwhile.
_SESSION_KEYS = ("DATASET_ID", "DATA", "MEDIA", "RUNS", "DECISIONS_LOG")
_active = dict.fromkeys(_SESSION_KEYS)
_local = threading.local()


def _cur(key):
    pin = getattr(_local, "pin", None)
    return (pin if pin is not None else _active)[key]


def current_paths():
    """The session folders this thread sees now; pass to pinned() to keep them in another thread."""
    return {k: _cur(k) for k in _SESSION_KEYS}


@contextmanager
def pinned(paths):
    """Inside the block this thread reads `paths` (a current_paths() dict) as config.DATA etc.,
    whatever activate() does in other threads."""
    prev = getattr(_local, "pin", None)
    _local.pin = dict(paths)
    try:
        yield
    finally:
        _local.pin = prev


def _session_property(key):
    def get(_mod):
        return _cur(key)

    def put(_mod, value):        # plain assignment (tests, activate) sets the active session, not a pin
        _active[key] = value
    return property(get, put)


class _ConfigModule(types.ModuleType):
    pass


for _k in _SESSION_KEYS:
    setattr(_ConfigModule, _k, _session_property(_k))
sys.modules[__name__].__class__ = _ConfigModule


def activate(dataset_id=None):
    """Point the app at a dataset under uploads/, or at no dataset when None.

    Each dataset keeps its own runs/ (pipeline cache and decision log), so datasets that
    reuse video ids never read each other's results.
    """
    if dataset_id is None:
        _active.update(dict.fromkeys(_SESSION_KEYS))
        return
    _active.update(session_paths(dataset_id))


def session_paths(dataset_id):
    """The folders of one saved session as a current_paths() dict, without activating it: pass to pinned() to read
    or write that session from a request whatever session is open (e.g. a tester's review, FEAT-012)."""
    if not DATASET_ID_RE.match(dataset_id or "") or not (UPLOADS / dataset_id).is_dir():
        raise ValueError(f"unknown dataset {dataset_id!r}")
    data = (UPLOADS / dataset_id).resolve()
    runs = data / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    return dict(DATASET_ID=dataset_id, DATA=data, MEDIA=data / "media", RUNS=runs, DECISIONS_LOG=runs / "decisions.jsonl")


# Which LLM runs the pipeline (app/llm.py). LLM_PROVIDER picks the default provider and
# LLM_MODEL its model; a session can override both from the UI (session.json "llm").
LLM_PROVIDERS = {
    "anthropic": "Anthropic Claude",
    "openai": "OpenAI",
    "gemini": "Google Gemini",
    "ollama": "Ollama (local)",
    "openai_compatible": "Local OpenAI-compatible server (LM Studio, llama.cpp, vLLM)",
    "claude_code": "Claude Code CLI (claude -p, subscription login)",
}
LLM_PROVIDER = (_env("LLM_PROVIDER") or "anthropic").lower()
if LLM_PROVIDER not in LLM_PROVIDERS:
    raise ValueError(f"LLM_PROVIDER={LLM_PROVIDER!r}: use one of {', '.join(LLM_PROVIDERS)}")
# Per-provider default model. None = pick one in the UI (the list comes from the provider).
DEFAULT_MODELS = {
    "anthropic": _env("ANTHROPIC_MODEL") or "claude-opus-5-5",
    "openai": _env("OPENAI_MODEL"),
    "gemini": _env("GEMINI_MODEL"),
    "ollama": _env("OLLAMA_MODEL"),
    "openai_compatible": _env("LOCAL_LLM_MODEL"),
    "claude_code": _env("CLAUDE_CODE_MODEL") or "claude-opus-5-5",
}
if _env("LLM_MODEL"):
    DEFAULT_MODELS[LLM_PROVIDER] = _env("LLM_MODEL")
MODEL = DEFAULT_MODELS["anthropic"]          # the Claude model when Anthropic is the provider
WORKSPACE_ID = _env("ANTHROPIC_WORKSPACE_ID", fallback=False)
WHISPER_MODEL = _env("WHISPER_MODEL") or "base"

OPENAI_API_KEY = _env("OPENAI_API_KEY")      # OpenAI LLM, and the recap's TTS / images below
GEMINI_API_KEY = _env("GEMINI_API_KEY") or _env("GOOGLE_API_KEY")
OLLAMA_BASE_URL = (_env("OLLAMA_BASE_URL") or "http://localhost:11434").rstrip("/")
# Ollama's own default context is small and it truncates long prompts silently, so ask for room.
OLLAMA_NUM_CTX = int(_env("OLLAMA_NUM_CTX") or 16384)
LOCAL_LLM_BASE_URL = (_env("LOCAL_LLM_BASE_URL") or "http://localhost:1234/v1").rstrip("/")
LOCAL_LLM_API_KEY = _env("LOCAL_LLM_API_KEY") or "not-needed"   # most local servers ignore it
# Claude Code CLI provider (app/llm.py _claude_code): runs `claude -p` headless on the user's own login.
CLAUDE_CODE_BIN = _env("CLAUDE_CODE_BIN") or shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude")
CLAUDE_CODE_TIMEOUT_S = float(_env("CLAUDE_CODE_TIMEOUT_S") or 600)    # per call
CLAUDE_CODE_RETRIES = int(_env("CLAUDE_CODE_RETRIES") or 4)            # on rate limits / overload only
CLAUDE_CODE_MAX_WAIT_S = float(_env("CLAUDE_CODE_MAX_WAIT_S") or 900)  # longer reset = give up, not sleep


def default_llm():
    return {"provider": LLM_PROVIDER, "model": DEFAULT_MODELS.get(LLM_PROVIDER)}


def llm_choice():
    """{"provider", "model"} the open session runs on: session.json's "llm", else the env default."""
    return resolve_llm(_session_value("llm"))


def resolve_llm(saved):
    """A session.json "llm" entry (or None) -> {"provider", "model"}."""
    if isinstance(saved, dict) and saved.get("provider") in LLM_PROVIDERS:
        return {"provider": saved["provider"], "model": saved.get("model") or DEFAULT_MODELS.get(saved["provider"])}
    return default_llm()


_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def execution_mode(provider):
    """Where a provider's model runs: "cloud_api" (Anthropic / OpenAI / Gemini) or "local_machine" (Ollama, the
    Claude Code CLI, and an OpenAI-compatible server on localhost / 127.0.0.1 / ::1). An OpenAI-compatible server at
    any other host is someone else's machine reached over the network, so it counts as "cloud_api"."""
    if provider in ("ollama", "claude_code"):
        return "local_machine"
    if provider == "openai_compatible":
        from urllib.parse import urlsplit
        try:
            host = (urlsplit(LOCAL_LLM_BASE_URL).hostname or "").lower()
        except ValueError:
            host = ""
        return "local_machine" if host in _LOCAL_HOSTS else "cloud_api"
    return "cloud_api"

# Generated media (app/genmedia.py). Optional: without a key the voice is macOS `say`.
TTS_PROVIDER = (_env("TTS_PROVIDER") or "auto").lower()      # auto | openai | say
TTS_MODEL = _env("OPENAI_TTS_MODEL") or "gpt-4o-mini-tts"
TTS_VOICE = _env("OPENAI_TTS_VOICE") or "marin"
IMAGE_MODEL = _env("OPENAI_IMAGE_MODEL") or "gpt-image-2"
IMAGE_QUALITY = _env("OPENAI_IMAGE_QUALITY") or "medium"     # low | medium | high

NA = "not available"   # the single rendering of "we have no value" - never 0

# Rule guard thresholds. These are applied in code after the model answers, so no
# amount of good-looking creative can talk a video past them.
MIN_HOURS = 48          # Instagram insights can lag up to 48h
MIN_REACH = 1000        # below this, rate metrics are not reliable
DEFAULT_THRESHOLDS = {"min_hours": MIN_HOURS, "min_reach": MIN_REACH}


_session_memo = {}      # session.json path -> (stat signature, parsed): an evaluation asks for it ~100 times per session


def _session_value(key):
    """One key of the open session's session.json, or None."""
    data = _cur("DATA")
    p = data / "session.json" if data is not None else None
    if p is None:
        return None
    try:
        st = p.stat()
        sig = (st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size)
        hit = _session_memo.get(str(p))
        if hit is None or hit[0] != sig:
            hit = (sig, json.loads(p.read_text(encoding="utf-8")))
            if len(_session_memo) >= 64:
                _session_memo.clear()
            _session_memo[str(p)] = hit
        return copy.deepcopy(hit[1].get(key))        # callers never share the remembered object
    except FileNotFoundError:
        return None
    except ValueError:
        return None


def thresholds():
    """The open session's rule guard thresholds: the defaults above unless changed in session.json."""
    t = dict(DEFAULT_THRESHOLDS)
    saved = _session_value("thresholds") or {}
    t.update({k: saved[k] for k in t if isinstance(saved.get(k), (int, float))})
    return t
CORE_METRICS = ["reach", "views", "total_interactions", "saved", "shares"]

COMMENT_LIMIT = 10
FRAME_HEIGHT = 768      # keyframes are downscaled before being sent to the vision model
