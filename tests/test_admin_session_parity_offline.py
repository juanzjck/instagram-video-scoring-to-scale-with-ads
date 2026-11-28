"""Offline tests for Admin Superuser Session Lifecycle Parity (TASK-2-04 / FEAT-002).

Runs on a temp uploads/ (conftest isolate_uploads moves config.UPLOADS and everything derived from it), never the
real one; the conftest audit-hook guard fails the test on any write there."""

import io
import pytest
from app import auth, config, dataset, trash

VALID_CAMPAIGN_CSV = b"""campaign_id,brand,brand_category,target_cac,brief,created_at
nike_parity_2026,Nike,Sportswear,25.0,Promote running shoes,2026-09-01T00:00:00
"""

VALID_CREATORS_CSV = b"""creator_id,handle,follower_count,engagement_rate_pct,creator_category,audience_top_gender,audience_top_age,audience_top_country,tone
c_001,@runner_jane,50000,4.2,Fitness,women,25-34,US,motivational
"""

VALID_VIDEOS_CSV = b"""video_id,campaign_id,creator_id,post_url,posted_at,duration_s,hours_since_post,views,reach,likes,comments,shares,saved,total_interactions,avg_watch_time_ms,skip_rate_pct,caption
vid_parity_01,nike_parity_2026,c_001,https://instagram.com/p/123,2026-09-05T12:00:00,30,72,10000,8000,500,50,30,20,600,15000,10.5,Running in the new Nike kicks!
vid_parity_02,nike_parity_2026,c_001,https://instagram.com/p/124,2026-09-05T12:00:00,30,72,12000,8500,600,60,35,25,720,14000,11.0,Another run in Nike kicks!
"""


def test_admin_cross_tenant_session_execution(brand_nike_client, admin_client):
    # Nike uploads a session
    files = [
        ("files", ("campaigns.csv", io.BytesIO(VALID_CAMPAIGN_CSV), "text/csv")),
        ("files", ("creators.csv", io.BytesIO(VALID_CREATORS_CSV), "text/csv")),
        ("files", ("videos.csv", io.BytesIO(VALID_VIDEOS_CSV), "text/csv")),
    ]
    up = brand_nike_client.post("/api/sessions/upload", files=files, data={"name": "Nike Parity Campaign"})
    assert up.status_code == 200
    sess_id = up.json()["session_id"]

    # Admin lists sessions - must see Nike's session
    s_list = admin_client.get("/api/sessions")
    assert s_list.status_code == 200
    all_sessions = s_list.json()
    assert any(s["id"] == sess_id for s in all_sessions)

    # Admin opens Nike's session
    op = admin_client.post(f"/api/sessions/{sess_id}/open")
    assert op.status_code == 200

    # Admin lists videos
    vids = admin_client.get("/api/videos")
    assert vids.status_code == 200
    assert any(v["video_id"] == "vid_parity_01" for v in vids.json())

    # Admin gets card
    card = admin_client.get("/api/videos/vid_parity_01/card")
    assert card.status_code == 200

    # Admin can record manual decision
    dec = admin_client.post("/api/videos/vid_parity_01/decision", json={
        "action": "scale",
        "reviewer": "admin_reviewer",
        "note": "Superuser approved scale"
    })
    assert dec.status_code == 200
    assert dec.json()["human_verdict"] == "SCALE"


def test_admin_can_create_session_with_brand_attribution(admin_client, brand_adidas_client, brand_nike_client):
    # Admin uploads dataset on behalf of Adidas
    files = [
        ("files", ("campaigns.csv", io.BytesIO(b"""campaign_id,brand,brand_category,target_cac,brief,created_at
adidas_attr_2026,Adidas,Sportswear,30.0,Promote soccer boots,2026-09-01T00:00:00
"""), "text/csv")),
        ("files", ("creators.csv", io.BytesIO(VALID_CREATORS_CSV), "text/csv")),
        ("files", ("videos.csv", io.BytesIO(b"""video_id,campaign_id,creator_id,post_url,posted_at,duration_s,hours_since_post,views,reach,likes,comments,shares,saved,total_interactions,avg_watch_time_ms,skip_rate_pct,caption
vid_attr_01,adidas_attr_2026,c_001,https://instagram.com/p/999,2026-09-05T12:00:00,30,72,12000,9000,600,60,40,25,725,16000,8.5,Adidas kicks!
vid_attr_02,adidas_attr_2026,c_001,https://instagram.com/p/998,2026-09-05T12:00:00,30,72,13000,9500,650,65,45,30,790,15000,9.0,More Adidas kicks!
"""), "text/csv")),
    ]
    res = admin_client.post("/api/sessions/upload", files=files, data={
        "name": "Adidas Assigned Session",
        "brand_owner_id": "user_adidas"
    })
    assert res.status_code == 200
    sess_id = res.json()["session_id"]
    assert res.json()["owner_id"] == "user_adidas"

    # Adidas opens the session successfully
    ad_open = brand_adidas_client.post(f"/api/sessions/{sess_id}/open")
    assert ad_open.status_code == 200

    # Nike cannot access Adidas session
    nike_open = brand_nike_client.post(f"/api/sessions/{sess_id}/open")
    assert nike_open.status_code == 403


def test_admin_copy_and_delete_brand_session(admin_client, brand_nike_client):
    files = [
        ("files", ("campaigns.csv", io.BytesIO(VALID_CAMPAIGN_CSV), "text/csv")),
        ("files", ("creators.csv", io.BytesIO(VALID_CREATORS_CSV), "text/csv")),
        ("files", ("videos.csv", io.BytesIO(VALID_VIDEOS_CSV), "text/csv")),
    ]
    up = brand_nike_client.post("/api/sessions/upload", files=files, data={"name": "Nike Copy Target"})
    sess_id = up.json()["session_id"]

    # Admin copies it
    cp = admin_client.post(f"/api/sessions/{sess_id}/copy")
    assert cp.status_code == 200
    new_sess_id = cp.json()["id"]

    # Admin deletes copy
    del_res = admin_client.delete(f"/api/sessions/{new_sess_id}")
    assert del_res.status_code == 200
    # FEAT-017: the delete is soft, the copy now sits in the trash instead of being removed
    assert not (config.UPLOADS / new_sess_id).exists()
    entry = next(m for m in trash.entries() if [i["id"] for i in m["items"]] == [new_sess_id])
    assert (trash.root() / entry["eid"] / "sessions" / new_sess_id / "session.json").is_file()
    assert entry["deleted_by"]["role"] == "admin"
