"""Tests for Admin Operations API, Analytics, User Management, Feedback Review, CSV Export, and Audit Log."""
from datetime import datetime, timezone
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.admin_audit_log import AdminAuditLog
from app.models.classification_feedback import ClassificationFeedback
from app.models.collection_request import CollectionRequest, CollectionStatus
from app.models.waste_report import WasteReport


def test_admin_endpoints_require_admin_role(client: TestClient, normal_user):
    endpoints = [
        ("GET", "/api/admin/overview"),
        ("GET", "/api/admin/analytics/waste-by-category"),
        ("GET", "/api/admin/analytics/trend?period=30d"),
        ("GET", "/api/admin/analytics/top-locations"),
        ("GET", "/api/admin/analytics/status-funnel"),
        ("GET", "/api/admin/users"),
        ("GET", "/api/admin/waste-reports"),
        ("GET", "/api/admin/feedback"),
        ("GET", "/api/admin/audit-log"),
        ("GET", "/api/admin/collection-requests/export.csv"),
    ]
    for method, url in endpoints:
        r_unauth = client.request(method, url)
        assert r_unauth.status_code == 401, f"{url} allowed unauthenticated"
        r_user = client.request(method, url, headers=normal_user["headers"])
        assert r_user.status_code == 403, f"{url} allowed regular user"


def test_admin_overview_and_analytics(client: TestClient, db_session: Session, normal_user, admin_user):
    uid = normal_user["user"].id
    rep = WasteReport(
        user_id=uid,
        image_path="/uploads/a.jpg",
        waste_type="Plastic",
        fine_class="plastic_bottle_pet",
        india_bin="Dry Recyclable (Blue Bin)",
        confidence=0.92,
        is_low_confidence=False,
        disposal_guidance="{}",
    )
    rep_low = WasteReport(
        user_id=uid,
        image_path="/uploads/b.jpg",
        waste_type="Other",
        fine_class="mixed_unidentifiable",
        india_bin="Verification Required",
        confidence=0.41,
        is_low_confidence=True,
        disposal_guidance="{}",
    )
    db_session.add_all([rep, rep_low])
    db_session.flush()

    now = datetime.now(timezone.utc)
    reqs = [
        CollectionRequest(
            user_id=uid,
            waste_report_id=rep.id,
            waste_type="Plastic",
            location="Indiranagar",
            lat=12.9784,
            lng=77.6408,
            status=CollectionStatus.COMPLETED.value,
            requested_at=now,
            completed_at=now,
        ),
        CollectionRequest(
            user_id=uid,
            waste_type="E-Waste",
            location="Koramangala",
            status=CollectionStatus.SUBMITTED.value,
        ),
    ]
    db_session.add_all(reqs)
    db_session.commit()

    ov = client.get("/api/admin/overview", headers=admin_user["headers"])
    assert ov.status_code == 200
    data = ov.json()
    assert data["total_reports"] == 2
    assert data["total_requests"] == 2
    assert data["low_confidence_rate"] == 50.0
    assert data["requests_by_status"]["completed"] == 1
    assert data["requests_by_status"]["submitted"] == 1
    assert len(data["needs_attention"]["oldest_submitted"]) == 1
    assert len(data["needs_attention"]["low_confidence_reports"]) == 1

    cat = client.get("/api/admin/analytics/waste-by-category", headers=admin_user["headers"])
    assert cat.status_code == 200
    assert len(cat.json()) >= 2

    trend = client.get("/api/admin/analytics/trend?period=7d", headers=admin_user["headers"])
    assert trend.status_code == 200
    assert len(trend.json()) == 7

    locs = client.get("/api/admin/analytics/top-locations", headers=admin_user["headers"])
    assert locs.status_code == 200
    assert len(locs.json()) == 2

    funnel = client.get("/api/admin/analytics/status-funnel", headers=admin_user["headers"])
    assert funnel.status_code == 200
    assert len(funnel.json()) == 6


