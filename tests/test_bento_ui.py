"""Offline checks for the shared bento grid and accessibility base (FEAT-026, TASK-14-02). The UI is static, so the
rules are read from style.css and the contrast is computed from its tokens. The Results, Dashboard and Recap screens
(TASK-14-03, TASK-14-04) are rendered in Node with synthetic payloads. No browser, model, key or network."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
CSS = re.sub(r"/\*.*?\*/", "", (STATIC / "style.css").read_text(encoding="utf-8"), flags=re.S)
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
JS = (STATIC / "app.js").read_text(encoding="utf-8")
TOKENS = dict(re.findall(r"(--[\w-]+):\s*([^;]+);", CSS[CSS.index(":root"):CSS.index("}")]))


def _rules(css=CSS):
    """(selector, declarations) of every innermost block, in file order."""
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        decl = dict((k.strip(), v.strip()) for k, v in (d.split(":", 1) for d in body.split(";") if ":" in d))
        for one in re.split(r",(?![^(]*\))", sel):
            yield " ".join(one.split()), decl


def _prop(selector, *names):
    """Last value the selector itself sets for any of the names."""
    hits = [d[n] for s, d in _rules() if s == selector for n in names if n in d]
    assert hits, f"{selector} sets none of {names}"
    return hits[-1]


def _block(start):
    """Body of the at-rule that starts with this text."""
    i = CSS.index("{", CSS.index(start))
    depth, j = 1, i + 1
    while depth:
        depth += {"{": 1, "}": -1}.get(CSS[j], 0)
        j += 1
    return CSS[i + 1:j - 1]


def _lum(value):
    m = re.fullmatch(r"var\((--[\w-]+)\)", value)
    h = (TOKENS[m.group(1)] if m else value).lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_contrast_helper_matches_known_values():
    assert _contrast("#fff", "#000") == pytest.approx(21)
    assert _contrast("#fff", "#2ECC8F") == pytest.approx(2.07, abs=0.01)


CHIPS = sorted({s for s, d in _rules() if re.fullmatch(r"\.chip(\.\w+)?", s) and ("color" in d or "background" in d)})


@pytest.mark.parametrize("chip", CHIPS)
def test_every_chip_is_readable(chip):
    assert _contrast(_prop(chip, "color"), _prop(chip, "background")) >= 4.5


def test_the_chip_list_is_complete():
    assert {".chip", ".chip.SCALE", ".chip.DO_NOT_SCALE", ".chip.DEFER_TO_HUMAN", ".chip.admin", ".chip.brand",
            ".chip.tester", ".chip.muted", ".chip.mixed", ".chip.stopped"} <= set(CHIPS)


@pytest.mark.parametrize("text, back", [(".btn", ".btn"), (".btn", ".btn:hover"),
                                        (".btn.ghost", ".btn.ghost"), (".btn.ghost", ".btn.ghost:hover"),
                                        (".btn.danger", ".btn.danger"), (".btn.danger", ".btn.danger:hover"),
                                        (".ts", ".ts"), (".ts:hover", ".ts:hover"), (".tab.active", ".tab.active")])
def test_buttons_are_readable_also_on_hover(text, back):
    assert _contrast(_prop(text, "color"), _prop(back, "background")) >= 4.5


def test_mint_is_unchanged_and_never_carries_white_text():
    assert (TOKENS["--primary"], TOKENS["--primary-dark"]) == ("#2ECC8F", "#1DB97A")
    for mint in ("--primary", "--primary-dark"):
        assert _contrast("var(--on-primary)", f"var({mint})") >= 4.5
    white = [s for s, d in _rules() if d.get("color", "").lower() in ("#fff", "#ffffff", "white")]
    assert white == []
    assert not re.search(r'style="[^"]*(--primary|color:\s*(#fff|white))', JS + HTML)


def test_text_links_and_missing_values_are_readable():
    for sel in (".vplay", ".vdlg-in a", "table.gt td .vlinks a", ".na", ".bars .na"):
        for back in ("--bg-card", "--bg-mint"):
            assert _contrast(_prop(sel, "color"), f"var({back})") >= 4.5, (sel, back)


def test_bento_has_12_6_and_1_columns_by_container_width():
    assert _prop("#main", "container") == "content / inline-size"
    assert '<main id="main"' in HTML
    base = dict(_rules(CSS[:CSS.index("@container")]))
    assert base[".bento"]["grid-template-columns"] == "repeat(12, minmax(0, 1fr))" and base[".bento"]["gap"] == "16px"
    tile = base[".bento > .tile"]
    assert (tile["margin"], tile["min-width"], tile["height"], tile["overflow-wrap"]) == ("0", "0", "auto", "anywhere")
    for n in (4, 6, 8, 12):
        assert base[f".bento > .t-{n}"]["grid-column"] == f"span {n}"
    assert base[".bento > .t-tall"]["grid-row"] == "span 2"
    mid = _block("@container content (max-width: 900px)")
    phone = _block("@container content (max-width: 599.98px)")
    assert "repeat(6, minmax(0, 1fr))" in mid and "grid-template-columns: minmax(0, 1fr)" in phone
    assert "grid-column: auto; grid-row: auto" in phone
    assert CSS.index("max-width: 900px") < CSS.index("max-width: 599.98px")      # the narrow rule must win


def test_visual_order_is_dom_order():
    assert not re.search(r"(?<![\w-])order\s*:", CSS)
    assert not re.search(r"\bdense\b", CSS) and "-reverse" not in CSS


def test_wide_tables_scroll_inside_a_tile():
    assert _prop(".tablewrap", "overflow-x") == "auto"
    assert _prop(".tile table", "overflow-wrap") == "normal"


def test_hidden_always_wins_so_testers_do_not_see_the_mode_switch():
    assert _prop("[hidden]", "display") == "none !important"
    assert "if (modeSet) modeSet.hidden = tester;" in JS
    assert not re.search(r"display:[^;}]*!important", CSS.replace("display: none !important", ""))
    assert ".style.display" not in JS                  # nothing shows a hidden element another way


def test_focus_ring_is_global_and_visible():
    assert _prop(":focus-visible", "outline") == "2px solid var(--focus) !important"
    for back in ("--bg-page", "--bg-card", "--bg-mint", "--icon-bg", "--primary", "--primary-dark", "--danger-bg", "--warn-bg"):
        assert _contrast("var(--focus)", f"var({back})") >= 3, back


def test_reduced_motion_covers_everything():
    last = CSS[CSS.rindex("@media (prefers-reduced-motion: reduce)"):]
    assert "*, *::before, *::after" in last
    for prop in ("animation-duration", "animation-iteration-count", "transition-duration", "scroll-behavior"):
        assert re.search(prop + r":[^;]*!important", last), prop


def test_static_versions_are_bumped():
    assert "app.js?v=44" in HTML and "style.css?v=28" in HTML


# ---------------------------------------------------------------- rendered screens (TASK-14-03, TASK-14-04)

_PRE = r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8');
const cut = (a, b) => { const i = src.indexOf(a), j = src.indexOf(b, i); if (i < 0 || j < 0) throw new Error('missing ' + a); return src.slice(i, j); };
const line = (a) => cut(a, '\n') + '\n';
const base = cut('const esc =', 'const mode =') + ['const fmtTs', 'const label', 'const chip', 'const dur', 'const plural', 'const NA', 'const evalBasis =',
  'const evalBasisName', 'const runNo', 'const isSourceRun'].map(line).join('');
const ok = (x, m) => { if (!x) { console.log('FAIL ' + m); process.exitCode = 1; } };
const strip = (h) => h.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ');
const clean = (h, m) => ok(!/NaN|undefined|\bnull\b|\[object/.test(h) && h.split('<div').length === h.split('</div').length
  && h.split('<section').length === h.split('</section').length && h.split('<table').length === h.split('</table').length, m + ': clean, balanced markup');
"""


