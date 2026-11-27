"""Offline unit and integration tests for campaign recap video generation (FEAT-011)."""

import json
import tempfile
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config, dataset, genmedia, llm, pipeline, recap
from app.main import app


@pytest.fixture
def mock_session_with_p6_4(tmp_path, monkeypatch):
    """Set up an isolated session scored with prompt version P6.4."""
    monkeypatch.setattr(config, "UPLOADS", tmp_path)
    sess_id = "test_recap_session"
    s_dir = tmp_path / sess_id
    s_dir.mkdir(parents=True, exist_ok=True)
    runs_dir = s_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)

    # Copy prompt library if present so pv.get finds custom versions
    real_prompts = Path("uploads/_prompts")
    if real_prompts.is_dir():
        import shutil
        shutil.copytree(real_prompts, tmp_path / "_prompts", dirs_exist_ok=True)

    session_data = {
        "id": sess_id,
        "name": "Test Brand Campaign",
        "llm": {"provider": "anthropic", "model": "claude-sonnet-4-6"},
        "run": {
            "prompt_id": "P6.4",
            "provider": "anthropic",
            "model": "claude-sonnet-4-6",
            "status": "done",
            "scored": 2,
            "videos": 2,
        },
        "form": {
            "campaigns.csv": [
                {
                    "campaign_id": "cmp_test",
                    "brand": "TestBrand",
                    "brand_category": "apparel",
                    "target_countries": "US",
                }
            ],
            "creators.csv": [
                {"creator_id": "cr_1", "handle": "creator1"},
                {"creator_id": "cr_2", "handle": "creator2"},
            ],
            "videos.csv": [
                {
                    "video_id": "vid_001",
                    "creator_id": "cr_1",
                    "campaign_id": "cmp_test",
                    "reach": "10000",
                    "saved": "500",
                    "views": "12000",
                },
                {
                    "video_id": "vid_002",
                    "creator_id": "cr_2",
                    "campaign_id": "cmp_test",
                    "reach": "8000",
                    "saved": "100",
                    "views": "9000",
                },
            ],
            "comments.csv": [],
        },
    }
    (s_dir / "session.json").write_text(json.dumps(session_data), encoding="utf-8")

    # Generate CSVs on disk so ingest loads them
    videos_csv = (
        "video_id,creator_id,campaign_id,reach,saved,views\n"
        "vid_001,cr_1,cmp_test,10000,500,12000\n"
        "vid_002,cr_2,cmp_test,8000,100,9000\n"
    )
    (s_dir / "videos.csv").write_text(videos_csv, encoding="utf-8")
    creators_csv = "creator_id,handle\ncr_1,creator1\ncr_2,creator2\n"
    (s_dir / "creators.csv").write_text(creators_csv, encoding="utf-8")
    campaigns_csv = "campaign_id,brand,brand_category,target_countries\ncmp_test,TestBrand,apparel,US\n"
    (s_dir / "campaigns.csv").write_text(campaigns_csv, encoding="utf-8")

    # Create score files for P6.4 under runs/<video_id>/llm/<model_slug>/score_p6.4.json
    slug = pipeline.llm_slug({"provider": "anthropic", "model": "claude-sonnet-4-6"})
    for vid, score_val, verdict, reasons in [
        ("vid_001", 82, "SCALE", ["Great hook at 0:02", "Clear CTA at 0:15"]),
        ("vid_002", 35, "DO_NOT_SCALE", ["Weak pacing at 0:05"]),
    ]:
        v_dir = runs_dir / vid / "llm" / slug
        v_dir.mkdir(parents=True, exist_ok=True)
        score_data = {
            "score": score_val,
            "verdict": verdict,
            "model_verdict": verdict,
            "reasons": reasons,
            "score_low": score_val - 5,
            "score_high": score_val + 5,
        }
        (v_dir / "score_p6.4.json").write_text(json.dumps(score_data), encoding="utf-8")

    dataset.open_session(sess_id)
    return sess_id


