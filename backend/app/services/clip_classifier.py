"""Local Offline Zero-Shot Waste Classifier powered by MobileCLIP2-S0 (Vision ONNX + Precomputed Text Embeddings).

Design & Safety Guarantees:
- Zero PyTorch/transformers runtime dependencies (requires only numpy, onnxruntime, Pillow).
- Works 100% offline with zero API keys or external network requests.
- Enforces EcoCycle's canonical 41-class taxonomy.json, 8 waste categories, and BBMP bin mapping.
- Never classifies unidentifiable, blank, or uncertain objects as Organic.
- Detects cross-category multiple foreground objects cleanly without hardcoding specific items.
- Surfaces high-severity hazard warnings whenever hazardous or e-waste classes lead or score >= 0.25 in top-3.
"""
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

from app.config import get_settings
from app.models.waste_report import WasteType
from app.services.recycling_guidance import load_taxonomy_data
from app.services.waste_classifier import (
    BaseWasteClassifier,
    ClassifierUnavailableError,
    ImagePreprocessor,
)

logger = logging.getLogger(__name__)
settings = get_settings()


class LocalCLIPWasteClassifier(BaseWasteClassifier):
    """Offline zero-shot vision classifier using MobileCLIP2-S0 ONNX + precomputed taxonomy centroids."""

    provider_name = "clip"

    def __init__(
        self,
        onnx_path: Optional[Union[str, Path]] = None,
        embeddings_path: Optional[Union[str, Path]] = None,
        card_path: Optional[Union[str, Path]] = None,
        confidence_threshold: Optional[float] = None,
    ):
        models_dir = Path(__file__).resolve().parent.parent / "models_ml"
        self.onnx_path = Path(onnx_path) if onnx_path else (models_dir / getattr(settings, "CLIP_ONNX_FILENAME", "clip_vision_s0.onnx"))
        self.embeddings_path = Path(embeddings_path) if embeddings_path else (models_dir / getattr(settings, "CLIP_EMBEDDINGS_FILENAME", "clip_text_embeddings.npy"))
        self.card_path = Path(card_path) if card_path else (models_dir / getattr(settings, "CLIP_MODEL_CARD_FILENAME", "clip_model_card.json"))

        self.session: Optional[ort.InferenceSession] = None
        self.input_name: Optional[str] = None
        self.text_embeddings: Optional[np.ndarray] = None
        self.card: Dict[str, Any] = {}
        self.classes: List[str] = []
        self.model_version: str = "ecocycle-mobileclip2-s0-v1.0.0"
        self.display_provider: str = "MobileCLIP2-S0 (Local ONNX)"
        self.img_size: int = 256
        self.mean: np.ndarray = np.array([0.0, 0.0, 0.0], dtype=np.float32)
        self.std: np.ndarray = np.array([1.0, 1.0, 1.0], dtype=np.float32)
        self.logit_scale: float = 64.33

        self.confidence_threshold: float = float(
            confidence_threshold if confidence_threshold is not None else getattr(settings, "CLIP_CONFIDENCE_THRESHOLD", 0.42)
        )
        self.cross_category_margin: float = 0.10
        self.min_cosine_sim: float = 0.165
        self.hazard_top3_prob: float = 0.25

        taxonomy = load_taxonomy_data()
        self.taxonomy_classes: List[Dict[str, Any]] = list(taxonomy.get("classes", []))
        self.taxonomy_by_fine: Dict[str, Dict[str, Any]] = {c["fine_class"]: c for c in self.taxonomy_classes}

        self._load_artifacts()

    def _load_artifacts(self) -> None:
        if not self.onnx_path.exists() or not self.embeddings_path.exists() or not self.card_path.exists():
            logger.error(
                "Local CLIP artifacts missing (onnx=%s, emb=%s, card=%s)",
                self.onnx_path.exists(),
                self.embeddings_path.exists(),
                self.card_path.exists(),
            )
            return

        try:
            self.card = json.loads(self.card_path.read_text(encoding="utf-8"))
            self.model_version = str(self.card.get("model_version") or self.model_version)
            arch = str(self.card.get("architecture") or "MobileCLIP2-S0")
            self.display_provider = f"{arch} (Local ONNX)"
            self.img_size = int(self.card.get("input_size", 256))
            norm = self.card.get("normalization", {})
            self.mean = np.array(norm.get("mean", [0.0, 0.0, 0.0]), dtype=np.float32)
            self.std = np.array(norm.get("std", [1.0, 1.0, 1.0]), dtype=np.float32)
            self.logit_scale = float(self.card.get("logit_scale", 64.33))
            self.classes = list(self.card.get("classes") or [c["fine_class"] for c in self.taxonomy_classes])

            thresholds = self.card.get("thresholds", {})
            self.confidence_threshold = float(thresholds.get("confidence_threshold", self.confidence_threshold))
            self.cross_category_margin = float(thresholds.get("cross_category_margin", self.cross_category_margin))
            self.min_cosine_sim = float(thresholds.get("min_cosine_sim", self.min_cosine_sim))
            self.hazard_top3_prob = float(thresholds.get("hazard_top3_prob", self.hazard_top3_prob))

            embs = np.load(str(self.embeddings_path)).astype(np.float32)
            norms = np.linalg.norm(embs, axis=1, keepdims=True) + 1e-8
            self.text_embeddings = embs / norms

            if self.text_embeddings.shape[0] != len(self.classes):
                raise ValueError(
                    f"Embedding row count {self.text_embeddings.shape[0]} != classes count {len(self.classes)}"
                )

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            opts.inter_op_num_threads = 1
            self.session = ort.InferenceSession(
                str(self.onnx_path),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            self.input_name = self.session.get_inputs()[0].name
            logger.info(
                "Loaded %s (%s, %d classes, input=%dx%d)",
                self.display_provider,
                self.model_version,
                len(self.classes),
                self.img_size,
                self.img_size,
            )
        except Exception as exc:
            logger.exception("Failed to initialize LocalCLIPWasteClassifier: %s", exc)
            self.session = None
            self.text_embeddings = None

    def is_available(self) -> bool:
        return (
            self.session is not None
            and self.input_name is not None
            and self.text_embeddings is not None
            and len(self.classes) > 0
        )

    def _preprocess_pil(self, pil_img: Image.Image) -> np.ndarray:
        """Apply exact MobileCLIP2-S0 bilinear shortest-edge resize + center crop + [0, 1] float normalization."""
        im = ImageOps.exif_transpose(pil_img)
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            bg = Image.new("RGB", im.size, (255, 255, 255))
            if im.mode != "RGBA":
                im = im.convert("RGBA")
            bg.paste(im, mask=im.split()[-1])
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")

        sz = self.img_size
        w, h = im.size
        if min(w, h) != sz:
            if w < h:
                nw = sz
                nh = max(1, int(round(h * (sz / float(w)))))
            else:
                nh = sz
                nw = max(1, int(round(w * (sz / float(h)))))
            im = im.resize((nw, nh), Image.Resampling.BILINEAR)

        w, h = im.size
        left = max(0, (w - sz) // 2)
        top = max(0, (h - sz) // 2)
        im = im.crop((left, top, left + sz, top + sz))

        arr = np.asarray(im, dtype=np.float32) / 255.0
        arr = (arr - self.mean) / self.std
        return np.transpose(arr, (2, 0, 1)).astype(np.float32)

    def _score_batch(self, batch: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        assert self.session is not None and self.input_name is not None and self.text_embeddings is not None
        raw_embs = self.session.run(None, {self.input_name: batch})[0]
        norms = np.linalg.norm(raw_embs, axis=1, keepdims=True) + 1e-8
        img_embs = raw_embs / norms
        sims = img_embs @ self.text_embeddings.T  # shape (B, C)
        logits = sims * min(self.logit_scale, 100.0)
        exp_l = np.exp(logits - np.max(logits, axis=1, keepdims=True))
        probs = exp_l / np.sum(exp_l, axis=1, keepdims=True)
        return sims, probs

    def _detect_multiple_objects(
        self,
        pil_img: Image.Image,
        sims_global: np.ndarray,
        probs_global: np.ndarray,
    ) -> Tuple[bool, List[str], List[Dict[str, Any]]]:
        """Run spatial split check only when global prediction has strong cross-category competition.

        Avoids latency overhead on single-object images while catching two distinct foreground
        waste items positioned side-by-side or stacked vertically.
        """
        top_idx = np.argsort(-probs_global)
        fc1 = self.classes[int(top_idx[0])]
        fc2 = self.classes[int(top_idx[1])]
        p2 = float(probs_global[int(top_idx[1])])
        cat1 = self.taxonomy_by_fine.get(fc1, {}).get("top_level_category")
        cat2 = self.taxonomy_by_fine.get(fc2, {}).get("top_level_category")

        w, h = pil_img.size
        if min(w, h) < 80:
            return False, [], []

        aspect = max(w, h) / float(min(w, h))
        cross_cat_competition = bool(cat1 and cat2 and cat1 != cat2 and p2 >= 0.20)
        if not cross_cat_competition and aspect < 1.35:
            return False, [], []

        if w >= h:
            half1 = pil_img.crop((0, 0, w // 2, h))
            half2 = pil_img.crop((w // 2, 0, w, h))
        else:
            half1 = pil_img.crop((0, 0, w, h // 2))
            half2 = pil_img.crop((0, h // 2, w, h))

        # Run sequential batch=1 calls so ORT reuses its batch=1 arena (keeps Render 512MB RAM low & faster CPU cache)
        findings = []
        for crop in (half1, half2):
            batch_c = np.expand_dims(self._preprocess_pil(crop), axis=0)
            sims_c, probs_c = self._score_batch(batch_c)
            idx_b = int(np.argmax(probs_c[0]))
            fc_b = self.classes[idx_b]
            p_b = float(probs_c[0][idx_b])
            s_b = float(sims_c[0][idx_b])
            meta_b = self.taxonomy_by_fine.get(fc_b, {})
            cat_b = meta_b.get("top_level_category")
            if fc_b != "mixed_unidentifiable" and cat_b != WasteType.OTHER.value and p_b >= 0.55 and s_b >= 0.21:
                findings.append((cat_b, fc_b, meta_b, p_b))

        if len(findings) == 2 and findings[0][0] != findings[1][0]:
            detected_names = [f[2].get("display_name", f[1]) for f in findings]
            meta_list = [f[2] for f in findings]
            return True, detected_names, meta_list
        return False, [], []

    def _build_hazard_warning(
        self,
        best_meta: Optional[Dict[str, Any]],
        top_3: List[Dict[str, Any]],
        extra_metas: Optional[List[Dict[str, Any]]] = None,
    ) -> Optional[Dict[str, Any]]:
        matched_labels: List[str] = []
        seen = set()

        def _check_meta(meta: Optional[Dict[str, Any]]) -> None:
            if not meta:
                return
            if meta.get("is_hazardous") or meta.get("is_ewaste"):
                label = meta.get("display_name") or meta.get("fine_class") or "Hazardous Item"
                if label not in seen:
                    seen.add(label)
                    matched_labels.append(label)

        _check_meta(best_meta)
        for m in (extra_metas or []):
            _check_meta(m)
        for cand in top_3:
            if float(cand.get("confidence", 0.0)) >= self.hazard_top3_prob:
                _check_meta(self.taxonomy_by_fine.get(cand["fine_class"]))

        if not matched_labels:
            return None

        return {
            "triggered": True,
            "severity": "high",
            "matched_classes": matched_labels,
            "message": (
                f"Safety Alert ({', '.join(matched_labels)}): Potential hazardous or electronic components detected. "
                "Do NOT place in ordinary household wet or dry waste bins — use authorized hazardous or e-waste collection."
            ),
        }

    def classify(
        self,
        image_input: Union[str, Path, bytes],
        original_filename: str = "",
    ) -> Dict[str, Any]:
        if not self.is_available():
            raise ClassifierUnavailableError(
                "Local MobileCLIP2-S0 ONNX artifacts are missing or failed to load.",
                reason="model_missing",
            )

        pil_img = ImagePreprocessor.load_and_validate(image_input)
        safe_name = Path(original_filename).name if original_filename else "uploaded_image"

        # Flat/blank solid image safety guard (never default to Organic)
        rgb_arr = np.asarray(pil_img.convert("RGB"), dtype=np.float32)
        if float(rgb_arr.std()) < 3.0:
            logger.info("[CLIP] '%s' rejected as flat/solid texture -> Other", safe_name)
            return {
                "provider": self.provider_name,
                "waste_type": WasteType.OTHER.value,
                "confidence": 0.0,
                "decision_status": "ambiguous",
                "confidence_label": "Confirmation Required",
                "is_low_confidence": True,
                "fine_class": "mixed_unidentifiable",
                "india_bin": "Verification Required",
                "raw_prediction": WasteType.OTHER.value,
                "raw_class_idx": None,
                "raw_class_name": "blank_or_uniform_image",
                "object_name": "Unclear Object",
                "material": "unknown",
                "visible_condition": "blank or uniform surface",
                "multiple_objects": False,
                "detected_objects": [],
                "reasoning": "Image contains uniform or featureless pixels with insufficient visual detail.",
                "subtype": None,
                "model_used": self.display_provider,
                "model_version": self.model_version,
                "top_3_predictions": [],
                "hazard_warning": None,
                "message": "We're not completely sure what this item is. Please select the correct item below.",
            }

        tensor = self._preprocess_pil(pil_img)
        batch = np.expand_dims(tensor, axis=0)
        sims_b, probs_b = self._score_batch(batch)
        sims = sims_b[0]
        probs = probs_b[0]

        top_indices = np.argsort(-probs)[:3]
        top_3: List[Dict[str, Any]] = []
        for idx_np in top_indices:
            idx = int(idx_np)
            fc = self.classes[idx]
            meta = self.taxonomy_by_fine.get(fc, {})
            top_3.append({
                "fine_class": fc,
                "display_name": meta.get("display_name", fc),
                "waste_type": meta.get("top_level_category", WasteType.OTHER.value),
                "india_bin": meta.get("india_bin", "Verification Required"),
                "confidence": round(float(probs[idx]), 4),
                "cosine_similarity": round(float(sims[idx]), 4),
            })

        best_idx = int(top_indices[0])
        second_idx = int(top_indices[1])
        best_fc = self.classes[best_idx]
        best_meta = self.taxonomy_by_fine.get(best_fc, {})
        best_cat = best_meta.get("top_level_category", WasteType.OTHER.value)
        best_prob = float(probs[best_idx])
        second_prob = float(probs[second_idx])
        best_sim = float(sims[best_idx])
        second_cat = self.taxonomy_by_fine.get(self.classes[second_idx], {}).get("top_level_category")

        # 1. Check for multiple distinct foreground waste items when cross-category competition exists
        is_multiple, detected_objects, extra_metas = self._detect_multiple_objects(pil_img, sims, probs)
        hazard_warning = self._build_hazard_warning(best_meta, top_3, extra_metas=extra_metas)

        if is_multiple:
            obj_list = ", ".join(detected_objects)
            logger.info("[CLIP] '%s' -> multiple_objects=%s", safe_name, detected_objects)
            return {
                "provider": self.provider_name,
                "waste_type": WasteType.OTHER.value,
                "confidence": round(best_prob, 4),
                "decision_status": "multiple_objects",
                "confidence_label": "Multiple Objects Detected",
                "is_low_confidence": True,
                "fine_class": "mixed_unidentifiable",
                "india_bin": "Verification Required",
                "raw_prediction": best_cat,
                "raw_class_idx": best_idx,
                "raw_class_name": best_fc,
                "object_name": "Multiple Items",
                "material": "mixed",
                "visible_condition": "multiple objects visible",
                "multiple_objects": True,
                "detected_objects": detected_objects,
                "reasoning": f"Detected multiple distinct waste items ({obj_list}) across the frame.",
                "subtype": None,
                "model_used": self.display_provider,
                "model_version": self.model_version,
                "top_3_predictions": top_3,
                "hazard_warning": hazard_warning,
                "message": (
                    f"Multiple objects detected ({obj_list}). Please select the specific item you want to classify "
                    "below or upload a close-up photo of one item at a time."
                ),
            }

        # 2. Ambiguity & uncertainty gating (never output uncertain items as Organic)
        cross_cat_close = (best_cat != second_cat) and ((best_prob - second_prob) < self.cross_category_margin) and (best_prob < 0.60)
        is_ambiguous = (
            best_fc == "mixed_unidentifiable"
            or best_cat == WasteType.OTHER.value
            or best_sim < self.min_cosine_sim
            or best_prob < self.confidence_threshold
            or cross_cat_close
        )

        if is_ambiguous:
            logger.info(
                "[CLIP] '%s' -> ambiguous/Other (top=%s cat=%s p=%.3f sim=%.3f)",
                safe_name,
                best_fc,
                best_cat,
                best_prob,
                best_sim,
            )
            return {
                "provider": self.provider_name,
                "waste_type": WasteType.OTHER.value,
                "confidence": round(best_prob, 4),
                "decision_status": "ambiguous",
                "confidence_label": "Confirmation Required",
                "is_low_confidence": True,
                "fine_class": best_fc if best_cat == WasteType.OTHER.value else "mixed_unidentifiable",
                "india_bin": "Verification Required",
                "raw_prediction": best_cat,
                "raw_class_idx": best_idx,
                "raw_class_name": best_fc,
                "object_name": best_meta.get("display_name", "Unclear Object") if best_sim >= self.min_cosine_sim else "Unclear Object",
                "material": best_meta.get("subtype", "unknown") if best_sim >= self.min_cosine_sim else "unknown",
                "visible_condition": "uncertain or ambiguous visual match",
                "multiple_objects": False,
                "detected_objects": [],
                "reasoning": (
                    f"Top visual similarity {best_sim:.3f} (margin {best_prob - second_prob:.2f}) requires user confirmation."
                ),
                "subtype": None,
                "model_used": self.display_provider,
                "model_version": self.model_version,
                "top_3_predictions": top_3,
                "hazard_warning": hazard_warning,
                "message": "We're not completely sure what this item is. Please select the correct item below.",
            }

        # 3. Confident taxonomy-mapped match
        logger.info(
            "[CLIP] '%s' -> fine=%s cat=%s p=%.3f sim=%.3f",
            safe_name,
            best_fc,
            best_cat,
            best_prob,
            best_sim,
        )
        return {
            "provider": self.provider_name,
            "waste_type": best_cat,
            "confidence": round(best_prob, 4),
            "decision_status": "verified",
            "confidence_label": f"Local MobileCLIP2-S0 ({round(best_prob * 100)}% match)",
            "is_low_confidence": False,
            "fine_class": best_fc,
            "india_bin": best_meta.get("india_bin", "Dry Recyclable (Blue Bin)"),
            "raw_prediction": best_cat,
            "raw_class_idx": best_idx,
            "raw_class_name": best_fc,
            "object_name": best_meta.get("display_name", best_fc),
            "material": best_meta.get("subtype", best_cat),
            "visible_condition": "clearly identifiable",
            "multiple_objects": False,
            "detected_objects": [],
            "reasoning": f"Matched '{best_meta.get('display_name', best_fc)}' visually via local zero-shot CLIP embeddings (cosine={best_sim:.3f}).",
            "subtype": best_meta.get("subtype"),
            "model_used": self.display_provider,
            "model_version": self.model_version,
            "top_3_predictions": top_3,
            "hazard_warning": hazard_warning,
            "message": None,
        }
