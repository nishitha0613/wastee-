#!/usr/bin/env python3
"""Compare ONNXWasteClassifier vs GeminiVisionClassifier across verified EcoCycle regression images.

Usage:
    # Run ONNX benchmark offline (always works) + Gemini if GEMINI_API_KEY is set:
    cd backend && .venv/bin/python ml/compare_onnx_vs_gemini.py
"""
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings
from app.services.gemini_classifier import GeminiVisionClassifier
from app.services.waste_classifier import ClassifierUnavailableError, ONNXWasteClassifier

# Gemini 2.5 Flash standard paid pricing ($0.30 / 1M input tokens, $2.50 / 1M output tokens)
INPUT_USD_PER_M = 0.30
OUTPUT_USD_PER_M = 2.50


def build_regression_set(backend_dir: Path) -> List[Dict]:
    fixtures = backend_dir / "tests" / "fixtures" / "images"
    processed = backend_dir / "ml" / "data" / "processed" / "test"
    raw_hf = backend_dir / "ml" / "data" / "raw" / "hf_targeted"

    candidates = [
        {"name": "Transparent PET Bottle (Fixture)", "path": fixtures / "test_plastic_bottle.jpg", "expected_cat": "Plastic", "expected_fine": "plastic_bottle_pet"},
        {"name": "User Uploaded PET Bottle (Black Stool + Green Turf)", "path": backend_dir / "uploads" / "f0eaba10ecfc4a0f98dda2aef036db50.jpg", "expected_cat": "Plastic", "expected_fine": "plastic_bottle_pet"},
        {"name": "Green Plastic Bottle (HF Water Bottle)", "path": raw_hf / "water_bottle" / "imnet1k_water_bott_0010.jpg", "expected_cat": "Plastic", "expected_fine": "plastic_bottle_pet"},
        {"name": "Crushed Plastic Bottle (TACO Crop)", "path": processed / "plastic_bottle_pet" / "taco_00003_cf648836.jpg" if (processed / "plastic_bottle_pet" / "taco_00003_cf648836.jpg").exists() else next((processed / "plastic_bottle_pet").glob("taco_*.jpg"), fixtures / "test_plastic_bottle.jpg"), "expected_cat": "Plastic", "expected_fine": "plastic_bottle_pet"},
        {"name": "Laptop", "path": next((processed / "laptop").glob("*.jpg"), raw_hf / "laptop" / "imnet1k_laptop_lap_0000.jpg"), "expected_cat": "E-Waste", "expected_fine": "laptop"},
        {"name": "Keyboard", "path": fixtures / "test_ewaste_keyboard.jpg", "expected_cat": "E-Waste", "expected_fine": "keyboard_mouse"},
        {"name": "Mobile Phone", "path": raw_hf / "phone" / "imnet1k_cellular_t_0000.jpg", "expected_cat": "E-Waste", "expected_fine": "phone"},
        {"name": "Steel Can", "path": fixtures / "test_steel_can.jpg", "expected_cat": "Metal", "expected_fine": "steel_can"},
        {"name": "Glass Bottle", "path": fixtures / "test_glass_bottle.jpg", "expected_cat": "Glass", "expected_fine": "glass_bottle_green"},
        {"name": "Cardboard", "path": fixtures / "test_paper_carton.jpg", "expected_cat": "Paper", "expected_fine": "cardboard"},
        {"name": "Banana", "path": raw_hf / "banana" / "imnet1k_banana_0000.jpg", "expected_cat": "Organic", "expected_fine": "fruit_veg_peel"},
        {"name": "Household Battery", "path": fixtures / "test_hazardous_battery.jpg", "expected_cat": "Hazardous", "expected_fine": "battery_household"},
        {"name": "Unclear / Ambiguous Object", "path": fixtures / "test_other_ambiguous.jpg", "expected_cat": "Other", "expected_fine": "mixed_unidentifiable"},
    ]
    return [c for c in candidates if Path(c["path"]).exists()]


def main():
    backend_dir = Path(__file__).resolve().parent.parent
    settings = get_settings()
    onnx_clf = ONNXWasteClassifier(backend_dir / (settings.AI_MODEL_PATH or "app/models_ml/waste_classifier.onnx"))
    gemini_clf = GeminiVisionClassifier()
    gemini_ready = gemini_clf.is_available()

    items = build_regression_set(backend_dir)
    print(f"Found {len(items)} verified regression images.")
    print(f"ONNX available: {onnx_clf.is_available()} ({onnx_clf.model_version})")
    print(f"Gemini available: {gemini_ready} ({gemini_clf.model})\n")

    onnx_lat = []
    gemini_lat = []
    onnx_correct = 0
    gemini_correct = 0
    total_in_tokens = 0
    total_out_tokens = 0
    rows = []

    for item in items:
        p = Path(item["path"])
        t0 = time.perf_counter()
        o_res = onnx_clf.classify(p, p.name)
        o_ms = (time.perf_counter() - t0) * 1000.0
        onnx_lat.append(o_ms)
        o_ok = o_res["waste_type"] == item["expected_cat"]
        if o_ok:
            onnx_correct += 1

        g_str = "SKIPPED (no GEMINI_API_KEY)"
        g_ok: Optional[bool] = None
        if gemini_ready:
            try:
                t1 = time.perf_counter()
                g_res = gemini_clf.classify(p, p.name)
                g_ms = (time.perf_counter() - t1) * 1000.0
                gemini_lat.append(g_ms)
                g_ok = g_res["waste_type"] == item["expected_cat"]
                if g_ok:
                    gemini_correct += 1
                u = g_res.get("usage") or {}
                total_in_tokens += int(u.get("prompt_token_count") or 0)
                total_out_tokens += int(u.get("candidates_token_count") or 0)
                g_str = f"{g_res['waste_type']} / {g_res['fine_class']} ({g_res.get('object_name')}) [{g_ms:.0f}ms]"
            except ClassifierUnavailableError as exc:
                g_str = f"UNAVAILABLE ({exc.reason}: {exc})"

        o_str = f"{o_res['waste_type']} / {o_res['fine_class']} (conf={o_res['confidence']}) [{o_ms:.1f}ms]"
        rows.append((item["name"], item["expected_cat"], o_str, o_ok, g_str, g_ok))
        print(f"- {item['name']} (expected {item['expected_cat']})")
        print(f"    ONNX:   {'PASS' if o_ok else 'FAIL'} -> {o_str}")
        print(f"    Gemini: {('PASS' if g_ok else 'FAIL') if g_ok is not None else 'N/A '} -> {g_str}")

    print("\n=== SUMMARY ===")
    print(f"ONNX Correct:   {onnx_correct}/{len(items)} | Mean Latency: {statistics.mean(onnx_lat):.2f} ms")
    if gemini_lat:
        est_cost = (total_in_tokens / 1e6) * INPUT_USD_PER_M + (total_out_tokens / 1e6) * OUTPUT_USD_PER_M
        print(f"Gemini Correct: {gemini_correct}/{len(gemini_lat)} | Mean Latency: {statistics.mean(gemini_lat):.1f} ms")
        print(f"Gemini Tokens:  in={total_in_tokens}, out={total_out_tokens} | Est. Cost: ${est_cost:.6f} USD")


if __name__ == "__main__":
    main()
