"""Offline checks for the admin Bulk run panel (FEAT-018, TASK-8-06) on a parent's Dashboard. The UI is static JS:
the wiring is checked on the source, and the render functions are run in node on sample /api/bulk payloads.
No model, key or network."""

import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
JS = (STATIC / "app.js").read_text(encoding="utf-8")


def test_panel_is_admin_only_and_mounted_on_the_collection_dashboard():
    oc = JS[JS.index("async function openCollection"):JS.index("function collectionMenu")]
    assert "const admin = isAdminUser() && tab !== \"reviews\"" in oc
    assert "${admin ? '<div class=\"br-panel\" id=\"br-panel\">" in oc and "if (admin) renderBulkPanel(" in oc
    rb = JS[JS.index("async function renderBulkPanel"):JS.index("function brForm")]
    assert "if (!box || !isAdminUser()) return;" in rb
    assert "v.id !== pl.baseline" in rb                     # P5 is never offered


def test_panel_calls_only_bulk_endpoints_and_never_changes_a_session_model():
    sec = JS[JS.index("// ------------------------------------------------------------------ bulk run (admin"):
             JS.index("// ------------------------------------------------------------------ ground truth (real results")]
    for ep in ("/api/bulk/plan?", '"/api/bulk"', "/api/bulk/cancel", "/resume", "/api/llm/models?provider="):
        assert ep in sec
    assert 'method: "PUT"' not in sec and "openSession(" not in sec     # the open session stays as it was
    assert "confirm: !!(b.plan.confirm_required && b.confirmed)" in sec


