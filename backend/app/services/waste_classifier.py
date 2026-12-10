"""Waste Classification Service.

Fine-tuned ONNX neural classifier backed by `taxonomy.json` and calibrated via
validation-set temperature scaling (`model_card.json`).

Features:
- Exact training preprocessing + alpha compositing + 2x Test-Time Augmentation (TTA).
- Top-3 fine-grained predictions rolled up to the 8 top-level categories + India BBMP bins.
- Confidence threshold + top-1/top-2 margin guard -> returns 'Other' with alternatives.
- Hazardous / E-Waste safety override: surfaces `hazard_warning` whenever any hazardous
  or e-waste class reaches calibrated probability >= 0.30, even if not top-1.
- Optional zero-shot CLIP verifier hook behind `ENABLE_CLIP_VERIFIER=true` (default OFF).
- Explicit `DevelopmentWasteClassifier` fallback only when ONNX model is missing/unloaded;
  logs ERROR and returns 'Other' with `model unavailable`.
"""
import abc
import io
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from PIL import Image, ImageOps, ImageStat, UnidentifiedImageError

from app.config import get_settings
from app.models.waste_report import WasteType
from app.services.recycling_guidance import load_taxonomy_data

logger = logging.getLogger(__name__)
settings = get_settings()

SUPPORTED_CATEGORIES: List[str] = [
    WasteType.ORGANIC.value,
    WasteType.PLASTIC.value,
    WasteType.PAPER.value,
    WasteType.GLASS.value,
    WasteType.METAL.value,
    WasteType.E_WASTE.value,
    WasteType.HAZARDOUS.value,
    WasteType.OTHER.value,
]

HAZARD_ALERT_PROB_THRESHOLD = 0.30
CONFIDENCE_MARGIN_THRESHOLD = 0.12


class CorruptedImageError(ValueError):
    """Raised when an uploaded file cannot be decoded as an image or is corrupted."""


class InvalidImageError(ValueError):
    """Raised when an image fails dimension or format constraints."""


class ClassifierUnavailableError(RuntimeError):
    """Raised when the configured AI vision provider is unavailable, rate-limited, or timed out."""

    def __init__(self, message: str, reason: str = "unavailable"):
        super().__init__(message)
        self.reason = reason


def get_taxonomy() -> Dict[str, Any]:
    """Return canonical taxonomy for API and UI correction picker."""
    data = load_taxonomy_data()
    return {
        "top_level_categories": data.get("top_level_categories", SUPPORTED_CATEGORIES),
        "bins": data.get("india_bins", []),
        "classes": [
            {
                "fine_class": c["fine_class"],
                "display_name": c["display_name"],
                "waste_type": c["top_level_category"],
                "india_bin": c["india_bin"],
                "subtype": c.get("subtype"),
                "is_hazardous": bool(c.get("is_hazardous", False)),
                "is_ewaste": bool(c.get("is_ewaste", False)),
                "is_recyclable": bool(c.get("is_recyclable", False)),
            }
            for c in data.get("classes", [])
        ],
    }


def get_fine_class_info(fine_class: str) -> Optional[Dict[str, Any]]:
    data = load_taxonomy_data()
    for c in data.get("classes", []):
        if c["fine_class"] == fine_class:
            return c
    return None


