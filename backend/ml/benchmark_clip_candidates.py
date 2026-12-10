#!/usr/bin/env python3
"""Benchmark Open-Source Zero-Shot Vision Models (MobileCLIP / CLIP / SigLIP2) vs Legacy ONNX.

Runs locally without paid APIs or external runtime calls once weights are cached.
Evaluates the 41-class EcoCycle taxonomy via prompt-ensemble cosine similarity,
exports Vision Encoder to ONNX, and measures:
- Exact 13-image regression accuracy & per-image predictions
- Mean CPU latency (ms)
- Vision ONNX model size (MB) + runtime RSS memory (MB)

Usage:
    cd backend && ml/.venv/bin/python ml/benchmark_clip_candidates.py
"""
import json
import resource
import statistics
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import onnxruntime as ort
import open_clip
import torch
from PIL import Image, ImageOps

BACKEND_DIR = Path(__file__).resolve().parent.parent


def load_taxonomy_classes() -> List[Dict]:
    return json.loads((BACKEND_DIR / "app" / "models_ml" / "taxonomy.json").read_text(encoding="utf-8"))["classes"]


def build_regression_set_local() -> List[Dict]:
    fixtures = BACKEND_DIR / "tests" / "fixtures" / "images"
    processed = BACKEND_DIR / "ml" / "data" / "processed" / "test"
    raw_hf = BACKEND_DIR / "ml" / "data" / "raw" / "hf_targeted"

    candidates = [
        {"name": "Transparent PET Bottle (Fixture)", "path": fixtures / "test_plastic_bottle.jpg", "expected_cat": "Plastic"},
        {"name": "User Uploaded PET Bottle (Black Stool + Green Turf)", "path": BACKEND_DIR / "uploads" / "f0eaba10ecfc4a0f98dda2aef036db50.jpg", "expected_cat": "Plastic"},
        {"name": "Green Plastic Bottle (HF Water Bottle)", "path": raw_hf / "water_bottle" / "imnet1k_water_bott_0010.jpg", "expected_cat": "Plastic"},
        {"name": "Crushed Plastic Bottle (TACO Crop)", "path": next((processed / "plastic_bottle_pet").glob("taco_*.jpg"), fixtures / "test_plastic_bottle.jpg"), "expected_cat": "Plastic"},
        {"name": "Laptop", "path": next((processed / "laptop").glob("*.jpg"), raw_hf / "laptop" / "imnet1k_laptop_lap_0000.jpg"), "expected_cat": "E-Waste"},
        {"name": "Keyboard", "path": fixtures / "test_ewaste_keyboard.jpg", "expected_cat": "E-Waste"},
        {"name": "Mobile Phone", "path": raw_hf / "phone" / "imnet1k_cellular_t_0000.jpg", "expected_cat": "E-Waste"},
        {"name": "Steel Can", "path": fixtures / "test_steel_can.jpg", "expected_cat": "Metal"},
        {"name": "Glass Bottle", "path": fixtures / "test_glass_bottle.jpg", "expected_cat": "Glass"},
        {"name": "Cardboard", "path": fixtures / "test_paper_carton.jpg", "expected_cat": "Paper"},
        {"name": "Banana", "path": raw_hf / "banana" / "imnet1k_banana_0000.jpg", "expected_cat": "Organic"},
        {"name": "Household Battery", "path": fixtures / "test_hazardous_battery.jpg", "expected_cat": "Hazardous"},
        {"name": "Unclear / Ambiguous Object", "path": fixtures / "test_other_ambiguous.jpg", "expected_cat": "Other"},
    ]
    return [c for c in candidates if Path(c["path"]).exists()]


