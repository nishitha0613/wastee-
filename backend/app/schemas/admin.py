from datetime import datetime
from typing import Dict, List, Optional
from pydantic import BaseModel, Field

from app.models.collection_request import CollectionStatus
from app.models.user import UserRole
from app.models.waste_report import WasteReport
from app.schemas.collection_request import AdminCollectionRequestResponse
from app.schemas.user import UserBasicInfo
from app.schemas.waste_report import WasteReportResponse


class AdminUserSummary(BaseModel):
    id: int
    name: str
    email: str
    role: str
    is_active: bool
    created_at: datetime
    reports_count: int = 0
    requests_count: int = 0


class UpdateUserRolePayload(BaseModel):
    role: UserRole


class UpdateUserActivePayload(BaseModel):
    is_active: bool


class AdminWasteReportResponse(WasteReportResponse):
    user: Optional[UserBasicInfo] = None


class AdminFeedbackItemResponse(BaseModel):
    id: int
    waste_report_id: int
    user_id: int
    user_email: Optional[str] = None
    image_path: Optional[str] = None
    predicted_fine_class: Optional[str] = None
    predicted_category: Optional[str] = None
    corrected_fine_class: str
    corrected_category: str
    notes: Optional[str] = None
    review_status: str
    reviewed_by_admin: Optional[int] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime


class ReviewFeedbackPayload(BaseModel):
    review_status: str = Field(..., pattern="^(approved|rejected)$")


class AdminAuditLogResponse(BaseModel):
    id: int
    admin_id: Optional[int] = None
    admin_email: Optional[str] = None
    action: str
    target_type: str
    target_id: Optional[int] = None
    details: Optional[str] = None
    created_at: datetime


class CategoryBreakdownItem(BaseModel):
    waste_type: str
    count: int
    percentage: float


class TrendPoint(BaseModel):
    date: str
    reports_count: int
    requests_count: int
    completed_count: int


class TopLocationItem(BaseModel):
    location: str
    total_requests: int
    pending_count: int
    completed_count: int
    top_waste_type: Optional[str] = None


class StatusFunnelItem(BaseModel):
    status: str
    count: int
    percentage: float


class NeedsAttentionPayload(BaseModel):
    oldest_submitted: List[AdminCollectionRequestResponse] = Field(default_factory=list)
    low_confidence_reports: List[AdminWasteReportResponse] = Field(default_factory=list)


class AdminOverviewResponse(BaseModel):
    total_users: int
    active_users: int
    total_reports: int
    total_requests: int
    requests_by_status: Dict[str, int]
    avg_completion_hours: Optional[float] = None
    classification_accuracy_from_feedback: Optional[float] = None
    low_confidence_rate: float = 0.0
    pending_feedback_count: int = 0
    latest_requests: List[AdminCollectionRequestResponse] = Field(default_factory=list)
    needs_attention: NeedsAttentionPayload