def _node(tmp_path, body):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(_PRE + body, encoding="utf-8")
    p = subprocess.run(["node", str(t), str(STATIC / "app.js")], capture_output=True, text=True)
    assert p.returncode == 0 and not p.stdout, p.stdout + p.stderr


def test_results_tiles_locked_unlocked_null_and_zero(tmp_path):
    _node(tmp_path, r"""
const body = { innerHTML: '' }, state = {}, $ = () => body, isAdminUser = () => true;
let payload, files;
const api = async (u) => u.startsWith('/api/evaluate') ? payload : u === '/api/dataset' ? { id: 's 1', files } : { values: { min_hours: 48, min_reach: 1000 }, defaults: { min_hours: 48, min_reach: 1000 } };
eval(base + cut('function reviewerFilter', 'async function saveThresholds') + cut('let evalP', '// The evaluation of every child')
  + cut('async function renderResults', '// ------------------------------------------------------------------ bulk run') + ';globalThis.render = renderResults');
const conf = (o) => ({ n: 0, tp: 0, fp: 0, fn: 0, tn: 0, recall: null, precision: null, f1: null, accuracy: null, winners: 0, ...o });
const good = conf({ n: 10, tp: 4, fp: 1, fn: 3, tn: 2, recall: 0.571, precision: 0.8, f1: 0.667, accuracy: 0.6, winners: 7 });
const make = (own, o = {}) => {
  const rows = () => ({ 'Human (blind)': conf(), 'P5 text-only': conf(), 'P6 multimodal': own });
  const m = { all: rows(), same: rows(), videos: own.n, winners: own.winners, never_scale_accuracy: 0.3 };
  const acc = { correct: 6, n: own.n, accuracy: own.accuracy, recall: own.recall, tp: own.tp, winners: own.winners };
  const st = (mean) => ({ n: mean == null ? 0 : 3, mean_s: mean, median_s: mean, total_s: mean });
  return { prompt: 'P6.2', videos: [{ video_id: 'v<1>', scenario: null, expected: null, expected_multimodal: null, p5_model: null, p5_final: null,
      p6_model: 'SCALE', p6_final: 'SCALE', p6_reasons_citing_time: null, features: {}, manual: {}, expected_scale: null }],
    verdict_accuracy: { 'P6 multimodal, after rule guard': { ...acc, cac: acc } }, feature_accuracy: {}, manual_review: [], reviewers: { all: [], selected: [] },
    reviewer_timing: { card: { decisions: 2, mean_s: 20, median_s: 21.5, agreed_with_ai: 1 }, text: { decisions: 0, mean_s: null, median_s: null, agreed_with_ai: 0 } },
    pipeline_timing: { stages: {}, per_video: {}, end_to_end: st(o.ai ?? null), human: st(o.human ?? null) },
    classification: { cac_outcome: m, expected_verdict: m }, llm: { provider: 'p', model: 'm' }, prompt_info: { scored: 1, videos: 1, active: 'P6.2' } };
};
const tilesOf = (h) => h.slice(0, h.indexOf('Methods evaluated')).split('<section').slice(1, 4);
const value = (t) => strip(t.match(/tile-value">([\s\S]*?)<\/p>/)[1]).trim();
const run = async (p, f = ['ground_truth.csv']) => { payload = p; files = f; await render(); clean(body.innerHTML, 'results'); return body.innerHTML; };
(async () => {
  let h = await run(make(good, { ai: 48, human: 192 })), t = tilesOf(h);
  ok(value(t[0]) === '57%' && t[0].includes('4 of 7 winners'), 'recall');
  ok(value(t[1]) === '1' && t[1].includes('of 5 videos it scaled') && t[1].includes('10 judged'), 'false SCALE is a count');
  ok(t[0].includes('P6.2 after the rule guard') && t[1].includes('P6.2 after the rule guard'), 'prompt named');
  ok(value(t[2]) === '48s' && t[2].includes('3m 12s') && t[2].includes('4.0× faster'), 'both times');
  ok(h.split('4.0× faster').length === 3, 'same comparison in the tile and the panel');
  const at = ['tile-value', 'Methods evaluated', 'Precision, recall, F1', 'Manual review vs AI', 'Verdict accuracy', 'Per video', 'Content features', 'Pipeline time', 'Reviewer decision time', 'Export', 'Rule guard thresholds', 'Answer keys'].map((x) => h.indexOf(x));
  ok(at.every((x, i) => x >= 0 && (!i || x > at[i - 1])), 'order ' + at);
  for (const id of ['eval-run', 'ak-files', 'ak-upload', 'ak-msg', 'th-save', 'th-msg', 'th-min_hours', 'th-min_reach']) ok(h.split(`id="${id}"`).length === 2, id);
  ok(h.split('<table').length === h.split('<div class="tablewrap"><table').length, 'every table scrolls in its own box');
  ok(h.includes('v&lt;1&gt;') && !h.includes('v<1>'), 'escaped');
  const timing = h.slice(h.indexOf('Reviewer decision time'));
  ok(/not available<\/span><\/b>\s+median, text only/.test(timing) && timing.includes('no decision logged') && !/faster|0\/0/.test(timing.slice(0, timing.indexOf('Export'))), 'text mode without decisions');
  // a real zero is a zero
  t = tilesOf(await run(make(conf({ n: 3, fn: 2, tn: 1, recall: 0, accuracy: 0.333, winners: 2 }), { ai: 48 })));
  ok(value(t[0]) === '0%' && t[0].includes('0 of 2 winners') && value(t[1]) === '0' && t[1].includes('scaled no video'), 'zero');
  ok(t[2].includes('not available') && !/faster|slower/.test(t[2]), 'no claim without a human time');
  // no winner among the judged videos: recall is unknown, the count is known
  t = tilesOf(await run(make(conf({ n: 2, fp: 1, tn: 1, accuracy: 0.5 }), { human: 60 })));
  ok(value(t[0]) === 'not available' && t[0].includes('No winner among 2 judged videos') && value(t[1]) === '1', 'no winner');
  ok(!/faster|slower/.test(t[2]), 'no claim without an AI time');
  // locked but nothing judged: the zeros of an empty confusion matrix are not results
  t = tilesOf(await run(make(conf())));
  ok(t.every((x) => value(x) === 'not available') && t[0].includes('No video scored with P6.2'), 'nothing judged');
  // not locked: no accuracy number anywhere in the tiles or the verdict table, even if the payload has one
  h = await run(make(good), []); t = tilesOf(h);
  ok(value(t[0]) === 'not available' && value(t[1]) === 'not available' && t[0].includes('data-evaltab="truth"') && !/\d%|of 7/.test(t[0] + t[1]), 'unlocked tiles');
  ok(!/\d%/.test(strip(h.slice(h.indexOf('Verdict accuracy vs'), h.indexOf('Per video')))) && h.includes('id="eval-run"') && h.includes('not locked yet'), 'unlocked table');
  ok(!/<td class="(ok|bad)"/.test(h), 'no right or wrong colour without a locked truth');
})();
""")


