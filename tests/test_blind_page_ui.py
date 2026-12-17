"""Offline checks for the public blind review page (TASK-14-07, FEAT-026): contrast computed from the page's own styles
and the style.css tokens, and the page script run in Node on synthetic payloads. No browser, model, key or network."""

import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
PAGE = (STATIC / "blind_review.html").read_text(encoding="utf-8")
CSS = re.sub(r"/\*.*?\*/", "", re.search(r"<style>(.*?)</style>", PAGE, re.S).group(1), flags=re.S)
SCRIPT = re.search(r"<script>(.*?)</script>", PAGE, re.S).group(1)
SHARED = (STATIC / "style.css").read_text(encoding="utf-8")
TOKENS = dict(re.findall(r"(--[\w-]+):\s*(#\w{6});", SHARED[SHARED.index(":root"):SHARED.index("}")]))
BASE, PHONE = CSS.split("@media (max-width: 700px) {")
DECISIONS = (".btn-scale", ".btn-dscale", ".btn-defer")


def _decl(selector, css=BASE):
    hits = [body for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css) if sel.strip() == selector]
    assert hits, selector
    return {k.strip(): v.strip() for body in hits for k, v in (d.split(":", 1) for d in body.split(";") if ":" in d)}


def _lum(value):
    h = TOKENS[re.search(r"var\((--[\w-]+)\)", value).group(1)].lstrip("#")       # a raw colour fails here: tokens only
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("sel", [s + h for s in DECISIONS for h in ("", ":hover")]
                         + [".timer-badge", ".blind-banner", ".video-item", ".video-item.active", "#review-note"])
def test_text_is_readable_on_its_own_background(sel):
    d = _decl(sel)
    assert _contrast(d["color"], d["background"]) >= 4.5


def test_text_on_the_panel_and_on_hover_is_readable():
    card, mint = "var(--bg-card)", "var(--bg-mint)"
    for sel in (".err", ".done h2", ".portal", ".portal small", "#review-note::placeholder"):
        assert _contrast(_decl(sel)["color"], card) >= 4.5, sel
    for text in ("var(--body)", "var(--heading)"):                       # inherited text, and queue items on hover
        for back in (card, mint, "var(--bg-page)"):
            assert _contrast(text, back) >= 4.5
    assert _decl(".video-item:hover") == {"background": mint}


def test_control_borders_and_the_focus_ring_stand_out():
    for back in ("var(--bg-card)", "var(--bg-mint)", "var(--bg-page)"):
        for line in [_decl(s)["border-color"] for s in DECISIONS + (".video-item.active",)] + [
                _decl("#review-note")["border"], _decl(".video-item")["border"], "var(--focus)"]:
            assert _contrast(line, back) >= 3, (line, back)
    assert "outline" not in CSS                                          # the shared ring is not switched off here


def test_the_three_decisions_look_equally_strong():
    for sel in DECISIONS:
        for state in ("", ":hover"):
            assert set(_decl(sel + state)) <= {"background", "color", "border-color"}        # only the hue differs
    assert _decl(".verdict-actions")["grid-template-columns"] == "repeat(3, minmax(0, 1fr))"
    # the shared rule is more specific: a colour there (also through the `border` shorthand) would override each button's
    assert not {"border", "border-color", "color", "background"} & set(_decl(".verdict-actions button"))
    ratios = [_contrast(_decl(s)["color"], _decl(s)["background"]) for s in DECISIONS]
    assert max(ratios) / min(ratios) < 1.2


def test_one_column_on_a_phone_and_no_motion():
    for sel in (".layout", ".verdict-actions"):
        assert _decl(sel, PHONE)["grid-template-columns"] == "minmax(0, 1fr)"
    assert _decl(".metrics")["grid-template-columns"] == "repeat(auto-fit, minmax(120px, 1fr))"    # 4, 2 or 1 by width
    assert _decl("#card-panel")["overflow-wrap"] == "anywhere"
    assert 'style="' not in PAGE                                         # an inline style would beat the breakpoint
    assert not re.search(r"transition|animation|smooth|autoplay", PAGE)


def test_stylesheet_version_and_hidden_rule():
    assert '<link rel="stylesheet" href="/static/style.css?v=28">' in PAGE
    assert re.search(r"\[hidden\]\s*\{\s*display:\s*none\s*!important", SHARED) and re.search(r"^\.sr \{", SHARED, re.M)


