"""Google Gemini Vision Waste Classification Service.

Uses the official Google Gen AI SDK (`google-genai`) to perform structured visual
object identification on waste photos, then validates and maps results strictly
against EcoCycle's single-source `taxonomy.json` and 333-item knowledge base.

Design & Safety Guarantees:
- Never exposes GEMINI_API_KEY in logs, responses, or client errors.
- Never invents disposal instructions or overrides EcoCycle taxonomy bins.
- Never defaults unidentifiable/ambiguous items to Organic.
- Does not ask Gemini for arbitrary self-reported percentages as calibrated probabilities.
- Explicitly flags multiple foreground objects, ambiguous images, and hazardous/e-waste items.
- Raises ClassifierUnavailableError on missing credentials, timeouts, 429 rate limits,
  or API errors instead of silently falling back to an inaccurate legacy classifier.
"""
import io
import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from PIL import Image
from pydantic import BaseModel, Field

from app.config import get_settings
from app.models.waste_report import WasteType
from app.services.recycling_guidance import load_taxonomy_data
from app.services.waste_classifier import (
    BaseWasteClassifier,
    ClassifierUnavailableError,
    ImagePreprocessor,
    InvalidImageError,
)

logger = logging.getLogger(__name__)
settings = get_settings()

# Safe non-heuristic normalization for minor phrasing variants only if model returns a close alias;
# unknown labels still fall back strictly to 'Other' / ambiguous.
_FINE_CLASS_SYNONYMS = {
    "smartphone": "phone",
    "mobile_phone": "phone",
    "cell_phone": "phone",
    "notebook": "laptop",
    "laptop_computer": "laptop",
    "computer_keyboard": "keyboard_mouse",
    "keyboard": "keyboard_mouse",
    "mouse": "keyboard_mouse",
    "pet_bottle": "plastic_bottle_pet",
    "water_bottle": "plastic_bottle_pet",
    "plastic_bottle": "plastic_bottle_pet",
    "banana": "fruit_veg_peel",
    "banana_peel": "fruit_veg_peel",
    "aa_battery": "battery_household",
    "aaa_battery": "battery_household",
    "li_ion_battery": "battery_lithium",
    "tin_can": "steel_can",
    "soda_can": "aluminium_can",
    "drink_can": "aluminium_can",
    "cardboard_box": "cardboard",
    "corrugated_cardboard": "cardboard",
}


class GeminiWasteIdentification(BaseModel):
    """Structured physical identification returned by Gemini Vision."""

    object_name: str = Field(
        description="Concise physical name of the main foreground object (e.g., 'Clear PET Water Bottle', 'Laptop', 'Banana', 'AA Alkaline Battery', 'Unclear Object')."
    )
    fine_class: str = Field(
        description="Exact EcoCycle taxonomy fine_class identifier from the provided list, or 'ambiguous' if the object cannot be reliably identified."
    )
    material: str = Field(
        description="Primary visible material(s), e.g., 'PET plastic', 'glass', 'aluminium', 'steel', 'paper/cardboard', 'mixed electronics/metal/plastic', 'organic fruit', or 'unknown'."
    )
    visible_condition: str = Field(
        description="Observed physical state, e.g., 'empty and clean', 'crushed', 'partially soiled', 'intact', 'broken/shattered', or 'unclear'."
    )
    multiple_objects: bool = Field(
        default=False,
        description="True only if two or more distinct foreground items of different materials/waste types appear in the image.",
    )
    detected_objects: List[str] = Field(
        default_factory=list,
        description="If multiple_objects is true, list the visible foreground objects (max 5).",
    )
    is_ambiguous: bool = Field(
        default=False,
        description="True if the image is too blurry, dark, cropped, occluded, or visually ambiguous to identify the object with certainty.",
    )
    ambiguity_reason: Optional[str] = Field(
        default=None,
        description="Brief reason why identification is uncertain when is_ambiguous is true.",
    )
    hazard_suspected: bool = Field(
        default=False,
        description="True if the object appears to be or contain batteries, lithium cells, electronics/PCB, CFL/LED bulbs, medical/sharps waste, chemicals/paint, pressurized aerosol cans, or broken glass.",
    )
    hazard_reason: Optional[str] = Field(
        default=None,
        description="Short note explaining suspected hazard if hazard_suspected is true.",
    )
    reasoning: str = Field(
        description="One concise sentence noting only visually observed features (never assume from background)."
    )