def test_recap_select_with_dynamic_prompt_versions(mock_session_with_p6_4):
    """Verify select() finds scores under P6.4 without raising NotReady."""
    top, dont, scores = recap.select("cmp_test")
    assert top == "vid_001"
    assert dont == "vid_002"
    assert len(scores) == 2
    assert scores["vid_001"]["score"] == 82
    assert scores["vid_001"]["verdict"] == "SCALE"
    assert scores["vid_002"]["score"] == 35
    assert scores["vid_002"]["verdict"] == "DO_NOT_SCALE"


def test_write_script_fallback_and_audio_synthesis():
    """Verify deterministic fallback script and PCM audio synthesis fallback."""
    facts_text = (
        "Brand: TestBrand\n"
        "Brand category: fintech\n"
        "Target countries: EC\n"
        "Videos reviewed in this campaign: 10\n\n"
        "TOP-SCORED VIDEO\n"
        "Creator: @amelinaespinosa\n"
        "Verdict: SCALE\n"
        "Score: 72 out of 100 (plausible range 65 to 79)\n"
        "Reach: 8,820\n"
        "Saves: 2\n"
        "Save rate: 0.02%\n"
        "Share rate: 0.02%\n"
        "Engagement rate: 0.07%\n"
        "<reasons>\n1. Strong demo\n</reasons>\n\n"
        "DO-NOT-SCALE EXAMPLE\n"
        "Creator: @sacanessa\n"
        "Verdict: DO NOT SCALE\n"
        "Score: 38 out of 100 (plausible range 30 to 45)\n"
        "Reach: 1,752\n"
        "Saves: 1\n"
        "Save rate: 0.06%\n"
        "Share rate: 0.06%\n"
        "Engagement rate: 0.17%\n"
        "<reasons>\n1. Unclear audio\n</reasons>"
    )
    sections = ["intro", "top", "dont", "outro"]

    # Test fallback directly
    script = recap._fallback_script(facts_text, sections, "en")
    assert all(s in script for s in sections)
    assert "TestBrand" in script["intro"]
    assert "10" in script["intro"]
    assert "@amelinaespinosa" in script["top"]
    assert "72" in script["top"]
    assert "@sacanessa" in script["dont"]
    assert "38" in script["dont"]

    # Verify zero invented numbers
    allowed = recap._numbers(facts_text)
    invented = recap._numbers(" ".join(script.values())) - allowed
    assert not invented

    # Test audio synthesis fallback
    with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
        wav_path = Path(tmp.name)
        dur, desc = genmedia._generate_fallback_wav(wav_path, script["intro"])
        assert dur > 1.0
        assert "synthetic fallback" in desc
        assert wav_path.exists()
        with wave.open(str(wav_path), "rb") as w:
            assert w.getnchannels() == 1
            assert w.getframerate() == 44100
            assert w.getnframes() > 0


def test_api_campaigns_returns_accurate_scored_counts(mock_session_with_p6_4):
    """Verify GET /api/campaigns reflects the session's run prompt version."""
    client = TestClient(app)
    res = client.get("/api/campaigns")
    assert res.status_code == 200
    campaigns = res.json()
    assert len(campaigns) >= 1
    cmp = next((c for c in campaigns if c["campaign_id"] == "cmp_test"), None)
    assert cmp is not None
    assert cmp["videos"] == 2
    assert cmp["scored"] == 2
    assert cmp["prompt_id"] == "P6.4"