def test_dashboard_has_one_tile_per_prompt(tmp_path):
    _node(tmp_path, r"""
const bar = cut('function bulkBar', '// The removals still on record');
eval(base + 'const selectAllBox = () => "", removedRunsBlock = () => "", runCheckbox = () => "";' + 'const state = {}, isAdminUser = () => false, runSel = () => new Set();'
  + bar + cut('function collectionDashboard', '// Every run') + ';globalThis.dash = collectionDashboard');
const m = (o) => ({ cac_outcome: { runs: 0, mean_accuracy: null, min_accuracy: null, max_accuracy: null, mean_recall: null, ...o } });
const full = m({ runs: 2, mean_accuracy: 0.7, min_accuracy: 0.6, max_accuracy: 0.8, mean_recall: 0 });
const row = (i, o = {}) => ({ id: 'r' + i, name: 'run <' + i + '>', llm: {}, scored: 10, videos: 10, error: null, run: { prompt_id: 'P6.2', provider: 'p', model: 'm', status: 'done' },
  verdict_accuracy: { 'P6.2 multimodal, after rule guard': { cac: { n: 10, correct: 0, accuracy: 0 } } }, ...o });
const two = { 'P5 text-only, model verdict': m(), 'P5 text-only, after rule guard': m(), 'P6.2 multimodal, model verdict': full, 'P6.2 multimodal, after rule guard': full };
const make = (runs, aggregate) => ({ name: 'C <x>', evaluated: runs.length, failed: 0, runs, aggregate });
const tiles = (h) => h.split('<section class="panel tile').slice(1);
let h = dash(make([], {})); clean(h, 'empty');
ok(h.includes('no runs') && !h.includes('class="bento"') && h.includes('0 of 0 runs'), '0 runs');
h = dash(make([row(1)], { P6: m({ runs: 1, mean_accuracy: 0.5, min_accuracy: 0.5, max_accuracy: 0.5, mean_recall: null }) })); clean(h, 'one');
ok(tiles(h).length === 1 && tiles(h)[0].startsWith(' t-12') && h.includes('mean of 1 run<') && !h.includes(' from 50%') && h.includes('not available'), '1 run, no spread, recall blank');
h = dash(make(Array.from({ length: 100 }, (_, i) => row(i)), two)); clean(h, 'hundred');
ok(tiles(h).length === 2 && h.split('data-open-session=').length === 101, '100 runs, one tile per prompt');
ok(!/\d%/.test(strip(tiles(h)[0])) && tiles(h)[0].includes('not available'), 'a prompt never scored has no number');
ok(tiles(h)[1].includes('>70%<') && tiles(h)[1].includes('>0%<') && tiles(h)[1].includes('from 60% to 80%') && tiles(h)[1].includes('Model verdict alone'), 'mean, real 0 recall, spread');
ok(h.indexOf('class="bento"') < h.indexOf('<table') && h.split('<table').length === h.split('<div class="tablewrap"><table').length, 'tiles, then a scrolling table');
ok(h.includes('run &lt;1&gt;') && h.includes('C &lt;x&gt;') && !h.includes('run <1>'), 'escaped');
h = dash(make([row(1, { scored: 3, run: { prompt_id: 'P6.2', provider: 'p', model: 'm', status: 'partial' } }), row(2, { scored: 0, verdict_accuracy: {}, run: { prompt_id: 'P6.2', provider: 'p', model: 'm', status: 'running' } }),
  row(3, { error: 'X: bad', scored: null, videos: null, run: null, verdict_accuracy: null })], two), { admin: true, cid: 'c' }); clean(h, 'partial');
ok(h.includes('partial') && h.includes('href="#/stopped"') && h.includes('>running<') && h.includes('X: bad') && h.includes('not available'), 'partial, running, failed');
""")


