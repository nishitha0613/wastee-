import logging
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.admin_audit_log import AdminAuditLog
from app.models.classification_feedback import ClassificationFeedback, FeedbackReviewStatus
from app.models.collection_request import CollectionRequest, CollectionStatus
from app.models.user import User, UserRole
from app.models.waste_report import WasteReport
from app.schemas.admin import (
    AdminAuditLogResponse,
    AdminFeedbackItemResponse,
    AdminOverviewResponse,
    AdminUserSummary,
    AdminWasteReportResponse,
    CategoryBreakdownItem,
    NeedsAttentionPayload,
    ReviewFeedbackPayload,
    StatusFunnelItem,
    TopLocationItem,
    TrendPoint,
    UpdateUserActivePayload,
    UpdateUserRolePayload,
)
from app.schemas.pagination import PaginatedResponse
from app.schemas.waste_report import DeleteReportResponse
from app.services.storage import BaseStorageService, get_storage_service
from app.utils.audit import record_audit_log
from app.utils.dependencies import get_current_admin

logger = logging.getLogger("app.routers.admin")

router = APIRouter(prefix="/admin", tags=["Admin - Operations & Analytics"])


@router.get("/overview", response_model=AdminOverviewResponse)
def get_admin_overview(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    total_users = db.query(func.count(User.id)).scalar() or 0
    active_users = db.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar() or 0
    total_reports = db.query(func.count(WasteReport.id)).scalar() or 0
    total_requests = db.query(func.count(CollectionRequest.id)).scalar() or 0

    counts = {s.value: 0 for s in CollectionStatus}
    for st, cnt in (
        db.query(CollectionRequest.status, func.count(CollectionRequest.id))
        .group_by(CollectionRequest.status)
        .all()
    ):
        if st in counts:
            counts[st] = cnt

    # Mean time-to-complete (hours)
    completed_reqs = (
        db.query(CollectionRequest.requested_at, CollectionRequest.completed_at)
        .filter(
            CollectionRequest.status == CollectionStatus.COMPLETED.value,
            CollectionRequest.completed_at.isnot(None),
        )
        .all()
    )
    avg_hours = None
    if completed_reqs:
        durations = []
        for req_at, comp_at in completed_reqs:
            if req_at and comp_at:
                r_dt = req_at if req_at.tzinfo else req_at.replace(tzinfo=timezone.utc)
                c_dt = comp_at if comp_at.tzinfo else comp_at.replace(tzinfo=timezone.utc)
                durations.append(max(0.0, (c_dt - r_dt).total_seconds() / 3600.0))
        if durations:
            avg_hours = round(sum(durations) / len(durations), 2)

    low_conf_count = (
        db.query(func.count(WasteReport.id))
        .filter(WasteReport.is_low_confidence.is_(True))
        .scalar()
        or 0
    )
    low_conf_rate = round((low_conf_count / total_reports) * 100.0, 2) if total_reports else 0.0

    # Classification accuracy derived from reviewed feedback vs total reports
    approved_corrections = (
        db.query(func.count(ClassificationFeedback.id))
        .filter(ClassificationFeedback.review_status == FeedbackReviewStatus.APPROVED.value)
        .scalar()
        or 0
    )
    pending_feedback = (
        db.query(func.count(ClassificationFeedback.id))
        .filter(ClassificationFeedback.review_status == FeedbackReviewStatus.PENDING.value)
        .scalar()
        or 0
    )
    classification_accuracy = None
    if total_reports > 0:
        classification_accuracy = round(
            max(0.0, (total_reports - approved_corrections) / total_reports) * 100.0, 2
        )

    latest_requests = (
        db.query(CollectionRequest)
        .order_by(CollectionRequest.requested_at.desc())
        .limit(6)
        .all()
    )
    oldest_submitted = (
        db.query(CollectionRequest)
        .filter(CollectionRequest.status == CollectionStatus.SUBMITTED.value)
        .order_by(CollectionRequest.requested_at.asc())
        .limit(5)
        .all()
    )
    low_conf_reports = (
        db.query(WasteReport)
        .filter(WasteReport.is_low_confidence.is_(True))
        .order_by(WasteReport.created_at.desc())
        .limit(5)
        .all()
    )

    return AdminOverviewResponse(
        total_users=total_users,
        active_users=active_users,
        total_reports=total_reports,
        total_requests=total_requests,
        requests_by_status=counts,
        avg_completion_hours=avg_hours,
        classification_accuracy_from_feedback=classification_accuracy,
        low_confidence_rate=low_conf_rate,
        pending_feedback_count=pending_feedback,
        latest_requests=latest_requests,
        needs_attention=NeedsAttentionPayload(
            oldest_submitted=oldest_submitted,
            low_confidence_reports=low_conf_reports,
        ),
    )


@router.get("/analytics/waste-by-category", response_model=List[CategoryBreakdownItem])
def analytics_waste_by_category(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(WasteReport.waste_type, func.count(WasteReport.id))
        .group_by(WasteReport.waste_type)
        .all()
    )
    total = sum(cnt for _, cnt in rows)
    if total == 0:
        # Fallback to collection requests if no waste reports yet
        rows = (
            db.query(CollectionRequest.waste_type, func.count(CollectionRequest.id))
            .group_by(CollectionRequest.waste_type)
            .all()
        )
        total = sum(cnt for _, cnt in rows)

    result = []
    for wt, cnt in sorted(rows, key=lambda x: -x[1]):
        label = wt or "Other"
        pct = round((cnt / total) * 100.0, 1) if total else 0.0
        result.append(CategoryBreakdownItem(waste_type=label, count=cnt, percentage=pct))
    return result


@router.get("/analytics/trend", response_model=List[TrendPoint])
def analytics_trend(
    period: str = Query("30d", pattern="^(7d|30d|90d)$"),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    days = {"7d": 7, "30d": 30, "90d": 90}[period]
    now = datetime.now(timezone.utc)
    start_dt = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)

    reports_by_day: Counter = Counter()
    for (dt,) in db.query(WasteReport.created_at).filter(WasteReport.created_at >= start_dt).all():
        if dt:
            reports_by_day[dt.strftime("%Y-%m-%d")] += 1

    reqs_by_day: Counter = Counter()
    comp_by_day: Counter = Counter()
    for req_at, st, comp_at in (
        db.query(CollectionRequest.requested_at, CollectionRequest.status, CollectionRequest.completed_at)
        .filter(CollectionRequest.requested_at >= start_dt)
        .all()
    ):
        if req_at:
            reqs_by_day[req_at.strftime("%Y-%m-%d")] += 1
        if st == CollectionStatus.COMPLETED.value and comp_at:
            comp_by_day[comp_at.strftime("%Y-%m-%d")] += 1

    points = []
    for i in range(days):
        day_str = (start_dt + timedelta(days=i)).strftime("%Y-%m-%d")
        points.append(
            TrendPoint(
                date=day_str,
                reports_count=reports_by_day[day_str],
                requests_count=reqs_by_day[day_str],
                completed_count=comp_by_day[day_str],
            )
        )
    return points


@router.get("/analytics/top-locations", response_model=List[TopLocationItem])
def analytics_top_locations(
    limit: int = Query(10, ge=1, le=50),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    reqs = db.query(CollectionRequest).all()
    grouped = defaultdict(list)
    for r in reqs:
        loc_key = (r.location or "Unknown").strip()
        grouped[loc_key].append(r)

    items = []
    for loc, rows in grouped.items():
        pending = sum(
            1 for r in rows
            if r.status in {
                CollectionStatus.SUBMITTED.value,
                CollectionStatus.ACCEPTED.value,
                CollectionStatus.SCHEDULED.value,
                CollectionStatus.COLLECTED.value,
            }
        )
        completed = sum(1 for r in rows if r.status == CollectionStatus.COMPLETED.value)
        top_wt = Counter(r.waste_type for r in rows if r.waste_type).most_common(1)
        items.append(
            TopLocationItem(
                location=loc,
                total_requests=len(rows),
                pending_count=pending,
                completed_count=completed,
                top_waste_type=top_wt[0][0] if top_wt else None,
            )
        )

    items.sort(key=lambda x: (-x.total_requests, x.location))
    return items[:limit]


@router.get("/analytics/status-funnel", response_model=List[StatusFunnelItem])
def analytics_status_funnel(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    counts = {s.value: 0 for s in CollectionStatus}
    for st, cnt in (
        db.query(CollectionRequest.status, func.count(CollectionRequest.id))
        .group_by(CollectionRequest.status)
        .all()
    ):
        if st in counts:
            counts[st] = cnt
    total = sum(counts.values())
    order = [
        CollectionStatus.SUBMITTED.value,
        CollectionStatus.ACCEPTED.value,
        CollectionStatus.SCHEDULED.value,
        CollectionStatus.COLLECTED.value,
        CollectionStatus.COMPLETED.value,
        CollectionStatus.REJECTED.value,
    ]
    return [
        StatusFunnelItem(
            status=st,
            count=counts[st],
            percentage=round((counts[st] / total) * 100.0, 1) if total else 0.0,
        )
        for st in order
    ]


@router.get("/users", response_model=PaginatedResponse[AdminUserSummary])
def list_users(
    search: Optional[str] = Query(None),
    role: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    query = db.query(User)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        query = query.filter(or_(User.name.ilike(pat), User.email.ilike(pat)))
    if role and role.strip():
        query = query.filter(User.role == role.strip().lower())
    if is_active is not None:
        query = query.filter(User.is_active.is_(is_active))

    total = query.count()
    users = query.order_by(User.created_at.desc()).offset((page - 1) * limit).limit(limit).all()

    user_ids = [u.id for u in users]
    rep_counts = {}
    req_counts = {}
    if user_ids:
        rep_counts = dict(
            db.query(WasteReport.user_id, func.count(WasteReport.id))
            .filter(WasteReport.user_id.in_(user_ids))
            .group_by(WasteReport.user_id)
            .all()
        )
        req_counts = dict(
            db.query(CollectionRequest.user_id, func.count(CollectionRequest.id))
            .filter(CollectionRequest.user_id.in_(user_ids))
            .group_by(CollectionRequest.user_id)
            .all()
        )

    items = [
        AdminUserSummary(
            id=u.id,
            name=u.name,
            email=u.email,
            role=u.role,
            is_active=bool(u.is_active),
            created_at=u.created_at,
            reports_count=rep_counts.get(u.id, 0),
            requests_count=req_counts.get(u.id, 0),
        )
        for u in users
    ]
    return PaginatedResponse.create(items=items, page=page, limit=limit, total=total)


@router.patch("/users/{user_id}/role", response_model=AdminUserSummary)
def update_user_role(
    user_id: int,
    payload: UpdateUserRolePayload,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if user.id == current_admin.id and payload.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot demote their own account.",
        )

    old_role = user.role
    user.role = payload.role.value
    record_audit_log(
        db,
        admin_id=current_admin.id,
        action="update_user_role",
        target_type="user",
        target_id=user.id,
        details={"old_role": old_role, "new_role": user.role},
    )
    db.commit()
    db.refresh(user)

    rep_cnt = db.query(func.count(WasteReport.id)).filter(WasteReport.user_id == user.id).scalar() or 0
    req_cnt = db.query(func.count(CollectionRequest.id)).filter(CollectionRequest.user_id == user.id).scalar() or 0
    return AdminUserSummary(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        is_active=bool(user.is_active),
        created_at=user.created_at,
        reports_count=rep_cnt,
        requests_count=req_cnt,
    )


@router.patch("/users/{user_id}/deactivate", response_model=AdminUserSummary)
def update_user_active_status(
    user_id: int,
    payload: Optional[UpdateUserActivePayload] = None,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if user.id == current_admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot deactivate their own account.",
        )

    new_active = payload.is_active if payload is not None else False
    old_active = bool(user.is_active)
    user.is_active = new_active
    record_audit_log(
        db,
        admin_id=current_admin.id,
        action="deactivate_user" if not new_active else "reactivate_user",
        target_type="user",
        target_id=user.id,
        details={"old_is_active": old_active, "new_is_active": new_active},
    )
    db.commit()
    db.refresh(user)

    rep_cnt = db.query(func.count(WasteReport.id)).filter(WasteReport.user_id == user.id).scalar() or 0
    req_cnt = db.query(func.count(CollectionRequest.id)).filter(CollectionRequest.user_id == user.id).scalar() or 0
    return AdminUserSummary(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        is_active=bool(user.is_active),
        created_at=user.created_at,
        reports_count=rep_cnt,
        requests_count=req_cnt,
    )


@router.get("/waste-reports", response_model=PaginatedResponse[AdminWasteReportResponse])
def admin_list_waste_reports(
    waste_type: Optional[str] = Query(None),
    low_confidence: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    query = db.query(WasteReport).join(User, WasteReport.user_id == User.id)
    if waste_type and waste_type.strip():
        query = query.filter(WasteReport.waste_type.ilike(waste_type.strip()))
    if low_confidence is not None:
        query = query.filter(WasteReport.is_low_confidence.is_(low_confidence))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        query = query.filter(
            or_(
                User.name.ilike(pat),
                User.email.ilike(pat),
                WasteReport.waste_type.ilike(pat),
                WasteReport.fine_class.ilike(pat),
            )
        )

    total = query.count()
    items = query.order_by(WasteReport.created_at.desc()).offset((page - 1) * limit).limit(limit).all()
    return PaginatedResponse.create(items=items, page=page, limit=limit, total=total)


@router.delete("/waste-reports/{report_id}", response_model=DeleteReportResponse)
async def admin_delete_waste_report(
    report_id: int,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
    storage: BaseStorageService = Depends(get_storage_service),
):
    report = db.query(WasteReport).filter(WasteReport.id == report_id).first()
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Waste report not found.")

    if report.image_path:
        await storage.delete_image(report.image_path)

    record_audit_log(
        db,
        admin_id=current_admin.id,
        action="delete_waste_report",
        target_type="waste_report",
        target_id=report.id,
        details={"waste_type": report.waste_type, "owner_id": report.user_id},
    )
    db.delete(report)
    db.commit()
    return {"message": "Waste report deleted successfully.", "id": report_id}


@router.get("/feedback", response_model=PaginatedResponse[AdminFeedbackItemResponse])
def admin_list_feedback(
    review_status: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    query = db.query(ClassificationFeedback)
    if review_status and review_status.strip():
        query = query.filter(ClassificationFeedback.review_status == review_status.strip().lower())

    total = query.count()
    rows = (
        query.order_by(ClassificationFeedback.created_at.desc())
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    items = [
        AdminFeedbackItemResponse(
            id=fb.id,
            waste_report_id=fb.waste_report_id,
            user_id=fb.user_id,
            user_email=fb.user.email if fb.user else None,
            image_path=fb.waste_report.image_path if fb.waste_report else None,
            predicted_fine_class=fb.predicted_fine_class,
            predicted_category=fb.predicted_category,
            corrected_fine_class=fb.corrected_fine_class,
            corrected_category=fb.corrected_category,
            notes=fb.notes,
            review_status=fb.review_status,
            reviewed_by_admin=fb.reviewed_by_admin,
            reviewed_at=fb.reviewed_at,
            created_at=fb.created_at,
        )
        for fb in rows
    ]
    return PaginatedResponse.create(items=items, page=page, limit=limit, total=total)


@router.patch("/feedback/{feedback_id}", response_model=AdminFeedbackItemResponse)
def admin_review_feedback(
    feedback_id: int,
    payload: ReviewFeedbackPayload,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    fb = db.query(ClassificationFeedback).filter(ClassificationFeedback.id == feedback_id).first()
    if not fb:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback record not found.")

    fb.review_status = payload.review_status
    fb.reviewed_by_admin = current_admin.id
    fb.reviewed_at = datetime.now(timezone.utc)

    record_audit_log(
        db,
        admin_id=current_admin.id,
        action="review_classification_feedback",
        target_type="classification_feedback",
        target_id=fb.id,
        details={
            "review_status": fb.review_status,
            "corrected_fine_class": fb.corrected_fine_class,
        },
    )
    db.commit()
    db.refresh(fb)

    return AdminFeedbackItemResponse(
        id=fb.id,
        waste_report_id=fb.waste_report_id,
        user_id=fb.user_id,
        user_email=fb.user.email if fb.user else None,
        image_path=fb.waste_report.image_path if fb.waste_report else None,
        predicted_fine_class=fb.predicted_fine_class,
        predicted_category=fb.predicted_category,
        corrected_fine_class=fb.corrected_fine_class,
        corrected_category=fb.corrected_category,
        notes=fb.notes,
        review_status=fb.review_status,
        reviewed_by_admin=fb.reviewed_by_admin,
        reviewed_at=fb.reviewed_at,
        created_at=fb.created_at,
    )


@router.get("/feedback/export")
def admin_export_approved_feedback(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ClassificationFeedback)
        .filter(ClassificationFeedback.review_status == FeedbackReviewStatus.APPROVED.value)
        .order_by(ClassificationFeedback.created_at.desc())
        .all()
    )
    records = [
        {
            "feedback_id": fb.id,
            "waste_report_id": fb.waste_report_id,
            "image_path": fb.waste_report.image_path if fb.waste_report else None,
            "predicted_fine_class": fb.predicted_fine_class,
            "predicted_category": fb.predicted_category,
            "corrected_fine_class": fb.corrected_fine_class,
            "corrected_category": fb.corrected_category,
            "reviewed_at": fb.reviewed_at.isoformat() if fb.reviewed_at else None,
        }
        for fb in rows
    ]
    record_audit_log(
        db,
        admin_id=current_admin.id,
        action="export_approved_feedback",
        target_type="classification_feedback",
        details={"count": len(records)},
    )
    db.commit()
    return {"total": len(records), "records": records}


@router.get("/audit-log", response_model=PaginatedResponse[AdminAuditLogResponse])
def admin_list_audit_log(
    action: Optional[str] = Query(None),
    admin_id: Optional[int] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    query = db.query(AdminAuditLog)
    if action and action.strip():
        query = query.filter(AdminAuditLog.action.ilike(f"%{action.strip()}%"))
    if admin_id is not None:
        query = query.filter(AdminAuditLog.admin_id == admin_id)

    total = query.count()
    rows = (
        query.order_by(AdminAuditLog.created_at.desc())
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    items = [
        AdminAuditLogResponse(
            id=row.id,
            admin_id=row.admin_id,
            admin_email=row.admin.email if row.admin else None,
            action=row.action,
            target_type=row.target_type,
            target_id=row.target_id,
            details=row.details,
            created_at=row.created_at,
        )
        for row in rows
    ]
    return PaginatedResponse.create(items=items, page=page, limit=limit, total=total)