def _build_system_instruction(taxonomy_classes: List[Dict[str, Any]]) -> str:
    class_catalog = "\n".join(
        f"- {c['fine_class']}: {c['display_name']} (category: {c['top_level_category']})"
        for c in taxonomy_classes
    )
    return f"""You are EcoCycle's visual object inspector for municipal waste segregation.

Your ONLY job is to inspect the image carefully and identify the PHYSICAL OBJECT shown, its material, condition, whether multiple distinct waste items are present, whether the image is ambiguous, and whether hazardous characteristics are visually present.

CRITICAL RULES:
1. Identify the actual physical object rather than guessing a waste stream from background surfaces (grass, desks, stools, tiles, outdoor ground) or lighting/colour alone.
2. NEVER classify an object as Organic ('food_waste', 'fruit_veg_peel', 'garden_waste') simply because you cannot identify it.
3. NEVER confuse transparent/clear PET plastic bottles with laptops, electronics, or glass — inspect caps, neck threads, thin flexible plastic ribs, condensation, and translucency vs glass thickness or metallic screens/keyboards.
4. Distinguish glass bottles (`glass_bottle_clear`, `glass_bottle_brown`, `glass_bottle_green`) from PET plastic bottles (`plastic_bottle_pet`).
5. Distinguish household/alkaline dry-cell batteries (`battery_household`) and lithium/rechargeable batteries (`battery_lithium`) from beverage cans (`aluminium_can`) and tin/steel cans (`steel_can`).
6. Distinguish electronic devices (`laptop`, `phone`, `keyboard_mouse`, `charger_cable`, `small_appliance_ewaste`) accurately.
7. If the foreground object is too blurry, heavily occluded, unidentifiable, or abstract, set `is_ambiguous=true` and `fine_class='ambiguous'`.
8. If multiple distinct objects of different waste types appear prominently in the foreground, set `multiple_objects=true` and list them in `detected_objects` so the user can choose.
9. Do NOT invent invisible markings, resin codes, or interior contents that cannot be established visually.
10. Set `hazard_suspected=true` whenever batteries, lithium packs, electronics, broken glass, CFL/LED bulbs, medical sharps/syringes, spray cans, or chemical/paint containers are visible or reasonably suspected.

Canonical `fine_class` options (choose one exact key below, or 'ambiguous'):
{class_catalog}
- ambiguous: Unidentifiable, blank, overly blurry, or uncertain object

Reference object -> fine_class examples:
- Plastic water bottle -> plastic_bottle_pet
- Laptop -> laptop
- Computer keyboard / mouse -> keyboard_mouse
- Mobile phone / smartphone -> phone
- Banana / banana peel -> fruit_veg_peel (or food_waste)
- Aluminium soda can -> aluminium_can
- Steel tin food can -> steel_can
- Clear glass bottle -> glass_bottle_clear
- Cardboard shipping box -> cardboard
- Household AA/AAA/9V battery -> battery_household
- Lithium / power-bank battery -> battery_lithium
"""