def test_dashboard_refresh_keeps_focus_and_never_holds_the_bulk_panel(tmp_path):
    oc = JS[JS.index("async function openCollection"):JS.index("function collectionMenu")]
    assert oc.index('id="br-panel"') < oc.index("</section>${tab") < oc.index('<div id="coll-dashboard">')
    assert "br-panel" not in JS[JS.index("function collectionDashboard"):JS.index("// Every run")]
    assert '$("#coll-dashboard")' in JS and "el.innerHTML = collectionDashboard" not in JS
    _node(tmp_path, r"""
let writes = 0, focused = null;
const btn = (id) => ({ tagName: 'BUTTON', id: '', dataset: { openSession: id }, focus(o) { focused = [id, o.preventScroll]; } });
let kids = [btn('a'), btn('b')];
const document = { activeElement: kids[1] };
const el = { contains: (x) => kids.includes(x), querySelectorAll: (s) => (s === '.tablewrap' ? [] : kids), set innerHTML(h) { writes++; kids = [btn('a'), btn('b')]; } };
eval(cut('function collPaint', 'function collRefreshDashboard') + ';globalThis.paint = collPaint');
paint(el, 'x'); ok(writes === 1 && focused[0] === 'b' && focused[1] === true, 'focus returns to the same control');
focused = null; paint(el, 'x'); ok(writes === 1 && focused === null, 'unchanged: nothing touched');
document.activeElement = {}; paint(el, 'y'); ok(writes === 2 && focused === null, 'focus elsewhere stays there');
""")


