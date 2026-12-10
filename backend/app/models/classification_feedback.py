import enum
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.database import Base


class FeedbackReviewStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ClassificationFeedback(Base):
    __tablename__ = "classification_feedback"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    waste_report_id = Column(
        Integer,
        ForeignKey("waste_reports.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    predicted_fine_class = Column(String(64), nullable=True)
    predicted_category = Column(String(50), nullable=True)
    corrected_fine_class = Column(String(64), nullable=False)
    corrected_category = Column(String(50), nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    reviewed_by_admin = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    review_status = Column(
        String(20),
        default=FeedbackReviewStatus.PENDING.value,
        server_default=FeedbackReviewStatus.PENDING.value,
        nullable=False,
        index=True,
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)

    waste_report = relationship("WasteReport", back_populates="feedback_entries")
    user = relationship("User", foreign_keys=[user_id], back_populates="feedback_submissions")
    reviewer = relationship("User", foreign_keys=[reviewed_by_admin])
