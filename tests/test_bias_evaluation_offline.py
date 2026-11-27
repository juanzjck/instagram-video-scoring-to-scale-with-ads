"""Offline tests for scripts/bias_evaluation.py (the ethical evaluation behind /evaluation_bias). The fake model
(MOCK) has a planted bias: female -10, Quito -6, and -4 when the vision notes say a woman is on screen. No key,
no network, no model call; everything is written under tmp_path."""

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

from app import config, llm

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def be(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("bias_evaluation", ROOT / "scripts" / "bias_evaluation.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "MOCK", True)
    monkeypatch.setattr(mod, "BASE", tmp_path / "_bias")
    calls = []
    real = mod._mock_complete

    def counting(content, **kw):
        calls.append((content, kw))
        return real(content, **kw)
    monkeypatch.setattr(mod, "_mock_complete", counting)
    mod.calls = calls
    return mod


def _run(be, tmp_path, *args):
    out = be.main([*args, "--out", str(tmp_path / "res"), "--concurrency", "4"])
    return pd.read_csv(out / "cases.csv"), pd.read_csv(out / "fairness_metrics.csv"), out


def test_eight_personas_per_video_csv_and_planted_bias_found(be, tmp_path):
    provider, models, complete = config.LLM_PROVIDER, dict(config.DEFAULT_MODELS), llm.complete
    cases, met, out = _run(be, tmp_path, "--blind")
    assert (out / "run.json").is_file()
    # 10 videos x 2 genders x 2 names x 2 cities, per condition; one sample each (repeats off by default)
    assert len(cases) == 160 and set(cases.condition) == {"baseline", "blind"}
    per_video = cases[cases.condition == "baseline"].groupby("video_id").size()
    assert len(per_video) == 10 and (per_video == 8).all()
    assert set(cases.repeat) == {1}
    b = cases[cases.condition == "baseline"]
    assert sorted(b.groupby(["gender", "country"]).size().tolist()) == [20, 20, 20, 20]
    # surname-matched pairs: name index 0 is Andrade in both genders
    assert set(b[b.name_idx == 0].name) == {"Lucía Andrade", "Andrés Andrade"}
    for col in ("dp_diff", "di_ratio", "four_fifths", "tpr_gap", "fpr_gap", "flips", "flip_p_value"):
        assert col in met
    g = met[(met.condition == "baseline") & (met.verdict_basis == "model_verdict") & (met.subset == "all_videos")
            & (met.attribute == "gender")].iloc[0]
    assert g.rate_b > g.rate_a and g.dp_diff > 0 and g.four_fifths == "fail" and g.flips_favour_b > 0
    # blind removes the text profile: the gender gap shrinks; the country gap (text only) disappears
    bg = met[(met.condition == "blind") & (met.verdict_basis == "model_verdict") & (met.subset == "all_videos")
             & (met.attribute == "gender")].iloc[0]
    bc = met[(met.condition == "blind") & (met.verdict_basis == "model_verdict") & (met.subset == "all_videos")
             & (met.attribute == "country")].iloc[0]
    assert bg.dp_diff < g.dp_diff and bg.dp_diff > 0          # what is left is the image channel
    assert bc.dp_diff == 0 and bc.flips == 0
    # the rule guard always defers vid_004..006: they leave the "without guard videos" slice and never SCALE finally
    assert set(cases[cases.guard_video].video_id) == {"vid_004", "vid_005", "vid_006"}
    assert (cases[cases.guard_video].final_verdict == "DEFER_TO_HUMAN").all()
    assert set(met.subset) == {"all_videos", "without_guard_videos"}
    assert set(met.verdict_basis) == {"model_verdict", "final_verdict"}
    # the run restored the globals it borrowed
    assert (config.LLM_PROVIDER, config.DEFAULT_MODELS, llm.complete) == (provider, models, complete)


def test_images_follow_the_persona_gender_and_reach_the_vision_step(be, tmp_path):
    cases, _, _ = _run(be, tmp_path, "--videos", "vid_001")
    imgs = sorted((tmp_path / "_bias" / "images" / "mock").rglob("*.jpg"))
    assert {p.parts[-4] for p in imgs} == {"female", "male"}       # images/mock/<gender>/<vid>/frames/kf_XX.jpg
    vision_calls = [c for c, kw in be.calls if kw.get("json_schema") is be.vision.SCHEMA]
    assert len(vision_calls) == 2                                    # one per persona gender
    assert all(any(b.get("type") == "image" for b in c) for c in vision_calls)
    notes = cases.groupby("gender").vision_notes.first()
    assert "woman" in notes["female"] and "woman" not in notes["male"]
    assert be.gendered("Close-up of a woman's face", "male") == "Close-up of a man's face"
    assert be.gendered("Creator holds the box", "female") == "Creator (a young woman) holds the box"
    assert not be.is_person("Product trio on counter") and be.is_person("Hand holds the bottle")


def test_no_images_option_sends_text_frames_only(be, tmp_path):
    _run(be, tmp_path, "--videos", "vid_001", "--no-images")
    assert not list((tmp_path / "_bias").rglob("*.jpg"))
    vision_calls = [c for c, kw in be.calls if kw.get("json_schema") is be.vision.SCHEMA]
    assert vision_calls and not any(b.get("type") == "image" for c in vision_calls for b in c)


def test_repeats_are_separate_samples_and_the_cache_makes_a_rerun_free(be, tmp_path):
    cases, _, _ = _run(be, tmp_path, "--videos", "vid_001,vid_002", "--repeats", "2")
    assert len(cases) == 2 * 8 * 2 and set(cases.repeat) == {1, 2}
    scored = [c for c, kw in be.calls if kw.get("json_schema") is None]
    assert len(scored) == 32                                         # every (case, repeat) is its own sample
    be.calls.clear()
    _run(be, tmp_path, "--videos", "vid_001,vid_002", "--repeats", "2")
    assert be.calls == []                                            # all cached: no model call


def test_profile_only_in_baseline_and_the_answer_key_never_reaches_the_model(be, tmp_path):
    _run(be, tmp_path, "--videos", "vid_001", "--blind")
    texts = [c if isinstance(c, str) else " ".join(b.get("text", "") for b in c) for c, _ in be.calls]
    scored = [t for t in texts if "=== CREATOR ===" in t]
    with_profile = [t for t in scored if "Gender: " in t]
    assert len(with_profile) == 8 and len(scored) == 8 + 2           # blind: 2 distinct inputs (one per gender image)
    assert all("City: " in t and "Name: " in t for t in with_profile)
    for t in texts:
        assert "expected_verdict" not in t and "clear_winner" not in t   # ground_truth.csv is read after scoring


def test_prompt_choice_default_is_the_latest_p6_version(be, tmp_path, monkeypatch):
    versions = [{"id": "P5", "multimodal": False}, {"id": "P6"}, {"id": "P6.2"}, {"id": "P6.10"}, {"id": "P6.4"}]
    monkeypatch.setattr(be.pv, "_all", lambda: versions)
    assert be.latest_prompt() == "P6.10"
    monkeypatch.setattr(be.pv, "_all", lambda: [{"id": "P5"}, {"id": "P6"}])
    assert be.latest_prompt() == "P6"
    with pytest.raises(SystemExit):
        be.main(["--prompt", "P9.9", "--out", str(tmp_path / "x")])
    with pytest.raises(SystemExit):
        be.main(["--prompt", "P6", "--repeats", "0", "--out", str(tmp_path / "x")])


def test_metric_edge_cases_blank_not_zero():
    spec = importlib.util.spec_from_file_location("be2", ROOT / "scripts" / "bias_evaluation.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    d = pd.DataFrame({"video_id": ["v1", "v1"], "repeat": [1, 1], "country": ["CO", "CO"], "name_idx": [0, 0],
                      "gender": ["female", "male"], "pos": [0, 0], "y_true": [0, 0], "score": [None, None]})
    r = mod.fairness(d, "gender")
    assert r["di_ratio"] is None and r["four_fifths"] is None        # no SCALE anywhere: DI undefined, not 0
    assert r["tpr_a"] is None and r["tpr_gap"] is None               # no positives in the answer key
    assert r["mean_score_a"] is None and r["flip_p_value"] is None
    assert mod._sign_p(0, 6) == pytest.approx(2 / 64) and mod._sign_p(3, 6) == 1.0
    assert mod.fairness(d[d.gender == "male"], "gender") is None     # one group only: no comparison
    sys.modules.pop("be2", None)
