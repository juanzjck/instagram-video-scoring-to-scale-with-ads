"""Offline checks for the shared bento grid and accessibility base (FEAT-026, TASK-14-02). The UI is static, so the
rules are read from style.css and the contrast is computed from its tokens. No browser, model, key or network."""

import re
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
