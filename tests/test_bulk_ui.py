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
  ${pre}\n${sec}\n module.exports = { state, brPlanHtml, brDetailHtml, brJobsHtml, brCanStart, brKey, brForm };`;
const m = new module.constructor(); m._compile(code, "br.js");
const { state, brPlanHtml, brDetailHtml, brJobsHtml, brCanStart, brKey, brForm } = m.exports;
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
let bad = out.filter(([, ok]) => !ok); out.forEach(([n, ok]) => console.log(ok ? "ok  " : "FAIL", n));
process.exit(bad.length ? 1 : 0);
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_bulk_collection_scope_and_dashboard_kpis(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    assert 't.id === "br-filter-coll"' in JS and "t.dataset.brKpis" in JS and 't.id === "coll-bulk-reset"' in JS
    t = tmp_path / "kpis.js"
    t.write_text(r"""const fs = require("fs");
const src = fs.readFileSync(process.argv[2], "utf8");
const grab = (re) => { const m = src.match(re); if (!m) throw new Error("missing " + re); return m[0]; };
const cut = (a, b) => { const i = src.indexOf(a); if (i < 0) throw new Error("missing " + a); const j = src.indexOf(b, i); if (j < 0) throw new Error("missing " + b); return src.slice(i, j); };
const sec = cut("// ------------------------------------------------------------------ bulk run (admin",
  "// ------------------------------------------------------------------ ground truth (real results");
const dash = cut("function collectionDashboard", "// Every run");
const pre = [
  /const esc = [\s\S]*?\}\[c\]\)\);/, /const label = .*;/, /const chip = .*;/, /const NA = .*;/, /const plural = .*;/,
  /const fmtBytes = [\s\S]*?GB`\);/, /const visionNote = .*;/, /function llmReason[\s\S]*?\n\}/,
  /const runNo = .*;/, /const isSourceRun = .*;/, /function runCheckbox[\s\S]*?\n\}/,
  /function selectAllBox[\s\S]*?\n\}/, /function bulkBar[\s\S]*?\n\}/, /function removedRunsBlock[\s\S]*?\n\}/,
].map(grab).join("\n");

const els = { "#coll-dashboard": { innerHTML: "", scrollIntoView: () => {} }, "#br-jobs": { innerHTML: "" }, "#br-detail": { innerHTML: "" }, "#coll-msg": { textContent: "" } };
const apiCalls = [];
let apiImpl = async () => ({});
global.__els = els; global.__apiCalls = apiCalls; global.__callApi = (p, o) => apiImpl(p, o);
const code = `
  const state = { sessionNames: { s1: "Sess 1", s2: "Sess 2", x1: "Other 1" }, job: null, runSel: {}, coll: null };
  const runSel = (cid) => (state.runSel[cid] ||= new Set());
  const sessionName = (id) => state.sessionNames[id] || id;
  const localTime = (t) => t ? "T:" + t : "";
  const isAdminUser = () => true;
  const ownerLabel = (u) => u;
  const whoLabel = (b) => b?.user_id || NA;
  const $ = (s) => global.__els[s] || null;
  const main = { querySelectorAll: () => [] };
  const api = (p, o) => { global.__apiCalls.push([p, o]); return global.__callApi(p, o); };
  ${pre}\n${dash}\n${sec}
  module.exports = { state, brJobsHtml, brDetailHtml, brJobOverlap, brSelectBulkKpis, collResetBulkKpis, collectionDashboard, collBulkDashboard };
`;
const m = new module.constructor();
m._compile(code, "bulk_kpis.js");
const X = m.exports;

const out = [];
const ok = (name, cond) => out.push([name, !!cond]);

