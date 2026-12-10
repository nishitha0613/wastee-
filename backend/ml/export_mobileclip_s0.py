#!/usr/bin/env python3
"""Export EcoCycle's primary offline MobileCLIP2-S0 Vision ONNX + 41-class text embeddings.

Produces lightweight production artifacts requiring ONLY numpy + onnxruntime + Pillow:
- backend/app/models_ml/clip_vision_s0.onnx (~43.7 MB)
- backend/app/models_ml/clip_text_embeddings.npy (shape: [41, 512], float32)
- backend/app/models_ml/clip_model_card.json (exact preprocess params & taxonomy metadata)

Usage:
    cd backend && HF_HUB_OFFLINE=1 ml/.venv/bin/python ml/export_mobileclip_s0.py
"""
import datetime as dt
import json
import statistics
import time
from pathlib import Path
from typing import Dict, List

import numpy as np
import onnxruntime as ort
import open_clip
import torch
from PIL import Image, ImageOps

BACKEND_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BACKEND_DIR / "app" / "models_ml"
PROMPTS_PATH = BACKEND_DIR / "ml" / "clip_prompts.json"

MODEL_NAME = "MobileCLIP2-S0"
PRETRAINED = "dfndr2b"
MODEL_VERSION = "ecocycle-mobileclip2-s0-v1.0.0"


class VisionEncoderWrapper(torch.nn.Module):
    def __init__(self, clip_model):
        super().__init__()
        self.clip_model = clip_model

    def forward(self, image: torch.Tensor) -> torch.Tensor:
        return self.clip_model.encode_image(image, normalize=True)