def test_admin_user_management_deactivation_and_audit_log(
    client: TestClient, db_session: Session, normal_user, admin_user
):
    uid = normal_user["user"].id

    r_list = client.get("/api/admin/users?search=regular", headers=admin_user["headers"])
    assert r_list.status_code == 200
    assert r_list.json()["total"] == 1

    # Promote user to admin
    r_role = client.patch(
        f"/api/admin/users/{uid}/role",
        json={"role": "admin"},
        headers=admin_user["headers"],
    )
    assert r_role.status_code == 200
    assert r_role.json()["role"] == "admin"

    # Demote back to user
    r_demote = client.patch(
        f"/api/admin/users/{uid}/role",
        json={"role": "user"},
        headers=admin_user["headers"],
    )
    assert r_demote.status_code == 200
    assert r_demote.json()["role"] == "user"

    # Deactivate user -> blocks both existing JWT and login
    r_deact = client.patch(
        f"/api/admin/users/{uid}/deactivate",
        json={"is_active": False},
        headers=admin_user["headers"],
    )
    assert r_deact.status_code == 200
    assert r_deact.json()["is_active"] is False

    r_me = client.get("/api/auth/me", headers=normal_user["headers"])
    assert r_me.status_code == 401

    r_login = client.post(
        "/api/auth/login",
        json={"email": normal_user["user"].email, "password": "Password123!"},
    )
    assert r_login.status_code == 403

    # Self-deactivation forbidden
    r_self = client.patch(
        f"/api/admin/users/{admin_user['user'].id}/deactivate",
        json={"is_active": False},
        headers=admin_user["headers"],
    )
    assert r_self.status_code == 400

    # Verify audit log recorded mutations
    logs = db_session.query(AdminAuditLog).all()
    actions = {l.action for l in logs}
    assert "update_user_role" in actions
    assert "deactivate_user" in actions

    r_audit = client.get("/api/admin/audit-log", headers=admin_user["headers"])
    assert r_audit.status_code == 200
    assert r_audit.json()["total"] >= 3


def test_admin_feedback_review_and_csv_export(
    client: TestClient, db_session: Session, normal_user, admin_user
):
    uid = normal_user["user"].id
    rep = WasteReport(
        user_id=uid,
        image_path="/uploads/fb.jpg",
        waste_type="Other",
        fine_class="mixed_unidentifiable",
        confidence=0.45,
        is_low_confidence=True,
        disposal_guidance="{}",
    )
    db_session.add(rep)
    db_session.flush()

    fb_res = client.post(
        f"/api/waste/reports/{rep.id}/feedback",
        json={"corrected_fine_class": "battery_household", "notes": "It is an AA battery"},
        headers=normal_user["headers"],
    )
    assert fb_res.status_code == 201
    fb_id = fb_res.json()["id"]
    assert fb_res.json()["corrected_category"] == "Hazardous"

    list_fb = client.get("/api/admin/feedback?review_status=pending", headers=admin_user["headers"])
    assert list_fb.status_code == 200
    assert list_fb.json()["total"] == 1

    approve = client.patch(
        f"/api/admin/feedback/{fb_id}",
        json={"review_status": "approved"},
        headers=admin_user["headers"],
    )
    assert approve.status_code == 200
    assert approve.json()["review_status"] == "approved"

    exp_fb = client.get("/api/admin/feedback/export", headers=admin_user["headers"])
    assert exp_fb.status_code == 200
    assert exp_fb.json()["total"] == 1

    # Collection request with lat/lng & CSV export
    cr_res = client.post(
        "/api/collection-requests",
        json={
            "waste_report_id": rep.id,
            "waste_type": "Plastic",
            "location": "MG Road Bengaluru",
            "lat": 12.9756,
            "lng": 77.6066,
        },
        headers=normal_user["headers"],
    )
    assert cr_res.status_code == 201
    assert cr_res.json()["lat"] == 12.9756

    csv_res = client.get(
        "/api/admin/collection-requests/export.csv?status=submitted",
        headers=admin_user["headers"],
    )
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "MG Road Bengaluru" in csv_res.text