def test_recap_with_and_without_video(tmp_path):
    _node(tmp_path, r"""
eval(base + cut('const RECAP_LANGS', 'state.recapLang') + cut('function recapPanel', 'async function renderRecap') + ';globalThis.panel = recapPanel');
const r = { language: 'es', duration_s: 31, video_url: '/v?a=1&b="', captions_url: '/c.vtt', chart_url: '/chart.png', top_video: 'v1', do_not_scale_video: null,
  cuts: { top: [{ video_id: 'v1', start_s: 2, length_s: 3, cited_s: 3 }] }, voice: null, tempo: 1, generated_at: 't', script: { a: '<b>Hola</b>' } };
let h = panel({ brand: 'B & C', campaign_id: 'c1', recap: r }); clean(h, 'video');
ok(h.split('<video').length === 2 && /tile t-4"[^>]*>\s*<video/.test(h) && h.indexOf('tile t-4') < h.indexOf('tile t-8') && !h.includes('class="top"'), 'video then facts');
ok(h.includes('&lt;b&gt;Hola') && !h.includes('<b>Hola') && h.includes('none in this campaign') && h.includes('a=1&amp;b=&quot;'), 'facts escaped');
h = panel({ brand: 'B', campaign_id: 'c1', recap: { language: 'es' } }); clean(h, 'no video');
ok(!/<video|href=|0s/.test(h) && h.includes('No video file for this recap') && h.includes('not available'), 'no video: a message, no dead link');
""")
    page = JS[JS.index("async function renderRecap"):JS.index("async function makeRecap")]
    assert "No recap video yet" in page and all(i in page for i in ('id="recap-lang"', 'id="recap-spinner"', 'id="recap-msg"', "data-recap="))


def test_decision_times_of_the_previous_card_are_shown_apart():
    assert '"card_before"].filter((m) => m !== "card_before" || t[m]?.decisions)' in JS      # hidden while there is none
    assert "with the previous card design" in JS
