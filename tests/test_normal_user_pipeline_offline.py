"""Offline tests for Normal (Brand) User Dataset Upload and Pipeline Execution (TASK-2-02, TASK-2-03 / FEAT-005).

Runs on a temp uploads/ (conftest isolate_uploads moves config.UPLOADS and everything derived from it), never the
real one; the conftest audit-hook guard fails the test on any write there."""

import io
import pytest
from app import auth, config, dataset, prompt_versions as pv

VALID_CAMPAIGN_CSV = b"""campaign_id,brand,brand_category,target_cac,brief,created_at
nike_fall_2026,Nike,Sportswear,25.0,Promote running shoes,2026-09-01T00:00:00
"""

VALID_CREATORS_CSV = b"""creator_id,handle,follower_count,engagement_rate_pct,creator_category,audience_top_gender,audience_top_age,audience_top_country,tone
c_001,@runner_jane,50000,4.2,Fitness,women,25-34,US,motivational
"""

VALID_VIDEOS_CSV = b"""video_id,campaign_id,creator_id,post_url,posted_at,duration_s,hours_since_post,views,reach,likes,comments,shares,saved,total_interactions,avg_watch_time_ms,skip_rate_pct,caption
vid_test_01,nike_fall_2026,c_001,https://instagram.com/p/123,2026-09-05T12:00:00,30,72,10000,8000,500,50,30,20,600,15000,10.5,Running in the new Nike kicks!
vid_test_02,nike_fall_2026,c_001,https://instagram.com/p/124,2026-09-05T12:00:00,30,72,12000,8500,600,60,35,25,720,14000,11.0,Another great run in Nike kicks!
"""

INVALID_VIDEOS_CSV = b"""video_id,campaign_id,creator_id,caption,skip_rate_pct
vid_test_01,nike_fall_2026,c_001,Missing required fields,not_a_number
"""


def test_brand_upload_dataset_inherits_production_prompt(brand_nike_client, admin_client):
    # Admin ensures production prompt is P6
    admin_client.post("/api/prompts/production", json={"id": "P6"})

    files = [
        ("files", ("campaigns.csv", io.BytesIO(VALID_CAMPAIGN_CSV), "text/csv")),
        ("files", ("creators.csv", io.BytesIO(VALID_CREATORS_CSV), "text/csv")),
        ("files", ("videos.csv", io.BytesIO(VALID_VIDEOS_CSV), "text/csv")),
    ]
    res = brand_nike_client.post("/api/sessions/upload", files=files, data={"name": "Nike Test Campaign"})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["name"] == "Nike Test Campaign"
    assert data["owner_id"] == "user_nike"
    assert data["prompts"]["active"] == "P6"


def test_upload_dataset_schema_validation_422(brand_nike_client):
    # Upload missing required columns or invalid CSV
    files = [
        ("files", ("campaigns.csv", io.BytesIO(VALID_CAMPAIGN_CSV), "text/csv")),
        ("files", ("creators.csv", io.BytesIO(VALID_CREATORS_CSV), "text/csv")),
        ("files", ("videos.csv", io.BytesIO(INVALID_VIDEOS_CSV), "text/csv")),
    ]
    res = brand_nike_client.post("/api/sessions/upload", files=files)
    assert res.status_code == 422
    assert "errors" in res.json().get("detail", {}) or "errors" in res.json()


def test_blank_is_not_zero_in_uploaded_dataset(brand_nike_client):
    # CSV with missing/empty numeric columns (reach, views, likes blank)
    videos_with_blanks = b"""video_id,campaign_id,creator_id,post_url,posted_at,duration_s,hours_since_post,views,reach,likes,comments,shares,saved,total_interactions,avg_watch_time_ms,skip_rate_pct,caption
vid_blank_01,nike_fall_2026,c_001,https://instagram.com/p/456,2026-09-05T12:00:00,30,72,,,,,20,,20,15000,10.5,Great shoes
vid_blank_02,nike_fall_2026,c_001,https://instagram.com/p/457,2026-09-05T12:00:00,30,72,12000,8500,600,60,35,25,720,14000,11.0,More shoes
"""
    files = [
        ("files", ("campaigns.csv", io.BytesIO(VALID_CAMPAIGN_CSV), "text/csv")),
        ("files", ("creators.csv", io.BytesIO(VALID_CREATORS_CSV), "text/csv")),
        ("files", ("videos.csv", io.BytesIO(videos_with_blanks), "text/csv")),
    ]
    res = brand_nike_client.post("/api/sessions/upload", files=files, data={"name": "Blank Test"})
    assert res.status_code == 200, res.text

    # Read current session form rows
    cur = dataset.current_session()
    v_rows = cur["form"]["videos.csv"]
    v0 = next(r for r in v_rows if r["video_id"] == "vid_blank_01")
    # Reach, views, likes should be empty or None, never 0
    assert v0.get("reach") in ("", None)
    assert v0.get("views") in ("", None)
    assert v0.get("likes") in ("", None)