class ImagePreprocessor:
    """Safely opens, validates, converts, resizes, and normalizes images for AI models."""

    DEFAULT_SIZE = 224

    @staticmethod
    def load_and_validate(image_input: Union[str, Path, bytes]) -> Image.Image:
        try:
            if isinstance(image_input, (str, Path)):
                path = Path(image_input)
                if not path.exists():
                    raise CorruptedImageError(f"Image path does not exist: {path.name}")
                raw_bytes = path.read_bytes()
            elif isinstance(image_input, bytes):
                raw_bytes = image_input
            else:
                raise CorruptedImageError("Unsupported image input type.")

            if len(raw_bytes) == 0:
                raise CorruptedImageError("Image byte stream is empty.")

            stream = io.BytesIO(raw_bytes)
            with Image.open(stream) as probe:
                probe.verify()

            stream.seek(0)
            img = Image.open(stream)
            img.load()
            img = ImageOps.exif_transpose(img)

            if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                bg = Image.new("RGB", img.size, (255, 255, 255))
                if img.mode != "RGBA":
                    img = img.convert("RGBA")
                bg.paste(img, mask=img.split()[-1])
                img = bg
            elif img.mode != "RGB":
                img = img.convert("RGB")

            if img.width < 16 or img.height < 16:
                raise InvalidImageError("Image dimensions are too small (minimum 16x16).")

            return img

        except InvalidImageError:
            raise
        except (UnidentifiedImageError, OSError, SyntaxError) as exc:
            raise CorruptedImageError(
                f"Uploaded image is corrupted, truncated, or in an unreadable format: {str(exc)}"
            ) from exc

    @staticmethod
    def letterbox_resize(img: Image.Image, target_size: int) -> Image.Image:
        """Proportion-preserving resize + center pad to square target_size (matches training eval_tf)."""
        scale = target_size / float(max(img.width, img.height))
        new_w = max(1, int(round(img.width * scale)))
        new_h = max(1, int(round(img.height * scale)))
        resample_mode = getattr(Image, "Resampling", Image).BILINEAR
        resized = img.resize((new_w, new_h), resample=resample_mode)
        canvas = Image.new("RGB", (target_size, target_size), (124, 116, 104))
        offset_x = (target_size - new_w) // 2
        offset_y = (target_size - new_h) // 2
        canvas.paste(resized, (offset_x, offset_y))
        return canvas

    @staticmethod
    def preprocess_for_inference(
        img: Image.Image,
        target_size: Optional[int] = None,
    ) -> Tuple[Image.Image, Dict[str, float]]:
        size = target_size or settings.IMAGE_INPUT_SIZE or ImagePreprocessor.DEFAULT_SIZE
        resized_img = ImagePreprocessor.letterbox_resize(img, size)

        stat = ImageStat.Stat(resized_img)
        mean_brightness = sum(stat.mean) / len(stat.mean)
        variance = sum(stat.var) / len(stat.var)

        metrics = {
            "mean_brightness": mean_brightness,
            "variance": variance,
            "width": img.width,
            "height": img.height,
        }
        return resized_img, metrics