# ---------------------------------------------------------------- the page script in Node

STUB = """
const els = {}, posts = [], focusLog = [];
const unesc = (s) => s.replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
const mk = (id) => ({ id, innerHTML: "", textContent: "", value: "", on: {}, addEventListener(e, f) { this.on[e] = f; },
  querySelectorAll() { return [...this.innerHTML.matchAll(/data-video-id="([^"]*)"/g)].map(m => {
    const b = { dataset: { videoId: unesc(m[1]) }, focus() { document.activeElement = b; focusLog.push(b.dataset.videoId); } }; return b; }); } });
const body = { dataset: {} };
globalThis.document = { body, activeElement: body, getElementById: (id) => els[id] ||= mk(id),
  querySelector: (s) => ({ focus() { focusLog.push(s); } }) };
globalThis.window = { location: { pathname: "/review/blind/tok" } };
globalThis.setInterval = () => 1; globalThis.clearInterval = () => {};
let videos = [], cards = {};
globalThis.fetch = async (u, o) => {
  if (o) { posts.push([u, JSON.parse(o.body)]); return { ok: true }; }
  return { ok: true, json: async () => u.endsWith("/card") ? cards[decodeURIComponent(u.split("/").at(-2))]
    : { videos, reviewer: "Ana", session_id: "s1" } };
};
"""


