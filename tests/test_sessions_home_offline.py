"""Offline tests for the Sessions screen (FEAT-028): the verdicts route and the tiles drawn from it, rendered in Node.
Made-up data, no browser, model, key or network."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import auth, collection, config, dataset, pipeline
from app.main import app
from tests.conftest import login_headers
from tests.test_claude_code import SRC, uploads  # noqa: F401

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
JS = (STATIC / "app.js").read_text(encoding="utf-8")


def _digest():
    return {str(p.relative_to(config.UPLOADS)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(config.UPLOADS.rglob("*")) if p.is_file()}


@pytest.fixture
def clients(uploads, admin_headers, brand_nike_headers, brand_adidas_headers):        # noqa: F811
    for dep in (auth.get_current_user, auth.get_current_user_optional, auth.require_admin):
        app.dependency_overrides.pop(dep, None)
    p = config.UPLOADS / SRC / "session.json"
    p.write_text(json.dumps(json.loads(p.read_text()) | {"owner_id": "user_nike"}))
    dataset._activate(SRC)
    tester = auth.User(id="user_t", email="t@example.test", name="T", role=auth.Role.TESTER)
    return {k: TestClient(app, headers=h) for k, h in (("admin", admin_headers), ("nike", brand_nike_headers),
                                                       ("adidas", brand_adidas_headers), ("tester", login_headers(tester)))}


def test_verdicts_match_each_sessions_own_video_list_and_change_nothing(clients):
    own = clients["admin"].get("/api/videos").json()        # first: any prompt lookup creates the shared prompt library
    before = _digest()
    got = clients["admin"].get("/api/sessions/verdicts").json()[SRC]
    assert own and [(v["video_id"], v["verdict"], v["decided"]) for v in got["videos"]] == [
        (v["video_id"], v["verdict"], v["decided"]) for v in own]
    assert got["prompt_id"] == own[0]["prompt_id"]
    assert _digest() == before


def test_verdicts_are_for_the_owner_and_admins_never_for_testers(clients):
    url = "/api/sessions/verdicts"
    assert SRC in clients["nike"].get(url).json() and clients["adidas"].get(url).json() == {}
    assert clients["tester"].get(url).status_code == 403
    assert TestClient(app).get(url).status_code == 401


def test_runs_of_a_collection_are_left_out_unless_open(clients):
    rec = collection.create(SRC, "Parent", 2)
    kids = collection.run_ids(collection._read(rec["id"]))
    assert len(kids) == 2
    dataset._activate(SRC)
    assert not set(kids) & set(clients["admin"].get("/api/sessions/verdicts").json())
    dataset._activate(kids[0])
    assert set(kids) & set(clients["admin"].get("/api/sessions/verdicts").json()) == {kids[0]}


def test_the_saved_model_is_the_sessions_own_not_the_open_ones(clients):
    """Two sessions on different models: each verdict comes from its own session's answers."""
    vid = next(iter(pipeline.ingest.load_inputs()[0]))
    other = dataset.copy_session(SRC)["id"]
    f = config.UPLOADS / other / "session.json"
    f.write_text(json.dumps(json.loads(f.read_text()) | {"llm": {"provider": "ollama", "model": "other-model"}, "run": None}))
    with config.pinned(config.session_paths(other)):
        pipeline._save(vid, pipeline.active_stage(), {"verdict": "FLAG_AUTHENTICITY"})
    dataset._activate(SRC)
    got = clients["admin"].get("/api/sessions/verdicts").json()
    assert next(v for v in got[other]["videos"] if v["video_id"] == vid)["verdict"] == "FLAG_AUTHENTICITY"
    assert next(v for v in got[SRC]["videos"] if v["video_id"] == vid)["verdict"] != "FLAG_AUTHENTICITY"


