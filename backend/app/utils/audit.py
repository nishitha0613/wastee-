import json
from typing import Any, Dict, Optional
from sqlalchemy.orm import Session
from app.models.admin_audit_log import AdminAuditLog


def record_audit_log(
    db: Session,
    admin_id: Optional[int],
    action: str,
    target_type: str,
    target_id: Optional[int] = None,
    details: Optional[Dict[str, Any]] = None,
) -> AdminAuditLog:
    """Persist an administrative audit log entry inside the active session."""
    entry = AdminAuditLog(
        admin_id=admin_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=json.dumps(details) if details is not None else None,
    )
    db.add(entry)
    return entry
