"""Tests for Real AI Waste Classification, Taxonomy, Knowledge Base, Safety Rules, and Feedback."""
import io
import json
import tempfile
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from app.models.waste_report import WasteType
from app.services.disposal_guidance import get_disposal_guidance
from app.services.knowledge_base import get_kb_count, search_knowledge_base
from app.services.recycling_guidance import get_recycling_guidance, load_taxonomy_data
from app.services.waste_classifier import (
    DevelopmentWasteClassifier,
    ONNXWasteClassifier,
    classify_waste,
    get_model_health,
    get_taxonomy,
    get_waste_classifier,
)
from tests.conftest import make_test_image


def test_taxonomy_integrity():
    """Every fine class in taxonomy.json must roll up to one of the 8 top-level categories and a valid India bin."""
    tax = load_taxonomy_data()
    valid_top = {wt.value for wt in WasteType}
    valid_bins = set(tax["india_bins"])
    classes = tax["classes"]
    assert len(classes) >= 35

    seen = set()
    for c in classes:
        fc = c["fine_class"]
        assert fc not in seen, f"Duplicate fine_class: {fc}"
        seen.add(fc)
        assert c["top_level_category"] in valid_top, f"Invalid top_level_category for {fc}"
        assert c["india_bin"] in valid_bins, f"Invalid india_bin for {fc}"
        assert len(c.get("action_steps", [])) >= 2
        assert len(c.get("precautions", [])) >= 2


def test_onnx_model_loaded_and_healthy():
    """Verify the trained ONNX model and model_card.json load cleanly (not fallback)."""
    clf = get_waste_classifier()
    assert isinstance(clf, ONNXWasteClassifier), f"Expected ONNXWasteClassifier, got {type(clf)}"
    assert clf.is_available() is True
    health = get_model_health()
    assert health["model_loaded"] is True
    assert health["model_version"] is not None
    assert health["taxonomy_classes"] >= 35


def test_plastic_bottle_never_classified_as_organic_or_hazardous():
    fixtures_dir = Path(__file__).parent / "fixtures" / "images"
    sample_bottle_path = fixtures_dir / "test_plastic_bottle.jpg"
    assert sample_bottle_path.exists()

    result = classify_waste(sample_bottle_path, original_filename="IMG_83921.jpg")
    assert result["waste_type"] == WasteType.PLASTIC.value, f"Got {result}"
    assert result["confidence"] >= 0.60
    assert not result["is_low_confidence"]
    assert len(result["top_3_predictions"]) == 3


def test_confidence_threshold_and_margin_fallback():
    classifier = get_waste_classifier()
    raw_mock = {
        "waste_type": WasteType.PLASTIC.value,
        "confidence": 0.45,
        "fine_class": "plastic_bottle_pet",
        "india_bin": "Dry Recyclable (Blue Bin)",
        "raw_class_name": "ambiguous_object",
        "top_3_predictions": [
            {"fine_class": "plastic_bottle_pet", "display_name": "PET Plastic Bottle", "waste_type": "Plastic", "india_bin": "Dry Recyclable (Blue Bin)", "confidence": 0.45},
            {"fine_class": "glass_bottle_clear", "display_name": "Clear Glass Bottle", "waste_type": "Glass", "india_bin": "Dry Recyclable (Blue Bin)", "confidence": 0.40},
        ],
        "model_used": "TestModel",
    }
    evaluated = classifier.apply_confidence_threshold(raw_mock, threshold=0.60)
    assert evaluated["waste_type"] == WasteType.OTHER.value
    assert evaluated["is_low_confidence"] is True
    assert len(evaluated["top_3_predictions"]) == 2
    assert "Identification uncertain" in evaluated["message"]


def test_hazard_warning_triggered_for_battery_and_ewaste():
    fixtures_dir = Path(__file__).parent / "fixtures" / "images"
    res_batt = classify_waste(fixtures_dir / "test_hazardous_battery.jpg", original_filename="item1.jpg")
    assert res_batt["waste_type"] == WasteType.HAZARDOUS.value
    assert res_batt["hazard_warning"] is not None
    assert res_batt["hazard_warning"]["triggered"] is True

    res_ew = classify_waste(fixtures_dir / "test_ewaste_keyboard.jpg", original_filename="item2.jpg")
    assert res_ew["waste_type"] == WasteType.E_WASTE.value
    assert res_ew["hazard_warning"] is not None
    assert res_ew["hazard_warning"]["triggered"] is True


def test_all_waste_categories_have_specific_guidance_and_bins():
    expected_bin_mappings = {
        WasteType.PLASTIC.value: "Dry Waste / Plastic Recycling",
        WasteType.PAPER.value: "Paper Recycling",
        WasteType.GLASS.value: "Glass Recycling",
        WasteType.METAL.value: "Metal Recycling",
        WasteType.ORGANIC.value: "Wet Waste / Composting",
        WasteType.E_WASTE.value: "Authorized E-waste Collection",
        WasteType.HAZARDOUS.value: "Appropriate Authorized Special Collection",
        WasteType.OTHER.value: "Verification Required",
    }

    for cat_key, expected_bin in expected_bin_mappings.items():
        guidance = get_recycling_guidance(cat_key)
        assert guidance["recommended_bin"] == expected_bin, f"Bin mismatch for {cat_key}"
        assert len(guidance["action_steps"]) >= 3
        assert len(guidance["precautions"]) >= 3
        assert len(guidance["environmental_impact"]) > 20