def _run(tmp_path, code):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    t = tmp_path / "t.js"
    t.write_text(STUB + SCRIPT + "\n(async () => {" + code + "})();", encoding="utf-8")
    p = subprocess.run(["node", str(t)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def _tags(html):
    out = []

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            out.append((tag, dict(attrs)))
    P().feed(html)
    return out


def _card(tmp_path, card):
    return _run(tmp_path, f"renderCard({json.dumps(card)}); console.log(JSON.stringify(els['card-panel'].innerHTML));")


def test_queue_items_are_buttons_that_name_their_state(tmp_path):
    html = _run(tmp_path, """
      state.videos = [{ video_id: "v1", decided: true }, { video_id: "v2" }, { video_id: "v3" }]; state.currentVideoId = "v2";
      renderList(); console.log(JSON.stringify(els["video-list"].innerHTML));""")
    items = [(t, a) for t, a in _tags(html) if "data-video-id" in a]
    assert [(t, a["type"], a["data-video-id"], a.get("aria-current")) for t, a in items] == [
        ("button", "button", "v1", None), ("button", "button", "v2", "true"), ("button", "button", "v3", None)]
    assert html.count("decided</span>") == 1 and html.index("decided</span>") < html.index('"v2"')
    assert '<span aria-hidden="true">✓</span>' in html


def test_focus_survives_a_new_list_and_moves_to_the_next_card_after_a_decision(tmp_path):
    out = _run(tmp_path, """
      const odd = `v"2'`;
      videos = [{ video_id: "v1" }, { video_id: odd }]; cards = { v1: { video_id: "v1" }, [odd]: { video_id: odd } };
      await init();
      const start = [...focusLog];                       // loading the page moves no focus
      document.activeElement = { dataset: { videoId: odd } };
      await selectVideo(odd);
      const kept = focusLog.splice(0);
      document.activeElement = body;                     // the pressed decision button went away with its card
      document.getElementById("review-note").value = " why ";
      await submitDecision("SCALE");
      console.log(JSON.stringify({ start, kept, after: focusLog, posts, current: state.currentVideoId, odd }));""")
    assert out["start"] == [] and out["kept"] == [out["odd"]]
    assert out["after"] == ["#card-panel h2"] and out["current"] == "v1"
    (url, sent), = out["posts"]
    assert url.endswith("/videos/v%222'/decision")
    assert set(sent) == {"verdict", "note", "elapsed_ms"} and (sent["verdict"], sent["note"]) == ("SCALE", "why")


def test_planted_ai_values_are_never_rendered(tmp_path):
    ai = {"verdict": "ZZAI", "score": "ZZAI", "reasons": ["ZZAI"], "model_verdict": "ZZAI"}
    html = _card(tmp_path, {
        "video_id": "v1", "caption": "Hola", "brand": "Marca", "creator": "@ana", "hours_since_post": 50, **ai,
        "score": ai, "features": ai, "explanation": "ZZAI", "spoken_summary": "ZZAI", "prompt_id": "ZZAI", "provider": "ZZAI",
        "injection_flags": [ai], "status": {"scored": "ZZAI"}, "frames": [{"note": "ZZAI", "on_screen_text": "ZZAI"}],
        "metrics": {"raw": {"reach": 5, "verdict": "ZZAI"}, "ai": "ZZAI"}})
    assert "Hola" in html and "ZZAI" not in html
    text = re.sub(r"<[^>]+>", " ", html)
    assert not re.search(r"\b(AI|model|prompt|score|confidence|suggest\w*|recommend\w*)\b", text, re.I)
    assert re.findall(r'placeholder="([^"]*)"', html) == ["Why did you make this scale decision?"]
    assert re.findall(r"submitDecision\('(\w+)'\)\">([^<]+)<", html) == [
        ("SCALE", "SCALE"), ("DO_NOT_SCALE", "DO NOT SCALE"), ("DEFER_TO_HUMAN", "DEFER")]
    assert '<label for="review-note">' in html


def test_hostile_text_is_escaped(tmp_path):
    bad = """v" onfocus="x()' y='<img src=q>&"""
    html = _card(tmp_path, {"video_id": bad, "caption": bad, "brand": bad, "creator": bad, "hours_since_post": bad,
                            "video_url": bad, "captions_url": bad, "metrics": {"raw": {"reach": bad}}})
    tags = _tags(html)
    assert "img" not in [t for t, _ in tags] and not [a for _, a in tags if "onfocus" in a or "y" in a]
    assert [a["src"] for _, a in tags if "src" in a] == [bad, bad]


def test_missing_is_not_zero(tmp_path):
    html = _card(tmp_path, {"video_id": "v1", "hours_since_post": 0,
                            "metrics": {"raw": {"reach": 0, "views": None, "likes": 1200}}})
    assert re.findall(r"<small>(\w+)</small><br><b>([^<]*)</b>", html) == [
        ("Reach", "0"), ("Views", "not available"), ("Likes", "1,200"), ("Comments", "not available")]
    assert "(0h since post)" in html
    html = _card(tmp_path, {"video_id": "v1", "hours_since_post": None, "metrics": None})
    assert html.count("not available") == 5 and "hours since post not available" in html


def test_missing_or_broken_clip_gives_a_plain_message(tmp_path):
    assert "No video clip available." in _card(tmp_path, {"video_id": "v1", "video_url": None})
    out = _run(tmp_path, """
      const video = { outerHTML: "" }, fire = (tagName) => els["card-panel"].on.error({ target: { tagName, closest: () => video } });
      fire("TRACK"); const track = video.outerHTML; fire("SOURCE"); console.log(JSON.stringify([track, video.outerHTML]));""")
    assert out[0] == "" and "No video clip available." in out[1]


def test_a_late_answer_never_puts_a_decision_on_another_video(tmp_path):
    out = _run(tmp_path, """
      const wait = {};
      state.videos = videos = [{ video_id: "slow" }, { video_id: "fast" }, { video_id: "third" }];
      globalThis.fetch = (u, o) => new Promise((ok) => {
        const id = decodeURIComponent(u.split("/").at(-2));
        if (o) posts.push(id);
        wait[(o ? "post " : "card ") + id] = () => ok({ ok: true, json: async () => ({ video_id: id, caption: "caption of " + id }) });
      });
      const a = selectVideo("slow"), b = selectVideo("fast");
      wait["card fast"](); await b; wait["card slow"](); await a;
      const shown = els["card-panel"].innerHTML;
      els["review-note"] = { value: "" };
      const d = submitDecision("SCALE"), c = selectVideo("third");        // opens another video before the save returns
      wait["card third"](); await c; wait["post fast"](); await d;
      console.log(JSON.stringify({ shown, posts, current: state.currentVideoId, decided: state.videos.filter(v => v.decided).map(v => v.video_id) }));""")
    assert "caption of fast" in out["shown"] and "caption of slow" not in out["shown"]
    assert out["posts"] == ["fast"] and out["decided"] == ["fast"] and out["current"] == "third"
