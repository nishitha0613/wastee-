import csv
import io
import logging
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.models.collection_request import CollectionRequest, CollectionStatus
from app.schemas.pagination import PaginatedResponse
from app.schemas.collection_request import (
    AdminCollectionRequestResponse,
    ScheduleRequestPayload,
    RejectRequestPayload,
    CollectionStatsResponse,
)
from app.utils.audit import record_audit_log
from app.utils.dependencies import get_current_admin

logger = logging.getLogger("app.routers.admin_collection")

router = APIRouter(
    prefix="/admin/collection-requests",
    tags=["Admin - Collection Management"],
)

ALLOWED_TRANSITIONS = {
    CollectionStatus.SUBMITTED.value: [
        CollectionStatus.ACCEPTED.value,
        CollectionStatus.REJECTED.value,
    ],
    CollectionStatus.ACCEPTED.value: [
        CollectionStatus.SCHEDULED.value,
    ],
    CollectionStatus.SCHEDULED.value: [
        CollectionStatus.COLLECTED.value,
    ],
    CollectionStatus.COLLECTED.value: [
        CollectionStatus.COMPLETED.value,
    ],
    CollectionStatus.COMPLETED.value: [],
    CollectionStatus.REJECTED.value: [],
}


def validate_status_transition(current_status: str, target_status: str) -> None:
    allowed = ALLOWED_TRANSITIONS.get(current_status, [])
    if target_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Invalid status transition from '{current_status}' to '{target_status}'. "
                f"Allowed target states: {allowed if allowed else 'None (Terminal state)'}."
            ),
        )


def parse_date_param(param: Optional[str], param_name: str) -> Optional[datetime]:
    if not param or not str(param).strip():
        return None
    val = str(param).strip().replace(" ", "+")
    try:
        if val.endswith("Z"):
            val = val[:-1] + "+00:00"
        return datetime.fromisoformat(val)
    except Exception:
        try:
            return datetime.strptime(val, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid date format for '{param_name}': '{param}'. Expected ISO-8601 or YYYY-MM-DD.",
            )


def _apply_collection_filters(
    query,
    status_filter: Optional[str],
    waste_type: Optional[str],
    raw_from: Optional[str],
    raw_to: Optional[str],
    search: Optional[str],
):
    if status_filter and status_filter.strip():
        query = query.filter(CollectionRequest.status == status_filter.strip().lower())

    if waste_type and waste_type.strip():
        query = query.filter(CollectionRequest.waste_type.ilike(waste_type.strip()))

    dt_from = parse_date_param(raw_from, "from_date")
    dt_to = parse_date_param(raw_to, "to_date")
    if dt_from:
        query = query.filter(CollectionRequest.requested_at >= dt_from)
    if dt_to:
        query = query.filter(CollectionRequest.requested_at <= dt_to)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                User.name.ilike(pattern),
                User.email.ilike(pattern),
                CollectionRequest.waste_type.ilike(pattern),
                CollectionRequest.location.ilike(pattern),
            )
        )
    return query


@router.get(
    "/stats",
    response_model=CollectionStatsResponse,
    summary="Get collection request counts by status",
)
def get_collection_statistics(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    counts = {s.value: 0 for s in CollectionStatus}
    rows = (
        db.query(CollectionRequest.status, func.count(CollectionRequest.id))
        .group_by(CollectionRequest.status)
        .all()
    )
    for st, cnt in rows:
        if st in counts:
            counts[st] = cnt

    counts["total"] = sum(counts.values())
    return CollectionStatsResponse(**counts)


@router.get(
    "/export.csv",
    summary="Export filtered collection requests as CSV",
)
def export_collection_requests_csv(
    status_filter: Optional[str] = Query(None, alias="status"),
    waste_type: Optional[str] = Query(None),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    query = db.query(CollectionRequest).join(User, CollectionRequest.user_id == User.id)
    query = _apply_collection_filters(query, status_filter, waste_type, from_date, to_date, search)
    rows = query.order_by(CollectionRequest.requested_at.desc()).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "id",
        "citizen_name",
        "citizen_email",
        "waste_type",
        "quantity",
        "location",
        "lat",
        "lng",
        "status",
        "requested_at",
        "scheduled_date",
        "completed_at",
        "rejection_reason",
        "additional_notes",
    ])
    for r in rows:
        writer.writerow([
            r.id,
            r.user.name if r.user else "",
            r.user.email if r.user else "",
            r.waste_type,
            r.quantity or "",
            r.location,
            r.lat if r.lat is not None else "",
            r.lng if r.lng is not None else "",
            r.status,
            r.requested_at.isoformat() if r.requested_at else "",
            r.scheduled_date.isoformat() if r.scheduled_date else "",
            r.completed_at.isoformat() if r.completed_at else "",
            r.rejection_reason or "",
            r.additional_notes or "",
        ])

    record_audit_log(
        db,
        admin_id=current_admin.id,
        action="export_collection_requests_csv",
        target_type="collection_request",
        details={"count": len(rows), "status": status_filter, "waste_type": waste_type},
    )
    db.commit()

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=ecocycle_collection_requests.csv"},
    )


