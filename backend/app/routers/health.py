from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.health import HealthCheckResponse
from app.services.knowledge_base import get_kb_count
from app.services.waste_classifier import get_model_health

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthCheckResponse,
    summary="Health check endpoint",
    description="Returns API operational status, loaded AI model status/version, taxonomy count, and knowledge base count.",
)
def health_check(db: Session = Depends(get_db)):
    model_info = get_model_health()
    kb_count = get_kb_count(db=db)
    return {
        "status": "ok" if model_info["provider_available"] else "degraded",
        "message": (
            f"Smart Waste Management API is running ({model_info['provider']})"
            if model_info["provider_available"]
            else f"Smart Waste Management API is running ({model_info['provider']} unavailable)"
        ),
        "model_loaded": model_info["model_loaded"],
        "model_version": model_info["model_version"],
        "model_used": model_info["model_used"],
        "provider": model_info["provider"],
        "provider_available": model_info["provider_available"],
        "configured_model": model_info["configured_model"],
        "taxonomy_classes": model_info["taxonomy_classes"],
        "kb_items": kb_count,
    }
