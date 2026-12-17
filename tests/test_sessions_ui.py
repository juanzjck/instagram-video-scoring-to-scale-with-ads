"""Offline checks for the sessions-first screen layout: the landing screen lists parent sessions, and
Review / Evaluation / Recap are sub-items of an open session. The UI is static JS, so these check the
page structure and the API data it is built from; no model, key or network."""

import re
import shutil
import subprocess

import pytest
from pathlib import Path

from fastapi.testclient import TestClient

from app import auth, collection
from app.main import app
from tests.test_claude_code import SRC, uploads  # noqa: F401

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


def _static(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_only_sessions_is_a_top_level_tab_the_rest_sit_inside_a_session():
    html = _static("index.html")
    top, inner = html.split('id="session-tabs"', 1)
    assert 'id="tab-home"' in top
    assert not any(f'id="tab-{t}"' in top for t in ("setup", "review", "eval", "recap"))
    inner = inner.split("</nav>", 1)[0]
    assert all(f'id="tab-{t}"' in inner for t in ("setup", "review", "eval", "recap"))
    assert re.search(r'id="session-tabs"[^>]*\bhidden\b', html)        # hidden until a session is open


def test_app_js_is_valid_and_wires_the_parent_dashboard():
    js = _static("app.js")
    assert 'view: "home"' in js and '"evaluation"' in js and "data-open-collection" in js
    if shutil.which("node"):
        p = subprocess.run(["node", "--check", str(STATIC / "app.js")],
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stderr


def test_role_switcher_ui_elements():
    html = _static("index.html")
    assert 'id="user-switcher"' in html
    assert 'id="role-badge"' in html
    js = _static("app.js")
    assert "initAuth" in js
    assert "Authorization" in js


def test_admin_users_tab_and_management_view():
    """Verify Users tab, user modal, and admin management logic in static UI files."""
    html = _static("index.html")
    assert 'id="tab-users"' in html
    assert 'id="user-modal"' in html
    assert 'id="user-form"' in html
    assert 'id="user-form-email"' in html
    assert 'id="user-form-role"' in html
    assert 'id="user-form-brand"' in html
    assert 'id="user-form-pw"' in html

    js = _static("app.js")
    assert "openUsersView" in js
    assert "renderUsers" in js
    assert "openUserModal" in js
    assert "handleUserFormSubmit" in js
    assert "/api/admin/users" in js
    if shutil.which("node"):
        p = subprocess.run(["node", "--check", str(STATIC / "app.js")], capture_output=True, text=True)
        assert p.returncode == 0, p.stderr


def test_parent_and_child_data_the_screens_are_built_from(uploads):
    cid = collection.create(SRC, "QA", 2)["id"]
    c = TestClient(app)
    admin = auth.get_user_by_email("admin@partgram.ai")
    token = auth.create_access_token(admin)
    headers = {"Authorization": f"Bearer {token}"}
    sessions = c.get("/api/sessions", headers=headers).json()
    kids = [s for s in sessions if (s.get("collection") or {}).get("id") == cid]
    assert len(kids) == 2 and not (next(s for s in sessions if s["id"] == SRC).get("collection"))
    dash = c.get(f"/api/collections/{cid}/evaluation", headers=headers).json()
    assert {r["id"] for r in dash["runs"]} == {k["id"] for k in kids}   # each dashboard row opens a child
    assert c.get("/api/collections", headers=headers).json()[0]["children"] == 2


def test_results_screen_shows_one_measure_with_its_basis():
    js = _static("app.js")
    assert "const evalBasis" in js and "evalBasisName" in js
    assert "Measured against the expected verdict" not in js and "vs expected verdict</th><th colspan=\"3\">" not in js
    assert 'rowspan="2"><b>${esc(m.reviewer)}' not in js          # one row per reviewer now


def test_open_session_lands_on_results_and_breadcrumb_follows_renames():
    js = _static("app.js")
    assert 'data-scored="${+x.scored || 0}"' in js                      # the button carries the scored count
    assert 'then === "eval" || scored > 0 ? "eval" : "setup"' in js     # scored -> Evaluation, else Dataset
    assert "+t.dataset.scored || 0" in js
    assert js.count("refreshCrumb()") >= 5 and "function refreshCrumb" in js
    assert "app.js?v=49" in _static("index.html")
    if shutil.which("node"):
        p = subprocess.run(["node", "--check", str(STATIC / "app.js")], capture_output=True, text=True)
        assert p.returncode == 0, p.stderr


def test_form_schema_loaded_before_setform_from_landing():
    """The landing screen never loads the form schema, so every path that calls setForm / clearForm
    from there must `await loadForm()` first (regression: "Cannot read properties of null (reading 'files')")."""
    js = _static("app.js")
    open_fn = js[js.index("async function openSession"):js.index("// Landing screen")]
    assert open_fn.index("await loadForm()") < open_fn.index("setForm(s.form)")
    reset_fn = js[js.index("async function resetDataset"):js.index("async function renderSetup")]
    assert reset_fn.index("await loadForm()") < reset_fn.index("clearForm()")
    assert "state.session = null; await loadForm(); clearForm();" in js


def test_reviews_merge_identical_calls_into_one_entry(uploads):
    from app import config, dataset
    dataset._activate(SRC)
    s = dataset._load_session(config.UPLOADS / SRC)
    vids = list(dataset.ingest.load_inputs()[0])[:3]

    def row(d, r="", m=""):
        return {"decision": d, "reason": r, "minutes_spent": m}
    s["manual_review"] = {
        "Ana": {"submitted_at": "t", "rows": {vids[0]: row("SCALE", "Strong saves", "2"), vids[1]: row("SCALE", "good"),
                                             vids[2]: row("SCALE")}},
        "Bo": {"submitted_at": "t", "rows": {vids[0]: row("scale", " strong  SAVES ", "5"), vids[1]: row("SCALE", "fine"),
                                            vids[2]: row("DO_NOT_SCALE")}},
        "Cy": {"rows": {vids[0]: row("DO_NOT_SCALE")}},                       # draft: hidden, not compared
    }
    dataset._save_session(s)
    by = {v["video_id"]: v for v in dataset.reviews()["videos"]}
    m = by[vids[0]]["merged"]
    assert m["reviewers"] == ["Ana", "Bo"] and m["count"] == 2 and m["decision"] == "SCALE"
    assert by[vids[1]]["merged"] is None and by[vids[1]]["agreement"] == "agree"   # same verdict, different reason
    assert by[vids[2]]["merged"] is None and by[vids[2]]["agreement"] == "split"
    assert by[vids[0]]["calls"]["Ana"]["decision"] == "SCALE"                      # per-reviewer detail still there
    assert "v.merged" in _static("app.js")


def _reviews_with(dataset, config, sheets):
    s = dataset._load_session(config.UPLOADS / SRC)
    s["manual_review"] = sheets
    dataset._save_session(s)
    return {x["video_id"]: x for x in dataset.reviews()["videos"]}


def test_reviews_merge_edge_cases(uploads):
    from app import config, dataset
    dataset._activate(SRC)
    v = list(dataset.ingest.load_inputs()[0])

    def row(d, r="", m=""):
        return {"decision": d, "reason": r, "minutes_spent": m}
    by = _reviews_with(dataset, config, {
        "A": {"submitted_at": "t", "rows": {v[0]: row("SCALE", "x"), v[1]: row("SCALE", "x"), v[2]: row("SCALE", "x")}},
        "B": {"submitted_at": "t", "rows": {v[0]: row("SCALE", "x"), v[1]: row("SCALE", "x"), v[2]: row("DO_NOT_SCALE", "x")}},
        "C": {"submitted_at": "t", "rows": {v[0]: row("SCALE", "x"), v[1]: row("", "")}},
    })
    assert by[v[0]]["merged"]["count"] == 3                       # 3 of 3
    assert by[v[1]]["merged"]["reviewers"] == ["A", "B"]          # 2 of 3 (C left it blank)
    assert by[v[2]]["merged"] is None and by[v[2]]["agreement"] == "split"
    assert by[v[1]]["calls"].keys() == {"A", "B"}


def test_reviews_merge_none_reason_equals_blank_reason(uploads):
    from app import config, dataset
    dataset._activate(SRC)
    v = list(dataset.ingest.load_inputs()[0])[0]
    by = _reviews_with(dataset, config, {
        "A": {"submitted_at": "t", "rows": {v: {"decision": "SCALE", "reason": None}}},
        "B": {"submitted_at": "t", "rows": {v: {"decision": "SCALE", "reason": ""}}}})
    assert by[v]["merged"] is not None                            # missing reason must not read as the word "None"


def test_reviews_merge_zero_and_single_reviewer(uploads):
    from app import config, dataset
    dataset._activate(SRC)
    assert all(x["merged"] is None for x in dataset.reviews()["videos"])
    s = dataset._load_session(config.UPLOADS / SRC)
    vid = list(dataset.ingest.load_inputs()[0])[0]
    s["manual_review"] = {"A": {"submitted_at": "t", "rows": {vid: {"decision": "SCALE", "reason": "r"}}}}
    dataset._save_session(s)
    assert all(x["merged"] is None for x in dataset.reviews()["videos"])


def test_collection_dashboard_uses_cac_first_and_the_expected_verdict_only_without_any_cac(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    js = tmp_path / "t.js"
    js.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const body = src.slice(src.indexOf('function collectionDashboard'), src.indexOf('// Every run'));
const esc = (s) => String(s ?? '');
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
eval(body + ';globalThis.f = collectionDashboard');
const ok = (x, m) => { if (!x) { console.log('FAIL ' + m); process.exit(1); } };
const none = {runs: 0, mean_accuracy: null, min_accuracy: null, max_accuracy: null, mean_recall: null};
const some = (a, r) => ({runs: 2, mean_accuracy: a, min_accuracy: a, max_accuracy: a, mean_recall: r});
const blank = {n: 0, correct: 0, accuracy: null, recall: null};
const make = (exp, cac, rowCac) => { const agg = {'P6.4 multimodal, after rule guard': {expected_verdict: exp, cac_outcome: cac},
    'P5 text-only, after rule guard': {expected_verdict: none, cac_outcome: none}};
  const run = (id) => ({id, name: id, llm: {}, scored: 10, videos: 10, error: null, verdict_accuracy: {
    'P6.4 multimodal, after rule guard': {n: 10, correct: 6, accuracy: 0.6, cac: rowCac}, 'P5 text-only, after rule guard': {...blank, cac: blank}}});
  return f({name: 'c', evaluated: 2, failed: 0, aggregate: agg, aggregate_by_llm: {'a / m': agg, 'b / m': agg}, runs: [run('a'), run('b')]}); };
// labels only (no CAC in any run): the results show, and say what they are measured against
let h = make(some(0.6, 0.571), none, blank);
ok(h.includes('>60%<') && h.includes('>57%<') && h.split('6/10').length === 3, 'label results in tile and rows');
ok(h.includes('No run has a real CAC outcome yet') && h.includes('Accuracy vs expected verdict') && !h.includes('vs CAC outcome'), 'labelled');
ok(h.includes('<b>60%</b>') && !/NaN|undefined|null|\b0%/.test(h), 'by model table, blanks never 0');
// any real CAC outcome: only CAC is shown, never mixed with the labels
h = make(some(0.6, 0.571), some(0.9, 0.8), {n: 10, correct: 9, accuracy: 0.9});
ok(h.includes('>90%<') && h.includes('9/10') && !h.includes('60%') && !h.includes('6/10') && !h.includes('expected verdict'), 'CAC first');
// neither: not available, and no claim about labels
h = make(none, none, blank);
ok(h.includes('not available') && h.includes('vs CAC outcome') && !h.includes('measured against the expected verdict'), 'nothing known');
""")
    p = subprocess.run(["node", str(js), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_collection_dashboard_renders_blank_and_error_runs_without_throwing(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    js = tmp_path / "t.js"
    js.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const body = src.slice(src.indexOf('function collectionDashboard'), src.indexOf('// Every run'));
const esc = (s) => String(s ?? '');
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
eval(body + ';globalThis.f = collectionDashboard');
const agg = {P6: {cac_outcome: {runs: 0, mean_accuracy: null, min_accuracy: null, max_accuracy: null, mean_recall: null}}};
const h = f({name: 'c', evaluated: 1, failed: 1, aggregate: agg, runs: [
  {id: 'a', name: 'a', llm: {}, scored: 0, videos: 3, error: null, verdict_accuracy: {P6: {}}},
  {id: 'b', name: null, llm: {}, error: 'X: y', verdict_accuracy: null, scored: null, videos: null},
  {id: 'c', llm: {provider: 'p'}, scored: 1, videos: 3, error: null, verdict_accuracy: {P6: {cac: {n: 2, correct: 1, accuracy: 0.5}}}}]});
if (/NaN|undefined|null|\b0%/.test(h) || !h.includes('50%')) { console.log(h); process.exit(1); }
""")
    p = subprocess.run(["node", str(js), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_collection_has_its_own_hash_routes_and_a_menu(tmp_path):
    js = _static("app.js")
    assert "hashchange" in js and "data-coll-tab" in js and "routeFromHash();" in js
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('const COLL_TABS'), b = src.indexOf('// Dashboard: the evaluation');
const c = src.indexOf('function collectionMenu'), d = src.indexOf('function routeFromHash');
const esc = (s) => String(s ?? '');
eval(src.slice(a, b) + src.slice(c, d) + ';globalThis.p = parseCollRoute; globalThis.r = collRoute; globalThis.m = collectionMenu');
const ok = (x) => { if (!x) { console.log('FAIL'); process.exit(1); } };
ok(JSON.stringify(p('#/collections/col-1')) === '{"cid":"col-1","tab":"dashboard"}');
ok(JSON.stringify(p('#/collections/col-1/reviews')) === '{"cid":"col-1","tab":"reviews"}');
ok(p('') === null && p('#/other') === null && p('#/collections/') === null);
ok(p(r('col-1', 'reviews')).tab === 'reviews' && p(r('col-1', 'dashboard')).tab === 'dashboard');
const h = m('col-1', 'reviews');
ok(h.includes('>Dashboard<') && h.includes('>Reviews<') && /active" role="tab" data-coll-tab="reviews"/.test(h));
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def _parse_routes(tmp_path, hashes):
    js = tmp_path / "r.js"
    js.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
eval(src.slice(src.indexOf('const collRoute'), src.indexOf('// Dashboard: the evaluation')) + ';globalThis.P = parseCollRoute; globalThis.R = collRoute');
const out = [];
for (const h of JSON.parse(process.argv[3])) { try { out.push(P(h)); } catch (e) { out.push('THROW ' + e.message); } }
out.push(P(R('a b/<x>&"', 'reviews')));
console.log(JSON.stringify(out));
""")
    p = subprocess.run(["node", str(js), str(STATIC / "app.js"), __import__("json").dumps(hashes)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return __import__("json").loads(p.stdout)


def test_parse_coll_route_edge_cases(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    d, rv = {"cid": "x", "tab": "dashboard"}, {"cid": "x", "tab": "reviews"}
    got = _parse_routes(tmp_path, ["", "#", "#/", "#/collections/", "#/collections/x", "#/collections/x/",
                                   "#/collections/x/reviews/", "#/collections/x/foo", "#/collections/x/reviews/y"])
    assert got[:9] == [None, None, None, None, d, d, rv, None, None]
    assert got[9] == {"cid": 'a b/<x>&"', "tab": "reviews"}          # encode/decode round-trips


def test_parse_coll_route_malformed_percent_escape_does_not_throw(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    got = _parse_routes(tmp_path, ["#/collections/%zz"])
    assert got[0] is None


def test_collection_reviews_unique_toggle_renders(tmp_path):
    js = _static("app.js")
    assert 'id="coll-unique"' in js and "reviews?unique=" in js
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const body = src.slice(src.indexOf('function collectionReviews'), src.indexOf('async function renderResults'));
const esc = (s) => String(s ?? ''); const CALL = {SCALE: 'Scale'}; const label = (v) => v;
eval(body + ';globalThis.f = collectionReviews');
const call = {reviewer: 'Ana', count: 3, variants: [{decision: 'SCALE', reason: '', runs: ['001', '002', '003'], count: 3}, {decision: 'DO_NOT_SCALE', reason: 'x', runs: ['004'], count: 1}]};
const h = f({name: 'c', unique: true, columns: ['Ana'], runs: [], agreement: {n: 0, agree: 0}, videos: [
  {video_id: 'v', creator: null, caption: null, merged: null, agreement: null, calls: {Ana: call}}]});
if (!/id="coll-unique" checked/.test(h) || !h.includes('3× · runs 001, 002, 003') || !h.includes('run 004') || /undefined|NaN/.test(h)) { console.log(h); process.exit(1); }
const g = f({name: 'c', unique: false, columns: ['run 001 · Ana'], runs: [], agreement: {n: 0, agree: 0}, videos: [
  {video_id: 'v', merged: null, agreement: null, calls: {'run 001 · Ana': {decision: 'SCALE', reason: ''}}}]});
if (/coll-unique" checked/.test(g) || g.includes('×')) { console.log(g); process.exit(1); }
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_run_prompt_selector_is_wired_and_cli_has_the_flag():
    js = _static("app.js")
    assert 'id="run-prompt"' in js and "prompt_id: state.runPrompt || null" in js and "?prompt=" in js
    cli = (Path(__file__).resolve().parent.parent / "scripts" / "score_video.py").read_text(encoding="utf-8")
    assert '"--prompt"' in cli and "prompt_id=prompt_id" in cli


def test_chosen_run_prompt_is_reset_when_a_session_is_opened():
    js = _static("app.js")
    open_fn = js[js.index("async function openSession"):js.index("// Landing screen")]
    assert 'state.runPrompt = ""' in open_fn


def test_prompts_module_has_its_own_tab_route_and_pages_render(tmp_path):
    html, js = _static("index.html"), _static("app.js")
    top = html.split('id="session-tabs"', 1)[0]
    assert 'id="tab-prompts"' in top and '"#/prompts"' in js and "openPromptLibrary" in js
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('const pvMetric'), b = src.indexOf('function pvPoll');
const pv = src.slice(a, b);                                    // pvResult, renderPrompts, library page, pvJobLine
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const localTime = (x) => x; const int = (x) => String(x);
const state = { view: 'prompts', pvEdit: null, pvView: null, pvOverride: null };
const main = { innerHTML: '' }, evalBody = { innerHTML: '' };
const $ = (s) => (s === '#eval-body' ? evalBody : null);
const setView = () => {}; const pvPoll = () => {};
const list = {active: 'P6', baseline: 'P5', adoptions: [], versions: [
  {id: 'P5', parent: null, note: 'base', builtin: true, sha256: 'a'.repeat(64), chars: 10, created_at: null, active: false},
  {id: 'P6', parent: 'P5', note: 'built', builtin: true, sha256: 'b'.repeat(64), chars: 11, created_at: null, active: true},
  {id: 'P6.2', parent: 'P6', note: '<img src=x onerror=alert(1)>', builtin: false, sha256: 'c'.repeat(64), chars: 12, created_at: 't', active: false}]};
const api = async (p) => (p === '/api/prompts' ? list : p === '/api/iterations' ? [] : { running: false });
eval(pv + ';globalThis.lib = renderPromptLibrary; globalThis.sess = renderPrompts');
const ok = (x, m) => { if (!x) { console.log('FAIL', m); process.exit(1); } };
(async () => {
  await lib();
  const h = main.innerHTML;
  ok(h.includes('data-pv="new" data-id="P6.2"') && h.includes('data-pv="delete" data-id="P6.2"'), 'library actions');
  ok(!h.includes('data-pv="new" data-id="P5"') && !h.includes('data-pv="delete" data-id="P6"'), 'P5/P6 read only');
  ok(!h.includes('data-pv="run"') && !h.includes('data-pv="adopt"'), 'no iteration or adopt in the library');
  ok(!h.includes('<img') && h.includes('&lt;img'), 'escaped');
  state.pvEdit = { parent: 'P6', text: '{video_summary} <b>', note: '' };
  await lib();
  ok(main.innerHTML.includes('&lt;b&gt;') && main.innerHTML.includes('data-pv="save"'), 'editor');
  state.view = 'eval'; state.pvEdit = null;
  await sess();
  const s = evalBody.innerHTML;
  ok(s.includes('data-pv="run" data-id="P6.2"') && s.includes('data-pv="adopt" data-id="P6.2"') && s.includes('data-pv="library"'), 'session tab');
  ok(!s.includes('data-pv="new"') && !s.includes('data-pv="delete"') && !s.includes('pv-text'), 'no editing in the session tab');
  ok(!s.includes('<img'), 'escaped');
})();
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_run_prompt_choice_follows_the_selector_and_falls_back_when_missing():
    js = _static("app.js")
    assert 'ev.target.id === "run-prompt") { state.runPrompt = ev.target.value;' in js
    assert "!(state.promptList?.versions || []).some((v) => v.id === state.runPrompt)) state.runPrompt = \"\"" in js


def test_static_and_index_are_revalidated_so_edited_js_is_never_stale():
    # A stale cached app.js (same ?v=) hid the Prompts page; the browser must revalidate.
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    assert c.get("/").headers.get("cache-control") == "no-cache"
    r = c.get("/static/app.js")
    assert r.status_code == 200 and r.headers.get("cache-control") == "no-cache"


def test_two_way_run_on_choice_shows_availability_without_a_model_call_or_a_key(uploads, monkeypatch):
    from app import config, dataset, llm
    dataset._activate(SRC)
    real = config._env
    monkeypatch.setattr(config, "_env", lambda k, *a: "sk-ant-SECRETVALUE" if k == "ANTHROPIC_API_KEY" else real(k, *a))
    monkeypatch.setattr(config, "CLAUDE_CODE_BIN", "/nonexistent/claude")
    monkeypatch.setattr(llm, "complete", lambda *a, **k: pytest.fail("no model call"))
    c = TestClient(app)
    r = c.get("/api/llm")
    info = {p["id"]: p for p in r.json()["providers"]}
    assert info["anthropic"]["configured"] is True and info["claude_code"]["configured"] is False
    assert "SECRETVALUE" not in r.text                                        # the env name may show, never the key
    monkeypatch.setattr(config, "CLAUDE_CODE_BIN", __file__)                  # any existing file counts as "found"
    j = c.put("/api/llm", json={"provider": "claude_code", "model": ""}).json()   # what the radio sends
    assert j["current"] == {"provider": "claude_code", "model": config.DEFAULT_MODELS["claude_code"]}
    assert dataset._load_session(config.UPLOADS / SRC)["llm"]["provider"] == "claude_code"     # per session, persisted
    assert c.put("/api/llm", json={"provider": "anthropic", "model": ""}).json()["current"]["provider"] == "anthropic"


def test_run_on_choice_renders_disabled_with_reason(tmp_path):
    js = _static("app.js")
    assert 'name="llm-which"' in js and "saveLlm(ev.target.value)" in js and "app.js?v=49" in _static("index.html")
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const body = src.slice(src.indexOf('const LLM_TWO'), src.indexOf('async function renderLlmPicker'));
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
eval(body + ';globalThis.f = llmTwoChoice');
const ok = (x, m) => { if (!x) { console.log('FAIL', m); process.exit(1); } };
const P = (id, configured, extra = {}) => ({id, configured, env: id === 'anthropic' ? 'ANTHROPIC_API_KEY' : 'CLAUDE_CODE_BIN', missing_sdk: null, ...extra});
let h = f({current: {provider: 'claude_code'}, providers: [P('claude_code', true), P('anthropic', false)]}, false);
ok(/value="claude_code"\s+checked\s+>/.test(h) && /value="anthropic"\s+disabled/.test(h) && h.includes('ANTHROPIC_API_KEY is not set'), 'anthropic disabled with reason');
h = f({current: {provider: 'anthropic'}, providers: [P('claude_code', false), P('anthropic', true)]}, false);
ok(/value="claude_code"\s+disabled/.test(h) && h.includes('claude CLI was not found') && /value="anthropic"\s+checked/.test(h), 'cli disabled with reason');
h = f({current: {provider: 'ollama'}, providers: [P('claude_code', true), P('anthropic', true)]}, true);
ok((h.match(/disabled/g) || []).length === 2 && h.includes('Using ollama'), 'disabled while a job runs; other provider noted');
ok(!/undefined|null/.test(h), 'clean');
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_run_on_choice_never_leaks_a_key_spawns_nothing_and_is_refused_while_running(uploads, monkeypatch):
    import subprocess as sp
    from app import config, dataset, jobs, llm
    dataset._activate(SRC)
    real = config._env
    monkeypatch.setattr(config, "_env", lambda k, *a: "sk-ant-DISTINCTIVE123" if k == "ANTHROPIC_API_KEY" else real(k, *a))
    monkeypatch.setattr(config, "CLAUDE_CODE_BIN", __file__)
    for name in ("run", "Popen", "check_output"):
        monkeypatch.setattr(sp, name, lambda *a, **k: pytest.fail("no process may be spawned"))
    monkeypatch.setattr(llm, "complete", lambda *a, **k: pytest.fail("no model call"))
    c = TestClient(app)
    seen = [c.get("/api/llm").text, c.put("/api/llm", json={"provider": "anthropic", "model": ""}).text,
            c.put("/api/llm", json={"provider": "nope", "model": ""}).text,
            c.put("/api/llm", json={"provider": "anthropic", "model": "bad model!"}).text,
            c.get("/api/llm/models?provider=claude_code").text,
            (config.UPLOADS / SRC / "session.json").read_text()]
    assert not any("DISTINCTIVE123" in s for s in seen)
    monkeypatch.setattr(jobs, "running", lambda: True)
    r = c.put("/api/llm", json={"provider": "claude_code", "model": ""})
    assert r.status_code == 409
    assert dataset._load_session(config.UPLOADS / SRC)["llm"]["provider"] == "anthropic"      # unchanged by the refused PUT


def test_switching_provider_keeps_separate_cache_folders_and_resets_the_model_to_the_default(uploads):
    from app import config, dataset, pipeline
    dataset._activate(SRC)
    c = TestClient(app)
    c.put("/api/llm", json={"provider": "anthropic", "model": "claude-custom-1"})
    a = pipeline.llm_slug(config.llm_choice())
    j = c.put("/api/llm", json={"provider": "claude_code", "model": ""}).json()
    b = pipeline.llm_slug(config.llm_choice())
    assert a == "anthropic--claude-custom-1" and b.startswith("claude_code--") and a != b
    assert j["current"]["model"] == config.DEFAULT_MODELS["claude_code"]
    back = c.put("/api/llm", json={"provider": "anthropic", "model": ""}).json()["current"]["model"]
    assert back == config.DEFAULT_MODELS["anthropic"]            # radio switch uses the provider default; a typed model is not remembered


def test_run_on_choice_escapes_provider_and_reason_text(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const body = src.slice(src.indexOf('const LLM_TWO'), src.indexOf('async function renderLlmPicker'));
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
eval(body + ';globalThis.f = llmTwoChoice');
const evil = '<img src=x onerror=alert(1)>';
const h = f({current: {provider: evil}, providers: [
  {id: 'claude_code', configured: false, env: evil, missing_sdk: evil},
  {id: 'anthropic', configured: false, env: '"><script>x</script>', missing_sdk: null}]}, false);
if (/<img|<script/.test(h)) { console.log(h); process.exit(1); }
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_failed_provider_switch_rerenders_the_radio_to_the_real_state():
    js = _static("app.js")
    fn = js[js.index("async function saveLlm"):js.index("// Prompt versions and iterations")]
    catch = fn[fn.index("catch (e)"):fn.index("return;")]     # the failure branch
    assert "renderLlmPicker" in catch


def test_put_llm_refuses_an_unavailable_provider_with_the_reason_but_never_the_key(uploads, monkeypatch):
    from app import config, dataset
    dataset._activate(SRC)
    real = config._env
    monkeypatch.setattr(config, "_env", lambda k, *a: None if k == "ANTHROPIC_API_KEY" else real(k, *a))
    monkeypatch.setattr(config, "CLAUDE_CODE_BIN", "/nonexistent/claude")
    c = TestClient(app)
    r = c.put("/api/llm", json={"provider": "anthropic", "model": ""})
    assert r.status_code == 400 and "ANTHROPIC_API_KEY is not set" in r.json()["detail"]
    r = c.put("/api/llm", json={"provider": "claude_code", "model": ""})
    assert r.status_code == 400 and "claude CLI was not found" in r.json()["detail"]
    assert "llm" not in dataset._load_session(config.UPLOADS / SRC)             # nothing was saved
    monkeypatch.setattr(config, "CLAUDE_CODE_BIN", __file__)
    assert c.put("/api/llm", json={"provider": "claude_code", "model": ""}).status_code == 200


@pytest.mark.parametrize("raw, shown", [
    ("http://user:pa55@host.example:11434/v1?token=SECRET#frag", "http://host.example:11434/v1"),
    ("http://localhost:1234/v1", "http://localhost:1234/v1"),
    ("http://[::1]:8080", "http://[::1]:8080"),
    ("not a url", "(invalid URL)"),
])
def test_base_urls_are_redacted_in_api_llm(uploads, monkeypatch, raw, shown):
    from app import config, dataset
    dataset._activate(SRC)
    monkeypatch.setattr(config, "OLLAMA_BASE_URL", raw)
    monkeypatch.setattr(config, "LOCAL_LLM_BASE_URL", raw)
    r = TestClient(app).get("/api/llm")
    urls = [p["base_url"] for p in r.json()["providers"] if p["id"] in ("ollama", "openai_compatible")]
    assert urls == [shown, shown]
    assert "pa55" not in r.text and "SECRET" not in r.text


def test_views_follow_the_runs_prompt_and_the_selector_only_picks_the_next_run():
    js = _static("app.js")
    assert 'const videosUrl = () => "/api/videos"' in js                       # no ?prompt=: the server defaults to the run's
    assert "?prompt=${encodeURIComponent(state.runPrompt)}" not in js and "&prompt=${encodeURIComponent(state.runPrompt)}" not in js
    assert 'state.runPrompt = ev.target.value; refreshRunLine()' in js and "Prompt for the next run" in js
    assert "app.js?v=49" in _static("index.html")


def test_evaluation_relabels_p6_rows_with_the_evaluated_version(tmp_path):
    js = _static("app.js")
    assert "Methods evaluated" in js and "app.js?v=49" in _static("index.html")
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('let evalP'), b = src.indexOf('// A result row or column named after a prompt');
const c = src.indexOf('const shown ='), d = src.indexOf('const STAGE_NAMES');
const esc = (s) => String(s ?? ''); const evalBasis = () => 'cac_outcome'; const evalBasisName = {cac_outcome: 'real CAC outcome'};
eval(src.slice(a, b) + src.slice(c, d) + ';globalThis.setP = (p) => { evalP = p; }; globalThis.pname = pname; globalThis.panel = classificationPanel;');
const ok = (x, m) => { if (!x) { console.log('FAIL', m); process.exit(1); } };
const conf = {n: 2, tp: 1, fp: 0, fn: 1, tn: 0, recall: 0.5, precision: 1, f1: 0.67, accuracy: 0.5, winners: 2};
const m = () => ({all: {'Human (blind)': conf, 'P5 text-only': conf, 'P6 multimodal': conf}, same: {'Human (blind)': conf, 'P5 text-only': conf, 'P6 multimodal': conf}, videos: 2, winners: 2, never_scale_accuracy: 0});
const cls = {expected_verdict: m(), cac_outcome: m()};
setP('P6.2');
let h = panel(cls, {p5: true, p6: true});
ok(h.includes('P6.2 multimodal') && !/>P6 multimodal</.test(h) && h.includes('P5 and P6.2'), 'relabelled');
ok(pname('P6 multimodal, after rule guard') === 'P6.2 multimodal, after rule guard' && pname('P6.3 x') === 'P6.3 x', 'pname');
setP('P6');
ok(panel(cls, {p5: true, p6: true}).includes('>P6 multimodal<'), 'default label unchanged');
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_evaluation_pname_edge_cases_and_escaping(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
eval(src.slice(src.indexOf('let evalP'), src.indexOf('// A result row or column named after a prompt')) + ';globalThis.setP = (p) => { evalP = p; }; globalThis.pname = pname;');
setP('P6.2');
const cases = {'P6 multimodal': 'P6.2 multimodal', 'P6.20 x': 'P6.20 x', 'P6.2 x': 'P6.2 x', 'xP6 y': 'xP6 y', 'P6x': 'P6x', 'P6_1': 'P6_1',
               'P5 text-only': 'P5 text-only', 'AI (P6, P5)': 'AI (P6.2, P5)'};
for (const [i, o] of Object.entries(cases)) if (pname(i) !== o) { console.log('FAIL', i, '->', pname(i), 'want', o); process.exit(1); }
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_api_errors_carry_the_http_status():
    assert "err.status = r.status;" in _static("app.js")


def test_start_pipeline_confirms_before_any_call_and_dashboard_shows_the_run(tmp_path):
    js = _static("app.js")
    assert "window.confirm(text)" in js and "/api/pipeline/plan" in js and "await openSession(res.session_id" in js
    assert "<th>Prompt · model</th>" in js and "x.run.prompt_id" in js
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('function startChoice'), b = src.indexOf('async function saveLlm');
const esc = (s) => String(s ?? '');
eval(src.slice(a, b) + ';globalThis.sc = startChoice');
const ok = (x, m) => { if (!x) { console.log('FAIL', m); process.exit(1); } };
const asked = []; const yes = (t) => { asked.push(t); return true; }; const no = (t) => { asked.push(t); return false; };
ok(sc({action: 'first', message: 'M1'}, yes) === 'auto' && asked[0] === 'M1', 'first');
ok(sc({action: 'child', message: 'M2'}, yes) === 'auto', 'child confirms with auto');
ok(sc({action: 'child', message: 'M2'}, no) === null, 'cancel = nothing starts');
asked.length = 0;
ok(sc({action: 'ask', message_resume: 'R', message_child: 'C'}, no) === null && asked.join() === 'R,C', 'ask: both declined');
let n = 0; ok(sc({action: 'ask', message_resume: 'R', message_child: 'C'}, () => ++n === 2) === 'child', 'ask: second option');
ok(sc({action: 'ask', message_resume: 'R', message_child: 'C'}, () => true) === 'resume', 'ask: resume');
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_import_csvs_matches_filenames_and_infers_campaign(tmp_path):
    js = _static("app.js")
    assert "function matchSchemaFile" in js
    assert "inferredCampaign = true" in js
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('function matchSchemaFile');
const b = src.indexOf('async function importCsvs');
eval(src.slice(a, b) + ';globalThis.matchSchemaFile = matchSchemaFile');
const form = { schema: { files: { 'campaigns.csv': {}, 'creators.csv': {}, 'videos.csv': {}, 'comments.csv': {} } } };
globalThis.form = form;
const ok = (x, m) => { if (!x) { console.log('FAIL', m); process.exit(1); } };
ok(matchSchemaFile('videos.csv') === 'videos.csv', 'exact videos.csv');
ok(matchSchemaFile('Videos.CSV') === 'videos.csv', 'case insensitive');
ok(matchSchemaFile('deuna_videos.csv') === 'videos.csv', 'prefix deuna_videos.csv');
ok(matchSchemaFile('my_creators.csv') === 'creators.csv', 'prefix creators.csv');
ok(matchSchemaFile('random.txt') === null, 'null for non-csv');
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_sessions_ui_deferred_auth_loading():
    js = _static("app.js")
    # Verify renderHome guards against unauthenticated calls
    assert "if (!currentAuthToken)" in js
    assert "showLoginModal(true)" in js
    assert "Please sign in to access PartGram" in js

    # Verify initial page load does not unconditionally invoke renderHome()
    assert "routeFromHash();\nif (!state.coll && state.view !== \"prompts\") renderHome();" not in js

    # Verify 401 interceptor in api() clears auth and shows login modal
    assert "if (r.status === 401" in js
    assert "localStorage.removeItem(\"partgram_token\")" in js

    # Verify logout clears session state and memory
    assert "state.session = null" in js
    assert "state.openSessions.clear()" in js


def test_recap_ui_button_and_error_rendering():
    js = _static("app.js")
    # Verify prompt column and canGenerate logic
    assert "<th>Prompt</th>" in js
    assert "const canGenerate = c.scored >= c.videos" in js
    # Verify loading spinner and status feedback
    assert 'id="recap-spinner"' in js
    assert 'recap-loading' in js
    # Verify error alert surfacing
    assert 'error-alert' in js
    assert "Failed to generate recap for" in js





def test_sessions_clickable_while_running(uploads, monkeypatch, tmp_path):   # noqa: F811
    """BUG-001: while a job runs, every session can still be opened (the server answers 200 and names the job's
    session); the UI keeps Open enabled, tolerates a refused autosave, shows a banner and disables mutating buttons."""
    from app import jobs
    monkeypatch.setattr(jobs, "running", lambda: True)
    c = TestClient(app)
    assert c.post(f"/api/sessions/{SRC}/open").status_code == 200
    assert "session_id" in c.get("/api/pipeline/status").json()

    js = _static("app.js")
    item = js[js.index("function sessionItem(x)"):js.index("async function openSession(")]
    open_btn = re.search(r'<button[^>]*data-open-session="[^>]*>', item).group(0)
    assert "disabled" not in open_btn                                         # Open stays clickable mid-run
    assert re.search(r'data-copy-session="[^>]*state\.job\?\.running \? "disabled"', item)
    assert re.search(r'data-delete-session="[^>]*state\.job\?\.running \? "disabled"', item)
    opener = js[js.index("async function openSession("):js.index("async function renderHome(")]
    assert "flushDraft()).catch(" in opener and opener.index("flushDraft") < opener.index("/open")
    assert "state.dirty = false" in opener                                    # old draft never lands in the new session
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const body = src.slice(src.indexOf('// A job is pinned to the session'), src.indexOf('// The dataset form.'));
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const STEPS = { scoring: 'scoring…' }, chip = (v) => `[${v}]`, dur = (s) => `${s}s`;
const state = { session: { id: 'B' } };
let banner = null;
const main = { firstChild: null, prepend(el) { this.firstChild = el; banner = el; } };
const document = { createElement: () => ({ remove() { banner = null; main.firstChild = null; } }) };
const $ = (sel) => (sel === '#job-banner' ? banner : null);
eval(body + ';Object.assign(globalThis, {videoStatus, jobLine, updateJobBanner, jobElsewhere})');
const ok = (x, m) => { if (!x) { console.log('FAIL', m); process.exit(1); } };
state.sessionNames.A = 'Nike <Q4>';
const job = { running: true, session_id: 'A', done: 1, total: 3, started_at: new Date().toISOString(),
              videos: { v1: { state: 'scoring' } } };
ok(jobElsewhere(job), 'job in A is elsewhere when B is open');
ok(videoStatus({ video_id: 'v1', scored: false, has_clip: true }, job) === 'clip in dataset, not scored', 'no bleed of A states into B');
ok(jobLine(job) === '', 'no job line for another session');
updateJobBanner(job);
ok(banner && banner.innerHTML.includes('Pipeline running in <b>Nike &lt;Q4&gt;</b>') && banner.innerHTML.includes('1 / 3'), 'banner names the running session');
state.session = { id: 'A' };
ok(!jobElsewhere(job) && videoStatus({ video_id: 'v1' }, job).includes('scoring'), 'running session shows per-video state');
ok(jobLine(job).startsWith('Running: 1 / 3'), 'running session shows live done/total');
updateJobBanner(job);
ok(banner.innerHTML.includes('this session: 1 / 3'), 'banner shows progress in the running session');
updateJobBanner({ ...job, running: false });
ok(banner === null, 'banner removed when the job ends');
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_brand_run_section_minimal(tmp_path):
    # FEAT-006: a brand sees a read-only model + prompt badge and Run Pipeline; no provider/prompt/re-run inputs.
    js = _static("app.js")
    setup = js[js.index("async function renderSetup"):js.index("// Brand run section")]
    assert 'state.promptList?.active || "P6"' not in js                         # no hardcoded prompt fallback
    assert 'Active (${esc(state.effective?.effective_prompt_id' in setup        # admins see the real effective id
    assert 'api("/api/prompts/effective")' in setup and 'api("/api/llm/status")' in setup
    assert 'currentUser?.role !== "admin" ? brandRunSection(' in setup
    assert 'if (currentUser?.role === "admin") renderLlmPicker()' in setup     # no /api/llm call for brands
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const body = src.slice(src.indexOf('const EXEC_MODE'), src.indexOf('// ------------------------------------------------------------------ which LLM runs the pipeline'));
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const jobLine = (j) => (j.running ? 'running' : '');
eval(body + ';globalThis.f = brandRunSection');
const ok = (x, m) => { if (!x) { console.log('FAIL', m); process.exit(1); } };
let h = f({running: false}, {provider: 'anthropic', model: 'claude-opus-5-5', execution_mode: 'cloud_api'},
          {effective_prompt_id: 'P6.4', source: 'production', production_prompt_id: 'P6.4'});
ok(h.includes('Model: <b>claude-opus-5-5</b> · Cloud API · Prompt: <b>P6.4</b>'), 'badge: ' + h);
ok(/id="start"\s*>Run Pipeline</.test(h), 'run button enabled');
for (const bad of ['llm-picker', 'llm-provider', 'llm-which', 'llm-model', 'run-prompt', 'id="force"', 'base_url', '<select', '<input', 'P6"'])
  ok(!h.includes(bad), 'no ' + bad);
h = f({running: true}, {model: 'qwen', execution_mode: 'local_machine'}, {effective_prompt_id: 'P6'});
ok(h.includes('Local machine') && /id="start"\s*disabled/.test(h), 'local + disabled while running');
h = f({running: false}, null, null);
ok(h.includes('Model: <b>not available</b> · not available · Prompt: <b>not available</b>') && !/undefined|null/.test(h), 'blank is not available');
h = f({running: false}, {model: '<img src=x onerror=1>', execution_mode: 'cloud_api'}, {effective_prompt_id: '<script>'});
ok(!/<img|<script/.test(h), 'escaped');
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_admin_sessions_owner_column_and_activity_drawer(uploads, tmp_path):    # noqa: F811
    """FEAT-014: the admin Sessions list shows each session's owner and filters by user; the Users view has a per-user
    Activity drawer fed by the admin activity routes. Missing values render 'not available', text is escaped."""
    import json as _json
    js = _static("app.js")
    assert 'id="owner-filter"' in js and "filterByOwner(" in js and "owner: ${esc(ownerLabel(x.owner_id))}" in js
    assert "/api/admin/users/activity" in js and "/api/admin/users/${encodeURIComponent(userId)}/activity" in js
    assert 'id="activity-drawer"' in js and "data-activity-user" in js
    users = js[js.index("async function renderUsers"):js.index("function openUserModal")]
    assert "activitySummary(acts.get(u.id))" in users and "openActivityDrawer" in users
    # The session list data carries owner_id, which the Owner column is built from.
    sp = uploads / SRC / "session.json"
    sp.write_text(_json.dumps(_json.loads(sp.read_text()) | {"owner_id": "user_nike"}))
    assert {s["id"]: s["owner_id"] for s in TestClient(app).get("/api/sessions").json()}[SRC] == "user_nike"
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const label = (v) => (v ? v.replaceAll('_', ' ') : '—');
const chip = (v) => `<span class="chip ${v ? esc(v) : 'muted'}">${esc(v ? label(v) : 'not scored')}</span>`;
const localTime = (iso) => (iso ? 'T' : '');
let currentUser = {role: 'admin'};
const state = {userNames: {user_nike: 'Nike <b>'}, ownerFilter: ''};
const a = src.indexOf('const isAdminUser'), b = src.indexOf('async function loadUserNames');
const c = src.indexOf('const NA_TXT'), d = src.indexOf('async function openActivityDrawer');
eval(src.slice(a, b) + src.slice(c, d) + ';globalThis.F = {ownerLabel, filterByOwner, ownerFilterControl, activitySummary, activitySession, activityRunRows}');
const ok = (x, m) => { if (!x) { console.log('FAIL ' + m); process.exit(1); } };
const list = [{id: 's1', owner_id: 'user_nike'}, {id: 's2', owner_id: null}, {id: 's3', owner_id: 'user_gone'}];
ok(F.ownerLabel(null) === 'unowned' && F.ownerLabel('user_gone') === 'user_gone (deleted user)', 'labels');
state.ownerFilter = 'user_nike'; ok(F.filterByOwner(list).map((x) => x.id).join() === 's1', 'filter user');
state.ownerFilter = '__unowned'; ok(F.filterByOwner(list).map((x) => x.id).join() === 's2', 'filter unowned');
const ctl = F.ownerFilterControl(list);
ok(ctl.includes('Nike &lt;b&gt;') && ctl.includes('user_gone (deleted user)') && !ctl.includes('<b>'), 'control escaped');
currentUser = {role: 'brand'}; ok(F.ownerFilterControl(list) === '' && F.filterByOwner(list).length === 3, 'brand: no filter');
ok(F.activitySummary(undefined).includes('not available'), 'summary blank');
const sum = F.activitySummary({sessions_owned: 1, decisions: {total: 2, inferred: 1, agreement: {rate: null, compared: 0}}});
ok(sum.includes('not available') && !/NaN|undefined|null/.test(sum), 'summary no rate');
const h = F.activitySession({id: 's1', name: '<x>', owned: true, scored: null, videos: 3, run_status: null, updated_at: null,
  decisions: [{video_id: 'v1', human_verdict: 'SCALE', ai_verdict: null, agrees_with_ai: null, note: '<i>n</i>', ts: null,
               elapsed_ms: null, inferred: true}], sheets: []});
ok(!/NaN|undefined|null/.test(h) && h.includes('not available') && h.includes('inferred') && !h.includes('<i>n</i>') && !h.includes('<x>'), 'session');
const r = F.activityRunRows([{session_id: 's1', n: 2, prompt_id: 'P6.2', provider: 'anthropic', model: 'm', started_at: null, status: 'done'}]);
ok(r.includes('002') && r.includes('P6.2') && r.includes('not available'), 'runs');
""")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_tester_assignment_ui_and_blind_landing(uploads, tmp_path, monkeypatch):    # noqa: F811
    """FEAT-012: the admin's session item has an assign / unassign control offering only tester accounts and a 'Tester
    inputs' panel; a tester lands on the sessions assigned to them and opens the blind manual review only, through the
    session-scoped tester routes (no AI, pipeline, prompt or evaluation calls). Blanks render 'not available'."""
    import json as _json
    js = _static("app.js")
    assert "/api/sessions/${encodeURIComponent(sid)}/assignees" in js and "data-assign-session" in js and "data-unassign" in js
    assert "/api/sessions/${encodeURIComponent(sid)}/tester-inputs" in js and "data-tester-inputs-panel" in js
    assert 'state.testerUsers = users.filter((u) => u.role === "tester")' in js
    assert "${assigneeControl(x)}" in js[js.index("function sessionItem"):js.index("async function openSession")]
    home = js[js.index("async function renderHome"):js.index("const COLL_TABS")]
    assert "if (isTesterUser()) return renderTesterHome();" in home
    assert "if (isTesterUser()) return;" in js[js.index("function routeFromHash"):js.index("function refIds")]
    tester = js[js.index("async function renderTesterHome"):js.index("// --- Interactive Authentication Gateway")]
    assert "/api/tester/sessions/" in tester and "renderManual()" in tester
    for ai_route in ("/api/videos", "/api/evaluate", "/api/prompts", "/api/pipeline", "/api/ground-truth", ".score", ".verdict", "ai_verdict", ".explanation"):
        assert ai_route not in tester, ai_route
    assert "/api/tester/sessions/${encodeURIComponent(state.testerSid)}/manual-review" in js     # mrUrl for testers

    # The tester's session list comes from GET /api/sessions: assigned sessions only, no AI counts.
    tess = auth.User(id="user_tester", email="t@x", name="Tess", role=auth.Role.TESTER)
    monkeypatch.setattr(auth, "load_users", lambda: [auth.UserInDB(**tess.model_dump(), password_hash="x:y")])
    c = TestClient(app)
    assert c.post(f"/api/sessions/{SRC}/assignees", json={"user_id": tess.id}).status_code == 200   # as admin (conftest)
    admin_get, admin_opt = app.dependency_overrides[auth.get_current_user], app.dependency_overrides[auth.get_current_user_optional]
    app.dependency_overrides[auth.get_current_user] = app.dependency_overrides[auth.get_current_user_optional] = lambda: tess
    try:
        listed = c.get("/api/sessions").json()
    finally:
        app.dependency_overrides[auth.get_current_user], app.dependency_overrides[auth.get_current_user_optional] = admin_get, admin_opt
    assert [x["id"] for x in listed] == [SRC] and "scored" not in listed[0] and listed[0]["my_review"] is None
    assert _json.loads((uploads / SRC / "session.json").read_text())["assignees"][0]["user_id"] == tess.id

    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const label = (v) => (v ? v.replaceAll('_', ' ') : '—');
const chip = (v) => `<span class="chip ${v ? esc(v) : 'muted'}">${esc(v ? label(v) : 'not scored')}</span>`;
const localTime = (iso) => (iso ? 'T' : '');
let currentUser = {role: 'admin'};
const state = {userNames: {t1: 'Tess <i>', b1: 'Brand'}, testerUsers: [{id: 't1', name: 'Tess <i>', role: 'tester'}, {id: 't2', name: 'Theo', role: 'tester'}]};
const cut = (a, b) => src.slice(src.indexOf(a), src.indexOf(b));
eval(cut('const isAdminUser', 'async function loadUserNames') + cut('function assigneeControl', 'async function assignTester')
  + cut('function testerInputsTable', 'async function toggleTesterInputs') + cut('function testerSessionRow', 'async function renderTesterHome')
  + ';globalThis.F = {assigneeControl, testerInputsTable, testerInputsPanel, testerSessionRow, isTesterUser}');
const ok = (x, m) => { if (!x) { console.log('FAIL ' + m); process.exit(1); } };
const h = F.assigneeControl({id: 's1', assignees: [{user_id: 't1'}]});
ok(h.includes('data-unassign="t1"') && h.includes('Tess &lt;i&gt;') && !h.includes('<i>'), 'assigned chip escaped');
ok(h.includes('<option value="t2">Theo</option>') && !h.includes('<option value="t1">') && !h.includes('b1'), 'only unassigned testers offered');
ok(h.includes('data-tester-inputs="s1"'), 'inputs button');
currentUser = {role: 'brand'}; ok(F.assigneeControl({id: 's1', assignees: []}) === '', 'brand: no control');
currentUser = {role: 'tester'}; ok(F.isTesterUser() && F.assigneeControl({id: 's1'}) === '', 'tester: no control');
const row = F.testerInputsTable({assigned: false, user: {user_id: 'gone', name: null},
  videos: [{video_id: 'v1', ai_verdict: 'SCALE', sheet: {decision: 'DO_NOT_SCALE', reason: '<b>x</b>', minutes_spent: null, submitted: true},
            decisions: [{human_verdict: 'DO_NOT_SCALE', note: ''}], elapsed_ms: null},
           {video_id: 'v2', ai_verdict: null, sheet: null, decisions: [], elapsed_ms: 1500}]});
ok(row.includes('gone (deleted user)') && row.includes('unassigned') && row.includes('&lt;b&gt;x&lt;/b&gt;'), 'inputs row');
ok(row.includes('not available') && !/NaN|undefined|null/.test(row) && row.includes('1.5 s') && row.includes('submitted'), 'blanks');
ok(F.testerInputsPanel({testers: []}).includes('not available') && F.testerInputsPanel(undefined).includes('not available'), 'empty panel');
const s = F.testerSessionRow({id: 's1', name: '<s>', campaign: null, videos_in_form: null, my_review: null});
ok(s.includes('&lt;s&gt;') && s.includes('not available') && s.includes('Start blind review') && s.includes('not started'), 'session row');
ok(F.testerSessionRow({id: 's1', name: 'x', my_review: {submitted_at: '2026', rows: 2}, videos_in_form: 2}).includes('View my review'), 'submitted row');
console.log('OK');
""")
    out = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert out.stdout.strip().endswith("OK"), out.stdout + out.stderr



def test_collection_delete_and_bulk_run_delete_ui(tmp_path):
    """FEAT-015/016: an admin gets 'Delete collection' (preview, typed name) and per-run checkboxes with a sticky bulk
    bar (preview incl. refused ids, typed 'delete N runs', required reason); run 001 of an auto-created parent has no
    checkbox; brands and testers see none of it. Removed runs show with their reasons; text is escaped."""
    js = _static("app.js")
    assert "/api/collections/${encodeURIComponent(cid)}/delete-preview" in js
    assert "/api/collections/${encodeURIComponent(cid)}/runs/delete-preview" in js
    assert "/api/collections/${encodeURIComponent(cid)}/runs/delete`" in js and "confirm_name" in js
    group = js[js.index("function collectionGroup"):js.index("function sessionItem")]
    assert "data-delete-collection" in group and "isAdminUser()" in group and "bulkBar(cid)" in group
    assert "An admin can recover it from the trash." in js                       # brand single-delete text
    assert "This cannot be undone" not in js[js.index("async function askDeleteSession"):js.index("// --- Collection delete")]
    oc = js[js.index("async function openCollection"):js.index("function collectionMenu")]
    assert "collectionDashboard(r, opts)" in oc and "admin ? api(base)" in oc
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const label = (v) => (v ? v.replaceAll('_', ' ') : '—');
const chip = (v) => `<span class="chip ${v ? esc(v) : 'muted'}">${esc(v ? label(v) : 'not scored')}</span>`;
const localTime = (iso) => (iso ? 'T' : '');
const assigneeControl = () => '';
const CSS = { escape: (s) => s };
let currentUser = {role: 'admin'};
const state = {userNames: {u1: 'Ann <b>'}, openSessions: new Set(), openCollections: new Set(), sessionNames: {}, session: {id: 'r2'}, view: 'home'};
let calls = [], homes = 0, refreshed = 0;
const renderHome = async () => { homes++; }; const refreshSessionList = async () => { refreshed++; };
const loadForm = async () => {}; const clearForm = () => {}; const openCollection = async () => {};
const main = { querySelectorAll: () => [], querySelector: () => null };
const $ = () => null;
const cut = (a, b) => src.slice(src.indexOf(a), src.indexOf(b));
eval(cut('function delDialog', '// Admin only: who owns') + cut('const isAdminUser', 'async function loadUserNames')
  + cut('function collectionGroup', '// Open a session and land') + cut('function collectionDashboard', '// Every run')
  + ';globalThis.F = {collectionGroup, collectionDashboard, collDeleteBody, runsDeleteBody, removedRunsBlock, bulkBar, askDeleteRuns, askDeleteCollection}');
const ok = (x, m) => { if (!x) { console.log('FAIL ' + m); process.exit(1); } };
const kid = (id, i) => ({id, name: 'run ' + i, collection: {id: 'c1', index: i, name: 'C'}, rows: {}, videos_in_form: 1, scored: 0, decisions: 0, recaps: 0});
const kids = () => [kid('src', 1), kid('r2', 2), kid('r3', 3)];
const meta = {id: 'c1', name: 'C', source: 'src', source_is_run: true, removed_count: 1,
  removed_runs: [{session_id: 'r4', name: 'run 4', index: 4, by: {user_id: 'u1', role: 'admin'}, at: '2026', reason: '<img src=x>'}]};
// admin: delete button, checkboxes except run 001, select all, bar hidden while nothing is selected
let h = F.collectionGroup('c1', kids(), meta);
ok(h.includes('data-delete-collection="c1"'), 'delete collection button');
ok(h.includes('data-run-sel="r2"') && h.includes('data-run-sel="r3"') && !h.includes('data-run-sel="src"'), 'no checkbox on run 001');
ok(h.includes('data-run-selall="c1"') && /data-bulk-bar="c1"\s+hidden/.test(h), 'select all + hidden bar');
ok(h.includes('1 run removed') && h.includes('&lt;img src=x&gt;') && !h.includes('<img') && h.includes('Ann &lt;b&gt; (admin)'), 'removed runs escaped');
// explicit parent: source is not a run, every child selectable
ok(F.collectionGroup('c1', [kid('r2', 2)], {...meta, source_is_run: false, source: 'other'}).includes('data-run-sel="r2"'), 'explicit parent');
ok(!/data-run-sel=|data-delete-collection/.test(F.collectionGroup('c1', kids(), undefined)), 'no record: no boxes');
state.runSel.c1 = new Set(['r2', 'r3']);
ok(/2 selected<\/span> ·/.test(F.bulkBar('c1')) && F.bulkBar('c1').includes('data-delete-runs="c1"') && !/hidden/.test(F.bulkBar('c1')), 'bar shows N selected');
ok(F.collectionGroup('c1', kids(), meta).includes('data-run-selall="c1" checked'), 'select all checked');
// dashboard
const r = {name: 'C', evaluated: 2, failed: 0, aggregate: {}, removed_count: 1, removed_runs: meta.removed_runs,
  runs: [{id: 'src', name: 'a', llm: {}, scored: 0, videos: 1, error: null, verdict_accuracy: {}},
         {id: 'r2', name: 'b', llm: {}, scored: 0, videos: 1, error: null, verdict_accuracy: {}}]};
h = F.collectionDashboard(r, {admin: true, cid: 'c1', source: 'src', source_is_run: true});
ok(h.includes('data-run-sel="r2"') && !h.includes('data-run-sel="src"') && h.includes('data-bulk-bar="c1"') && h.includes('1 run removed'), 'dashboard admin');
h = F.collectionDashboard(r);
ok(!h.includes('data-run-sel') && !h.includes('data-bulk-bar') && h.includes('1 run removed'), 'dashboard non-admin');
// brands and testers: nothing
for (const role of ['brand', 'tester']) {
  currentUser = {role};
  h = F.collectionGroup('c1', kids(), meta);
  ok(!/data-run-sel|data-delete-collection|data-bulk-bar|data-run-selall/.test(h), role + ' sees no controls');
  ok(F.bulkBar('c1') === '', role + ' no bar');
}
currentUser = {role: 'admin'};
// previews
const cp = {id: 'c1', name: 'C <x>', source: 'src', source_action: 'deleted', open_now: true, running: false,
  members: [{id: 'src', index: 1, name: 'n', owner_id: null, ground_truth_locked: true, decisions: null, iterations: 2, open_now: true, assignees: []}]};
h = F.collDeleteBody(cp);
ok(h.includes('it is deleted too') && h.includes('open campaign') && h.includes('C &lt;x&gt;') && h.includes('decisions: not available') && h.includes('run 001'), 'collection preview');
ok(F.collDeleteBody({...cp, source_action: 'kept', open_now: false}).includes('it is kept'), 'source kept');
const rp = {id: 'c1', name: 'C', confirm: 'delete 2 runs', open_now: true, running: false, stale_report: true, removed_count: 0,
  runs: [{id: 'r2', index: 2, name: 'b', decisions: 0, iterations: 0}, {id: 'r3', index: 3, name: 'c', decisions: 1, iterations: 0}],
  refused: [{id: 'src', reason: 'run 001 is the source <b>'}]};
h = F.runsDeleteBody(rp);
ok(h.includes('delete 2 runs') && h.includes('id="del-reason"') && h.includes('run 001 is the source &lt;b&gt;') && h.includes('snapshot'), 'runs preview');
// bulk delete flow: only previewed runs are sent, typed confirm and reason are required, open session reset
const els = {};
const mk = (id) => (els[id] ||= {id, value: '', disabled: false, textContent: '', h: {}, addEventListener(tp, f) { this.h[tp] = f; }, focus() {}});
const dlg = {innerHTML: '', closed: false, querySelector: (s) => mk(s), showModal() {}, close() { this.closed = true; }};
delDialog = () => dlg;
api = async (path, opts = {}) => { calls.push([path, opts]);
  if (path.endsWith('/runs/delete-preview')) return rp;
  if (path.endsWith('/runs/delete')) return {trash_eid: 'e1', moved: ['r2', 'r3'], failed: [], closed_open_session: true};
  throw new Error('unexpected ' + path); };
state.runSel.c1 = new Set(['r2', 'r3', 'src']);
(async () => {
  await F.askDeleteRuns('c1');
  ok(JSON.parse(calls[0][1].body).ids.length === 3, 'preview gets the selection');
  const go = els['#del-go'], name = els['#del-name'], reason = els['#del-reason'];
  name.value = 'delete 2 runs'; name.h.input();
  ok(go.disabled, 'reason required');
  reason.value = 'bad clips'; reason.h.input();
  ok(!go.disabled, 'enabled with confirm + reason');
  name.value = 'delete 3 runs'; name.h.input(); ok(go.disabled, 'wrong confirm');
  name.value = 'delete 2 runs'; name.h.input();
  await els['#delform'].h.submit({preventDefault() {}});
  const body = JSON.parse(calls[1][1].body);
  ok(calls[1][0] === '/api/collections/c1/runs/delete' && body.ids.join() === 'r2,r3' && body.confirm === 'delete 2 runs' && body.reason === 'bad clips', 'delete body');
  ok(dlg.closed && state.session === null && homes === 1 && !state.runSel.c1.has('r2'), 'open session reset and selection pruned');
  console.log('OK');
})().catch((e) => { console.log('FAIL ' + e.stack); process.exit(1); });
""")
    out = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert out.stdout.strip().endswith("OK"), out.stdout + out.stderr


def test_trash_screen_admin_only_and_actions(tmp_path):
    """FEAT-017: a top-level Trash tab (#/trash) hidden for non-admins like Prompts; renderTrash lists entries with kind,
    names, who, when, reason, size and total disk usage; an entry shows conflicts, parent status, held_by, warnings and
    other_trash; Restore sends the ticked ids (standalone when the parent is missing) and shows the 409 message; Purge
    needs the typed entry id. Blanks render 'not available'; all text is escaped."""
    html, js = _static("index.html"), _static("app.js")
    top = html.split('id="session-tabs"', 1)[0]
    assert re.search(r'id="tab-trash"[^>]*\bhidden\b', top)
    assert 'if (location.hash === "#/trash") { if (state.view !== "trash") openTrash(); return; }' in js
    assert "if (tabTrash) tabTrash.hidden = !isAdmin;" in js and "if (tabTrash) tabTrash.hidden = true;" in js
    assert '$("#tab-trash")?.addEventListener("click", () => openTrash());' in js
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
const localTime = (iso) => (iso ? 'T' : '');
let currentUser = {role: 'admin'};
const state = {userNames: {u1: 'Ann'}, sessionNames: {}, view: 'trash'};
let homes = 0, calls = [];
const renderHome = async () => { homes++; }; const setView = (v) => { state.view = v; }; const loadUserNames = async () => {};
const els = {};
const mk = (id) => (els[id] ||= {id, value: '', disabled: false, textContent: '', h: {}, dataset: {}, addEventListener(tp, f) { this.h[tp] = f; }});
let boxes = [];
const main = { innerHTML: '', querySelector: (s) => (s === '[data-trash-purge]' ? mk(s) : null), querySelectorAll: (s) => (s === '[data-trash-item]' ? boxes : []) };
const $ = (s) => (s === '#session-list' ? null : mk(s));
let api;
const cut = (a, b) => src.slice(src.indexOf(a), src.indexOf(b));
eval(cut('const NA = ', 'function runCheckbox') + cut('const isAdminUser', 'async function loadUserNames')
  + cut('// --- Admin Trash (FEAT-017)', '// --- end Admin Trash')
  + ';globalThis.F = {trashList, trashDetail, renderTrash, restoreTrash, purgeTrash, openTrash, fmtBytes}');
const ok = (x, m) => { if (!x) { console.log('FAIL ' + m); process.exit(1); } };
const list = {count: 2, total_bytes: 3 * 1048576, entries: [
  {eid: 'E1-c1', kind: 'runs', deleted_by: {user_id: 'u1', role: 'admin'}, deleted_at: '2026', reason: '<script>x</script>', cid: 'c1',
   collection_snapshot: {name: 'Coll <i>'}, items: [{id: 's1', name: 'Run <b>'}], pending: 1, bytes: 2048},
  {eid: 'E2-s2', kind: 'session', deleted_by: null, deleted_at: null, reason: null, items: [{id: 's2', name: null}], pending: null, bytes: null}]};
const detail = {entry: {eid: 'E1-c1', kind: 'runs', cid: 'c1', deleted_by: null, reason: null, collection_snapshot: {name: 'Coll'},
    items: [{id: 's1', name: 'Run <b>', restored_at: null}, {id: 's0', name: 'old', restored_at: '2026'}]}, bytes: 2048,
  preview: {eid: 'E1-c1', kind: 'runs', collection: {id: null, action: null, conflict: false},
    items: [{id: 's1', name: 'Run <b>', index: 2, action: 'restore', conflict: true, parent: {id: 'c1', status: 'missing', held_by: 'E0-c1', full: false}}],
    other_trash: [{id: 's9', eid: 'E9-c1'}], blocked: ['the parent collection c1 of s1 is missing; trash entry E0-c1 holds it'],
    warnings: [{id: 's1', code: 'owner_missing', message: 'owner u9 no longer exists <x>'}]}};
api = async (path, opts = {}) => { calls.push([path, opts]);
  if (path === '/api/admin/trash') return list;
  if (path === '/api/admin/trash/E1-c1') return detail;
  if (path.endsWith('/restore')) { const e = new Error('the parent collection c1 of s1 is missing; trash entry E0-c1 holds it: restore that entry first'); e.status = 409; throw e; }
  if (opts.method === 'DELETE') return {eid: 'E1-c1', bytes: 2048, ids: ['s1']};
  return []; };
(async () => {
  // list
  let h = F.trashList(list);
  ok(h.includes('<b>3.0 MB</b>') && h.includes('2 entries') && h.includes('2.0 KB'), 'usage');
  ok(h.includes('Runs of a collection') && h.includes('collection Coll &lt;i&gt;, Run &lt;b&gt;') && h.includes('Ann (admin)'), 'list row');
  ok(h.includes('&lt;script&gt;') && !/<script|Run <b>|Coll <i>/.test(h), 'escaped');
  ok(h.includes('data-trash-open="E2-s2"') && (h.match(/not available/g) || []).length >= 4 && !/undefined|null|NaN/.test(h), 'blanks');
  ok(F.trashList({entries: [], count: 0, total_bytes: 0}).includes('The trash is empty'), 'empty');
  // detail
  h = F.trashDetail(detail);
  ok(h.includes('data-trash-item="s1"') && h.includes('id already in use') && h.includes('missing') && h.includes('held by trash entry <code>E0-c1</code>'), 'parent status + conflict');
  ok(h.includes('Restore as standalone') && h.includes('data-standalone="1"') && h.includes('owner_missing') && h.includes('&lt;x&gt;'), 'standalone + warnings');
  ok(h.includes('<code>s9</code> in <code>E9-c1</code>') && h.includes('Already restored: old') && h.includes('run 002'), 'other trash + restored');
  ok(!/Run <b>|undefined|null|NaN/.test(h) && h.includes('Run &lt;b&gt;') && h.includes('not available'), 'detail clean');
  ok(!F.trashDetail({...detail, preview: {...detail.preview, items: [{...detail.preview.items[0], parent: {id: 'c1', status: 'live'}}]}}).includes('Restore as standalone'), 'no standalone when parent live');
  // render as admin, with the entry open
  state.trashEid = 'E1-c1';
  await F.renderTrash();
  ok(main.innerHTML.includes('id="trash-detail"') && calls.some(([p]) => p === '/api/admin/trash/E1-c1'), 'renders entry');
  // restore: ticked ids, standalone flag, 409 message shown
  boxes = [{checked: true, dataset: {trashItem: 's1'}}, {checked: false, dataset: {trashItem: 's3'}}];
  await F.restoreTrash('E1-c1', true, {disabled: false});
  const rb = JSON.parse(calls.find(([p]) => p.endsWith('/restore'))[1].body);
  ok(rb.ids.join() === 's1' && rb.standalone === true, 'restore body');
  ok(els['#trash-detail-msg'].textContent.includes('Not restored') && els['#trash-detail-msg'].textContent.includes('E0-c1'), '409 message');
  // a successful restore refreshes the session/collection lists and closes an emptied entry
  const api409 = api;
  api = async (path, opts = {}) => (path.endsWith('/restore')
    ? (calls.push([path, opts]), {restored: ['s1'], collection_restored: false, results: [{id: 's1', ok: true}],
       ground_truth: {s1: {match: true}}, warnings: [], entry_removed: true})
    : path === '/api/collections' ? (calls.push([path]), [{id: 'c1'}]) : api409(path, opts));
  calls = [];
  await F.restoreTrash('E1-c1', false, {});
  ok(state.trashEid === null && calls.some(([p]) => p === '/api/collections') && state.collections?.[0]?.id === 'c1', 'lists refreshed');
  ok(els['#trash-msg'].textContent.includes('Restored 1 session') && els['#trash-msg'].textContent.includes('s1 unchanged'), 'restore message');
  api = api409; state.trashEid = 'E1-c1';
  // purge needs the typed id
  calls = [];
  els['#trash-purge-name'].value = 'nope';
  await F.purgeTrash('E1-c1', {});
  ok(!calls.length, 'no purge without typed id');
  els['#trash-purge-name'].value = 'E1-c1';
  await F.purgeTrash('E1-c1', {});
  const pc = calls.find(([, o]) => o.method === 'DELETE');
  ok(pc && pc[0] === '/api/admin/trash/E1-c1' && JSON.parse(pc[1].body).confirm === 'E1-c1' && state.trashEid === null, 'purge');
  // brands and testers never reach the trash: home, no API call
  for (const role of ['brand', 'tester']) {
    currentUser = {role}; calls = []; const before = homes;
    await F.renderTrash(); await F.openTrash();
    ok(homes === before + 2 && !calls.length, role + ' bounced home');
  }
  console.log('OK');
})().catch((e) => { console.log('FAIL ' + e.stack); process.exit(1); });
""")
    out = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert out.stdout.strip().endswith("OK"), out.stdout + out.stderr


def test_recap_language_selector_spanish_default_english_option(tmp_path):
    """The Recap tab has a Spanish / English selector (Spanish selected by default); Generate sends ?language= and
    each language's recap shows on its own; text is escaped."""
    js = _static("app.js")
    mk = js[js.index("async function makeRecap"):js.index("// ------------------------------------------------------------------ events")]
    assert "&language=${lang}" in mk
    assert 'if (ev.target.id === "recap-lang") { state.recapLang = ev.target.value; renderRecap(); }' in js
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const fmtTs = (x) => String(x);
const state = {view: 'recap'};
const main = {innerHTML: ''};
const els = {}; const $ = (s) => (els[s] ||= {hidden: true, textContent: '', className: ''});
let calls = [];
const rec = (lang) => ({language: lang, duration_s: 40, generated_at: 'T', video_url: '/v_' + lang, captions_url: '/c', chart_url: '/p',
  top_video: 'v1', do_not_scale_video: null, cuts: {top: []}, voice: 'say', tempo: 1, script: {intro: '<b>hola</b>'}});
let cs = [{campaign_id: 'c<1>', brand: 'B', brand_category: 'x', videos: 2, scored: 2, prompt_id: 'P6', recap: rec('es'), recaps: {es: rec('es'), en: null}}];
let api = async (p, o) => { calls.push([p, o]); return p === '/api/campaigns' ? cs : {}; };
const a = src.indexOf('// Recaps are made in one language'), b = src.indexOf('// ------------------------------------------------------------------ events');
eval(src.slice(a, b) + ';globalThis.F = {renderRecap, makeRecap}');
const ok = (x, m) => { if (!x) { console.log('FAIL ' + m); process.exit(1); } };
(async () => {
  await F.renderRecap();
  let h = main.innerHTML;
  ok(/<option value="es" selected>Spanish<\/option>/.test(h) && h.includes('<option value="en" >English</option>'), 'spanish default: ' + h.slice(0, 400));
  ok(h.includes('data-lang="es"') && h.includes('Regenerate in Spanish') && h.includes('· Spanish ·'), 'spanish row + panel');
  ok(!h.includes('<b>hola</b>') && h.includes('c&lt;1&gt;'), 'escaped');
  state.recapLang = 'en';
  await F.renderRecap();
  h = main.innerHTML;
  ok(/<option value="en" selected>English/.test(h) && h.includes('Generate in English') && h.includes('data-lang="en"') && h.includes('data-force="false"'), 'english option');
  ok(h.includes('/v_es'), 'the spanish recap stays listed');
  calls = [];
  await F.makeRecap({disabled: false, dataset: {recap: 'c1', force: 'false', lang: 'en'}});
  ok(calls[0][0] === '/api/campaigns/c1/recap?force=false&language=en' && calls[0][1].method === 'POST', 'post english: ' + calls[0][0]);
  calls = [];
  await F.makeRecap({disabled: false, dataset: {recap: 'c1', force: 'true', lang: 'xx'}});
  ok(calls[0][0].endsWith('&language=es'), 'unknown language falls back to spanish');
  console.log('OK');
})().catch((e) => { console.log('FAIL ' + e.stack); process.exit(1); });
""")
    out = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert out.stdout.strip().endswith("OK"), out.stdout + out.stderr


def test_reports_nav_admin_only_and_routing(tmp_path):
    """FEAT-013/021/022: top-level Reports tab (#/reports) is adminOnly and hidden for brand/tester roles;
    bare #/reports opens on 'eval' sub-tab, deep links open 'gen' with prefilled pickers without mutating active session,
    and styles live cleanly in style.css with zero inline <style> tags in index.html."""
    html, js, css = _static("index.html"), _static("app.js"), _static("style.css")
    assert "<style" not in html.lower(), "index.html must have zero inline <style> tags"
    assert "style.css?v=30" in html and "app.js?v=49" in html
    for cls in (".rep-subtabs", ".rep-kpis", ".rep-meter", ".rep-active-chips", ".rep-sort", ".rep-camp-row", ".rep-run-row"):
        assert cls in css, f"style.css missing {cls}"

    top = html.split('id="session-tabs"', 1)[0]
    assert 'id="tab-reports" class="tab adminOnly" role="tab" hidden>Reports</button>' in top
    assert top.index('id="tab-prompts"') < top.index('id="tab-reports"')
    assert 'if (tabReports) tabReports.hidden = !isAdmin;' in js
    assert 'if (tabReports) tabReports.hidden = true;' in js
    assert 'querySelectorAll(".adminOnly")' in js
    assert '$("#tab-reports")?.addEventListener("click", () => openReports());' in js
    assert "parseReportsRoute(location.hash)" in js

    rep_sec = js[js.index("// --- Admin Reports & All-Runs Evaluation Dashboard"):]
    assert 'method: "PUT"' not in rep_sec and "openSession(" not in rep_sec and "/api/session/" not in rep_sec

    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const dur = (s) => (s == null ? '—' : `${s}s`);
const parseDelimited = (t) => t.split('\n').map((l) => l.split(','));
let currentUser = { role: 'admin' };
const isAdminUser = () => currentUser?.role === 'admin';
const state = { view: 'home', timerId: null };
let homes = 0, calls = [];
const renderHome = () => { homes++; state.view = 'home'; };
const setView = (v) => { state.view = v; };
const main = { innerHTML: '', addEventListener() {} };
const location = { hash: '' };
const tabReportsEl = { hidden: true };
const adminOnlyEls = [tabReportsEl];
const document = { querySelectorAll: (s) => (s === '.adminOnly' ? adminOnlyEls : []) };
const $ = (s) => (s === '#tab-reports' ? tabReportsEl : null);
const api = async (p) => { calls.push(p); return p.startsWith('/api/admin/evaluations') ? { campaigns: [], summary: {}, by_llm: {}, mixed_runs: [], available_filters: {}, pagination: { page: 1, total_pages: 0, total_campaigns: 0, total_runs: 0 } } : p === '/api/prompts' ? { baseline: 'P5', versions: [] } : []; };
const repSec = src.slice(src.indexOf('// --- Admin Reports & All-Runs Evaluation Dashboard'));
const updateRoleSrc = src.slice(src.indexOf('function updateRoleUI()'), src.indexOf('async function handleLogin('));
eval(repSec + '\n' + updateRoleSrc + `;
  globalThis.F = { parseReportsRoute, reportsRoute, openReports, renderReports, repDefaultState, repHandleClick, updateRoleUI };`);
const ok = (x, m) => { if (!x) { console.log('FAIL ' + m); process.exit(1); } };
(async () => {
  ok(F.parseReportsRoute('#/other') === null, 'non-reports null');
  const bare = F.parseReportsRoute('#/reports');
  ok(bare.scope === '' && bare.tab === 'eval', 'bare reports defaults to eval');
  const rs = F.parseReportsRoute('#/reports?session=s_1&type=classification&format=csv');
  ok(rs.scope === 'session' && rs.session === 's_1' && rs.type === 'classification' && rs.format === 'csv' && rs.tab === 'gen', 'session deep link opens gen');
  const rc = F.parseReportsRoute('#/reports?collection=col-1');
  ok(rc.scope === 'collection' && rc.collection === 'col-1' && rc.tab === 'gen', 'collection deep link opens gen');
  ok(F.reportsRoute({ scope: 'collection', collectionId: 'col-1' }) === '#/reports?collection=col-1', 'reportsRoute collection');

  // Role UI visibility: adminOnly & tabReports hidden for logged-out/brand/tester, visible for admin
  const badge = {}, userDisplay = {}, btnLogout = {}, tabPrompts = {}, tabUsers = {}, tabTrash = {}, tabStopped = {}, tabEval = {};
  const roleFn = new Function('currentUser', 'document', 'badge', 'userDisplay', 'btnLogout', 'tabPrompts', 'tabReports', 'tabUsers', 'tabTrash', 'tabStopped', 'tabEval', '$',
    updateRoleSrc + '; updateRoleUI();');
  for (const [u, expHidden] of [[null, true], [{ role: 'brand', email: 'b@x' }, true], [{ role: 'tester', email: 't@x' }, true], [{ role: 'admin', email: 'a@x' }, false]]) {
    tabReportsEl.hidden = !expHidden;
    roleFn(u, document, badge, userDisplay, btnLogout, tabPrompts, tabReportsEl, tabUsers, tabTrash, tabStopped, tabEval, () => null);
    ok(tabReportsEl.hidden === expHidden, 'tabReports hidden=' + expHidden + ' for ' + (u?.role || 'anon'));
  }

  // Non-admins bounce home with zero API calls
  for (const role of ['brand', 'tester']) {
    currentUser = { role }; calls = []; const b = homes;
    await F.openReports(rs);
    await F.renderReports();
    ok(homes === b + 2 && calls.length === 0, role + ' bounced without API calls');
  }

  // Admin opens bare #/reports -> lands on 'eval' sub-tab by default, switches to 'gen' via [data-rep-tab="gen"]
  currentUser = { role: 'admin' }; calls = [];
  await F.openReports();
  ok(state.view === 'reports' && state.rep.tab === 'eval', 'bare #/reports opens on eval tab');
  ok(main.innerHTML.includes('All-Runs Evaluation Dashboard') && !main.innerHTML.includes('id="rep-gen-section"'), 'eval section rendered by default');
  ok(main.innerHTML.includes('data-rep-tab="eval" role="tab" aria-selected="true"'), 'eval subtab active');
  await F.repHandleClick({ dataset: { repTab: 'gen' } });
  ok(state.rep.tab === 'gen', 'switched to gen tab');
  ok(main.innerHTML.includes('Report Table Generator') && main.innerHTML.includes('id="rep-gen-section"') && !main.innerHTML.includes('All-Runs Evaluation Dashboard'), 'gen section rendered after subtab switch');

  // Admin opens with deep link -> opens 'gen' automatically with prefilled pickers without mutating active session, and switches back to 'eval'
  calls = [];
  await F.openReports(rs);
  ok(state.view === 'reports' && state.rep.tab === 'gen', 'deep link opens on gen tab');
  ok(state.rep.gen.scope === 'session' && state.rep.gen.sessionId === 's_1' && state.rep.gen.type === 'classification' && state.rep.gen.format === 'csv', 'deep link prefilled');
  ok(main.innerHTML.includes('Report Table Generator') && !main.innerHTML.includes('All-Runs Evaluation Dashboard'), 'deep link renders Report Builder');
  ok(calls.some((p) => p.startsWith('/api/admin/evaluations?')) && calls.includes('/api/sessions') && calls.includes('/api/collections') && calls.includes('/api/prompts'), 'loaded read-only endpoints');
  ok(!calls.some((p) => p === '/api/session' || p.includes('/open')), 'never switches active session');
  await F.repHandleClick({ dataset: { repTab: 'eval' } });
  ok(state.rep.tab === 'eval' && main.innerHTML.includes('All-Runs Evaluation Dashboard') && !main.innerHTML.includes('id="rep-gen-section"'), 'switches back to eval cleanly');
  console.log('OK');
})().catch((e) => { console.log('FAIL ' + e.stack); process.exit(1); });
""")
    out = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert out.stdout.strip().endswith("OK"), out.stdout + out.stderr


def test_reports_generator_pickers_inline_preview_and_downloads(tmp_path):
    """FEAT-013/022: Report Generator supports segmented scope pickers (.rep-seg-btn / #rep-gen-scope),
    session/sessions/collection pickers, excludes P5 baseline, renders inline Markdown/CSV/JSON previews
    safely escaped, and sends Bearer-authenticated download requests."""
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const dur = (s) => (s == null ? '—' : `${s}s`);
eval(src.slice(src.indexOf('function parseDelimited'), src.indexOf('const parseCsv')) + '; globalThis.parseDelimited = parseDelimited;');
const currentUser = { role: 'admin' };
const isAdminUser = () => true;
const currentAuthToken = 'tok_secret_123';
const state = { view: 'reports' };
const els = { '#rep-gen-section': { outerHTML: '' } };
const $ = (s) => els[s] || null;
const setView = () => {}; const renderHome = () => {}; const location = { hash: '#/reports' };
let apiCalls = [], fetchCalls = [], downloaded = [];
const api = async (p) => { apiCalls.push(p); return '| Metric | Value |\n|:---|---:|\n| Accuracy | 80% |'; };
const fetch = async (url, opts) => {
  fetchCalls.push([url, opts]);
  return { ok: true, headers: { get: (k) => k.toLowerCase() === 'content-disposition' ? 'attachment; filename="report-s1.csv"' : '' }, blob: async () => ({ size: 10 }) };
};
const URL = { createObjectURL: () => 'blob:1', revokeObjectURL: () => {} };
const document = {
  createElement: () => ({ click() { downloaded.push(this.download); }, remove() {} }),
  body: { appendChild() {} },
};
const main = { innerHTML: '', addEventListener() {} };
const repSec = src.slice(src.indexOf('// --- Admin Reports & All-Runs Evaluation Dashboard'));
eval(repSec + ';globalThis.F = { repReportUrl, repGeneratorSectionHtml, repPreviewHtml, repGenerateReport, repDownloadReport, repDefaultState, repHandleClick, repHandleChange };');
const ok = (x, m) => { if (!x) { console.log('FAIL ' + m); process.exit(1); } };
(async () => {
  const rep = F.repDefaultState();
  rep.sessions = [{ id: 's1', name: 'Sess <1>' }, { id: 's2', name: 'Sess 2' }];
  rep.collections = [{ id: 'c1', name: 'Coll 1', children: 3 }];
  rep.prompts = { baseline: 'P5', versions: [{ id: 'P5', builtin: true }, { id: 'P6', builtin: true }, { id: 'P6.4', is_production: true }] };
  rep.gen.scope = 'session'; rep.gen.sessionId = 's1'; rep.gen.promptId = 'P6.4'; rep.gen.type = 'classification'; rep.gen.format = 'markdown';
  state.rep = rep;

  // URL generation for .md / .csv / .json
  ok(F.repReportUrl(rep.gen) === '/api/reports/session/s1?prompt_id=P6.4&type=classification&format=markdown', 'session url');
  ok(F.repReportUrl(rep.gen, 'csv', true) === '/api/reports/session/s1?prompt_id=P6.4&type=classification&format=csv&download=1', 'csv download url');
  ok(F.repReportUrl(rep.gen, 'json', true) === '/api/reports/session/s1?prompt_id=P6.4&type=classification&format=json&download=1', 'json download url');
  ok(F.repReportUrl({ scope: 'sessions', sessionIds: ['s1', 's2'], type: 'all', format: 'markdown' }, 'markdown', true)
    === '/api/reports/sessions?ids=s1%2Cs2&type=all&format=markdown&download=1', 'multi-session url');
  ok(F.repReportUrl({ scope: 'collection', collectionId: 'c1', type: 'all', format: 'json' })
    === '/api/reports/collection/c1?type=all&format=json', 'collection url');

  // Picker HTML excludes P5 baseline, escapes session names, and renders segmented scope buttons + hidden select
  let gh = F.repGeneratorSectionHtml(rep);
  ok(gh.includes('Sess &lt;1&gt;') && !gh.includes('Sess <1>') && gh.includes('value="P6.4"') && !gh.includes('value="P5"'), 'picker options');
  ok(gh.includes('data-rep-dl="markdown"') && gh.includes('data-rep-dl="csv"') && gh.includes('data-rep-dl="json"'), 'download buttons');
  ok(gh.includes('class="rep-seg-btn active" data-rep-gen-scope="session" aria-pressed="true"'), 'active segmented session button');
  ok(gh.includes('<select id="rep-gen-scope" hidden aria-hidden="true">'), 'hidden #rep-gen-scope synced');

  // Segmented scope button clicks switch scope & picker controls
  await F.repHandleClick({ dataset: { repGenScope: 'collection' } });
  ok(rep.gen.scope === 'collection' && els['#rep-gen-section'].outerHTML.includes('id="rep-gen-collection"') && els['#rep-gen-section'].outerHTML.includes('data-rep-gen-scope="collection" aria-pressed="true"'), 'segmented click switches to collection');
  await F.repHandleClick({ dataset: { repGenScope: 'sessions' } });
  ok(rep.gen.scope === 'sessions' && els['#rep-gen-section'].outerHTML.includes('data-rep-gen-sess="s1"') && els['#rep-gen-section'].outerHTML.includes('data-rep-gen-scope="sessions" aria-pressed="true"'), 'segmented click switches to sessions');
  F.repHandleChange({ id: 'rep-gen-scope', value: 'session', dataset: {} });
  ok(rep.gen.scope === 'session' && els['#rep-gen-section'].outerHTML.includes('id="rep-gen-session"'), 'hidden #rep-gen-scope change restores session picker');

  // Generate inline Markdown preview
  await F.repGenerateReport();
  ok(apiCalls[0] === '/api/reports/session/s1?prompt_id=P6.4&type=classification&format=markdown', 'generate fetched report');
  ok(els['#rep-gen-section'].outerHTML.includes('<table>') && els['#rep-gen-section'].outerHTML.includes('80%'), 'markdown table preview');

  // Inline CSV & JSON previews (with XSS check)
  const csvPrev = F.repPreviewHtml({ format: 'csv', outputFormat: 'csv', output: 'Metric,Val\nAcc,<script>1</script>' });
  ok(csvPrev.includes('<table>') && csvPrev.includes('&lt;script&gt;1&lt;/script&gt;') && !csvPrev.includes('<script>1'), 'csv table preview escaped');
  const jsonPrev = F.repPreviewHtml({ format: 'json', outputFormat: 'json', output: { ok: true, x: '<b>' } });
  ok(jsonPrev.includes('&lt;b&gt;') && !jsonPrev.includes('<b>'), 'json preview escaped');

  // Authenticated download triggers Bearer fetch with ?download=1
  await F.repDownloadReport('csv');
  ok(fetchCalls.length === 1 && fetchCalls[0][0].endsWith('&format=csv&download=1'), 'download url');
  ok(fetchCalls[0][1].headers.Authorization === 'Bearer tok_secret_123', 'bearer header sent');
  ok(downloaded[0] === 'report-s1.csv', 'filename from content-disposition');
  console.log('OK');
})().catch((e) => { console.log('FAIL ' + e.stack); process.exit(1); });
""")
    out = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert out.stdout.strip().endswith("OK"), out.stdout + out.stderr