// 1. Overlap badges and 'This collection' filter toggle in brJobsHtml
const jobs = [
  { job_id: "j_exact", status: "done", settings: { session_ids: ["s1", "s2"], prompt_id: "P6.4", provider: "anthropic", model: "m1", mode: "score_only" }, runs_done: 2, runs_total: 2, created_at: "t1", finished_at: "t2" },
  { job_id: "j_part", status: "partial", settings: { session_ids: ["s1"], prompt_id: "P6.4", provider: "anthropic", model: "m1", mode: "full" }, runs_done: 1, runs_total: 1, created_at: "t1", finished_at: null },
  { job_id: "j_extra", status: "done", settings: { session_ids: ["s1", "x1"], prompt_id: "P6.4", provider: "anthropic", model: "m1", mode: "score_only" }, runs_done: 2, runs_total: 2, created_at: "t1", finished_at: "t2" },
  { job_id: "j_other", status: "done", settings: { session_ids: ["x1"], prompt_id: "P6.4", provider: "anthropic", model: "m1", mode: "score_only" }, runs_done: 1, runs_total: 1, created_at: "t1", finished_at: "t2" },
];
const bScope = { jobs, runIds: ["s1", "s2"], filterColl: false };
let h = X.brJobsHtml(bScope);
ok("badges: exact, partial, extra, other", h.includes("Exact match") && h.includes("1 of 2 runs") && h.includes("1 of 2 runs (+1 other)") && h.includes("Other sessions"));
ok("toggle shows count and unchecked", h.includes('id="br-filter-coll"') && h.includes("This collection (3 of 4)") && !/id="br-filter-coll"[^>]*checked/.test(h));
ok("all jobs shown when filter off", h.includes("j_exact") && h.includes("j_other") && h.includes('data-br-kpis="j_exact"'));

bScope.filterColl = true;
h = X.brJobsHtml(bScope);
ok("filter on hides other sessions", h.includes("j_exact") && h.includes("j_part") && h.includes("j_extra") && !h.includes("j_other"));
ok("toggle checked when filter on", /id="br-filter-coll"[^>]*checked/.test(h));

const hEmpty = X.brJobsHtml({ jobs: [jobs[3]], runIds: ["s1", "s2"], filterColl: true });
ok("filter on with 0 matching shows message", hEmpty.includes("This collection (0 of 1)") && hEmpty.includes("No bulk job matches") && !hEmpty.includes("j_other"));

// 2. Selecting a bulk job (cac_outcome) updates collectionDashboard() top KPIs & per-run rows
const collEval = {
  name: "Campaign C",
  evaluated: 2,
  failed: 0,
  aggregate: { P6: { cac_outcome: { runs: 2, mean_accuracy: 0.5, min_accuracy: 0.5, max_accuracy: 0.5, mean_recall: 0.5 } } },
  runs: [
    { id: "s1", name: "Run 1", llm: { provider: "anthropic", model: "m1" }, scored: 3, videos: 3, error: null, verdict_accuracy: { P6: { cac: { n: 3, correct: 2, accuracy: 0.67 } } } },
    { id: "s2", name: "Run 2", llm: { provider: "anthropic", model: "m1" }, scored: 3, videos: 3, error: null, verdict_accuracy: { P6: { cac: { n: 3, correct: 1, accuracy: 0.33 } } } },
  ],
};
X.state.coll = { cid: "c1", tab: "dashboard", bulkJob: null, evalData: collEval, opts: { admin: true, cid: "c1" } };
X.state.br = bScope;