def test_uncertain_object_guidance_does_not_invent_recycling():
    uncertain_guidance = get_disposal_guidance(WasteType.OTHER.value, is_low_confidence=True)
    assert "unable to confidently identify" in uncertain_guidance["primary_method"].lower()
    assert uncertain_guidance["recommended_bin"] == "Verification Required"
    assert uncertain_guidance["collection_recommended"] is False


def test_complete_fixture_material_streams_flow():
    """Unmocked end-to-end classification across all 8 waste categories including uncertain/Other."""
    fixtures_dir = Path(__file__).parent / "fixtures" / "images"
    stream_tests = [
        ("test_plastic_bottle.jpg", WasteType.PLASTIC.value, "Dry Waste / Plastic Recycling"),
        ("test_glass_bottle.jpg", WasteType.GLASS.value, "Glass Recycling"),
        ("test_paper_carton.jpg", WasteType.PAPER.value, "Paper Recycling"),
        ("test_food_organic.jpg", WasteType.ORGANIC.value, "Wet Waste / Composting"),
        ("test_steel_can.jpg", WasteType.METAL.value, "Metal Recycling"),
        ("test_ewaste_keyboard.jpg", WasteType.E_WASTE.value, "Authorized E-waste Collection"),
        ("test_hazardous_battery.jpg", WasteType.HAZARDOUS.value, "Appropriate Authorized Special Collection"),
    ]
    for fname, expected_type, expected_bin in stream_tests:
        fpath = fixtures_dir / fname
        assert fpath.exists(), f"Missing fixture: {fname}"
        res = classify_waste(fpath, original_filename="upload.jpg")
        assert res["waste_type"] == expected_type, f"{fname} -> got {res['waste_type']} (top3={res['top_3_predictions']})"
        assert res["confidence"] >= 0.60, f"{fname} low confidence: {res['confidence']}"
        assert not res["is_low_confidence"]
        guidance = get_disposal_guidance(res["waste_type"], subtype=res.get("subtype"))
        assert guidance["recommended_bin"] == expected_bin

    # 8th category: ambiguous mixed-material item must fall back to Other with alternatives
    ambig_res = classify_waste(fixtures_dir / "test_other_ambiguous.jpg", original_filename="ambiguous.jpg")
    assert ambig_res["waste_type"] == WasteType.OTHER.value
    assert ambig_res["is_low_confidence"] is True
    assert len(ambig_res["top_3_predictions"]) == 3

    # Slim vertical-cylinder energy can near battery threshold stays safely gated to Other + hazard warning
    edge_can = classify_waste(fixtures_dir / "test_metal_can.jpg", original_filename="redbull.jpg")
    assert edge_can["waste_type"] == WasteType.OTHER.value
    assert edge_can["is_low_confidence"] is True
    assert edge_can["hazard_warning"]["triggered"] is True


def test_blank_solid_image_and_dev_fallback_behavior():
    img = Image.new("RGB", (224, 224), color=(200, 200, 200))
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        img.save(tmp.name)
        tmp_path = Path(tmp.name)

    try:
        res = classify_waste(tmp_path, original_filename="blank.jpg")
        assert res["waste_type"] == WasteType.OTHER.value
        assert res["is_low_confidence"] is True
        assert res["confidence"] < 0.60
    finally:
        tmp_path.unlink(missing_ok=True)

    # Verify DevelopmentWasteClassifier logs unavailable and returns Other (never Organic)
    dev_clf = DevelopmentWasteClassifier()
    buf = io.BytesIO()
    Image.new("RGB", (100, 100), color=(40, 180, 40)).save(buf, format="JPEG")
    dev_res = dev_clf.classify(buf.getvalue(), original_filename="green.jpg")
    assert dev_res["waste_type"] == WasteType.OTHER.value
    assert dev_res["is_low_confidence"] is True
    assert "unavailable" in dev_res["message"].lower()


def test_knowledge_base_search_and_taxonomy_endpoints(client: TestClient, normal_user):
    assert get_kb_count() >= 300
    hits = search_knowledge_base("pizza box", limit=5)
    assert len(hits) >= 1
    assert any("pizza" in h["item_name"].lower() for h in hits)

    r_search = client.get("/api/waste/search?q=CFL%20bulb")
    assert r_search.status_code == 200
    data = r_search.json()
    assert data["count"] >= 1
    assert any("cfl" in item["item_name"].lower() for item in data["items"])

    r_tax = client.get("/api/waste/taxonomy")
    assert r_tax.status_code == 200
    assert len(r_tax.json()["classes"]) >= 35

    # End-to-end identify via API with real fixture photo + feedback submission
    bottle_bytes = (Path(__file__).parent / "fixtures" / "images" / "test_plastic_bottle.jpg").read_bytes()
    r_id = client.post(
        "/api/waste/identify",
        files={"file": ("bottle.jpg", bottle_bytes, "image/jpeg")},
        headers=normal_user["headers"],
    )
    assert r_id.status_code == 201
    body = r_id.json()
    assert body["waste_type"] == "Plastic"
    assert body["fine_class"] is not None
    assert body["india_bin"] is not None
    assert len(body["top_3_predictions"]) == 3

    r_fb = client.post(
        f"/api/waste/reports/{body['id']}/feedback",
        json={"corrected_fine_class": "plastic_container_hdpe", "notes": "Actually HDPE"},
        headers=normal_user["headers"],
    )
    assert r_fb.status_code == 201
    assert r_fb.json()["corrected_category"] == "Plastic"