def test_recap_build_end_to_end_offline(mock_session_with_p6_4, monkeypatch):
    """Verify recap.build creates recap.mp4, recap.vtt, chart.png, and recap.json."""
    # Force fallback script by making complete raise an error
    def fake_complete(*args, **kwargs):
        raise RuntimeError("simulated offline mode: no external LLM")

    monkeypatch.setattr(llm, "complete", fake_complete)
    monkeypatch.setattr(genmedia, "speak", lambda text, wav, language="en", style=None:
                        genmedia._generate_fallback_wav(wav, text))          # never a paid TTS call

    meta = recap.build("cmp_test", language="en", force=True)
    assert meta["campaign_id"] == "cmp_test"
    assert meta["prompt_id"] == "P6.4"
    assert meta["top_video"] == "vid_001"
    assert meta["do_not_scale_video"] == "vid_002"

    out_folder = recap.folder("cmp_test", "en")             # one folder per language
    assert (out_folder / "recap.json").is_file()
    assert (out_folder / "recap.mp4").is_file()
    assert (out_folder / "recap.vtt").is_file()
    assert (out_folder / "chart.png").is_file()
    assert (out_folder / "recap.mp4").stat().st_size > 1000

    # Test GET and POST API endpoints
    client = TestClient(app)
    get_res = client.get("/api/campaigns/cmp_test/recap")
    assert get_res.status_code == 200
    payload = get_res.json()
    assert "/artifacts/recaps/cmp_test/en/recap.mp4" in payload["video_url"]
    assert "/artifacts/recaps/cmp_test/en/recap.vtt" in payload["captions_url"]
    assert "/artifacts/recaps/cmp_test/en/chart.png" in payload["chart_url"]


def test_recap_spanish_and_english_live_side_by_side(mock_session_with_p6_4, monkeypatch):
    """The recap language is chosen per build: an English recap is kept next to the Spanish one, never on top
    of it; the API lists both per campaign, serves each by ?language=, and Spanish comes first by default.
    A recap made before the language split (in the campaign folder itself) still shows under its language."""
    monkeypatch.setattr(llm, "complete", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")))
    spoken = []
    monkeypatch.setattr(genmedia, "speak", lambda text, wav, language="en", style=None:
                        (spoken.append(language), genmedia._generate_fallback_wav(wav, text))[1])
    c = TestClient(app)
    r = c.post("/api/campaigns/cmp_test/recap?force=true&language=en")
    assert r.status_code == 200 and r.json()["language"] == "en" and "/cmp_test/en/recap.mp4" in r.json()["video_url"]
    assert set(spoken) == {"en"}
    en_bytes = (recap.folder("cmp_test", "en") / "recap.mp4").read_bytes()
    r = c.post("/api/campaigns/cmp_test/recap?force=true&language=es")
    assert r.status_code == 200 and r.json()["language"] == "es" and "/cmp_test/es/recap.mp4" in r.json()["video_url"]
    assert "es" in spoken
    assert (recap.folder("cmp_test", "en") / "recap.mp4").read_bytes() == en_bytes      # English untouched
    assert recap.load("cmp_test", "es")["language"] == "es" and recap.load("cmp_test", "en")["language"] == "en"
    # without force the cached recap of the asked language comes back, no rebuild
    n = len(spoken)
    assert c.post("/api/campaigns/cmp_test/recap?language=en").json()["language"] == "en" and len(spoken) == n
    cmp = next(x for x in c.get("/api/campaigns").json() if x["campaign_id"] == "cmp_test")
    assert cmp["recaps"]["es"]["language"] == "es" and cmp["recaps"]["en"]["language"] == "en"
    assert cmp["recap"]["language"] == "es"                                              # Spanish first
    assert c.get("/api/campaigns/cmp_test/recap?language=en").json()["language"] == "en"
    assert c.get("/api/campaigns/cmp_test/recap").json()["language"] == "es"
    assert c.post("/api/campaigns/cmp_test/recap?language=fr").status_code == 422
    with pytest.raises(ValueError):
        recap.folder("cmp_test", "../x")
    # a pre-split recap in the campaign folder is shown under the language it was narrated in
    import shutil
    legacy = recap.folder("cmp_test")
    for f in ("recap.json", "recap.mp4", "recap.vtt", "chart.png"):
        shutil.copy(recap.folder("cmp_test", "en") / f, legacy / f)
    shutil.rmtree(recap.folder("cmp_test", "en"))
    p = c.get("/api/campaigns/cmp_test/recap?language=en").json()
    assert p["language"] == "en" and "/artifacts/recaps/cmp_test/recap.mp4" in p["video_url"]
    assert c.get(p["video_url"].split("?")[0]).status_code == 200