def run_existing_onnx_baseline(items: List[Dict], tax_by_fine: Dict[str, Dict]) -> Dict:
    onnx_path = BACKEND_DIR / "app" / "models_ml" / "waste_classifier.onnx"
    card = json.loads((BACKEND_DIR / "app" / "models_ml" / "model_card.json").read_text(encoding="utf-8"))
    classes = card["classes"]
    temp = float(card.get("temperature", 1.0))
    mean = np.array(card["normalization"]["mean"], dtype=np.float32)
    std = np.array(card["normalization"]["std"], dtype=np.float32)
    sz = int(card.get("input_size", 224))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    sess = ort.InferenceSession(str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name

    def _prep(pil_im: Image.Image) -> np.ndarray:
        im = ImageOps.exif_transpose(pil_im).convert("RGB")
        scale = sz / float(max(im.width, im.height))
        nw, nh = max(1, int(round(im.width * scale))), max(1, int(round(im.height * scale)))
        rs = im.resize((nw, nh), Image.Resampling.BILINEAR)
        canvas = Image.new("RGB", (sz, sz), (124, 116, 104))
        canvas.paste(rs, ((sz - nw) // 2, (sz - nh) // 2))
        arr = np.array(canvas, dtype=np.float32) / 255.0
        t1 = np.transpose((arr - mean) / std, (2, 0, 1))
        arr_f = np.array(canvas.transpose(Image.Transpose.FLIP_LEFT_RIGHT), dtype=np.float32) / 255.0
        t2 = np.transpose((arr_f - mean) / std, (2, 0, 1))
        return np.stack([t1, t2], axis=0)

    latencies = []
    ok_cnt = 0
    results = []
    for item in items:
        with Image.open(item["path"]) as im:
            batch = _prep(im)
        if not latencies:
            _ = sess.run(None, {in_name: batch})
        t0 = time.perf_counter()
        logits = np.mean(sess.run(None, {in_name: batch})[0], axis=0) / max(temp, 1e-4)
        probs = np.exp(logits - np.max(logits))
        probs /= probs.sum()
        ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(ms)
        idx = int(np.argmax(probs))
        fc = classes[idx]
        p = float(probs[idx])
        raw_cat = tax_by_fine[fc]["top_level_category"]
        eff_cat = "Other" if (p < 0.60 or raw_cat == "Other") else raw_cat
        ok = eff_cat == item["expected_cat"]
        if ok:
            ok_cnt += 1
        results.append({"name": item["name"], "expected_cat": item["expected_cat"], "pred_cat": eff_cat, "fine_class": fc, "conf": round(p, 2), "ok": ok, "latency_ms": round(ms, 1)})
    return {
        "model_name": f"MobileNetV3-ONNX ({card.get('model_version')})",
        "size_mb": round(onnx_path.stat().st_size / (1024 * 1024), 2),
        "correct": ok_cnt,
        "total": len(items),
        "accuracy_pct": round(ok_cnt / len(items) * 100.0, 1),
        "mean_ms": round(statistics.mean(latencies), 1),
        "results": results,
    }

CANDIDATES = [
    ("MobileCLIP2-S0", "dfndr2b"),
    ("MobileCLIP2-S2", "dfndr2b"),
    ("ViT-B-32", "openai"),
    ("ViT-B-32-SigLIP2-256", "webli"),
]


def _get_rss_mb() -> float:
    # macOS ru_maxrss is in bytes; Linux is in KiB
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(rss / (1024 * 1024) if sys.platform == "darwin" else rss / 1024, 1)


def _preprocess_pil_for_clip(pil_img: Image.Image, preprocess_tf) -> np.ndarray:
    im = ImageOps.exif_transpose(pil_img)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        if im.mode != "RGBA":
            im = im.convert("RGBA")
        bg.paste(im, mask=im.split()[-1])
        im = bg
    elif im.mode != "RGB":
        im = im.convert("RGB")
    t = preprocess_tf(im).unsqueeze(0).numpy().astype(np.float32)
    return t


class VisionWrapper(torch.nn.Module):
    def __init__(self, clip_model):
        super().__init__()
        self.clip_model = clip_model

    def forward(self, image: torch.Tensor) -> torch.Tensor:
        feats = self.clip_model.encode_image(image, normalize=True)
        return feats


def build_text_embeddings(model, tokenizer, fine_classes: List[str], prompt_map: Dict[str, List[str]]) -> np.ndarray:
    """Compute [num_classes, dim] L2-normalized text embedding centroids across prompt ensembles."""
    all_vecs = []
    model.eval()
    with torch.no_grad():
        for fc in fine_classes:
            prompts = prompt_map.get(fc) or [f"a photo of {fc.replace('_', ' ')}"]
            toks = tokenizer(prompts)
            tfeats = model.encode_text(toks, normalize=True)
            centroid = tfeats.mean(dim=0)
            centroid = centroid / centroid.norm(dim=-1, keepdim=True)
            all_vecs.append(centroid.cpu().numpy().astype(np.float32))
    return np.stack(all_vecs, axis=0)


def extract_preprocess_params(preprocess_tf) -> Dict:
    """Inspect torchvision CLIP preprocess transform to record exact resize/crop/mean/std for pure numpy runtime."""
    size = 224
    mean = [0.48145466, 0.4578275, 0.40821073]
    std = [0.26862954, 0.26130258, 0.27577711]
    interpolation = "bicubic"
    for tf in getattr(preprocess_tf, "transforms", []):
        cls_name = type(tf).__name__
        if cls_name == "Resize":
            sz = tf.size
            size = sz[0] if isinstance(sz, (tuple, list)) else int(sz)
            interpolation = str(getattr(tf, "interpolation", "bicubic")).split(".")[-1].lower()
        elif cls_name == "CenterCrop":
            sz = tf.size
            size = sz[0] if isinstance(sz, (tuple, list)) else int(sz)
        elif cls_name == "Normalize":
            mean = [float(x) for x in tf.mean]
            std = [float(x) for x in tf.std]
    return {"img_size": size, "mean": mean, "std": std, "interpolation": interpolation}


def evaluate_candidate(
    model_name: str,
    pretrained: str,
    fine_classes: List[str],
    tax_by_fine: Dict[str, Dict],
    prompt_map: Dict[str, List[str]],
    items: List[Dict],
    export_dir: Path,
) -> Dict:
    print(f"\n=== Evaluating {model_name} ({pretrained}) ===")
    t_load = time.perf_counter()
    model, _, preprocess_val = open_clip.create_model_and_transforms(model_name, pretrained=pretrained)
    tokenizer = open_clip.get_tokenizer(model_name)
    model.eval()
    load_sec = round(time.perf_counter() - t_load, 2)
    pp_info = extract_preprocess_params(preprocess_val)
    print(f"Loaded in {load_sec}s | preprocess={pp_info}")

    text_embs = build_text_embeddings(model, tokenizer, fine_classes, prompt_map)
    logit_scale = float(getattr(model, "logit_scale", torch.tensor(np.log(100.0))).exp().item())
    print(f"Text embeddings shape={text_embs.shape}, logit_scale={logit_scale:.2f}")

    # Export vision encoder to temporary ONNX to measure size + CPU ORT latency + parity
    slug = f"{model_name}_{pretrained}".replace("/", "_").replace("-", "_").lower()
    onnx_path = export_dir / f"{slug}_vision.onnx"
    wrapper = VisionWrapper(model).eval()
    dummy = torch.randn(1, 3, pp_info["img_size"], pp_info["img_size"], dtype=torch.float32)

    with torch.no_grad():
        pt_emb = wrapper(dummy).numpy()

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
    size_mb = round(onnx_path.stat().st_size / (1024 * 1024), 2)

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    sess = ort.InferenceSession(str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    ort_emb = sess.run(None, {in_name: dummy.numpy()})[0]
    max_diff = float(np.max(np.abs(pt_emb - ort_emb)))
    print(f"Exported ONNX: {onnx_path.name} ({size_mb} MB) | PyTorch parity max_diff={max_diff:.2e}")

    # Evaluate regression set via ONNX session
    latencies = []
    correct_cat = 0
    results = []
    for item in items:
        p = Path(item["path"])
        with Image.open(p) as im:
            x = _preprocess_pil_for_clip(im, preprocess_val)

        # Warm first iteration
        if not latencies:
            _ = sess.run(None, {in_name: x})

        t0 = time.perf_counter()
        img_emb = sess.run(None, {in_name: x})[0][0]
        img_emb = img_emb / (np.linalg.norm(img_emb) + 1e-8)
        sims = text_embs @ img_emb  # cosine similarity in [-1, 1]
        logits = sims * min(logit_scale, 100.0)
        exp_l = np.exp(logits - np.max(logits))
        probs = exp_l / np.sum(exp_l)
        lat_ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(lat_ms)

        top_idx = np.argsort(-probs)[:3]
        best_i = int(top_idx[0])
        best_fc = fine_classes[best_i]
        best_cat = tax_by_fine[best_fc]["top_level_category"]
        best_sim = float(sims[best_i])
        best_prob = float(probs[best_i])
        top3_str = [(fine_classes[int(i)], round(float(probs[int(i)]), 3), round(float(sims[int(i)]), 3)) for i in top_idx]

        # Check ambiguity: if low cosine sim or mixed_unidentifiable -> Other
        eff_cat = "Other" if (best_fc == "mixed_unidentifiable" or best_sim < 0.16) else best_cat
        ok = eff_cat == item["expected_cat"]
        if ok:
            correct_cat += 1

        results.append({
            "name": item["name"],
            "expected_cat": item["expected_cat"],
            "pred_cat": eff_cat,
            "fine_class": best_fc,
            "prob": round(best_prob, 3),
            "cos_sim": round(best_sim, 3),
            "top3": top3_str,
            "ok": ok,
            "latency_ms": round(lat_ms, 1),
        })
        print(
            f"  {'PASS' if ok else 'FAIL'} | {item['name'][:34]:34s} | exp={item['expected_cat']:9s} "
            f"got={eff_cat:9s} ({best_fc:22s} p={best_prob:.2f} sim={best_sim:.3f}) [{lat_ms:.1f}ms]"
        )

    mean_ms = round(statistics.mean(latencies), 1)
    p95_ms = round(sorted(latencies)[int(0.95 * len(latencies))], 1)
    rss_mb = _get_rss_mb()
    print(f"--> {model_name}: {correct_cat}/{len(items)} ({correct_cat / len(items) * 100:.1f}%) | "
          f"mean={mean_ms}ms p95={p95_ms}ms | size={size_mb} MB | proc_peak_rss={rss_mb} MB")

    return {
        "model_name": model_name,
        "pretrained": pretrained,
        "onnx_path": str(onnx_path),
        "size_mb": size_mb,
        "max_diff": max_diff,
        "correct": correct_cat,
        "total": len(items),
        "accuracy_pct": round(correct_cat / len(items) * 100.0, 1),
        "mean_ms": mean_ms,
        "p95_ms": p95_ms,
        "peak_rss_mb": rss_mb,
        "preprocess": pp_info,
        "logit_scale": round(logit_scale, 2),
        "results": results,
    }


def main():
    tax_classes = load_taxonomy_classes()
    fine_classes = [c["fine_class"] for c in tax_classes]
    tax_by_fine = {c["fine_class"]: c for c in tax_classes}
    prompt_map = json.loads((BACKEND_DIR / "ml" / "clip_prompts.json").read_text(encoding="utf-8"))
    items = build_regression_set_local()

    # 1. Baseline ONNX metrics
    print(f"Running benchmark on {len(items)} regression images across {len(fine_classes)} taxonomy classes.")
    baseline = run_existing_onnx_baseline(items, tax_by_fine)
    print(f"\nBaseline ONNX: {baseline['correct']}/{len(items)} ({baseline['accuracy_pct']}%) | mean={baseline['mean_ms']}ms | size={baseline['size_mb']} MB")

    export_dir = BACKEND_DIR / "ml" / "data" / "clip_eval"
    export_dir.mkdir(parents=True, exist_ok=True)

    candidate_reports = []
    for m_name, pre in CANDIDATES:
        try:
            rep = evaluate_candidate(m_name, pre, fine_classes, tax_by_fine, prompt_map, items, export_dir)
            candidate_reports.append(rep)
        except Exception as exc:
            print(f"Candidate {m_name} ({pre}) failed: {exc}")

    report_path = export_dir / "benchmark_report.json"
    report_path.write_text(json.dumps({"baseline": baseline, "candidates": candidate_reports}, indent=2), encoding="utf-8")
    print(f"\nSaved full benchmark JSON -> {report_path}")


if __name__ == "__main__":
    main()