const cacJob = {
  job_id: "j_cac",
  status: "done",
  running: false,
  mixed: false,
  settings: { session_ids: ["s1", "s2"], prompt_id: "P6.4", provider: "anthropic", model: "claude-opus-4-5", mode: "full" },
  sessions: {
    s1: {
      status: "done", videos: 4, done: 4, errors: 0, target_session: "s1_run2", run_n: 2,
      run: { prompt_id: "P6.4", provider: "anthropic", model: "claude-opus-4-5", status: "done", scored: 4, videos: 4 },
      evaluation: {
        answered: 4, ground_truth_locked: true, why: null, mixed: false, providers: ["anthropic"], models: ["claude-opus-4-5"],
        metrics: { cac_outcome: { n: 4, tp: 2, fp: 1, fn: 0, tn: 1, accuracy: 0.75, precision: 0.667, recall: 1.0, f1: 0.8, winners: 2 } },
      },
    },
    s2: {
      status: "done", videos: 4, done: 4, errors: 0, target_session: "s2_run2", run_n: 2,
      run: { prompt_id: "P6.4", provider: "anthropic", model: "claude-opus-4-5", status: "done", scored: 4, videos: 4 },
      evaluation: {
        answered: 4, ground_truth_locked: true, why: null, mixed: false, providers: ["anthropic"], models: ["claude-opus-4-5"],
        metrics: { cac_outcome: { n: 4, tp: 1, fp: 0, fn: 1, tn: 2, accuracy: 0.75, precision: 1.0, recall: 0.5, f1: 0.667, winners: 2 } },
      },
    },
  },
  aggregate: {
    metric_source: "cac_outcome", sessions_total: 2, sessions_evaluated: 2, videos_scored: 8,
    n: 8, tp: 3, fp: 1, fn: 1, tn: 3,
    accuracy: 0.75, precision: 0.75, recall: 0.75, f1: 0.75,
    false_scale: 1, false_scale_rate: 0.25, winners_caught: 3, winners: 4, winners_caught_rate: 0.75,
    mean_accuracy: 0.75, min_accuracy: 0.75, max_accuracy: 0.75, mean_recall: 0.75,
    human: {
      metric_source: "cac_outcome", n: 8, reviewers: ["Ana", "Bo"], mean_minutes: 3.5,
      tp: 2, fp: 2, fn: 2, tn: 2, accuracy: 0.5, precision: 0.5, recall: 0.5, f1: 0.5,
      false_scale: 2, false_scale_rate: 0.5, winners_caught: 2, winners: 4, winners_caught_rate: 0.5,
    },
    mixed: false, providers: ["anthropic"], models: ["claude-opus-4-5"],
  },
};