def preprocess_clip_numpy(pil_img: Image.Image, img_size: int, mean: List[float], std: List[float]) -> np.ndarray:
    """Exact numpy/Pillow equivalent of open_clip's MobileCLIP2-S0 validation transform:
    EXIF transpose -> RGB -> Resize shortest edge to img_size (bicubic/bilinear matching open_clip) -> CenterCrop -> float [0,1] -> normalize.
    """
    im = ImageOps.exif_transpose(pil_img)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        if im.mode != "RGBA":
            im = im.convert("RGBA")
        bg.paste(im, mask=im.split()[-1])
        im = bg
    elif im.mode != "RGB":
        im = im.convert("RGB")

    w, h = im.size
    if min(w, h) != img_size:
        if w < h:
            nw = img_size
            nh = int(round(h * (img_size / float(w))))
        else:
            nh = img_size
            nw = int(round(w * (img_size / float(h))))
        im = im.resize((nw, nh), Image.Resampling.BILINEAR)

    w, h = im.size
    left = max(0, (w - img_size) // 2)
    top = max(0, (h - img_size) // 2)
    im = im.crop((left, top, left + img_size, top + img_size))

    arr = np.asarray(im, dtype=np.float32) / 255.0
    m = np.array(mean, dtype=np.float32)
    s = np.array(std, dtype=np.float32)
    arr = (arr - m) / s
    chw = np.transpose(arr, (2, 0, 1))
    return np.expand_dims(chw, axis=0).astype(np.float32)


def main() -> None:
    taxonomy = json.loads((MODELS_DIR / "taxonomy.json").read_text(encoding="utf-8"))["classes"]
    fine_classes = [c["fine_class"] for c in taxonomy]
    tax_by_fine = {c["fine_class"]: c for c in taxonomy}
    prompt_map: Dict[str, List[str]] = json.loads(PROMPTS_PATH.read_text(encoding="utf-8"))

    missing_prompts = [fc for fc in fine_classes if not prompt_map.get(fc)]
    if missing_prompts:
        raise RuntimeError(f"Missing visual prompts for taxonomy classes: {missing_prompts}")

    print(f"Loading {MODEL_NAME} ({PRETRAINED})...")
    model, _, preprocess_val = open_clip.create_model_and_transforms(MODEL_NAME, pretrained=PRETRAINED)
    tokenizer = open_clip.get_tokenizer(MODEL_NAME)
    model.eval()

    # Extract exact preprocess parameters from open_clip transform
    img_size = 256
    mean = [0.0, 0.0, 0.0]
    std = [1.0, 1.0, 1.0]
    interpolation = "bilinear"
    for tf in getattr(preprocess_val, "transforms", []):
        cname = type(tf).__name__
        if cname == "Resize":
            sz = tf.size
            img_size = sz[0] if isinstance(sz, (tuple, list)) else int(sz)
            interpolation = str(getattr(tf, "interpolation", "bilinear")).split(".")[-1].lower()
        elif cname == "CenterCrop":
            sz = tf.size
            img_size = sz[0] if isinstance(sz, (tuple, list)) else int(sz)
        elif cname == "Normalize":
            mean = [float(x) for x in tf.mean]
            std = [float(x) for x in tf.std]

    # Build L2-normalized [41, D] text embedding centroids
    text_vecs = []
    with torch.no_grad():
        for fc in fine_classes:
            toks = tokenizer(prompt_map[fc])
            tfeats = model.encode_text(toks, normalize=True)
            centroid = tfeats.mean(dim=0)
            centroid = centroid / centroid.norm(dim=-1, keepdim=True)
            text_vecs.append(centroid.cpu().numpy().astype(np.float32))
    text_embs = np.stack(text_vecs, axis=0)
    logit_scale = float(getattr(model, "logit_scale", torch.tensor(np.log(100.0))).exp().item())

    # Export ONNX Vision Encoder
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    onnx_path = MODELS_DIR / "clip_vision_s0.onnx"
    emb_path = MODELS_DIR / "clip_text_embeddings.npy"
    card_path = MODELS_DIR / "clip_model_card.json"

    wrapper = VisionEncoderWrapper(model).eval()
    dummy = torch.randn(1, 3, img_size, img_size, dtype=torch.float32)
    with torch.no_grad():
        pt_out = wrapper(dummy).numpy()

    torch.onnx.export(
        wrapper,
        dummy,
        str(onnx_path),
        export_params=True,
        opset_version=17,
        do_constant_folding=True,
        input_names=["image"],
        output_names=["embedding"],
        dynamic_axes={"image": {0: "batch_size"}, "embedding": {0: "batch_size"}},
        dynamo=False,
    )

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    sess = ort.InferenceSession(str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    ort_out = sess.run(None, {in_name: dummy.numpy()})[0]
    max_diff = float(np.max(np.abs(pt_out - ort_out)))
    if max_diff >= 1e-4:
        raise RuntimeError(f"ONNX vs PyTorch parity check failed: max_diff={max_diff}")

    np.save(str(emb_path), text_embs)

    size_mb = round(onnx_path.stat().st_size / (1024 * 1024), 2)
    card = {
        "model_version": MODEL_VERSION,
        "architecture": MODEL_NAME,
        "pretrained": PRETRAINED,
        "onnx_filename": onnx_path.name,
        "embeddings_filename": emb_path.name,
        "size_mb": size_mb,
        "embedding_dim": int(text_embs.shape[1]),
        "num_classes": len(fine_classes),
        "classes": fine_classes,
        "logit_scale": round(logit_scale, 4),
        "input_size": img_size,
        "normalization": {"mean": mean, "std": std, "interpolation": interpolation},
        "thresholds": {
            "confidence_threshold": 0.42,
            "cross_category_margin": 0.10,
            "min_cosine_sim": 0.165,
            "hazard_top3_prob": 0.25,
        },
        "parity_max_diff": max_diff,
        "exported_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    card_path.write_text(json.dumps(card, indent=2), encoding="utf-8")
    print(f"Exported {onnx_path.name} ({size_mb} MB), {emb_path.name} {text_embs.shape}, max_diff={max_diff:.2e}")

    # Evaluate numpy+ORT parity against 13-image regression set + extra fixture images
    fixtures = BACKEND_DIR / "tests" / "fixtures" / "images"
    processed = BACKEND_DIR / "ml" / "data" / "processed" / "test"
    raw_hf = BACKEND_DIR / "ml" / "data" / "raw" / "hf_targeted"
    items = [
        {"name": "Transparent PET Bottle (Fixture)", "path": fixtures / "test_plastic_bottle.jpg", "expected_cat": "Plastic"},
        {"name": "User Uploaded PET Bottle (Black Stool + Green Turf)", "path": BACKEND_DIR / "uploads" / "f0eaba10ecfc4a0f98dda2aef036db50.jpg", "expected_cat": "Plastic"},
        {"name": "Green Plastic Bottle (HF Water Bottle)", "path": raw_hf / "water_bottle" / "imnet1k_water_bott_0010.jpg", "expected_cat": "Plastic"},
        {"name": "Crushed Plastic Bottle (TACO Crop)", "path": next((processed / "plastic_bottle_pet").glob("taco_*.jpg")), "expected_cat": "Plastic"},
        {"name": "Laptop", "path": next((processed / "laptop").glob("*.jpg")), "expected_cat": "E-Waste"},
        {"name": "Keyboard", "path": fixtures / "test_ewaste_keyboard.jpg", "expected_cat": "E-Waste"},
        {"name": "Mobile Phone", "path": raw_hf / "phone" / "imnet1k_cellular_t_0000.jpg", "expected_cat": "E-Waste"},
        {"name": "Steel Can", "path": fixtures / "test_steel_can.jpg", "expected_cat": "Metal"},
        {"name": "Glass Bottle", "path": fixtures / "test_glass_bottle.jpg", "expected_cat": "Glass"},
        {"name": "Cardboard", "path": fixtures / "test_paper_carton.jpg", "expected_cat": "Paper"},
        {"name": "Banana", "path": raw_hf / "banana" / "imnet1k_banana_0000.jpg", "expected_cat": "Organic"},
        {"name": "Household Battery", "path": fixtures / "test_hazardous_battery.jpg", "expected_cat": "Hazardous"},
        {"name": "Unclear / Ambiguous Object", "path": fixtures / "test_other_ambiguous.jpg", "expected_cat": "Other"},
        {"name": "Fixture Food Organic", "path": fixtures / "test_food_organic.jpg", "expected_cat": "Organic"},
        {"name": "Fixture Metal Energy Can", "path": fixtures / "test_metal_can.jpg", "expected_cat": "Metal"},
    ]

    print("\n=== ZERO-TORCH PURE NUMPY+ORT EVALUATION ===")
    latencies = []
    ok_13 = 0
    for idx_item, it in enumerate(items):
        if not Path(it["path"]).exists():
            continue
        with Image.open(it["path"]) as im:
            x = preprocess_clip_numpy(im, img_size, mean, std)
        if not latencies:
            _ = sess.run(None, {in_name: x})
        t0 = time.perf_counter()
        emb = sess.run(None, {in_name: x})[0][0]
        emb = emb / (np.linalg.norm(emb) + 1e-8)
        sims = text_embs @ emb
        logits = sims * min(logit_scale, 100.0)
        exp_l = np.exp(logits - np.max(logits))
        probs = exp_l / np.sum(exp_l)
        ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(ms)

        top3_idx = np.argsort(-probs)[:3]
        fc = fine_classes[int(top3_idx[0])]
        cat = tax_by_fine[fc]["top_level_category"]
        p1 = float(probs[int(top3_idx[0])])
        sim1 = float(sims[int(top3_idx[0])])
        top3_fmt = [(fine_classes[int(i)], round(float(probs[int(i)]), 3), round(float(sims[int(i)]), 3)) for i in top3_idx]
        ok = cat == it["expected_cat"]
        if idx_item < 13 and ok:
            ok_13 += 1
        print(f"  {'PASS' if ok else 'FAIL'} | {it['name']:52s} | exp={it['expected_cat']:9s} got={cat:9s} ({fc:25s} p={p1:.3f} sim={sim1:.3f}) [{ms:.1f}ms] top3={top3_fmt}")

    print(f"\n13-Image Benchmark Score: {ok_13}/13 ({ok_13/13*100:.1f}%) | mean_latency={statistics.mean(latencies):.1f}ms")


if __name__ == "__main__":
    main()
