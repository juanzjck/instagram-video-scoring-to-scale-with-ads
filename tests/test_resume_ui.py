"""Offline checks for the admin Stopped runs page and Resume dialog (FEAT-019, TASK-9-05), plus the mixed-run labels
and Stopped badges elsewhere. The UI is static JS: the wiring is checked on the source, and the render functions run in
node on sample /api/admin/stopped and resume-plan payloads. No model, key or network."""

import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
JS = (STATIC / "app.js").read_text(encoding="utf-8")
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
SR_START = "// ------------------------------------------------------------------ stopped runs (admin, FEAT-019)"
SR_END = "// ------------------------------------------------------------------ events"
SEC = JS[JS.index(SR_START):JS.index(SR_END)]


def _between(a, b):
    return JS[JS.index(a):JS.index(b, JS.index(a))]


def test_route_and_nav_are_admin_only():
    assert '<button id="tab-stopped" class="tab" role="tab" hidden>Stopped runs</button>' in HTML
    assert "if (tabStopped) tabStopped.hidden = !isAdmin;" in JS and "if (tabStopped) tabStopped.hidden = true;" in JS
    assert 'if (location.hash === "#/stopped") { if (state.view !== "stopped") openStoppedRuns(); return; }' in JS
    assert '$("#tab-stopped")?.addEventListener("click", () => openStoppedRuns());' in JS
    for fn in ("async function openStoppedRuns", "async function renderStopped"):
        body = SEC[SEC.index(fn):]
        assert body[:200].count("if (!isAdminUser()) return renderHome();") == 1
    assert "trash$|stopped$" in JS                       # setView drops the hash when leaving the page
    assert 'state.view !== "trash" && state.view !== "stopped" && state.view !== "reports") renderHome();' in JS   # reload on #/stopped stays there


def test_page_never_changes_a_session_model_or_opens_a_session():
    assert 'method: "PUT"' not in SEC and "openSession(" not in SEC and "saveLlm(" not in SEC
    for ep in ("/api/admin/stopped", "/api/llm/models?provider=", "/resume/plan?", "/api/admin/runs/", "/api/bulk/",
               "/api/pipeline/status"):
        assert ep in SEC
    assert 'api("/api/llm")' in SEC                      # read only: provider availability
    assert "confirm: !!(srPaid(s.plan) && s.confirmed)" in SEC
    assert "updateJobBanner(job)" in SEC                  # the bulk-variant banner, with its Cancel button


def test_badges_and_mixed_labels_in_other_views():
    jobs = _between("function brJobsHtml", "async function brModels")
    assert 'href="#/stopped"' in jobs and 'j.status === "partial"' in jobs and "Run resume" in jobs
    run_line = _between("async function refreshRunLine", "function startChoice")
    assert 'r.status === "partial" && isAdminUser()' in run_line and 'href="#/stopped"' in run_line and "r.mixed" in run_line
    assert "mixed run · scored on ${esc(v.provider || \"not available\")}" in _between("async function loadList", "const STEPS")
    assert "v.mixed" in _between("function videoStatus", "function jobLine")
    assert "c.mixed" in _between("function renderCard", "function startTimer")
    res = _between("async function renderResults", "// ------------------------------------------------------------------ bulk run")
    assert "<th>Scored on</th>" in res and "e.mixed" in res and "e.providers" in res
    assert "not available" in res
    dash = _between("function collectionDashboard", "// Every run")
    assert "x.mixed" in dash and "collByLlm(r, basis)" in dash and "aggregate_by_llm" in dash and "mixed_runs" in dash
    assert "app.js?v=48" in HTML and "style.css?v=30" in HTML