(async () => {
  apiImpl = async () => cacJob;
  await X.brSelectBulkKpis("j_cac");
  ok("fetched /api/bulk/j_cac", apiCalls.length === 1 && apiCalls[0][0] === "/api/bulk/j_cac");
  ok("stored state.coll.bulkJob", X.state.coll.bulkJob?.job_id === "j_cac");
  const hCac = els["#coll-dashboard"].innerHTML;
  ok("cac banner + reset btn", hCac.includes("j_cac") && hCac.includes("P6.4") && hCac.includes("real CAC outcome") && hCac.includes('id="coll-bulk-reset"') && hCac.includes("Back to collection runs"));
  ok("cac summary KPIs", hCac.includes("75%") && hCac.includes("3 / 4") && hCac.includes("3 · 1 · 1 · 3") && hCac.includes("25%"));
  ok("human comparison rendered", hCac.includes("Human (blind)") && hCac.includes("Ana, Bo") && hCac.includes("3.5 min/video") && hCac.includes("50%"));
  ok("per-run rows updated", hCac.includes("s1_run2") && hCac.includes("run 002") && hCac.includes("100%"));

  // Cached detailJob avoids redundant GET /api/bulk/{id}
  X.state.br.detailJob = cacJob;
  X.state.br.jobId = "j_cac";
  await X.brSelectBulkKpis("j_cac");
  ok("reuses cached detailJob without second fetch", apiCalls.length === 1);
  ok("detail panel includes View KPIs above", X.brDetailHtml(cacJob).includes('data-br-kpis="j_cac"'));

  // 3. expected_verdict fallback + mixed provider
  const expJob = {
    job_id: "j_exp",
    status: "done",
    running: false,
    mixed: true,
    settings: { session_ids: ["s1"], prompt_id: "P6.5", provider: "anthropic", model: "m1", mode: "score_only" },
    sessions: {
      s1: {
        status: "done", videos: 6, done: 6, errors: 0, answers_path: "uploads/_bulk/j_exp/s1/answers.jsonl",
        evaluation: {
          answered: 6, ground_truth_locked: true, why: null, mixed: true, providers: ["anthropic", "claude_code"], models: ["m1"],
          metrics: {
            cac_outcome: { n: 0, accuracy: null, precision: null, recall: null, f1: null },
            expected_scale: { n: 6, tp: 2, fp: 1, fn: 1, tn: 2, accuracy: 0.667, precision: 0.667, recall: 0.667, f1: 0.667, winners: 3 },
            expected_verdict: { correct: 4, n: 6, accuracy: 0.667 },
          },
        },
      },
    },
    aggregate: {
      metric_source: "expected_verdict", sessions_total: 1, sessions_evaluated: 1, videos_scored: 6,
      n: 6, tp: 2, fp: 1, fn: 1, tn: 2,
      accuracy: 0.667, precision: 0.667, recall: 0.667, f1: 0.667,
      false_scale: 1, false_scale_rate: 0.333, winners_caught: 2, winners: 3, winners_caught_rate: 0.667,
      mean_accuracy: 0.667, min_accuracy: 0.667, max_accuracy: 0.667, mean_recall: 0.667,
      cac_outcome: { n: 0, accuracy: null, precision: null, recall: null, f1: null },
      expected_verdict: { n: 6, exact_correct: 4, exact_n: 6, exact_accuracy: 0.667 },
      human: null,
      mixed: true, providers: ["anthropic", "claude_code"], models: ["m1"],
    },
  };
  apiImpl = async () => expJob;
  await X.brSelectBulkKpis("j_exp");
  const hExp = els["#coll-dashboard"].innerHTML;
  ok("expected_verdict fallback + mixed chip", hExp.includes("expected verdict") && hExp.includes("Score-only") && hExp.includes("anthropic + claude_code") && hExp.includes('class="chip mixed"') && hExp.includes("67%") && hExp.includes("exact 3-way: 67% (4/6)"));
  ok("missing human shows not available", /Human \(blind\)[\s\S]*not available/.test(hExp));

  // 4. 'Back to collection runs' reset restores collection view
  X.collResetBulkKpis();
  const hReset = els["#coll-dashboard"].innerHTML;
  ok("reset clears bulkJob and restores collection runs", X.state.coll.bulkJob === null && hReset.includes("Campaign C: 2 of 2 runs evaluated") && hReset.includes("vs CAC outcome") && !hReset.includes("Bulk job KPIs:"));

  // 5. Blank is not zero: unlocked GT / null metrics render 'not available' / '—', never '0'
  const nullJob = {
    job_id: "j_null",
    status: "partial",
    running: false,
    mixed: false,
    settings: { session_ids: ["s1", "s2"], prompt_id: "P6.4", provider: "anthropic", model: "m1", mode: "score_only" },
    sessions: {
      s1: { status: "done", videos: 3, done: 3, errors: 0, evaluation: { answered: 3, ground_truth_locked: false, metrics: null, why: "ground truth not locked" } },
      s2: { status: "pending", videos: null, done: null, errors: 0, evaluation: { answered: null, ground_truth_locked: false, metrics: null, why: "no videos scored" } },
    },
    aggregate: {
      metric_source: null, sessions_total: 2, sessions_evaluated: 0, videos_scored: 3,
      n: 0, tp: null, fp: null, fn: null, tn: null,
      accuracy: null, precision: null, recall: null, f1: null,
      false_scale: null, false_scale_rate: null, winners_caught: null, winners: null, winners_caught_rate: null,
      mean_accuracy: null, min_accuracy: null, max_accuracy: null, mean_recall: null,
      human: null, mixed: false, providers: ["anthropic"], models: ["m1"],
    },
  };
  const hNull = X.collectionDashboard(collEval, { bulkJob: nullJob });
  ok("null metrics render not available and em-dash", hNull.includes("not available") && hNull.includes("—") && hNull.includes("ground truth not locked") && hNull.includes("no videos scored"));
  ok("null metrics never render 0% or 0 in KPI cells", !/0%|>0<\/td>/.test(hNull));

  const bad = out.filter(([, pass]) => !pass);
  out.forEach(([n, pass]) => console.log(pass ? "ok  " : "FAIL", n));
  process.exit(bad.length ? 1 : 0);
})();
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_reports_all_runs_dashboard_and_blank_is_not_zero(tmp_path):
    """FEAT-021: All-Runs Evaluation Dashboard renders campaign groups with expand/collapse, pagination,
    filter state, separated mixed_runs, cac_outcome vs expected_verdict basis, and 'not available' / '—'
    for null/unlocked ground truth (never 0 / 0%)."""
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "all_runs.js"
    t.write_text(r"""const fs = require("fs");
const src = fs.readFileSync(process.argv[2], "utf8");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const dur = (s) => (s == null ? "—" : `${s}s`);
const parseDelimited = (x) => x.split("\n").map((l) => l.split(","));
const currentUser = { role: "admin" };
const isAdminUser = () => true;
const state = { view: "reports" };
const els = { "#rep-eval-section": { outerHTML: "" } };
const $ = (s) => els[s] || null;
const setView = () => {}; const renderHome = () => {}; const location = { hash: "#/reports" };
const apiCalls = [];
let nextEval = null;
const api = async (p) => { apiCalls.push(p); return nextEval; };
const main = { innerHTML: "", addEventListener() {} };
const repSec = src.slice(src.indexOf("// --- Admin Reports & All-Runs Evaluation Dashboard"));
eval(repSec + `;
  globalThis.F = { state, repDefaultState, repEvalQuery, repEvalSectionHtml, repHandleChange, repHandleClick, repAllRunsCsv, repAllRunsMarkdown };`);

const out = [];
const ok = (name, cond) => out.push([name, !!cond]);

const sampleEval = {
  campaigns: [
    {
      campaign_key: "brand_campaign::xtb::1",
      campaign_id: "1",
      brand: "XTB",
      campaign_name: "XTB · 1",
      collection_ids: ["col_1"],
      runs_total: 2,
      runs_evaluated: 2,
      videos_scored: 6,
      mixed_runs: 1,
      providers: ["anthropic", "claude_code"],
      models: ["claude-opus-4-5"],
      prompts: ["P6.4"],
      modes: ["full", "score_only"],
      summary: {
        metric_source: "cac_outcome",
        n: 6,
        accuracy: 0.833, precision: 0.75, recall: 1.0, f1: 0.857,
        false_scale: 1, false_scale_rate: 0.333,
        winners_caught: 3, winners: 3, winners_caught_rate: 1.0,
        mean_accuracy: 0.833, min_accuracy: 0.667, max_accuracy: 1.0,
        mean_precision: 0.75, min_precision: 0.5, max_precision: 1.0,
        mean_recall: 1.0, min_recall: 1.0, max_recall: 1.0,
        mean_f1: 0.857, min_f1: 0.714, max_f1: 1.0,
        mean_false_scale: 0.5, min_false_scale: 0, max_false_scale: 1,
        mean_winners_caught: 1.5, min_winners_caught: 1, max_winners_caught: 2,
        human: { metric_source: "cac_outcome", n: 6, reviewers: ["Ana", "Bo"], mean_minutes: 3.2, accuracy: 0.667, recall: 0.5, false_scale: 1 },
      },
      runs: [
        {
          run_id: "full:s1:1", session_id: "s1", session_name: "XTB Run 1", collection_id: "col_1", run_n: 1,
          mode: "full", prompt_id: "P6.4", provider: "anthropic", model: "claude-opus-4-5", mixed: false,
          providers: ["anthropic"], models: ["claude-opus-4-5"], status: "done", duration_s: 14.2,
          videos_total: 3, videos_scored: 3, ground_truth_locked: true,
          metrics: { metric_source: "cac_outcome", n: 3, accuracy: 1.0, precision: 1.0, recall: 1.0, f1: 1.0, false_scale: 0, false_scale_rate: 0.0, winners_caught: 1, winners: 1, winners_caught_rate: 1.0 },
          human: { metric_source: "cac_outcome", n: 3, reviewers: ["Ana"], mean_minutes: 3.0, accuracy: 0.667, recall: 0.5, false_scale: 1 },
        },
        {
          run_id: "score_only:bulk_9:s2", session_id: "s2", session_name: "XTB Run 2", collection_id: null, bulk_job_id: "bulk_9",
          mode: "score_only", prompt_id: "P6.4", provider: "anthropic", model: "claude-opus-4-5", mixed: true,
          providers: ["anthropic", "claude_code"], models: ["claude-opus-4-5"], status: "partial", stop_reason: "rate_limit", duration_s: 8.5,
          videos_total: 3, videos_scored: 3, ground_truth_locked: true,
          metrics: { metric_source: "cac_outcome", n: 3, accuracy: 0.667, precision: 0.5, recall: 1.0, f1: 0.667, false_scale: 1, false_scale_rate: 0.5, winners_caught: 2, winners: 2, winners_caught_rate: 1.0 },
          human: null,
        },
      ],
    },
    {
      campaign_key: "brand_campaign::deuna::1",
      campaign_id: "1",
      brand: "Deuna",
      campaign_name: "Deuna · 1",
      collection_ids: [],
      runs_total: 2,
      runs_evaluated: 1,
      videos_scored: 3,
      mixed_runs: 0,
      providers: ["anthropic"],
      models: ["claude-opus-4-5"],
      prompts: ["P6"],
      modes: ["score_only"],
      summary: {
        metric_source: "expected_verdict",
        n: 3,
        accuracy: 0.667, precision: 0.667, recall: 1.0, f1: 0.8,
        false_scale: 1, false_scale_rate: 0.5,
        winners_caught: 2, winners: 2, winners_caught_rate: 1.0,
        mean_accuracy: 0.667, min_accuracy: 0.667, max_accuracy: 0.667,
        mean_precision: 0.667, min_precision: 0.667, max_precision: 0.667,
        mean_recall: 1.0, min_recall: 1.0, max_recall: 1.0,
        mean_f1: 0.8, min_f1: 0.8, max_f1: 0.8,
        mean_false_scale: 1, min_false_scale: 1, max_false_scale: 1,
        mean_winners_caught: 2, min_winners_caught: 2, max_winners_caught: 2,
        human: null,
      },
      runs: [
        {
          run_id: "score_only:bulk_10:deuna_unlocked", session_id: "deuna_unlocked", session_name: "Deuna Unlocked",
          collection_id: null, bulk_job_id: "bulk_10", mode: "score_only", prompt_id: "P6",
          provider: "anthropic", model: "claude-opus-4-5", mixed: false, providers: ["anthropic"], models: ["claude-opus-4-5"],
          status: "done", duration_s: null, videos_total: 3, videos_scored: 3, ground_truth_locked: false,
          metrics: null, human: null, why: "ground truth not locked",
        },
      ],
    },
  ],
  summary: {
    metric_source: "cac_outcome",
    runs_total: 4, runs_evaluated: 3, videos_scored: 9, mixed_runs: 1,
    n: 6, accuracy: 0.833, precision: 0.75, recall: 1.0, f1: 0.857,
    false_scale: 1, false_scale_rate: 0.333, winners_caught: 3, winners: 3, winners_caught_rate: 1.0,
    mean_accuracy: 0.833, min_accuracy: 0.667, max_accuracy: 1.0,
    human: { metric_source: "cac_outcome", n: 6, reviewers: ["Ana", "Bo"], accuracy: 0.667, recall: 0.5, false_scale: 1 },
  },
  by_llm: {
    "anthropic / claude-opus-4-5": {
      provider: "anthropic", model: "claude-opus-4-5", runs_total: 3, runs_evaluated: 2, videos_scored: 6,
      metric_source: "cac_outcome", n: 3,
      mean_accuracy: 1.0, min_accuracy: 1.0, max_accuracy: 1.0,
      mean_precision: 1.0, min_precision: 1.0, max_precision: 1.0,
      mean_recall: 1.0, min_recall: 1.0, max_recall: 1.0,
      mean_f1: 1.0, min_f1: 1.0, max_f1: 1.0,
      false_scale: 0, false_scale_rate: 0.0, winners_caught: 1, winners: 1, winners_caught_rate: 1.0,
    },
  },
  mixed_runs: ["score_only:bulk_9:s2"],
  available_filters: {
    prompts: ["P6", "P6.4"], providers: ["anthropic", "claude_code"], models: ["claude-opus-4-5"],
    collections: [{ id: "col_1", name: "XTB Col" }], statuses: ["done", "partial"], modes: ["full", "score_only"],
  },
  pagination: { page: 1, limit: 25, total_campaigns: 2, total_pages: 3, total_runs: 4, has_next: true, has_prev: false },
};

(async () => {
  const rep = F.repDefaultState();
  rep.evalData = sampleEval;
  F.state.rep = rep;
  nextEval = sampleEval;

  // 1. Collapsed default hides nested run rows, shows campaign summary, basis badges, separated mixed runs, pagination
  let h = F.repEvalSectionHtml(rep);
  ok("collapsed hides nested run rows", !h.includes('data-run-id="full:s1:1"'));
  ok("shows campaign headers + cac vs expected basis", h.includes("XTB · 1") && h.includes("Deuna · 1") && h.includes("CAC outcome") && h.includes("Expected verdict"));
  ok("by_llm separates mixed runs", h.includes("By Provider / Model (unmixed runs only)") && h.includes("score_only:bulk_9:s2") && h.includes('class="chip mixed"'));
  ok("pagination controls reflect has_prev=false has_next=true", /id="rep-page-prev" disabled/.test(h) && !/id="rep-page-next" disabled/.test(h) && h.includes("Page 1 of 3"));

  // 2. Toggle expand shows nested full & score_only rows with mixed chip, unlocked GT 'not available', links
  await F.repHandleClick({ id: "", dataset: { repToggle: "brand_campaign::xtb::1" } });
  await F.repHandleClick({ id: "", dataset: { repToggle: "brand_campaign::deuna::1" } });
  h = els["#rep-eval-section"].outerHTML;
  ok("expanded shows nested full and score_only rows", h.includes('data-run-id="full:s1:1"') && h.includes('data-run-id="score_only:bulk_9:s2"') && h.includes("bulk_9"));
  ok("nested mixed run shows anthropic + claude_code and mixed chip", h.includes("anthropic + claude_code") && h.includes('class="chip mixed"'));
  ok("unlocked GT shows not available and why, never 0%", h.includes("ground truth not locked") && h.includes("not available"));

  // 3. Blank is not zero when all metrics are null
  const nullEval = {
    campaigns: [{
      campaign_key: "empty", campaign_name: "Empty Camp", runs_total: 1, runs_evaluated: 0, videos_scored: null, mixed_runs: 0,
      providers: [], models: [], prompts: [], modes: ["full"],
      summary: { metric_source: null, n: 0, accuracy: null, precision: null, recall: null, f1: null, mean_accuracy: null, mean_precision: null, mean_recall: null, mean_f1: null, false_scale: null, winners_caught: null, human: null },
      runs: [{ run_id: "full:sx:1", session_id: "sx", session_name: "SX", mode: "full", status: "partial", prompt_id: null, provider: null, model: null, mixed: false, providers: [], models: [], duration_s: null, videos_total: null, videos_scored: null, metrics: null, human: null, why: "no videos scored" }],
    }],
    summary: { metric_source: null, runs_total: 1, runs_evaluated: 0, videos_scored: null, mixed_runs: 0, n: 0, accuracy: null, precision: null, recall: null, f1: null, mean_accuracy: null, false_scale: null, winners_caught: null, human: null },
    by_llm: {}, mixed_runs: [], available_filters: {},
    pagination: { page: 1, limit: 25, total_campaigns: 1, total_pages: 1, total_runs: 1, has_next: false, has_prev: false },
  };
  rep.expanded.add("empty");
  const hNull = F.repEvalSectionHtml({ ...rep, evalData: nullEval });
  ok("null metrics render not available / em-dash and never 0%", hNull.includes("not available") && hNull.includes("—") && !/\b0%/.test(hNull));

  // 4. Filter changes reset page to 1 and build expected query params; Next advances page
  rep.evalData = sampleEval;
  rep.filters.page = 2;
  await F.repHandleChange({ id: "rep-filter-mode", value: "score_only", dataset: {} });
  ok("filter change resets page=1 and queries mode=score_only", rep.filters.page === 1 && apiCalls.at(-1).includes("mode=score_only") && apiCalls.at(-1).includes("page=1"));
  await F.repHandleClick({ id: "rep-page-next", dataset: {} });
  ok("next page increments page to 2", rep.filters.page === 2 && apiCalls.at(-1).includes("page=2"));

  // 5. Export CSV and Markdown respect blank-is-not-zero
  const csvOut = F.repAllRunsCsv(sampleEval);
  const mdOut = F.repAllRunsMarkdown(sampleEval);
  ok("CSV export includes runs and not available for null metrics", csvOut.includes("full:s1:1") && csvOut.includes("score_only:bulk_10:deuna_unlocked,deuna_unlocked") && csvOut.includes("not available"));
  ok("Markdown export includes header and table", mdOut.includes("# All-Runs Evaluation Dashboard") && mdOut.includes("| XTB · 1 |"));

  const bad = out.filter(([, pass]) => !pass);
  out.forEach(([n, pass]) => console.log(pass ? "ok  " : "FAIL", n));
  process.exit(bad.length ? 1 : 0);
})();
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout
