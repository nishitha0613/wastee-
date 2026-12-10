"""Disposal Guidance Service backed by taxonomy.json via recycling_guidance."""
from typing import Any, Dict, Optional

from app.services.recycling_guidance import (
    RECYCLING_GUIDANCE_CATALOG,
    get_recycling_guidance,
)


def _build_guidance_database() -> Dict[str, Dict[str, Any]]:
    db: Dict[str, Dict[str, Any]] = {}
    for cat_name, info in RECYCLING_GUIDANCE_CATALOG.items():
        entry = info.copy()
        entry["disposal_method"] = info.get("primary_method", "")
        entry["recommendation"] = info.get("primary_method", "")
        entry["do"] = info.get("action_steps", [])
        entry["dont"] = info.get("precautions", [])
        entry["bin"] = info.get("recommended_bin", "")
        db[cat_name] = entry
    return db


GUIDANCE_DATABASE: Dict[str, Dict[str, Any]] = _build_guidance_database()


def get_disposal_guidance(
    waste_type: str,
    is_low_confidence: bool = False,
    subtype: Optional[str] = None,
    fine_class: Optional[str] = None,
) -> Dict[str, Any]:
    """Retrieve structured disposal guidance and recycling methods."""
    raw_guidance = get_recycling_guidance(
        waste_type,
        is_low_confidence=is_low_confidence,
        subtype=subtype,
        fine_class=fine_class,
    )
    result = raw_guidance.copy()
    result["disposal_method"] = raw_guidance.get("primary_method", "")
    result["recommendation"] = raw_guidance.get("primary_method", "")
    result["do"] = raw_guidance.get("action_steps", [])
    result["dont"] = raw_guidance.get("precautions", [])
    result["bin"] = raw_guidance.get("recommended_bin", "")
    if subtype:
        result["subtype"] = subtype
    return result