NODE = r"""const fs = require("fs");
const src = fs.readFileSync(process.argv[2], "utf8");
const grab = (re) => { const m = src.match(re); if (!m) throw new Error("missing " + re); return m[0]; };
const cut = (a, b) => { const i = src.indexOf(a); return src.slice(i, src.indexOf(b, i)); };
const sec = cut("// ------------------------------------------------------------------ stopped runs (admin", "// ------------------------------------------------------------------ events");
const byllm = cut("function collByLlm", "// Every run");
const pre = [/const esc = [\s\S]*?\}\[c\]\)\);/, /const NA = .*;/, /const plural = .*;/, /const visionNote = .*;/,
  /function llmReason[\s\S]*?\n\}/].map(grab).join("\n");
global.calls = [];
const code = `const state = { sessionNames: {}, job: null, view: "stopped" }; const localTime = (t) => t ? "T:" + t : "";
  const isAdminUser = () => true; const $ = () => null; const main = { innerHTML: "" };
  const updateJobBanner = () => {}; const renderHome = () => {}; const setView = (v) => { state.view = v; };
  let apiImpl = null; const api = (p, o) => { calls.push([p, o]); return apiImpl(p, o); };
  ${pre}\n${sec}\n${byllm}
  module.exports = { state, srListHtml, srPlanHtml, srDialogHtml, srCanResume, srKey, srResets, srResume, srErrorText, collByLlm,
    setApi: (f) => { apiImpl = f; } };`;
const m = new module.constructor(); const g = global;
m._compile(code, "sr.js");
const X = m.exports;
const out = [];
const ok = (name, cond) => out.push([name, !!cond]);
(async () => {
  const now = new Date(2026, 10, 28, 12, 0, 0).getTime();
  Date.now = () => now;
  const soon = Math.floor(now / 1000) + 600, d = new Date(soon * 1000);
  const hh = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  ok("resets future: HH:MM", X.srResets(soon, now).includes(`resumable after <b>${hh}</b>`));
  ok("resets past: resumable now", X.srResets(Math.floor(now / 1000) - 60, now).startsWith("resumable now"));
  ok("resets null: not available", X.srResets(null, now).includes("not available"));
  ok("resets other day: date shown", !X.srResets(Math.floor(now / 1000) + 3 * 86400, now).includes(`<b>${hh}</b>`)
     && /resumable after <b>\S+ \d+ \d\d:\d\d<\/b>|resumable after <b>\d+ \S+ \d\d:\d\d<\/b>/.test(X.srResets(Math.floor(now / 1000) + 3 * 86400, now)));
  const list = [
    { kind: "run", id: "s1", session_id: "s1", job_id: null, name: "Puma run", collection: { id: "c1", name: "Puma tests", index: 3 }, run_n: 3,
      prompt_id: "P6.4", provider: "claude_code", model: "claude-opus-5-5", mixed: true, scored: 4, videos: 10,
      reason: "stop_error", stop_error: "usage limit reached", resets_at: soon, updated_at: "2026-11-28T10:00:00Z", mode: "full", origin: null },
    { kind: "bulk", id: "bulk_9", session_id: null, job_id: "bulk_9", name: "Bulk full · 2 sessions", collection: null,
      prompt_id: "P6.4", provider: "anthropic", model: "claude-opus-5-5", mixed: false, scored: null, videos: 20,
      reason: "cancelled", stop_error: null, resets_at: null, updated_at: null, mode: "full", origin: "run_resume", session_ids: ["a", "b"] }];
  const info = { providers: [{ id: "anthropic", label: "Anthropic", configured: true, env: "ANTHROPIC_API_KEY" },
    { id: "claude_code", label: "Claude Code", configured: true }, { id: "ollama", label: "Ollama", configured: true },
    { id: "openai", label: "OpenAI", configured: false, env: "OPENAI_API_KEY" }], default: { provider: "anthropic", model: "" } };
  const s = { list, info, rowKey: null, provider: null, model: "", plan: null, planKey: null, confirmed: false, jobId: null };
  X.state.sr = s;
  let h = X.srListHtml(s);
  ok("reason words", h.includes("Stopped by a provider error") && h.includes("usage limit reached") && h.includes("Cancelled by an admin"));
  ok("resets in list", h.includes(`resumable after <b>${hh}</b>`));
  ok("mixed badge", h.includes('class="chip mixed"'));
  ok("kind labels", h.includes("Session run") && h.includes("Run resume"));
  ok("collection + run n", h.includes("Puma tests") && h.includes("run 003"));
  ok("scored null -> not available, never 0", h.includes('<span class="na">not available</span> / 20') && !h.includes(">0 / 20"));
  ok("updated null -> not available", /bulk_9[\s\S]*not available/.test(h));
  ok("resume buttons", h.includes('data-sr-open="run:s1"') && h.includes('data-sr-open="bulk:bulk_9"'));
  X.state.job = { running: true }; ok("busy: resume buttons disabled", /data-sr-open="run:s1" disabled/.test(X.srListHtml(s))); X.state.job = null;
  ok("no stopped run", X.srListHtml({ list: [] }).includes("No stopped run"));

  // the dialog: own provider choice, model defaults to the run's
  Object.assign(s, { rowKey: "run:s1", provider: "claude_code", model: "claude-opus-5-5" });
  h = X.srDialogHtml(s);
  ok("provider radios", h.includes("Claude API (paid)") && h.includes("This machine (subscription)") && h.includes('value="ollama"'));
  ok("unconfigured provider not offered", !h.includes('value="openai"'));
  ok("current provider checked", /value="claude_code"\s+checked/.test(h));
  ok("model default", h.includes('value="claude-opus-5-5"'));
  ok("no preview: resume disabled", /id="sr-go" disabled/.test(h));

  const plan = (over = {}) => Object.assign({ kind: "run", session_id: "s1", run_n: 3, action: "mixed",
    settings: { session_ids: ["s1"], prompt_id: "P6.4", prompt_sha256: "x", provider: "anthropic", model: "claude-opus-5-5", mode: "full" },
    sessions: [], calls: { vision: 0, scoring: 6, total: 6 }, disk_bytes: 0, paid: true, confirm_required: true,
    execution_mode: "cloud_api", confirm_text: "Resume Puma run on anthropic: 6 billed calls", blocking: [], can_start: true }, over);
  s.provider = "anthropic"; s.plan = plan(); s.planKey = X.srKey(s); s.confirmed = false;
  h = X.srPlanHtml(s);
  ok("mixed wording", h.includes("Continue as a mixed run"));
  ok("calls shown", h.includes("<b>6</b>") && h.includes("cloud API") && h.includes("paid"));
  ok("confirm text", h.includes("6 billed calls"));
  ok("paid: confirm box", h.includes('id="sr-confirm"'));
  ok("paid unconfirmed: disabled", !X.srCanResume(s));
  s.confirmed = true; ok("paid confirmed: enabled", X.srCanResume(s));
  ok("dialog resume enabled", !/id="sr-go" disabled/.test(X.srDialogHtml(s)));
  s.model = "claude-sonnet-5"; ok("stale (model): disabled", !X.srCanResume(s)); ok("stale banner", X.srPlanHtml(s).includes("preview again"));
  s.model = "claude-opus-5-5"; s.provider = "claude_code"; ok("stale (provider): disabled", !X.srCanResume(s));
  s.provider = "anthropic"; ok("back to previewed: enabled", X.srCanResume(s));
  X.state.job = { running: true }; ok("busy: disabled", !X.srCanResume(s)); X.state.job = null;
  s.plan = plan({ can_start: false, blocking: [{ code: "model_changed", message: "the run used another model" }] });
  h = X.srPlanHtml(s);
  ok("blocked: disabled", !X.srCanResume(s)); ok("blocking shown", h.includes("Blocking") && h.includes("another model"));
  ok("blocked: no confirm box", !h.includes('id="sr-confirm"'));
  s.provider = "claude_code"; s.plan = plan({ action: "resume", paid: false, confirm_required: false, execution_mode: "local_machine",
    settings: { ...plan().settings, provider: "claude_code" } }); s.planKey = X.srKey(s); s.confirmed = false;
  h = X.srPlanHtml(s);
  ok("resume wording", h.includes("Resume in place")); ok("free: no confirm box", !h.includes('id="sr-confirm"'));
  ok("free: enabled without confirm", X.srCanResume(s)); ok("this machine", h.includes("this machine"));
  s.plan = plan({ action: "child" }); ok("child wording", X.srPlanHtml(s).includes("New child run"));
  ok("calls null -> not available", X.srPlanHtml(Object.assign({}, s, { plan: plan({ calls: {} }) })).includes("not available"));

  // Resume: 409 confirm_required reloads the preview (Resume disabled again); key_rejected shows its message
  s.provider = "anthropic"; s.plan = plan(); s.planKey = X.srKey(s); s.confirmed = true;
  const err = (status, detail) => { const e = new Error(typeof detail === "string" ? detail : detail.message); e.status = status; e.detail = detail; return e; };
  X.setApi(async () => { throw err(409, { code: "confirm_required", message: "confirm", preview: plan({ calls: { vision: 0, scoring: 7, total: 7 } }) }); });
  await X.srResume({ disabled: false });
  const sent = g.calls[g.calls.length - 1];
  ok("posts to run resume", sent[0] === "/api/admin/runs/s1/resume" && sent[1].method === "POST");
  const body = JSON.parse(sent[1].body);
  ok("sends previewed settings + confirm", body.provider === "anthropic" && body.model === "claude-opus-5-5" && body.confirm === true);
  ok("confirm_required: preview reloaded", s.plan.calls.total === 7 && s.planKey === X.srKey(s) && !s.confirmed && !X.srCanResume(s));
  ok("key_rejected text", X.srErrorText(err(422, { code: "key_rejected", message: "invalid x-api-key", preview: {} })).includes("invalid x-api-key"));
  ok("string detail", X.srErrorText(err(422, "bad model")) === "bad model");
  s.confirmed = true;
  X.setApi(async () => ({ job_id: "bulk_10", job: {}, plan: s.plan, status: { running: true, kind: "bulk", bulk: { job_id: "bulk_10" } } }));
  await X.srResume({ disabled: false });
  ok("resumed: job tracked", s.jobId === "bulk_10" && X.state.job.running && s.plan === null);
  clearInterval(X.state.srPollId);
  Object.assign(s, { rowKey: "bulk:bulk_9", provider: "anthropic", model: "claude-opus-5-5", plan: plan({ kind: "bulk" }), confirmed: true });
  s.planKey = X.srKey(s); X.state.job = null;
  X.setApi(async () => ({ job_id: "bulk_9", status: { running: false } }));
  await X.srResume({ disabled: false }); clearInterval(X.state.srPollId);
  ok("bulk posts to bulk resume", g.calls[g.calls.length - 1][0] === "/api/bulk/bulk_9/resume");
  ok("never touches /api/llm", g.calls.every(([p, o]) => !(p.startsWith("/api/llm") && o?.method)));

  // collection Dashboard: the per provider / model comparison names the mixed runs it leaves out
  h = X.collByLlm({ runs: [{ id: "r2", name: "Run 002" }], mixed_runs: ["r2"],
    aggregate_by_llm: { "anthropic / claude-opus-5-5": { "P6 multimodal, after rule guard": { cac_outcome: { runs: 1, mean_accuracy: 0.5, mean_recall: null } } } } });
  ok("by llm table", h.includes("anthropic / claude-opus-5-5") && h.includes("50%"));
  ok("mixed runs named", h.includes("Run 002") && h.includes("left out"));
  ok("recall null -> not available", h.includes("not available"));
  ok("nothing to compare: hidden", X.collByLlm({ runs: [], mixed_runs: [], aggregate_by_llm: { "a / m": {} } }) === "");
  const bad = out.filter(([, v]) => !v); out.forEach(([n, v]) => console.log(v ? "ok  " : "FAIL", n));
  process.exit(bad.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
"""


def test_stopped_render_functions(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(NODE)
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_js_syntax():
    if not shutil.which("node"):
        pytest.skip("node not installed")
    p = subprocess.run(["node", "--check", str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