class GeminiVisionClassifier(BaseWasteClassifier):
    """Primary EcoCycle classifier powered by Google Gemini Vision API (`google-genai`)."""

    provider_name = "gemini"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        client: Optional[Any] = None,
    ):
        self._api_key_overridden = api_key is not None
        self.api_key = api_key if api_key is not None else getattr(settings, "GEMINI_API_KEY", None)
        raw_model = (model or getattr(settings, "GEMINI_MODEL", "gemini-2.5-flash") or "gemini-2.5-flash").strip()
        if any(m in raw_model.lower() for m in ("your_", "<set_", "placeholder", "example")):
            logger.warning("Placeholder GEMINI_MODEL '%s' ignored; defaulting to 'gemini-2.5-flash'.", raw_model)
            raw_model = "gemini-2.5-flash"
        self.model = raw_model
        self.model_version = self.model
        self.display_provider = f"Gemini Vision ({self.model})"
        self.timeout_seconds = float(
            timeout_seconds if timeout_seconds is not None else getattr(settings, "GEMINI_TIMEOUT_SECONDS", 25.0)
        )
        self.max_image_side = int(getattr(settings, "GEMINI_MAX_IMAGE_SIDE", 1024))
        self._injected_client = client
        self._client = client

        taxonomy = load_taxonomy_data()
        self.taxonomy_classes = list(taxonomy.get("classes", []))
        self.taxonomy_by_fine = {c["fine_class"]: c for c in self.taxonomy_classes}
        self.system_instruction = _build_system_instruction(self.taxonomy_classes)

    def _resolved_key(self) -> str:
        raw = self.api_key if self._api_key_overridden else (self.api_key or getattr(settings, "GEMINI_API_KEY", None) or "")
        return (raw or "").strip()

    def is_available(self) -> bool:
        if self._injected_client is not None:
            return True
        key = self._resolved_key()
        if not key:
            return False
        lowered = key.lower()
        bad_markers = ("<set_", "your_api_key", "placeholder", "replace_with", "changeme", "dummy")
        return not any(m in lowered for m in bad_markers)

    def _get_client(self):
        if self._injected_client is not None:
            return self._injected_client

        key = self._resolved_key()
        lowered = key.lower()
        bad_markers = ("<set_", "your_api_key", "placeholder", "replace_with", "changeme", "dummy")
        if not key or any(m in lowered for m in bad_markers):
            raise ClassifierUnavailableError(
                "Gemini Vision API is not configured (GEMINI_API_KEY missing). Set a valid key or switch AI_PROVIDER.",
                reason="missing_api_key",
            )

        if self._client is None:
            try:
                from google import genai
                from google.genai import types
            except ImportError as exc:
                raise ClassifierUnavailableError(
                    "google-genai SDK is not installed on the backend.",
                    reason="sdk_missing",
                ) from exc

            timeout_ms = max(1000, int(self.timeout_seconds * 1000))
            self._client = genai.Client(
                api_key=key,
                http_options=types.HttpOptions(timeout=timeout_ms),
            )
        return self._client

    def _prepare_image_bytes(self, image_input: Union[str, Path, bytes]) -> tuple[bytes, str, float]:
        # Enforce byte size ceiling even when classify() is called directly
        if isinstance(image_input, (str, Path)):
            p = Path(image_input)
            raw_size = p.stat().st_size if p.exists() else 0
        elif isinstance(image_input, bytes):
            raw_size = len(image_input)
        else:
            raw_size = 0

        if raw_size > settings.max_upload_bytes:
            raise InvalidImageError(
                f"Image exceeds maximum allowed size ({settings.max_upload_bytes} bytes)."
            )

        img = ImagePreprocessor.load_and_validate(image_input)
        resized_probe, metrics = ImagePreprocessor.preprocess_for_inference(img, target_size=224)
        variance = float(metrics.get("variance", 0.0))

        # Downscale huge mobile camera captures while preserving aspect ratio for fast API upload
        if max(img.width, img.height) > self.max_image_side:
            scale = self.max_image_side / float(max(img.width, img.height))
            new_w = max(16, int(round(img.width * scale)))
            new_h = max(16, int(round(img.height * scale)))
            resample_mode = getattr(Image, "Resampling", Image).LANCZOS
            img = img.resize((new_w, new_h), resample=resample_mode)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        return buf.getvalue(), "image/jpeg", variance

    def _resolve_fine_class(self, raw_fine: str) -> Optional[str]:
        cleaned = (raw_fine or "").strip().lower().replace("-", "_").replace(" ", "_")
        if cleaned in self.taxonomy_by_fine:
            return cleaned
        if cleaned in _FINE_CLASS_SYNONYMS:
            mapped = _FINE_CLASS_SYNONYMS[cleaned]
            if mapped in self.taxonomy_by_fine:
                return mapped
        return None

    def _build_top_candidates(self, fine_meta: Optional[Dict[str, Any]], parsed: GeminiWasteIdentification) -> List[Dict[str, Any]]:
        candidates: List[Dict[str, Any]] = []
        if fine_meta:
            candidates.append({
                "fine_class": fine_meta["fine_class"],
                "display_name": fine_meta["display_name"],
                "waste_type": fine_meta["top_level_category"],
                "india_bin": fine_meta["india_bin"],
                "confidence": None,
            })
        elif parsed.detected_objects:
            # Map detected object hints against KB/taxonomy names when multiple items exist
            for obj in parsed.detected_objects[:3]:
                fc = self._resolve_fine_class(obj)
                if fc and fc in self.taxonomy_by_fine:
                    meta = self.taxonomy_by_fine[fc]
                    candidates.append({
                        "fine_class": meta["fine_class"],
                        "display_name": meta["display_name"],
                        "waste_type": meta["top_level_category"],
                        "india_bin": meta["india_bin"],
                        "confidence": None,
                    })
        return candidates

    def classify(
        self,
        image_input: Union[str, Path, bytes],
        original_filename: str = "",
    ) -> Dict[str, Any]:
        jpeg_bytes, mime_type, variance = self._prepare_image_bytes(image_input)

        # Reject completely flat/blank canvases before incurring API cost
        if variance < 0.02:
            return {
                "provider": self.provider_name,
                "waste_type": WasteType.OTHER.value,
                "confidence": None,
                "decision_status": "ambiguous",
                "confidence_label": "Confirmation Required — Blank or Flat Image",
                "is_low_confidence": True,
                "fine_class": "mixed_unidentifiable",
                "india_bin": "Verification Required",
                "raw_prediction": WasteType.OTHER.value,
                "raw_class_idx": -1,
                "raw_class_name": "blank_or_solid_color",
                "object_name": "Unclear / Blank Image",
                "material": "unknown",
                "visible_condition": "uniform surface",
                "multiple_objects": False,
                "detected_objects": [],
                "reasoning": "Uploaded image appears completely uniform or blank with no discernible object.",
                "subtype": None,
                "model_used": self.display_provider,
                "model_version": self.model_version,
                "top_3_predictions": [],
                "hazard_warning": None,
                "message": "We're not completely sure what this item is. Please select the correct item below.",
                "usage": None,
            }

        client = self._get_client()

        from google.genai import types
        from google.genai.errors import APIError

        prompt = (
            "Inspect this image and identify the foreground waste item cleanly. "
            "Follow all rules in the system instruction and populate every JSON field."
        )

        t0 = time.perf_counter()
        try:
            response = client.models.generate_content(
                model=self.model,
                contents=[
                    types.Part.from_bytes(data=jpeg_bytes, mime_type=mime_type),
                    prompt,
                ],
                config=types.GenerateContentConfig(
                    system_instruction=self.system_instruction,
                    response_mime_type="application/json",
                    response_schema=GeminiWasteIdentification,
                    temperature=0.1,
                ),
            )
        except APIError as exc:
            code = getattr(exc, "code", None)
            err_lower = str(exc).lower()
            logger.error("Gemini API error (code=%s): %s", code, type(exc).__name__)
            if code == 429:
                raise ClassifierUnavailableError(
                    "Gemini Vision API rate limit exceeded. Please wait a moment and try again.",
                    reason="rate_limit",
                ) from exc
            if code == 403 and ("billing" in err_lower or "free tier" in err_lower or "permission_denied" in err_lower):
                raise ClassifierUnavailableError(
                    "Gemini Vision API is unavailable for this project (free tier disabled or billing required in Google AI Studio).",
                    reason="billing_or_project_unavailable",
                ) from exc
            if code in (401, 403):
                raise ClassifierUnavailableError(
                    "Gemini Vision API authentication failed. Verify GEMINI_API_KEY in backend/.env.",
                    reason="auth_error",
                ) from exc
            raise ClassifierUnavailableError(
                "Gemini Vision API is currently unavailable. Please try again later.",
                reason="api_error",
            ) from exc
        except TimeoutError as exc:
            logger.error("Gemini Vision API request timed out after %.1fs", self.timeout_seconds)
            raise ClassifierUnavailableError(
                "AI vision request timed out. Please try again with a clearer or smaller photo.",
                reason="timeout",
            ) from exc
        except Exception as exc:
            exc_name = type(exc).__name__.lower()
            exc_msg = str(exc).lower()
            if "timeout" in exc_name or "timed out" in exc_msg:
                logger.error("Gemini Vision transport timeout: %s", type(exc).__name__)
                raise ClassifierUnavailableError(
                    "AI vision request timed out. Please try again.",
                    reason="timeout",
                ) from exc
            if "rate" in exc_msg or "429" in exc_msg or "resource_exhausted" in exc_msg:
                logger.error("Gemini Vision rate limit: %s", type(exc).__name__)
                raise ClassifierUnavailableError(
                    "Gemini Vision API rate limit reached. Please retry shortly.",
                    reason="rate_limit",
                ) from exc
            logger.error("Gemini Vision connection/inference failure: %s", type(exc).__name__)
            raise ClassifierUnavailableError(
                "Unable to reach Gemini Vision service right now. Please try again.",
                reason="network_error",
            ) from exc

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        # Parse & validate structured JSON response cleanly
        parsed: Optional[GeminiWasteIdentification] = None
        try:
            raw_parsed = getattr(response, "parsed", None)
            if isinstance(raw_parsed, GeminiWasteIdentification):
                parsed = raw_parsed
            elif isinstance(raw_parsed, dict):
                parsed = GeminiWasteIdentification(**raw_parsed)
            else:
                raw_text = getattr(response, "text", None) or ""
                parsed = GeminiWasteIdentification(**json.loads(raw_text))
        except Exception as exc:
            logger.error("Failed to parse Gemini Vision structured JSON: %s", exc)
            raise ClassifierUnavailableError(
                "Gemini Vision returned an unreadable identification response. Please try again.",
                reason="invalid_response",
            ) from exc

        # Extract token usage metadata if returned by SDK
        usage_meta = getattr(response, "usage_metadata", None)
        usage_info = None
        if usage_meta is not None:
            usage_info = {
                "prompt_token_count": getattr(usage_meta, "prompt_token_count", None),
                "candidates_token_count": getattr(usage_meta, "candidates_token_count", None),
                "total_token_count": getattr(usage_meta, "total_token_count", None),
                "latency_ms": latency_ms,
            }

        resolved_fine = self._resolve_fine_class(parsed.fine_class)
        fine_meta = self.taxonomy_by_fine.get(resolved_fine) if resolved_fine else None

        # Validate whether object is ambiguous, multi-object, or unknown to our taxonomy
        is_unknown = fine_meta is None or fine_meta["fine_class"] == "mixed_unidentifiable"
        is_multiple = bool(parsed.multiple_objects)
        is_ambiguous = bool(parsed.is_ambiguous) or is_unknown

        # Safety hazard check via canonical taxonomy OR explicit Gemini visual suspicion
        is_haz_or_ew = bool(
            (fine_meta and (fine_meta.get("is_hazardous") or fine_meta.get("is_ewaste")))
            or parsed.hazard_suspected
        )
        hazard_warning = None
        if is_haz_or_ew:
            matched_labels = []
            if fine_meta and (fine_meta.get("is_hazardous") or fine_meta.get("is_ewaste")):
                matched_labels.append(fine_meta["display_name"])
            elif parsed.object_name:
                matched_labels.append(parsed.object_name)
            hazard_note = parsed.hazard_reason or "Potential hazardous or electronic components detected."
            hazard_warning = {
                "triggered": True,
                "severity": "high",
                "matched_classes": matched_labels or ["Hazardous / E-Waste Item"],
                "message": (
                    f"Safety Alert ({', '.join(matched_labels) if matched_labels else 'Hazardous Item'}): "
                    f"{hazard_note} Do NOT place in regular wet or dry household bins — use authorized hazardous or e-waste collection."
                ),
            }

        top_candidates = self._build_top_candidates(fine_meta, parsed)

        if is_multiple:
            safe_name = Path(original_filename).name if original_filename else "uploaded_image"
            logger.info("[Gemini Vision] '%s' -> multiple_objects=%s", safe_name, parsed.detected_objects)
            obj_list = ", ".join(parsed.detected_objects[:5]) if parsed.detected_objects else "multiple items"
            return {
                "provider": self.provider_name,
                "waste_type": WasteType.OTHER.value,
                "confidence": None,
                "decision_status": "multiple_objects",
                "confidence_label": "Multiple Objects Detected",
                "is_low_confidence": True,
                "fine_class": "mixed_unidentifiable",
                "india_bin": "Verification Required",
                "raw_prediction": fine_meta["top_level_category"] if fine_meta else WasteType.OTHER.value,
                "raw_class_idx": None,
                "raw_class_name": parsed.object_name,
                "object_name": parsed.object_name or "Multiple Items",
                "material": parsed.material or "mixed",
                "visible_condition": parsed.visible_condition or "multiple objects visible",
                "multiple_objects": True,
                "detected_objects": parsed.detected_objects[:5],
                "reasoning": parsed.reasoning,
                "subtype": None,
                "model_used": self.display_provider,
                "model_version": self.model_version,
                "top_3_predictions": top_candidates,
                "hazard_warning": hazard_warning,
                "message": (
                    f"Multiple objects detected ({obj_list}). Please select the specific item you want to classify "
                    "below or upload a close-up photo of one item at a time."
                ),
                "usage": usage_info,
            }

        if is_ambiguous:
            safe_name = Path(original_filename).name if original_filename else "uploaded_image"
            logger.info("[Gemini Vision] '%s' -> ambiguous/unknown (%s)", safe_name, parsed.fine_class)
            return {
                "provider": self.provider_name,
                "waste_type": WasteType.OTHER.value,
                "confidence": None,
                "decision_status": "ambiguous",
                "confidence_label": "Confirmation Required",
                "is_low_confidence": True,
                "fine_class": fine_meta["fine_class"] if fine_meta else "mixed_unidentifiable",
                "india_bin": "Verification Required",
                "raw_prediction": WasteType.OTHER.value,
                "raw_class_idx": None,
                "raw_class_name": parsed.object_name or "ambiguous",
                "object_name": parsed.object_name or "Unclear Object",
                "material": parsed.material or "unknown",
                "visible_condition": parsed.visible_condition or "unclear",
                "multiple_objects": False,
                "detected_objects": [],
                "reasoning": parsed.reasoning or parsed.ambiguity_reason,
                "subtype": None,
                "model_used": self.display_provider,
                "model_version": self.model_version,
                "top_3_predictions": top_candidates,
                "hazard_warning": hazard_warning,
                "message": "We're not completely sure what this item is. Please select the correct item below.",
                "usage": usage_info,
            }

        # Verified mapping directly from EcoCycle taxonomy.json
        assert fine_meta is not None
        waste_type = fine_meta["top_level_category"]
        india_bin = fine_meta["india_bin"]
        subtype = fine_meta.get("subtype")
        safe_name = Path(original_filename).name if original_filename else "uploaded_image"
        logger.info(
            "[Gemini Vision] '%s' -> object='%s' fine=%s cat=%s latency=%.1fms",
            safe_name,
            parsed.object_name,
            fine_meta["fine_class"],
            waste_type,
            latency_ms,
        )

        return {
            "provider": self.provider_name,
            "waste_type": waste_type,
            "confidence": None,
            "decision_status": "verified",
            "confidence_label": "Verified via Gemini Vision + EcoCycle Taxonomy",
            "is_low_confidence": False,
            "fine_class": fine_meta["fine_class"],
            "india_bin": india_bin,
            "raw_prediction": waste_type,
            "raw_class_idx": None,
            "raw_class_name": parsed.object_name or fine_meta["display_name"],
            "object_name": parsed.object_name or fine_meta["display_name"],
            "material": parsed.material,
            "visible_condition": parsed.visible_condition,
            "multiple_objects": False,
            "detected_objects": [],
            "reasoning": parsed.reasoning,
            "subtype": subtype,
            "model_used": self.display_provider,
            "model_version": self.model_version,
            "top_3_predictions": top_candidates,
            "hazard_warning": hazard_warning,
            "message": None,
            "usage": usage_info,
        }