@router.get(
    "",
    response_model=PaginatedResponse[AdminCollectionRequestResponse],
    summary="List all collection requests with search, filter, and pagination",
)
def list_all_collection_requests(
    status_filter: Optional[str] = Query(None, alias="status"),
    waste_type: Optional[str] = Query(None),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None, include_in_schema=False),
    end_date: Optional[str] = Query(None, include_in_schema=False),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    query = db.query(CollectionRequest).join(User, CollectionRequest.user_id == User.id)
    query = _apply_collection_filters(
        query,
        status_filter,
        waste_type,
        from_date or start_date,
        to_date or end_date,
        search,
    )

    total = query.count()
    offset = (page - 1) * limit
    items = query.order_by(CollectionRequest.requested_at.desc()).offset(offset).limit(limit).all()
    return PaginatedResponse.create(items=items, page=page, limit=limit, total=total)


@router.get(
    "/{request_id}",
    response_model=AdminCollectionRequestResponse,
    summary="Get detailed collection request by ID",
)
def get_admin_collection_request(
    request_id: int,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    req = db.query(CollectionRequest).filter(CollectionRequest.id == request_id).first()
    if not req:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Collection request not found.",
        )
    return req


@router.patch(
    "/{request_id}/accept",
    response_model=AdminCollectionRequestResponse,
    summary="Accept a submitted collection request",
)
def accept_collection_request(
    request_id: int,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    req = db.query(CollectionRequest).filter(CollectionRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Collection request not found.")

    validate_status_transition(req.status, CollectionStatus.ACCEPTED.value)

    req.status = CollectionStatus.ACCEPTED.value
    req.assigned_to = current_admin.id
    record_audit_log(
        db,
        admin_id=current_admin.id,
        action="accept_collection_request",
        target_type="collection_request",
        target_id=req.id,
    )
    db.commit()
    db.refresh(req)
    return req


@router.patch(
    "/{request_id}/reject",
    response_model=AdminCollectionRequestResponse,
    summary="Reject a collection request",
)
def reject_collection_request(
    request_id: int,
    payload: Optional[RejectRequestPayload] = None,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    req = db.query(CollectionRequest).filter(CollectionRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Collection request not found.")

    validate_status_transition(req.status, CollectionStatus.REJECTED.value)

    req.status = CollectionStatus.REJECTED.value
    req.assigned_to = current_admin.id
    if payload and payload.reason:
        req.rejection_reason = payload.reason.strip()

    record_audit_log(
        db,
        admin_id=current_admin.id,
        action="reject_collection_request",
        target_type="collection_request",
        target_id=req.id,
        details={"reason": req.rejection_reason},
    )
    db.commit()
    db.refresh(req)
    return req


@router.patch(
    "/{request_id}/schedule",
    response_model=AdminCollectionRequestResponse,
    summary="Schedule an accepted collection request",
)
def schedule_collection_request(
    request_id: int,
    payload: ScheduleRequestPayload,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    req = db.query(CollectionRequest).filter(CollectionRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Collection request not found.")

    validate_status_transition(req.status, CollectionStatus.SCHEDULED.value)

    req.status = CollectionStatus.SCHEDULED.value
    req.scheduled_date = payload.scheduled_date
    req.assigned_to = current_admin.id
    record_audit_log(
        db,
        admin_id=current_admin.id,
        action="schedule_collection_request",
        target_type="collection_request",
        target_id=req.id,
        details={"scheduled_date": payload.scheduled_date.isoformat()},
    )
    db.commit()
    db.refresh(req)
    return req


@router.patch(
    "/{request_id}/collect",
    response_model=AdminCollectionRequestResponse,
    summary="Mark collection request as collected",
)
def mark_collection_as_collected(
    request_id: int,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    req = db.query(CollectionRequest).filter(CollectionRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Collection request not found.")

    validate_status_transition(req.status, CollectionStatus.COLLECTED.value)

    req.status = CollectionStatus.COLLECTED.value
    record_audit_log(
        db,
        admin_id=current_admin.id,
        action="collect_collection_request",
        target_type="collection_request",
        target_id=req.id,
    )
    db.commit()
    db.refresh(req)
    return req


@router.patch(
    "/{request_id}/complete",
    response_model=AdminCollectionRequestResponse,
    summary="Mark collection request as completed",
)
def complete_collection_request(
    request_id: int,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    req = db.query(CollectionRequest).filter(CollectionRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Collection request not found.")

    validate_status_transition(req.status, CollectionStatus.COMPLETED.value)

    req.status = CollectionStatus.COMPLETED.value
    req.completed_at = datetime.now(timezone.utc)
    record_audit_log(
        db,
        admin_id=current_admin.id,
        action="complete_collection_request",
        target_type="collection_request",
        target_id=req.id,
    )
    db.commit()
    db.refresh(req)
    return req