def test_home_tiles_and_next_steps(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const cut = (a, b) => { const i = src.indexOf(a), j = src.indexOf(b, i); if (i < 0 || j < 0) throw new Error('missing ' + a); return src.slice(i, j); };
const ok = (x, m) => { if (!x) { console.log('FAIL ' + m); process.exitCode = 1; } };
const state = { job: null, session: null, sessionNames: {}, openSessions: new Set(), openCollections: new Set(), userNames: {} };
let admin = true;
const isAdminUser = () => admin, ownerLabel = (x) => x, localTime = (x) => x ? 'T' : '', sessionBody = () => 'BODY';
eval(cut('const esc =', 'const mode =') + cut('const plural', '\n') + '\n' + cut('const RACK', '// {sessions, verdicts, job}')
  + ';Object.assign(globalThis, {nextStep, rack, heroTile, todoTile, parentsList, sessionCard, jobTile, startTile})');
const x = (o = {}) => ({ id: 's1', name: 'A <b>', generated: true, videos_in_form: 2, scored: 0, decisions: 0, owner_id: 'u', campaign: { brand: 'B' }, ...o });
const v = (...k) => ({ videos: k.map(([verdict, decided], i) => ({ video_id: 'v' + i, verdict, decided: !!decided })) });
const kind = (a, b) => nextStep(a, b).kind + ':' + nextStep(a, b).then;
ok(kind(x({ generated: false }), v()) === 'draft:setup', 'draft');
ok(kind(x(), v([null], [null])) === 'score:setup', 'nothing scored');
ok(nextStep(x(), v(['SCALE'], [null])).text === '1 of 2 scored.', 'partly scored');
ok(kind(x(), v(['SCALE', 1], ['DO_NOT_SCALE'])) === 'review:review' && nextStep(x(), v(['SCALE', 1], ['DO_NOT_SCALE'])).n === 1, 'one left to review');
ok(kind(x(), v(['SCALE', 1], ['SCALE', 1])) === 'results:truth', 'reviewed: add results');
ok(kind(x({ ground_truth: { locked_at: 'x' } }), v(['SCALE'], ['SCALE'])) === 'done:results', 'locked');
ok(kind(x({ manual_review: { Ann: { submitted_at: 'x' } } }), v(['SCALE'], ['SCALE'])) === 'results:truth', 'a submitted blind sheet counts as reviewed');
ok(kind(x({ manual_review: { Ann: { submitted_at: null } } }), v(['SCALE'], ['SCALE'])) === 'review:review', 'a draft sheet does not');
ok(kind(x({ scored: 2, decisions: 1 }), undefined) === 'review:review', 'no verdicts: the counts are used');
admin = false;
ok(kind(x(), v(['SCALE', 1], ['SCALE', 1])) === 'done:recap', 'a brand goes to the recap');
ok(!/evaluation/i.test(heroTile(x(), v(['SCALE', 1], ['SCALE', 1]))) && !/owner/.test(sessionCard(x(), v(['SCALE']))), 'no admin screens or owners for a brand');
admin = true;
let h = rack(v(['SCALE'], ['DO_NOT_SCALE'], ['DEFER_TO_HUMAN'], ['FLAG_FRAUD'], [null]).videos);
ok(h.includes('aria-label="1 scale, 1 don’t scale, 1 human decides, 1 flagged, 1 not scored"') && (h.match(/<i /g) || []).length === 5, 'rack says the counts');
ok(rack(v(...Array(45).fill(['SCALE'])).videos).includes('+5'), 'long racks are cut');
for (const html of [heroTile(x(), v(['SCALE'])), sessionCard(x(), undefined), todoTile([x()], { s1: v([null]) }), startTile([x()], true)])
  ok(!html.includes('A <b>') && html.includes('A &lt;b&gt;') && !/undefined|NaN|\[object/.test(html), 'escaped and clean');
ok(heroTile(undefined, undefined).includes('No campaigns yet'), 'empty start');
h = todoTile([x(), x({ id: 's2', name: 'Two' }), x({ id: 's3', name: 'Three' })], { s1: v([null], [null]), s2: v([null]), s3: v([null]) });
ok(h.includes('<span class="q">4</span>') && h.includes('and 1 more') && h.includes('data-open-session="s1"'), 'todo adds up, names two');
ok(todoTile([x({ generated: false })], {}).includes('Nothing is waiting'), 'todo empty');
h = parentsList([['c1', [x({ collection: { id: 'c1', name: 'P' }, scored: 1 }), x({ collection: { id: 'c1' } })], { id: 'c1', name: 'P <i>' }]]);
ok(h.includes('P &lt;i&gt;') && h.includes('2 runs, 1 with scored videos') && h.includes('aria-expanded="false"') && h.includes('data-open-collection="c1"'), 'parents');
state.job = { running: true, session_id: 's1', done: 5, total: 8, videos: { a: { state: 'error' }, b: { state: 'done' } } };
ok(kind(x(), v([null])) === 'running:setup' && /5 <small>of 8 videos/.test(jobTile(state.job)) && jobTile(state.job).includes('1 failed, 3 left'), 'running job');
""", encoding="utf-8")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0 and not p.stdout, p.stdout + p.stderr


def test_every_session_action_is_still_reachable():
    body = JS[JS.index("function sessionBody"):JS.index("async function openSession")]
    for action in ("data-open-session", "data-review-link", "/prompt-pack", "/export", "media=true", "data-copy-session", "data-delete-session"):
        assert action in body, action
    assert "${sessionBody(x, current)}" in JS[JS.index("function sessionCard"):JS.index("async function loadHome")]
    assert "${sessionBody(x, current)}" in JS[JS.index("function sessionItem"):JS.index("function sessionBody")]


def test_the_font_is_served_from_the_app_with_its_licence():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert 'url("fonts/PlusJakartaSans.woff")' in css and "http" not in css[css.index("@font-face"):css.index("@font-face") + 200]
    assert (STATIC / "fonts" / "PlusJakartaSans.woff").read_bytes()[:4] == b"wOFF"
    assert "SIL OPEN FONT LICENSE" in (STATIC / "fonts" / "OFL.txt").read_text(encoding="utf-8")