def test_bulk_render_functions(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""const fs = require("fs");
const src = fs.readFileSync(process.argv[2], "utf8");
const grab = (re) => { const m = src.match(re); if (!m) throw new Error("missing " + re); return m[0]; };
const sec = src.slice(src.indexOf("// ------------------------------------------------------------------ bulk run (admin"),
  src.indexOf("// ------------------------------------------------------------------ ground truth (real results"));
const pre = [
  /const esc = [\s\S]*?\}\[c\]\)\);/, /const label = .*;/, /const chip = .*;/, /const NA = .*;/, /const plural = .*;/,
  /const fmtBytes = [\s\S]*?GB`\);/, /const visionNote = .*;/, /function llmReason[\s\S]*?\n\}/,
].map(grab).join("\n");
const code = `const state = { sessionNames: {}, job: null }; const sessionName = (id) => state.sessionNames[id] || id;
  const localTime = (t) => t ? "T:" + t : ""; const isAdminUser = () => true; const $ = () => null;
  const updateJobBanner = () => {}; const main = { querySelectorAll: () => [] };
  let apiCalls = []; let apiImpl = async (p, o) => { apiCalls.push([p, o]); return { status: { running: false } }; };
  const api = (p, o) => apiImpl(p, o);
  ${pre}\n${sec}\n module.exports = { state, brPlanHtml, brDetailHtml, brJobsHtml, brCanStart, brKey, brForm, brResume, apiCalls };`;
const m = new module.constructor(); m._compile(code, "br.js");
const { state, brPlanHtml, brDetailHtml, brJobsHtml, brCanStart, brKey, brForm, brResume, apiCalls } = m.exports;
const plan = { settings: { session_ids: ["a", "b"], prompt_id: "P6.4", prompt_sha256: "abc", provider: "anthropic", model: "claude-opus-5-5", mode: "score_only" },
  sessions: [{ session_id: "a", videos: 10, action: "score_only", vision_calls: 0, scoring_calls: 8, vision_reused: true, disk_bytes: 0, missing_features: ["vid_002", "vid_009"] },
             { session_id: "b", videos: 10, action: "score_only", vision_calls: 0, scoring_calls: 10, vision_reused: true, disk_bytes: 0, missing_features: [] }],
  calls: { vision: 0, scoring: 18, total: 18 }, disk_bytes: 0, paid: true, confirm_required: true, execution_mode: "cloud_api",
  confirm_text: "Score-only over 2 sessions ...", blocking: [{ code: "missing_features", session_id: "a", videos: ["vid_002"], message: "a: no cached vision features" }], can_start: false };
const b = { sel: new Set(["a", "b"]), prompt: "P6.4", provider: "anthropic", model: "claude-opus-5-5", mode: "score_only", plan, confirmed: false,
  sessions: [{ id: "a", name: "Sess A", videos_in_form: 10, scored: 0 }, { id: "b", name: "Sess B", videos_in_form: 10, scored: 10, collection: { name: "C" } }],
  prompts: [{ id: "P6" , builtin: true}, { id: "P6.4", is_production: true }], info: { providers: [{ id: "anthropic", label: "Anthropic", configured: true }] }, runIds: ["a"] };
state.br = b; b.planKey = brKey(b);
const out = [];
let h = brPlanHtml(b); out.push(["blocked: start disabled", /id="br-start" disabled/.test(h)], ["blocking shown", h.includes("Blocking")], ["missing vids", h.includes("vid_002, vid_009")], ["no confirm box when blocked", !h.includes("br-confirm")]);
plan.blocking = []; plan.can_start = true; h = brPlanHtml(b);
out.push(["paid: confirm box", h.includes('id="br-confirm"')], ["paid unconfirmed: disabled", !brCanStart(b)]);
b.confirmed = true; out.push(["confirmed: can start", brCanStart(b)]);
b.mode = "full"; out.push(["stale: cannot start", !brCanStart(b)], ["stale banner", brPlanHtml(b).includes("preview again")]);
b.mode = "score_only"; state.job = { running: true }; out.push(["busy: cannot start", !brCanStart(b)]); state.job = null;
plan.paid = false; plan.confirm_required = false; b.confirmed = false; out.push(["free provider: no confirm needed", brCanStart(b)]);
const job = { job_id: "bulk_1", status: "partial", running: false, settings: plan.settings, created_at: "x", finished_at: null,
  sessions: { a: { status: "done", videos: 10, done: 10, errors: 0, answers_path: "uploads/_bulk/bulk_1/a.jsonl",
                   evaluation: { answered: 10, ground_truth_locked: true, why: null, metrics: { cac_outcome: { n: 10, accuracy: 0.7, fp: 1, recall: 0.5 }, expected_verdict: { n: 10, correct: 8, accuracy: 0.8 } },
                     videos: { vid_001: { model_verdict: "SCALE", final_verdict: "DEFER_TO_HUMAN", score: null, rule_override: "reach < 1,000" } } } },
              b: { status: "pending", videos: 10, done: 0, errors: 0, answers_path: null, evaluation: { answered: 0, ground_truth_locked: false, metrics: null, why: "ground truth not locked", videos: {} } } } };
h = brDetailHtml(job);
out.push(["resume button", h.includes('data-br-resume="bulk_1"')], ["metrics 70%", h.includes("70%")], ["score null -> not available", /vid_001[\s\S]*not available/.test(h)],
  ["why shown", h.includes("ground truth not locked")], ["finished null -> not available", h.includes("finished <span class=\"na\">not available")]);
out.push(["no resume when done", !brDetailHtml({ ...job, status: "done" }).includes("data-br-resume")]);
const full = { ...job, settings: { ...plan.settings, mode: "full" }, sessions: { a: { status: "done", videos: 10, done: 10, errors: 0, target_session: "a_run2", run_n: 2, created_child: true, run: { prompt_id: "P6.4", provider: "claude_code", model: "m", status: "done", scored: 10, videos: 10 } } } };
h = brDetailHtml(full); out.push(["full: new child + run 002", h.includes("new child") && h.includes("run 002")]);
h = brJobsHtml({ jobs: [{ job_id: "bulk_1", status: "partial", settings: plan.settings, runs_done: 1, runs_total: 2, created_at: "x", finished_at: null }] });
out.push(["jobs list", h.includes("1 / 2") && h.includes("Details")]);
h = brForm(b); out.push(["form: names", h.includes("Sess A") && h.includes("this parent")]);
b.provider = "claude_code";
h = brDetailHtml(job);
out.push(["detail shows chosen provider on Resume button", h.includes("Resume on claude_code")]);
(async () => {
  await brResume("bulk_1", false, { disabled: false });
  const sent = JSON.parse(apiCalls[0][1].body);
  out.push(["brResume sends chosen provider without overriding model", sent.provider === "claude_code" && !("model" in sent) && sent.confirm === false]);
  let bad = out.filter(([, ok]) => !ok); out.forEach(([n, ok]) => console.log(ok ? "ok  " : "FAIL", n));
  process.exit(bad.length ? 1 : 0);
})();
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout
