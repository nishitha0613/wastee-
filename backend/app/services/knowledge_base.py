"""Item Knowledge Base Service.

Provides text search (`GET /api/waste/search?q=`) and classifier post-processing
enrichment across 330+ common household and street waste items, backed by the
`item_knowledge_base` SQL table with a JSON fallback.
"""
import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

KB_JSON_PATH = Path(__file__).resolve().parent.parent / "data" / "item_knowledge_base.json"


@lru_cache(maxsize=1)
def load_kb_items_from_json() -> List[Dict[str, Any]]:
    if not KB_JSON_PATH.exists():
        logger.warning("Knowledge base JSON not found at %s", KB_JSON_PATH)
        return []
    with open(KB_JSON_PATH, "r", encoding="utf-8") as f:
        payload = json.load(f)
    items = payload.get("items", []) if isinstance(payload, dict) else payload
    return list(items)


def _row_to_dict(row: Any) -> Dict[str, Any]:
    def _parse_list(val: Any) -> List[str]:
        if isinstance(val, list):
            return val
        if isinstance(val, str) and val.strip():
            try:
                parsed = json.loads(val)
                return parsed if isinstance(parsed, list) else [val]
            except Exception:
                return [val]
        return []

    return {
        "id": getattr(row, "id", None),
        "slug": row.slug,
        "item_name": row.item_name,
        "aliases": _parse_list(row.aliases),
        "fine_class": row.fine_class,
        "waste_type": row.waste_type,
        "category": row.category,
        "india_bin": row.india_bin,
        "recommended_bin": row.recommended_bin,
        "subtype": row.subtype,
        "do_steps": _parse_list(row.do_steps),
        "dont_steps": _parse_list(row.dont_steps),
        "recyclable": bool(row.recyclable),
        "is_hazardous": bool(row.is_hazardous),
        "india_notes": row.india_notes,
        "environmental_impact": row.environmental_impact,
    }


def _load_db_items_if_populated(db: Optional[Session]) -> Optional[List[Dict[str, Any]]]:
    if db is None:
        return None
    try:
        from app.models.item_knowledge_base import ItemKnowledgeBase
        rows = db.query(ItemKnowledgeBase).all()
        if rows:
            return [_row_to_dict(r) for r in rows]
    except Exception as exc:
        logger.debug("KB DB query unavailable, falling back to JSON: %s", exc)
    return None


def get_kb_count(db: Optional[Session] = None) -> int:
    if db is not None:
        try:
            from app.models.item_knowledge_base import ItemKnowledgeBase
            cnt = db.query(ItemKnowledgeBase).count()
            if cnt > 0:
                return int(cnt)
        except Exception:
            pass
    return len(load_kb_items_from_json())


def search_knowledge_base(
    query: str,
    limit: int = 10,
    db: Optional[Session] = None,
) -> List[Dict[str, Any]]:
    """Search knowledge base items by name, aliases, fine class, waste type, or India bin."""
    q = (query or "").strip().lower()
    items = _load_db_items_if_populated(db)
    if items is None:
        items = load_kb_items_from_json()

    if not q:
        return items[:limit]

    tokens = [t for t in q.split() if t]
    scored = []
    for idx, item in enumerate(items):
        name = (item.get("item_name") or "").lower()
        aliases = [a.lower() for a in (item.get("aliases") or [])]
        fine = (item.get("fine_class") or "").lower().replace("_", " ")
        wtype = (item.get("waste_type") or "").lower()
        notes = (item.get("india_notes") or "").lower()

        score = 0
        if q == name or q in aliases:
            score += 100
        elif name.startswith(q) or any(a.startswith(q) for a in aliases):
            score += 70
        elif q in name:
            score += 50
        elif any(q in a for a in aliases):
            score += 45
        elif q in fine or q in wtype:
            score += 30
        elif q in notes:
            score += 15
        elif len(tokens) > 1:
            haystack = " ".join([name, *aliases, fine, wtype, notes])
            matched_tokens = sum(1 for t in tokens if t in haystack)
            if matched_tokens == len(tokens):
                score += 25
            elif matched_tokens > 0:
                score += matched_tokens * 6

        if score > 0:
            entry = dict(item)
            if entry.get("id") is None:
                entry["id"] = idx + 1
            scored.append((score, entry))

    scored.sort(key=lambda pair: (-pair[0], pair[1]["item_name"]))
    return [entry for _, entry in scored[:limit]]


def enrich_with_knowledge_base(
    fine_class: Optional[str],
    waste_type: str,
    db: Optional[Session] = None,
    object_name: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return representative knowledge-base metadata matching object_name and/or fine class."""
    if waste_type == "Other" and not object_name:
        return None
    if not fine_class and not object_name:
        return None

    items = _load_db_items_if_populated(db)
    if items is None:
        items = load_kb_items_from_json()

    def _pack(item: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "slug": item.get("slug"),
            "item_name": item.get("item_name"),
            "india_notes": item.get("india_notes"),
            "aliases": item.get("aliases", []),
            "india_bin": item.get("india_bin"),
            "do_steps": item.get("do_steps", []),
            "dont_steps": item.get("dont_steps", []),
            "environmental_impact": item.get("environmental_impact"),
        }

    # 1. Try matching specific object_name within the validated fine_class / waste_type first
    if object_name:
        q = object_name.strip().lower()
        q_tokens = {t for t in q.replace("-", " ").split() if len(t) > 2}
        best_item = None
        best_score = 0
        for item in items:
            item_fc = item.get("fine_class")
            item_wt = item.get("waste_type")
            if fine_class and item_fc != fine_class and item_wt != waste_type:
                continue
            name = (item.get("item_name") or "").lower()
            aliases = [a.lower() for a in (item.get("aliases") or [])]
            score = 0
            if q == name or q in aliases:
                score = 100
            elif q in name or name in q or any(q in a or a in q for a in aliases):
                score = 70
            elif q_tokens:
                hay = f"{name} {' '.join(aliases)}"
                overlap = sum(1 for t in q_tokens if t in hay)
                if overlap:
                    score = overlap * 15
            if score > 0 and item_fc == fine_class:
                score += 20
            if score > best_score:
                best_score = score
                best_item = item
        if best_item and best_score >= 25:
            return _pack(best_item)

    # 2. Fall back to first item matching fine_class
    if fine_class and waste_type != "Other":
        for item in items:
            if item.get("fine_class") == fine_class:
                return _pack(item)
    return None