class OptionalCLIPVerifier:
    """Optional zero-shot CLIP verifier gated behind ENABLE_CLIP_VERIFIER=true."""

    def __init__(self, enabled: bool = False):
        self.enabled = bool(enabled)
        self.available = False
        if self.enabled:
            logger.info("ENABLE_CLIP_VERIFIER=true, checking optional CLIP backend...")
            # Isolated hook: only active if open_clip or clip_onnx is explicitly installed
            try:
                import open_clip  # noqa: F401
                self.available = True
            except ImportError:
                logger.warning("ENABLE_CLIP_VERIFIER is true, but optional open_clip is not installed; skipping.")

    def verify(self, img: Image.Image, top_3: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not (self.enabled and self.available):
            return None
        return None


class BaseWasteClassifier(abc.ABC):
    """Abstract base class defining the waste classification contract."""

    model_version: Optional[str] = None

    def is_available(self) -> bool:
        return False

    @abc.abstractmethod
    def classify(
        self,
        image_input: Union[str, Path, bytes],
        original_filename: str = "",
    ) -> Dict[str, Any]:
        pass

    def apply_confidence_threshold(
        self,
        raw_result: Dict[str, Any],
        threshold: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Apply confidence + top1-top2 margin gating; fallback strictly to 'Other'."""
        eff_threshold = threshold if threshold is not None else settings.AI_CONFIDENCE_THRESHOLD
        confidence = max(0.0, min(1.0, round(float(raw_result.get("confidence", 0.0)), 4)))
        predicted_type = raw_result.get("waste_type", WasteType.OTHER.value)
        fine_class = raw_result.get("fine_class")
        india_bin = raw_result.get("india_bin")
        top_3 = raw_result.get("top_3_predictions", [])
        hazard_warning = raw_result.get("hazard_warning")
        model_version = raw_result.get("model_version", self.model_version)

        # Margin check when top-2 probabilities exist
        small_margin = False
        if len(top_3) >= 2:
            margin = float(top_3[0].get("confidence", 0.0)) - float(top_3[1].get("confidence", 0.0))
            if margin < CONFIDENCE_MARGIN_THRESHOLD and confidence < 0.78:
                small_margin = True

        if confidence < eff_threshold or small_margin or predicted_type == WasteType.OTHER.value:
            reason = (
                "close competing categories" if small_margin and confidence >= eff_threshold
                else f"AI confidence ({round(confidence * 100)}%) is below verification threshold ({round(eff_threshold * 100)}%)"
            )
            return {
                "waste_type": WasteType.OTHER.value,
                "confidence": round(confidence, 2),
                "is_low_confidence": True,
                "fine_class": fine_class,
                "india_bin": india_bin or "Verification Required",
                "raw_prediction": predicted_type,
                "raw_class_idx": raw_result.get("raw_class_idx"),
                "raw_class_name": raw_result.get("raw_class_name"),
                "subtype": None,
                "model_used": raw_result.get("model_used", "Unknown"),
                "model_version": model_version,
                "top_3_predictions": top_3,
                "hazard_warning": hazard_warning,
                "message": (
                    f"Identification uncertain ({reason}) — please confirm from the top candidates "
                    "below or check packaging resin codes before disposal."
                ),
            }

        return {
            "waste_type": predicted_type,
            "confidence": round(confidence, 2),
            "is_low_confidence": False,
            "fine_class": fine_class,
            "india_bin": india_bin,
            "raw_prediction": predicted_type,
            "raw_class_idx": raw_result.get("raw_class_idx"),
            "raw_class_name": raw_result.get("raw_class_name"),
            "subtype": raw_result.get("subtype"),
            "model_used": raw_result.get("model_used", "Unknown"),
            "model_version": model_version,
            "top_3_predictions": top_3,
            "hazard_warning": hazard_warning,
            "message": None,
        }


class ONNXWasteClassifier(BaseWasteClassifier):
    """Production ONNX fine-grained waste classifier with temperature calibration & TTA."""

    def __init__(self, model_path: Union[str, Path]):
        self.model_path = Path(model_path)
        self.session = None
        self.input_name = "input"
        self.classes: List[str] = []
        self.temperature: float = 1.0
        self.mean = [0.485, 0.456, 0.406]
        self.std = [0.229, 0.224, 0.225]
        self.input_size: int = 224
        self.model_version: Optional[str] = None
        self.taxonomy_by_fine: Dict[str, Dict[str, Any]] = {}
        self.clip_verifier = OptionalCLIPVerifier(enabled=getattr(settings, "ENABLE_CLIP_VERIFIER", False))

        self._load_metadata()
        self._init_session()

    def _load_metadata(self) -> None:
        taxonomy = load_taxonomy_data()
        self.taxonomy_by_fine = {c["fine_class"]: c for c in taxonomy.get("classes", [])}

        card_path = self.model_path.parent / "model_card.json"
        if card_path.exists():
            try:
                card = json.loads(card_path.read_text(encoding="utf-8"))
                self.classes = list(card.get("classes", []))
                self.temperature = float(card.get("temperature", 1.0))
                self.input_size = int(card.get("input_size", 224))
                self.model_version = card.get("model_version")
                norm = card.get("normalization", {})
                if norm.get("mean") and norm.get("std"):
                    self.mean = list(norm["mean"])
                    self.std = list(norm["std"])
            except Exception as exc:
                logger.error("Failed to load model_card.json: %s", exc)

    def _init_session(self) -> None:
        try:
            import onnxruntime as ort
            if self.model_path.exists() and self.classes:
                opts = ort.SessionOptions()
                opts.intra_op_num_threads = 2
                self.session = ort.InferenceSession(
                    str(self.model_path),
                    sess_options=opts,
                    providers=["CPUExecutionProvider"],
                )
                self.input_name = self.session.get_inputs()[0].name
                logger.info(
                    "ONNX Waste Classifier loaded (%s, version=%s, classes=%d)",
                    self.model_path.name,
                    self.model_version,
                    len(self.classes),
                )
            else:
                logger.error("ONNX model or model_card classes missing at %s", self.model_path)
                self.session = None
        except Exception as exc:
            logger.error("Failed to initialize ONNX session: %s", exc)
            self.session = None

    def is_available(self) -> bool:
        return self.session is not None and len(self.classes) > 0

    def _to_tensor(self, pil_img: Image.Image):
        import numpy as np
        arr = np.array(pil_img, dtype=np.float32) / 255.0
        mean = np.array(self.mean, dtype=np.float32)
        std = np.array(self.std, dtype=np.float32)
        arr = (arr - mean) / std
        arr = np.transpose(arr, (2, 0, 1))
        return np.expand_dims(arr, axis=0)

    def classify(
        self,
        image_input: Union[str, Path, bytes],
        original_filename: str = "",
    ) -> Dict[str, Any]:
        if not self.is_available():
            raise RuntimeError("ONNX model session is not loaded.")

        import numpy as np

        img = ImagePreprocessor.load_and_validate(image_input)
        resized_img, metrics = ImagePreprocessor.preprocess_for_inference(img, target_size=self.input_size)

        # Flat / solid-color guard
        if metrics["variance"] < 0.02:
            raw_result = {
                "waste_type": WasteType.OTHER.value,
                "confidence": 0.15,
                "fine_class": "mixed_unidentifiable",
                "india_bin": "Verification Required",
                "raw_class_idx": -1,
                "raw_class_name": "blank_or_solid_color",
                "subtype": None,
                "top_3_predictions": [],
                "hazard_warning": None,
                "model_used": f"EcoCycle ONNX ({self.model_version or self.model_path.name}) [Low Variance Filter]",
                "model_version": self.model_version,
            }
            return self.apply_confidence_threshold(raw_result)

        # Test-Time Augmentation: average logits of original + horizontal flip
        tensor_orig = self._to_tensor(resized_img)
        tensor_flip = self._to_tensor(resized_img.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
        batch_tensor = np.concatenate([tensor_orig, tensor_flip], axis=0)

        logits_batch = self.session.run(None, {self.input_name: batch_tensor})[0]
        logits = np.mean(logits_batch, axis=0)

        # Temperature-scaled softmax probabilities
        scaled = logits / max(self.temperature, 1e-4)
        exp_logits = np.exp(scaled - np.max(scaled))
        probs = exp_logits / np.sum(exp_logits)

        # Top-3 fine predictions
        sorted_indices = np.argsort(-probs)
        top_3: List[Dict[str, Any]] = []
        for idx in sorted_indices[:3]:
            fc = self.classes[int(idx)]
            meta = self.taxonomy_by_fine.get(fc, {})
            top_3.append({
                "fine_class": fc,
                "display_name": meta.get("display_name", fc.replace("_", " ").title()),
                "waste_type": meta.get("top_level_category", WasteType.OTHER.value),
                "india_bin": meta.get("india_bin", "Verification Required"),
                "confidence": round(float(probs[int(idx)]), 4),
            })

        best_idx = int(sorted_indices[0])
        best_fine = self.classes[best_idx]
        best_meta = self.taxonomy_by_fine.get(best_fine, {})
        best_category = best_meta.get("top_level_category", WasteType.OTHER.value)
        best_prob = float(probs[best_idx])

        # Also aggregate top-level category probability for calibrated stream confidence
        cat_prob_sum = 0.0
        for i, p in enumerate(probs):
            fc_i = self.classes[i]
            if self.taxonomy_by_fine.get(fc_i, {}).get("top_level_category") == best_category:
                cat_prob_sum += float(p)
        # Use max(best_prob, aggregated category prob) when fine siblings share same top-level category,
        # while keeping fine_class confidence transparent in top_3_predictions.
        effective_confidence = max(best_prob, min(0.99, cat_prob_sum))

        # Safety rule: check if ANY hazardous or e-waste fine class has calibrated prob >= 0.30
        hazard_matches: List[str] = []
        for i, p in enumerate(probs):
            fc_i = self.classes[i]
            meta_i = self.taxonomy_by_fine.get(fc_i, {})
            if (meta_i.get("is_hazardous") or meta_i.get("is_ewaste")) and float(p) >= HAZARD_ALERT_PROB_THRESHOLD:
                hazard_matches.append(meta_i.get("display_name", fc_i))

        hazard_warning = None
        if hazard_matches:
            hazard_warning = {
                "triggered": True,
                "severity": "high",
                "matched_classes": hazard_matches,
                "message": (
                    f"Safety Alert: Potential hazardous or electronic waste detected ({', '.join(hazard_matches)}). "
                    "Do NOT place in regular wet or dry bins — route to an authorized hazardous / e-waste drop-off."
                ),
            }

        self.clip_verifier.verify(resized_img, top_3)

        raw_result = {
            "waste_type": best_category,
            "confidence": effective_confidence,
            "fine_class": best_fine,
            "india_bin": best_meta.get("india_bin", "Verification Required"),
            "raw_class_idx": best_idx,
            "raw_class_name": best_meta.get("display_name", best_fine),
            "subtype": best_meta.get("subtype"),
            "top_3_predictions": top_3,
            "hazard_warning": hazard_warning,
            "model_used": f"EcoCycle ONNX ({self.model_version or self.model_path.name})",
            "model_version": self.model_version,
        }

        # Note: margin check should inspect fine-class margin only across *different* top-level categories
        # so two plastic subtypes (e.g. PET vs HDPE) don't unnecessarily drop Plastic to Other.
        result = self._apply_with_category_margin(raw_result)
        safe_name = Path(original_filename).name if original_filename else "uploaded_image"
        logger.info(
            "[AI Classifier] '%s' -> fine=%s (%.3f), cat=%s (%.3f), low_conf=%s",
            safe_name, best_fine, best_prob, result["waste_type"], result["confidence"], result["is_low_confidence"],
        )
        return result

    def _apply_with_category_margin(self, raw_result: Dict[str, Any]) -> Dict[str, Any]:
        top_3 = raw_result.get("top_3_predictions", [])
        eff_threshold = settings.AI_CONFIDENCE_THRESHOLD
        confidence = max(0.0, min(1.0, round(float(raw_result.get("confidence", 0.0)), 4)))
        predicted_type = raw_result.get("waste_type", WasteType.OTHER.value)

        # Compute margin against highest-scoring candidate from a DIFFERENT top-level category
        cross_cat_margin = 1.0
        if len(top_3) >= 2:
            top1_conf = float(top_3[0].get("confidence", 0.0))
            for cand in top_3[1:]:
                if cand.get("waste_type") != predicted_type:
                    cross_cat_margin = top1_conf - float(cand.get("confidence", 0.0))
                    break

        small_margin = cross_cat_margin < CONFIDENCE_MARGIN_THRESHOLD and confidence < 0.78
        if confidence < eff_threshold or small_margin or predicted_type == WasteType.OTHER.value:
            modified = dict(raw_result)
            # Let base apply_confidence_threshold format low-confidence cleanly
            if small_margin:
                modified["confidence"] = min(confidence, eff_threshold - 0.01)
            return self.apply_confidence_threshold(modified)

        return {
            "waste_type": predicted_type,
            "confidence": round(confidence, 2),
            "is_low_confidence": False,
            "fine_class": raw_result.get("fine_class"),
            "india_bin": raw_result.get("india_bin"),
            "raw_prediction": predicted_type,
            "raw_class_idx": raw_result.get("raw_class_idx"),
            "raw_class_name": raw_result.get("raw_class_name"),
            "subtype": raw_result.get("subtype"),
            "model_used": raw_result.get("model_used", "Unknown"),
            "model_version": raw_result.get("model_version", self.model_version),
            "top_3_predictions": top_3,
            "hazard_warning": raw_result.get("hazard_warning"),
            "message": None,
        }


class DevelopmentWasteClassifier(BaseWasteClassifier):
    """Explicit emergency fallback used ONLY when the trained ONNX model is unavailable.

    Logs an ERROR and always returns 'Other' with a clear 'model unavailable' notice.
    NEVER guesses categories from filenames or brittle color heuristics.
    NEVER defaults unknown images to Organic.
    """

    model_version = None

    def is_available(self) -> bool:
        return False

    def classify(
        self,
        image_input: Union[str, Path, bytes],
        original_filename: str = "",
    ) -> Dict[str, Any]:
        ImagePreprocessor.load_and_validate(image_input)
        logger.error("DevelopmentWasteClassifier invoked: ONNX model is unavailable.")
        return {
            "waste_type": WasteType.OTHER.value,
            "confidence": 0.0,
            "is_low_confidence": True,
            "fine_class": "mixed_unidentifiable",
            "india_bin": "Verification Required",
            "raw_prediction": WasteType.OTHER.value,
            "raw_class_idx": -1,
            "raw_class_name": "model_unavailable",
            "subtype": None,
            "model_used": "DevelopmentWasteClassifier (model unavailable)",
            "model_version": None,
            "top_3_predictions": [],
            "hazard_warning": None,
            "message": "AI model unavailable — please select the waste category manually or retry later.",
        }


def _create_default_classifier(provider_override: Optional[str] = None) -> BaseWasteClassifier:
    provider = (provider_override or getattr(settings, "AI_PROVIDER", "clip") or "clip").strip().lower()

    if provider == "clip":
        from app.services.clip_classifier import LocalCLIPWasteClassifier
        return LocalCLIPWasteClassifier()

    if provider == "gemini":
        from app.services.gemini_classifier import GeminiVisionClassifier
        return GeminiVisionClassifier()

    if provider == "onnx":
        model_path_str = getattr(settings, "AI_MODEL_PATH", None)
        if model_path_str:
            base_dir = Path(__file__).resolve().parent.parent.parent
            resolved_path = Path(model_path_str) if Path(model_path_str).is_absolute() else (base_dir / model_path_str)
            if resolved_path.exists():
                try:
                    clf = ONNXWasteClassifier(resolved_path)
                    if clf.is_available():
                        return clf
                except Exception as exc:
                    logger.error("Failed to load ONNXWasteClassifier: %s", exc)
        logger.error("Trained ONNX waste classifier unavailable! Falling back to DevelopmentWasteClassifier.")
        return DevelopmentWasteClassifier()

    return DevelopmentWasteClassifier()


_active_classifier: Optional[BaseWasteClassifier] = None


def get_waste_classifier() -> BaseWasteClassifier:
    global _active_classifier
    if _active_classifier is None:
        _active_classifier = _create_default_classifier()
    return _active_classifier


def set_waste_classifier(classifier: BaseWasteClassifier) -> None:
    global _active_classifier
    _active_classifier = classifier


def reload_waste_classifier(provider_override: Optional[str] = None) -> BaseWasteClassifier:
    global _active_classifier
    _active_classifier = _create_default_classifier(provider_override=provider_override)
    return _active_classifier


def get_model_health() -> Dict[str, Any]:
    clf = get_waste_classifier()
    taxonomy = load_taxonomy_data()
    provider_name = getattr(clf, "provider_name", None)
    if not provider_name:
        if isinstance(clf, ONNXWasteClassifier):
            provider_name = "onnx"
        elif isinstance(clf, DevelopmentWasteClassifier):
            provider_name = "development"
        else:
            provider_name = getattr(settings, "AI_PROVIDER", "clip")

    available = bool(clf.is_available())
    configured_model = getattr(clf, "model_version", None)
    if provider_name == "gemini" and not configured_model:
        configured_model = getattr(settings, "GEMINI_MODEL", "gemini-2.5-flash")

    return {
        "provider": provider_name,
        "provider_available": available,
        "configured_model": configured_model,
        "model_loaded": available,
        "model_version": configured_model,
        "model_used": getattr(clf, "display_provider", None) or (
            f"MobileCLIP2-S0 ({configured_model})" if provider_name == "clip"
            else f"Gemini Vision ({configured_model})" if provider_name == "gemini"
            else f"ONNX ({configured_model})" if (provider_name == "onnx" and available)
            else "DevelopmentWasteClassifier (unavailable)"
        ),
        "taxonomy_classes": len(taxonomy.get("classes", [])),
    }


def classify_waste(
    image: Union[str, Path, bytes],
    original_filename: str = "",
) -> Dict[str, Any]:
    return get_waste_classifier().classify(image, original_filename=original_filename)