def test_single_video_session_rejected_422(brand_nike_client):
    """Verify upload with fewer than 2 videos is rejected with 422 error."""
    single_video_csv = b"""video_id,campaign_id,creator_id,post_url,posted_at,duration_s,hours_since_post,views,reach,likes,comments,shares,saved,total_interactions,avg_watch_time_ms,skip_rate_pct,caption
vid_solo_01,nike_fall_2026,c_001,https://instagram.com/p/123,2026-09-05T12:00:00,30,72,10000,8000,500,50,30,20,600,15000,10.5,Solo video
"""
    files = [
        ("files", ("campaigns.csv", io.BytesIO(VALID_CAMPAIGN_CSV), "text/csv")),
        ("files", ("creators.csv", io.BytesIO(VALID_CREATORS_CSV), "text/csv")),
        ("files", ("videos.csv", io.BytesIO(single_video_csv), "text/csv")),
    ]
    res = brand_nike_client.post("/api/sessions/upload", files=files, data={"name": "Solo Test"})
    assert res.status_code == 422
    err_text = str(res.json())
    assert "at least 2 videos" in err_text


def test_normal_user_executes_pipeline_with_admin_prompt(brand_nike_client, admin_client):
    # Ensure production prompt is P6
    admin_client.post("/api/prompts/production", json={"id": "P6"})

    # Upload session for Nike
    files = [
        ("files", ("campaigns.csv", io.BytesIO(VALID_CAMPAIGN_CSV), "text/csv")),
        ("files", ("creators.csv", io.BytesIO(VALID_CREATORS_CSV), "text/csv")),
        ("files", ("videos.csv", io.BytesIO(VALID_VIDEOS_CSV), "text/csv")),
    ]
    up_res = brand_nike_client.post("/api/sessions/upload", files=files, data={"name": "Nike Pipeline Run"})
    assert up_res.status_code == 200

    # Brand user lists videos - prompt_id must be P6 (the admin mandated prompt)
    v_res = brand_nike_client.get("/api/videos")
    assert v_res.status_code == 200
    videos = v_res.json()
    assert len(videos) >= 1
    assert videos[0]["prompt_id"] == "P6"


def test_normal_user_prompt_override_forbidden(brand_nike_client):
    # Nike has its own session open (each test starts with a clean temp uploads/, nothing left by earlier tests)
    files = [
        ("files", ("campaigns.csv", io.BytesIO(VALID_CAMPAIGN_CSV), "text/csv")),
        ("files", ("creators.csv", io.BytesIO(VALID_CREATORS_CSV), "text/csv")),
        ("files", ("videos.csv", io.BytesIO(VALID_VIDEOS_CSV), "text/csv")),
    ]
    assert brand_nike_client.post("/api/sessions/upload", files=files, data={"name": "Nike Override"}).status_code == 200

    # Brand user attempting to pass custom prompt parameter
    res = brand_nike_client.post("/api/videos/vid_test_01/process?prompt=P5")
    assert res.status_code == 403
    assert "Forbidden" in res.json().get("detail", "")

    # Also forbidden on process-all
    p_all = brand_nike_client.post("/api/process-all?prompt=P5")
    assert p_all.status_code == 403


def test_cross_tenant_pipeline_execution_forbidden(brand_nike_client, brand_adidas_client):
    # Nike creates a session
    files = [
        ("files", ("campaigns.csv", io.BytesIO(VALID_CAMPAIGN_CSV), "text/csv")),
        ("files", ("creators.csv", io.BytesIO(VALID_CREATORS_CSV), "text/csv")),
        ("files", ("videos.csv", io.BytesIO(VALID_VIDEOS_CSV), "text/csv")),
    ]
    up = brand_nike_client.post("/api/sessions/upload", files=files, data={"name": "Nike Private Session"})
    assert up.status_code == 200

    # Adidas user tries to access /api/videos or process on active Nike session
    res = brand_adidas_client.get("/api/videos")
    assert res.status_code == 403
    assert "belongs to another brand" in res.json().get("detail", "")

    # Adidas user tries to process a video in Nike session
    res_proc = brand_adidas_client.post("/api/videos/vid_test_01/process")
    assert res_proc.status_code == 403

    # Adidas user tries to view review card in Nike session
    res_card = brand_adidas_client.get("/api/videos/vid_test_01/card")
    assert res_card.status_code == 403

