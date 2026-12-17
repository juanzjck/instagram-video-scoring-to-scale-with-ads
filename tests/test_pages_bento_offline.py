"""Offline checks for the tile layout of Dataset, Prompts, Reports, Users, Trash and Stopped runs (FEAT-029).
No browser, model, key or network."""

import re
import shutil
import subprocess

import pytest

from tests.test_bento_ui import CSS, JS, STATIC, TOKENS, _block, _contrast


def _fn(name):
    i = JS.index(name)
    return JS[i:JS.index("\n}\n", i) + 2]


def test_home_rules_never_change_the_grid_of_other_pages():
    # The 600-1080px rule of the home page once applied to every .bento: a t-8 tile then asked for 8 of 6 columns.
    body = _block("@container content (min-width: 600px) and (max-width: 1080px)")
    for sel, decl in re.findall(r"([^{}]+)\{([^{}]*)\}", body):
        if "grid-template-columns" in decl:
            assert {s.strip() for s in sel.split(",")} == {"#home-top", "#session-list"}


def test_text_on_dark_and_green_tiles_is_readable():
    assert "label:not(.btn)" in CSS[CSS.index(".pg.go :is("):][:60]              # a dark file button keeps light text
    assert ".rep-kpi.rep-kpi-accent :is(" in CSS                                 # must outrank .rep-kpi .k / .cap
    assert _contrast(TOKENS["--ink-soft"], TOKENS["--ink"]) >= 4.5
    assert _contrast(TOKENS["--on-primary"], TOKENS["--primary"]) >= 4.5
    assert _contrast(TOKENS["--accent-text"], "#FFFFFF") >= 4.5


def test_dataset_keeps_every_control():
    page = _fn("async function renderSetup") + _fn("function brandRunSection")
    for i in ("ds-reset", "session-title", "session-status", "ds-import", "form-clear", "ds-campaign", "ds-form", "generate",
              "form-msg", "llm-picker", "start", "force", "run-prompt", "run-line", "job-msg"):
        assert f'id="{i}"' in page, i
    for c in ('class="url"', 'class="clip"', 'class="st"'):
        assert c in page


def test_open_close_label_is_only_on_the_table_itself():
    # `.ftable summary::after` also labelled the nested "Bulk add" line
    assert '.ftable > summary::after' in CSS and not re.search(r"\.ftable(\[open\])? summary", CSS)


def test_users_page_keeps_its_actions():
    page = _fn("async function renderUsers")
    for c in ("btn-create-user", "btn-activity-user", "btn-edit-user", "btn-del-user", "activity-drawer", "users-other-activity"):
        assert c in page, c
    assert "isSelf ?" in page and "Cannot delete your active account" in page


ESC = r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const ok = (x, m) => { if (!x) { console.log('FAIL', m); process.exit(1); } };
const cut = (a, b) => src.slice(src.indexOf(a), src.indexOf(b, src.indexOf(a)));
"""


def _node(tmp_path, body):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(ESC + body)
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr + p.stdout


def test_tables_fold_once_the_dataset_is_ready_and_open_on_errors(tmp_path):
    _node(tmp_path, r"""
const state = {dsReady: false}, form = {errors: [], data: {'videos.csv': [{a: 1}], 'comments.csv': []}, schema: {required: ['videos.csv'],
  files: {'videos.csv': {title: 'Videos', one_row_per: 'video', cols: []}, 'comments.csv': {title: 'Comments', one_row_per: 'comment', cols: []}}}};
const formCols = () => [], formCell = () => '', refOptions = () => '';
eval(cut('function formSection', '// Rows of pasted or uploaded text') + ';globalThis.f = formSection');
const open = (n) => /^<details class="ftable panel tile" [^>]*\bopen>/.test(f(n));
ok(open('videos.csv') && !open('comments.csv'), 'draft: required open, empty optional folded');
ok(f('videos.csv').includes('<span class="q">1</span>') && f('comments.csv').includes('<span class="q">0</span>'), 'row counts');
state.dsReady = true; ok(!open('videos.csv'), 'ready: folded');
form.errors = [{file: 'videos.csv', row: 0, message: 'bad'}]; ok(open('videos.csv'), 'errors: open');
""")


def test_production_prompt_is_the_big_tile_and_not_repeated(tmp_path):
    _node(tmp_path, r"""
const localTime = (x) => x, int = String, main = {innerHTML: ''}, state = {view: 'prompts', pvEdit: null, pvView: null};
const v = (id, o) => ({id, parent: 'P6', note: '', builtin: false, sha256: 'a'.repeat(64), chars: 9, created_at: 't', ...o});
let versions = [v('P5', {parent: null, builtin: true}), v('P6', {parent: 'P5', builtin: true}), v('P6.2', {is_production: true}), v('P6.3')];
const api = async () => ({baseline: 'P5', versions});
eval(cut('async function renderPromptLibrary', 'const pvJobLine') + ';globalThis.f = renderPromptLibrary');
(async () => {
  await f(); let h = main.innerHTML;
  ok(h.includes('<h1>P6.2</h1>') && !h.includes('data-pv="set-production" data-id="P6.2"'), 'production tile');
  for (const x of ['P5', 'P6', 'P6.2', 'P6.3']) ok(h.split(`data-pv="view" data-id="${x}"`).length === 2, 'once: ' + x);
  ok(h.indexOf('<h3>P6.3') < h.indexOf('<h3>P6 ') && h.indexOf('<h3>P6 ') < h.indexOf('<h3>P5'), 'newest first');
  ok(h.includes('data-pv="delete" data-id="P6.2"') && !h.includes('data-pv="delete" data-id="P6"'), 'built in stays');
  versions = versions.map((x) => ({...x, is_production: false})); await f();
  ok(main.innerHTML.includes('No version in production'), 'none');
})();
""")


def test_report_text_is_formatted_after_it_is_escaped(tmp_path):
    _node(tmp_path, r"""
eval(cut('function repParseMarkdown', 'function repPreviewHtml') + ';globalThis.f = repParseMarkdown');
const h = f('# R `x`\n- **Model:** <img src=x>\n| A |\n|---|\n| **<b>** |');
ok(h.includes('<h1>R <code>x</code></h1>') && h.includes('<b>Model:</b> &lt;img src=x&gt;') && h.includes('<b>&lt;b&gt;</b>') && !h.includes('<img'), h);
""")
