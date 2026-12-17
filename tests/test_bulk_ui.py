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


def test_reports_redesign_timing_meters_chips_and_sorting(tmp_path):
    """FEAT-022 & FEAT-023: Redesigned #/reports KPI cards (including dual Review Time & Run Duration),
    .rep-meter AI-vs-Human bars, .rep-active-chips single-chip clearing, repSortCampaigns / [data-rep-sort]
    keeping null last (never coerced to 0), .rep-camp-row/.rep-run-row Review Time / Duration cells,
    and CSV/Markdown export timing fields."""
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "rep_redesign.js"
    t.write_text(r"""const fs = require("fs");
const src = fs.readFileSync(process.argv[2], "utf8");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
eval(src.slice(src.indexOf("const dur ="), src.indexOf("\n", src.indexOf("const dur =")) + 1) + "; globalThis.dur = dur;");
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
  globalThis.F = {
    state, repDefaultState, repEvalSectionHtml, repMeterHtml, repSortCampaigns,
    repHandleClick, repAllRunsCsv, repAllRunsMarkdown
  };`);

const out = [];
const ok = (name, cond) => out.push([name, !!cond]);

const timedEval = {
  campaigns: [
    {
      campaign_key: "c_zero",
      campaign_id: "c0",
      brand: "Beta",
      campaign_name: "Beta · Zero Acc",
      collection_ids: ["col_1"],
      runs_total: 1, runs_evaluated: 1, videos_scored: 2, mixed_runs: 0,
      providers: ["anthropic"], models: ["claude-opus-4-5"], prompts: ["P6.4"], modes: ["full"],
      summary: {
        metric_source: "cac_outcome", n: 2,
        accuracy: 0.0, mean_accuracy: 0.0, min_accuracy: 0.0, max_accuracy: 0.0,
        precision: 0.0, mean_precision: 0.0, min_precision: 0.0, max_precision: 0.0,
        recall: 0.0, mean_recall: 0.0, min_recall: 0.0, max_recall: 0.0,
        f1: 0.0, mean_f1: 0.0, min_f1: 0.0, max_f1: 0.0,
        false_scale: 1, false_scale_rate: 1.0, winners_caught: 0, winners: 1, winners_caught_rate: 0.0,
        mean_duration_s: 5.0, min_duration_s: 5.0, max_duration_s: 5.0, mean_per_video_s: 2.5, timed_runs: 1,
        human: { metric_source: "cac_outcome", n: 2, reviewers: ["Ana"], mean_minutes: 1.5, mean_s: 90, accuracy: 0.5, recall: 0.5, false_scale: 1 },
      },
      runs: [
        {
          run_id: "full:sz:1", session_id: "sz", session_name: "Beta Run 1", collection_id: "col_1", run_n: 1,
          mode: "full", prompt_id: "P6.4", provider: "anthropic", model: "claude-opus-4-5", mixed: false,
          providers: ["anthropic"], models: ["claude-opus-4-5"], status: "done",
          duration_s: 5.0, mean_duration_s: 5.0, mean_per_video_s: 2.5,
          videos_total: 2, videos_scored: 2, ground_truth_locked: true,
          metrics: { metric_source: "cac_outcome", n: 2, accuracy: 0.0, precision: 0.0, recall: 0.0, f1: 0.0, false_scale: 1, false_scale_rate: 1.0, winners_caught: 0, winners: 1, winners_caught_rate: 0.0 },
          human: { metric_source: "cac_outcome", n: 2, reviewers: ["Ana"], mean_minutes: 1.5, mean_s: 90, accuracy: 0.5, recall: 0.5, false_scale: 1 },
        },
      ],
    },
    {
      campaign_key: "c_null",
      campaign_id: "cn",
      brand: "Gamma",
      campaign_name: "Gamma · Null Metrics",
      collection_ids: [],
      runs_total: 1, runs_evaluated: 0, videos_scored: 2, mixed_runs: 0,
      providers: ["anthropic"], models: ["claude-opus-4-5"], prompts: ["P6"], modes: ["score_only"],
      summary: {
        metric_source: null, n: 0,
        accuracy: null, mean_accuracy: null, min_accuracy: null, max_accuracy: null,
        precision: null, mean_precision: null, recall: null, mean_recall: null, f1: null, mean_f1: null,
        false_scale: null, false_scale_rate: null, winners_caught: null, winners: null, winners_caught_rate: null,
        mean_duration_s: null, min_duration_s: null, max_duration_s: null, mean_per_video_s: null, timed_runs: 0,
        human: null,
      },
      runs: [
        {
          run_id: "score_only:bulk_n:sn", session_id: "sn", session_name: "Gamma Unlocked", collection_id: null, bulk_job_id: "bulk_n",
          mode: "score_only", prompt_id: "P6", provider: "anthropic", model: "claude-opus-4-5", mixed: false,
          providers: ["anthropic"], models: ["claude-opus-4-5"], status: "done",
          duration_s: null, mean_duration_s: null, mean_per_video_s: null,
          videos_total: 2, videos_scored: 2, ground_truth_locked: false,
          metrics: null, human: null, why: "ground truth not locked",
        },
      ],
    },
    {
      campaign_key: "c_high",
      campaign_id: "ch",
      brand: "Alpha",
      campaign_name: "Alpha · High Acc",
      collection_ids: ["col_1"],
      runs_total: 2, runs_evaluated: 2, videos_scored: 6, mixed_runs: 0,
      providers: ["anthropic"], models: ["claude-opus-4-5"], prompts: ["P6.4"], modes: ["full"],
      summary: {
        metric_source: "cac_outcome", n: 6,
        accuracy: 0.9, mean_accuracy: 0.9, min_accuracy: 0.85, max_accuracy: 0.95,
        precision: 0.9, mean_precision: 0.9, recall: 1.0, mean_recall: 1.0, f1: 0.947, mean_f1: 0.947,
        false_scale: 0, false_scale_rate: 0.0, winners_caught: 3, winners: 3, winners_caught_rate: 1.0,
        mean_duration_s: 20.0, min_duration_s: 16.0, max_duration_s: 24.0, mean_per_video_s: 6.7, timed_runs: 2,
        human: { metric_source: "cac_outcome", n: 6, reviewers: ["Ana", "Bo"], mean_minutes: 3.2, mean_s: 192, accuracy: 0.667, recall: 0.5, false_scale: 1 },
      },
      runs: [
        {
          run_id: "full:sh:1", session_id: "sh", session_name: "Alpha Run 1", collection_id: "col_1", run_n: 1,
          mode: "full", prompt_id: "P6.4", provider: "anthropic", model: "claude-opus-4-5", mixed: false,
          providers: ["anthropic"], models: ["claude-opus-4-5"], status: "done",
          duration_s: 20.0, mean_duration_s: 20.0, mean_per_video_s: 6.7,
          videos_total: 3, videos_scored: 3, ground_truth_locked: true,
          metrics: { metric_source: "cac_outcome", n: 3, accuracy: 0.9, precision: 0.9, recall: 1.0, f1: 0.947, false_scale: 0, false_scale_rate: 0.0, winners_caught: 3, winners: 3, winners_caught_rate: 1.0 },
          human: { metric_source: "cac_outcome", n: 3, reviewers: ["Ana", "Bo"], mean_minutes: 3.2, mean_s: 192, accuracy: 0.667, recall: 0.5, false_scale: 1 },
        },
      ],
    },
  ],
  summary: {
    metric_source: "cac_outcome",
    runs_total: 4, runs_evaluated: 3, videos_scored: 10, mixed_runs: 0,
    n: 8, accuracy: 0.833, mean_accuracy: 0.833, min_accuracy: 0.667, max_accuracy: 1.0,
    precision: 0.75, recall: 1.0, mean_recall: 1.0, min_recall: 1.0, max_recall: 1.0, f1: 0.857,
    false_scale: 1, false_scale_rate: 0.333, winners_caught: 3, winners: 3, winners_caught_rate: 1.0,
    mean_duration_s: 15.0, min_duration_s: 5.0, max_duration_s: 24.0, mean_per_video_s: 5.0, timed_runs: 3,
    human: { metric_source: "cac_outcome", n: 8, reviewers: ["Ana", "Bo"], mean_minutes: 3.2, mean_s: 192, accuracy: 0.667, recall: 0.5, false_scale: 1 },
  },
  by_llm: {
    "anthropic / claude-opus-4-5": {
      provider: "anthropic", model: "claude-opus-4-5", runs_total: 4, runs_evaluated: 3, videos_scored: 10,
      metric_source: "cac_outcome", n: 8,
      mean_accuracy: 0.833, min_accuracy: 0.667, max_accuracy: 1.0,
      mean_precision: 0.75, min_precision: 0.5, max_precision: 1.0,
      mean_recall: 1.0, min_recall: 1.0, max_recall: 1.0,
      mean_f1: 0.857, min_f1: 0.714, max_f1: 1.0,
      false_scale: 1, false_scale_rate: 0.333, winners_caught: 3, winners: 3, winners_caught_rate: 1.0,
      mean_duration_s: 15.0, mean_per_video_s: 5.0,
    },
  },
  mixed_runs: [],
  available_filters: {
    prompts: ["P6", "P6.4"], providers: ["anthropic"], models: ["claude-opus-4-5"],
    collections: [{ id: "col_1", name: "Alpha Col" }], statuses: ["done"], modes: ["full", "score_only"],
  },
  pagination: { page: 1, limit: 25, total_campaigns: 3, total_pages: 1, total_runs: 4, has_next: false, has_prev: false },
};

(async () => {
  const rep = F.repDefaultState();
  rep.evalData = timedEval;
  F.state.rep = rep;
  nextEval = timedEval;

  // 1. KPI cards: Review Time & Run Duration + .rep-meter AI vs Human bars
  const h = F.repEvalSectionHtml(rep);
  ok("KPI Review Time & Run Duration shows AI mean/per-vid/range/timed_runs and Human side-by-side",
    h.includes("Review Time &amp; Run Duration")
    && h.includes("AI mean run") && h.includes("15s") && h.includes("5.0s/vid")
    && h.includes("5.0s–24s") && h.includes("3 timed runs") && h.includes("2 reviewers")
    && h.includes("Human blind") && h.includes("3.2m (3m 12s)"));
  ok("KPI renders .rep-meter comparison bars when AI and Human values are non-null",
    h.includes('class="rep-meter"')
    && h.includes('class="rep-meter-fill ai" style="width:83.3%"')
    && h.includes('class="rep-meter-fill human" style="width:66.7%"'));

  const mNull = F.repMeterHtml(null, null);
  ok("repMeterHtml omits .rep-meter bars and renders not available when both values are null",
    !mNull.includes('class="rep-meter"') && mNull.includes("AI vs Human:") && mNull.includes("not available"));
  const mHalf = F.repMeterHtml(0.8, null);
  ok("repMeterHtml renders AI bar and Human not available when only AI is non-null",
    mHalf.includes('class="rep-meter-fill ai" style="width:80%"') && !mHalf.includes('class="rep-meter-fill human"') && mHalf.includes("not available"));

  // 2. .rep-active-chips rendering and single-chip clearing (data-rep-clear-filter)
  ok("no active filters renders empty .rep-active-chips without .rep-filter-chip",
    h.includes('<div class="rep-active-chips"></div>') && !h.includes('class="rep-filter-chip"'));
  rep.filters = { campaign: "Alpha", collection_id: "col_1", prompt_id: "P6.4", model: "anthropic", mode: "score_only", status: "done", page: 2, limit: 25 };
  const hChips = F.repEvalSectionHtml(rep);
  ok("active filters render .rep-active-chips with collection name and data-rep-clear-filter buttons",
    hChips.includes('class="rep-active-chips"')
    && hChips.includes('data-rep-clear-filter="campaign"')
    && hChips.includes("Alpha Col")
    && hChips.includes('data-rep-clear-filter="collection_id"')
    && hChips.includes('data-rep-clear-filter="mode"')
    && hChips.includes("Score-only"));
  await F.repHandleClick({ dataset: { repClearFilter: "mode" } });
  ok("clearing single mode chip resets mode=all, page=1, preserves other filters, and refetches",
    rep.filters.mode === "all" && rep.filters.page === 1 && rep.filters.campaign === "Alpha"
    && apiCalls.at(-1).includes("mode=all") && !els["#rep-eval-section"].outerHTML.includes('data-rep-clear-filter="mode"'));
  await F.repHandleClick({ dataset: { repClearFilter: "campaign" } });
  ok("clearing campaign chip empties campaign filter",
    rep.filters.campaign === "" && !els["#rep-eval-section"].outerHTML.includes('data-rep-clear-filter="campaign"'));

  // 3. repSortCampaigns & [data-rep-sort] asc/desc toggle with null ALWAYS last (never coerced to 0)
  const descAcc = F.repSortCampaigns(timedEval.campaigns, { key: "accuracy", dir: "desc" }).map((c) => c.campaign_key);
  const ascAcc = F.repSortCampaigns(timedEval.campaigns, { key: "accuracy", dir: "asc" }).map((c) => c.campaign_key);
  ok("repSortCampaigns accuracy desc puts null last", JSON.stringify(descAcc) === '["c_high","c_zero","c_null"]');
  ok("repSortCampaigns accuracy asc puts 0.0 first and null last (never coerced to 0)", JSON.stringify(ascAcc) === '["c_zero","c_high","c_null"]');

  const ascDur = F.repSortCampaigns(timedEval.campaigns, { key: "mean_duration_s", dir: "asc" }).map((c) => c.campaign_key);
  const descDur = F.repSortCampaigns(timedEval.campaigns, { key: "mean_duration_s", dir: "desc" }).map((c) => c.campaign_key);
  ok("repSortCampaigns mean_duration_s asc/desc keeps null last",
    JSON.stringify(ascDur) === '["c_zero","c_high","c_null"]' && JSON.stringify(descDur) === '["c_high","c_zero","c_null"]');

  // Click sorting via [data-rep-sort]
  await F.repHandleClick({ dataset: { repSort: "accuracy" } });
  let hs = els["#rep-eval-section"].outerHTML;
  ok("first [data-rep-sort=accuracy] click sets desc and orders high -> zero -> null",
    rep.sort.key === "accuracy" && rep.sort.dir === "desc"
    && hs.includes('data-rep-sort="accuracy" aria-sort="descending"')
    && hs.indexOf("Alpha · High Acc") < hs.indexOf("Beta · Zero Acc")
    && hs.indexOf("Beta · Zero Acc") < hs.indexOf("Gamma · Null Metrics"));
  await F.repHandleClick({ dataset: { repSort: "accuracy" } });
  hs = els["#rep-eval-section"].outerHTML;
  ok("second [data-rep-sort=accuracy] click toggles asc and keeps null last",
    rep.sort.key === "accuracy" && rep.sort.dir === "asc"
    && hs.includes('data-rep-sort="accuracy" aria-sort="ascending"')
    && hs.indexOf("Beta · Zero Acc") < hs.indexOf("Alpha · High Acc")
    && hs.indexOf("Alpha · High Acc") < hs.indexOf("Gamma · Null Metrics"));
  await F.repHandleClick({ dataset: { repSort: "accuracy" } });
  ok("third [data-rep-sort=accuracy] click clears sort",
    rep.sort.key === null && els["#rep-eval-section"].outerHTML.includes('data-rep-sort="accuracy" aria-sort="none"'));
  await F.repHandleClick({ dataset: { repSort: "campaign" } });
  ok("first [data-rep-sort=campaign] click sorts asc (Alpha -> Beta -> Gamma)",
    rep.sort.key === "campaign" && rep.sort.dir === "asc"
    && els["#rep-eval-section"].outerHTML.includes('data-rep-sort="campaign" aria-sort="ascending"'));
  await F.repHandleClick({ dataset: { repSort: "campaign" } });
  await F.repHandleClick({ dataset: { repSort: "campaign" } });

  // 4. Review Time / Duration column on .rep-camp-row and nested .rep-run-row + CSV/Markdown timing fields
  await F.repHandleClick({ dataset: { repToggle: "c_high" } });
  await F.repHandleClick({ dataset: { repToggle: "c_null" } });
  const hRows = els["#rep-eval-section"].outerHTML;
  ok("table includes Review Time / Duration column header", hRows.includes(">Review Time / Duration<"));
  ok(".rep-camp-row renders AI spread + per-vid + Human time stack",
    hRows.includes('class="rep-camp-row is-open" data-campaign-key="c_high"')
    && hRows.includes("20s") && hRows.includes("16s–24s") && hRows.includes("6.7s/vid") && hRows.includes("3.2m (3m 12s)"));
  ok("nested .rep-run-row renders run duration and null campaign/run timing renders not available",
    hRows.includes('class="rep-run-row" data-run-id="full:sh:1"')
    && hRows.includes('class="rep-run-row" data-run-id="score_only:bulk_n:sn"')
    && hRows.includes('class="rep-time-stack"')
    && hRows.includes('<span class="hint">AI</span> <span class="na">not available</span>')
    && hRows.includes('<span class="hint">Human</span> <span class="na">not available</span>'));

  const csvOut = F.repAllRunsCsv(timedEval);
  const csvLines = csvOut.split("\n");
  ok("CSV header includes human_mean_minutes, mean_duration_s, mean_per_video_s",
    csvLines[0].includes("human_mean_minutes,duration_s,mean_duration_s,mean_per_video_s"));
  const alphaCsv = csvLines.find((l) => l.includes("full:sh:1"));
  const nullCsv = csvLines.find((l) => l.includes("score_only:bulk_n:sn"));
  ok("CSV row exports timing values for timed run and not available for null run",
    alphaCsv.includes(",3.2,20,20,6.7,") && nullCsv.includes(",not available,not available,not available,not available,"));

  const mdOut = F.repAllRunsMarkdown(timedEval);
  ok("Markdown includes summary timing line and table timing columns with not available for null",
    mdOut.includes("mean_duration_s=15s · mean_per_video_s=5.0s · human_mean_minutes=3.2m")
    && mdOut.includes("| duration_s | mean_duration_s | mean_per_video_s | human_mean_minutes |")
    && mdOut.includes("| 20s | 20s | 6.7s | 3.2m |")
    && mdOut.includes("| not available | not available | not available | not available |"));

  const bad = out.filter(([, pass]) => !pass);
  out.forEach(([n, pass]) => console.log(pass ? "ok  " : "FAIL", n));
  process.exit(bad.length ? 1 : 0);
})();
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_collection_opens_on_its_own_finished_score_only_job(tmp_path):
    """The answers of a score-only job live in the job: the dashboard loads them without a click."""
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const cut = (a, b) => { const i = src.indexOf(a), j = src.indexOf(b, i); if (i < 0 || j < 0) throw new Error(a); return src.slice(i, j); };
const ok = (x, m) => { if (!x) { console.log('FAIL ' + m); process.exit(1); } };
const els = { '#br-panel': {}, '#coll-msg': { textContent: '' }, '#coll-dashboard': { scrollIntoView() { scrolled++; } } };
let scrolled = 0, painted = 0, calls = [], jobs = [], gate = null;
const state = { sessionNames: {} }, $ = (s) => els[s] || null, isAdminUser = () => true;
const collRefreshDashboard = () => { painted++; }, brForm = () => '', brPlanHtml = () => '', brJobsHtml = () => '', brModels = () => {}, brOpenJob = () => {};
const brProviderOk = () => true, brDefaultModel = () => 'm', esc = String, updateJobBanner = () => {}, brPoll = () => {};
const api = async (p) => { calls.push(p);
  if (p === '/api/sessions') return [{ id: 's1' }, { id: 's2' }];
  if (p === '/api/prompts') return { versions: [{ id: 'P6.4' }], baseline: 'P5', system_default: 'P6.4' };
  if (p === '/api/llm') return { providers: [{ id: 'a' }], default: { provider: 'a' } };
  if (p === '/api/bulk') return jobs;
  if (p === '/api/pipeline/status') return { running: false };
  if (gate) await gate;
  return { job_id: p.split('/').pop(), status: 'done', aggregate: {} }; };
eval(cut('function brJobOverlap', 'function brJobsHtml') + cut('async function renderBulkPanel', 'function brForm') + cut('async function brSelectBulkKpis', 'function collBulkDashboard')
  + ';globalThis.F = { renderBulkPanel, brOwnJob, brSelectBulkKpis, collResetBulkKpis }');
const job = (id, o = {}, s = {}) => ({ job_id: id, status: 'done', ...o, settings: { mode: 'score_only', session_ids: ['s1', 's2'], ...s } });
const open = async (o = {}) => { calls = []; scrolled = painted = 0; state.br = null; state.coll = { cid: 'c', tab: 'dashboard', bulkJob: null, ...o }; await F.renderBulkPanel('c', ['s1', 's2']); return state.coll.bulkJob?.job_id; };
(async () => {
  jobs = [job('full', {}, { mode: 'full' }), job('partial', { status: 'partial' }), job('some', {}, { session_ids: ['s1'] }), job('more', {}, { session_ids: ['s1', 's2', 'x'] }), job('new'), job('old')];
  ok(await open() === 'new' && painted === 1 && scrolled === 0 && els['#coll-msg'].textContent === '', 'newest finished exact score-only job, page not moved');
  ok(await open({ bulkJob: { job_id: 'old' } }) === 'old' && !calls.includes('/api/bulk/new'), 'a chosen job stays');
  ok(await open({ tab: 'reviews' }) === undefined, 'not on Reviews');
  await open(); F.collResetBulkKpis();
  ok(state.coll.bulkJob === null && state.coll.showRuns === true, 'back to the runs');
  ok(await open({ showRuns: true }) === undefined, 'stays on the runs when asked');
  await F.brSelectBulkKpis('old'); ok(state.coll.bulkJob.job_id === 'old' && scrolled === 1, 'a click still works');
  let go; gate = new Promise((r) => { go = r; });
  const p = open(); await new Promise((r) => setTimeout(r, 5)); const other = state.coll = { cid: 'd', tab: 'dashboard', bulkJob: null }; go(); await p; gate = null;
  ok(other.bulkJob === null && painted === 0, 'another collection opened meanwhile is untouched');
  jobs = jobs.slice(0, 4); ok(await open() === undefined, 'no exact finished job: the runs stay');
  jobs = []; ok(await open() === undefined, 'no jobs');
})().catch((e) => { console.error(e); process.exit(2); });
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout
