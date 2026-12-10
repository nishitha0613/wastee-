"""Comprehensive Tests for Google Gemini Vision Migration, Provider Architecture,
Taxonomy Validation, Safety Rules, Error Handling, KB Enrichment, and Feedback.
"""
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.models.waste_report import WasteType
from app.services.gemini_classifier import GeminiVisionClassifier, GeminiWasteIdentification
from app.services.waste_classifier import (
    ClassifierUnavailableError,
    InvalidImageError,
    get_model_health,
    reload_waste_classifier,
    set_waste_classifier,
)
from tests.conftest import make_test_image


class _FakeModels:
    def __init__(self, handler):
        self._handler = handler
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        return self._handler(model, contents, config)


class _FakeGenAIClient:
    def __init__(self, handler):
        self.models = _FakeModels(handler)


def _mock_response(
    *,
    object_name: str,
    fine_class: str,
    material: str = "plastic",
    visible_condition: str = "intact",
    multiple_objects: bool = False,
    detected_objects=None,
    is_ambiguous: bool = False,
    ambiguity_reason=None,
    hazard_suspected: bool = False,
    hazard_reason=None,
    reasoning: str = "Clearly visible foreground object.",
):
    parsed = GeminiWasteIdentification(
        object_name=object_name,
        fine_class=fine_class,
        material=material,
        visible_condition=visible_condition,
        multiple_objects=multiple_objects,
        detected_objects=detected_objects or [],
        is_ambiguous=is_ambiguous,
        ambiguity_reason=ambiguity_reason,
        hazard_suspected=hazard_suspected,
        hazard_reason=hazard_reason,
        reasoning=reasoning,
    )
    return SimpleNamespace(
        parsed=parsed,
        text=parsed.model_dump_json(),
        usage_metadata=SimpleNamespace(
            prompt_token_count=280,
            candidates_token_count=95,
            total_token_count=375,
        ),
    )


@pytest.fixture
def restore_classifier():
    yield
    reload_waste_classifier(provider_override="onnx")


def _make_textured_image(size=(128, 128), fg=(45, 130, 195), bg=(220, 224, 230)) -> bytes:
    """Create a realistic non-blank JPEG with contrasting foreground geometry (variance >> 0.02)."""
    im = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(im)
    w, h = size
    draw.rectangle([w // 4, h // 6, 3 * w // 4, 5 * h // 6], fill=fg, outline=(25, 35, 50), width=3)
    draw.ellipse([w // 3, h // 3, 2 * w // 3, 2 * h // 3], fill=(245, 245, 250))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


@pytest.mark.parametrize(
    "label_name,fine_class,material,expected_cat,expected_bin,expect_hazard",
    [
        ("Clear PET Water Bottle", "plastic_bottle_pet", "PET plastic", "Plastic", "Dry Recyclable (Blue Bin)", False),
        ("Laptop Computer", "laptop", "mixed electronics", "E-Waste", "E-Waste (Authorized Collection)", True),
        ("Computer Keyboard", "keyboard_mouse", "plastic and electronics", "E-Waste", "E-Waste (Authorized Collection)", True),
        ("Mobile Smartphone", "phone", "glass and electronics", "E-Waste", "E-Waste (Authorized Collection)", True),
        ("Household AA Battery", "battery_household", "alkaline battery", "Hazardous", "Hazardous / Special (Black/Drop-off)", True),
        ("Lithium Power Bank Battery", "battery_lithium", "lithium-ion", "Hazardous", "Hazardous / Special (Black/Drop-off)", True),
        ("Banana", "fruit_veg_peel", "organic fruit", "Organic", "Wet Waste (Green Bin)", False),
        ("Clear Glass Bottle", "glass_bottle_clear", "clear glass", "Glass", "Dry Recyclable (Blue Bin)", False),
        ("Corrugated Cardboard Box", "cardboard", "corrugated cardboard", "Paper", "Dry Recyclable (Blue Bin)", False),
        ("Steel Tin Can", "steel_can", "tin-plated steel", "Metal", "Dry Recyclable (Blue Bin)", False),
    ],
)
def test_gemini_regression_object_taxonomy_mapping(
    label_name, fine_class, material, expected_cat, expected_bin, expect_hazard
):
    client = _FakeGenAIClient(
        lambda *_: _mock_response(
            object_name=label_name,
            fine_class=fine_class,
            material=material,
            hazard_suspected=expect_hazard,
        )
    )
    clf = GeminiVisionClassifier(client=client, model="gemini-2.5-flash")
    img_bytes = _make_textured_image()
    res = clf.classify(img_bytes, original_filename="item.jpg")

    assert res["provider"] == "gemini"
    assert res["object_name"] == label_name
    assert res["fine_class"] == fine_class
    assert res["waste_type"] == expected_cat
    assert res["india_bin"] == expected_bin
    assert res["is_low_confidence"] is False
    assert res["confidence"] is None  # Never fabricates calibrated numeric probabilities
    if expect_hazard:
        assert res["hazard_warning"] is not None
        assert res["hazard_warning"]["triggered"] is True
    else:
        assert res["hazard_warning"] is None


def test_gemini_ambiguous_and_unknown_object_never_organic():
    # Case 1: Model explicitly marks ambiguous
    ambig_client = _FakeGenAIClient(
        lambda *_: _mock_response(
            object_name="Unclear Blurry Item",
            fine_class="ambiguous",
            material="unknown",
            is_ambiguous=True,
            ambiguity_reason="Heavy motion blur obscures material cues.",
        )
    )
    clf_ambig = GeminiVisionClassifier(client=ambig_client)
    res_ambig = clf_ambig.classify(make_test_image(color=(120, 125, 130), size=(120, 120)))
    assert res_ambig["waste_type"] == WasteType.OTHER.value
    assert res_ambig["waste_type"] != WasteType.ORGANIC.value
    assert res_ambig["is_low_confidence"] is True
    assert res_ambig["india_bin"] == "Verification Required"
    assert "not completely sure" in res_ambig["message"].lower()

    # Case 2: Model hallucinates an unknown class outside taxonomy.json
    unknown_client = _FakeGenAIClient(
        lambda *_: _mock_response(
            object_name="Mystery Contraption",
            fine_class="alien_polymer_xyz",
            material="unknown",
            is_ambiguous=False,
        )
    )
    clf_unk = GeminiVisionClassifier(client=unknown_client)
    res_unk = clf_unk.classify(make_test_image(color=(80, 95, 110), size=(120, 120)))
    assert res_unk["waste_type"] == WasteType.OTHER.value
    assert res_unk["is_low_confidence"] is True
    assert res_unk["india_bin"] == "Verification Required"


def test_gemini_multiple_objects_and_blank_image_handling():
    multi_client = _FakeGenAIClient(
        lambda *_: _mock_response(
            object_name="Water Bottle and Battery",
            fine_class="plastic_bottle_pet",
            multiple_objects=True,
            detected_objects=["plastic_bottle_pet", "battery_household"],
            hazard_suspected=True,
            hazard_reason="A household battery is visible next to the bottle.",
        )
    )
    clf = GeminiVisionClassifier(client=multi_client)
    res = clf.classify(_make_textured_image())
    assert res["multiple_objects"] is True
    assert res["waste_type"] == WasteType.OTHER.value
    assert res["is_low_confidence"] is True
    assert "Multiple objects detected" in res["message"]
    assert res["hazard_warning"]["triggered"] is True

    # Blank solid image returns ambiguous without calling Gemini API
    called = {"count": 0}
    def _should_not_run(*args):
        called["count"] += 1
        return _mock_response(object_name="X", fine_class="plastic_bottle_pet")

    clf_blank = GeminiVisionClassifier(client=_FakeGenAIClient(_should_not_run))
    blank_res = clf_blank.classify(make_test_image(color=(255, 255, 255), size=(100, 100)))
    assert called["count"] == 0
    assert blank_res["waste_type"] == WasteType.OTHER.value
    assert blank_res["is_low_confidence"] is True


def test_gemini_invalid_image_upload_and_missing_key():
    clf = GeminiVisionClassifier(api_key="", model="gemini-2.5-flash")
    assert clf.is_available() is False
    with pytest.raises(ClassifierUnavailableError) as exc_info:
        clf.classify(_make_textured_image())
    assert exc_info.value.reason == "missing_api_key"

    with pytest.raises(InvalidImageError):
        clf.classify(make_test_image(color=(100, 150, 200), size=(10, 10)))


def test_gemini_timeout_and_rate_limit_return_503_without_onnx_fallback(
    client: TestClient, normal_user, restore_classifier
):
    from google.genai.errors import APIError

    # 1. Timeout handling
    def _raise_timeout(*args):
        raise TimeoutError("Deadline exceeded")

    set_waste_classifier(GeminiVisionClassifier(client=_FakeGenAIClient(_raise_timeout)))
    img = _make_textured_image()
    r_timeout = client.post(
        "/api/waste/identify",
        files={"file": ("bottle.jpg", img, "image/jpeg")},
        headers=normal_user["headers"],
    )
    assert r_timeout.status_code == 503
    assert "timed out" in r_timeout.json()["detail"].lower()

    # 2. 429 Rate Limit handling
    def _raise_rate_limit(*args):
        raise APIError(429, {"error": {"message": "Quota exceeded"}})

    set_waste_classifier(GeminiVisionClassifier(client=_FakeGenAIClient(_raise_rate_limit)))
    r_429 = client.post(
        "/api/waste/identify",
        files={"file": ("bottle.jpg", img, "image/jpeg")},
        headers=normal_user["headers"],
    )
    assert r_429.status_code == 503
    assert "rate limit" in r_429.json()["detail"].lower()


def test_gemini_end_to_end_kb_health_and_feedback(client: TestClient, normal_user, restore_classifier):
    # Mount mocked Gemini returning plastic_bottle_pet for plastic bottle photo
    bottle_path = Path(__file__).parent / "fixtures" / "images" / "test_plastic_bottle.jpg"
    bottle_bytes = bottle_path.read_bytes()

    fake_client = _FakeGenAIClient(
        lambda *_: _mock_response(
            object_name="PET Water Bottle",
            fine_class="plastic_bottle_pet",
            material="clear PET plastic",
            visible_condition="empty and clean",
            reasoning="Clear ribbed PET bottle with blue screw cap.",
        )
    )
    gemini_clf = GeminiVisionClassifier(client=fake_client, model="gemini-2.5-flash")
    set_waste_classifier(gemini_clf)

    # /api/health exposes provider metadata without secrets
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    health = r_health.json()
    assert health["provider"] == "gemini"
    assert health["provider_available"] is True
    assert health["configured_model"] == "gemini-2.5-flash"
    assert "GEMINI_API_KEY" not in json.dumps(health)

    # /api/waste/identify enriches from taxonomy + 333-item KB and persists report with confidence=None
    r_id = client.post(
        "/api/waste/identify",
        files={"file": ("pet_bottle.jpg", bottle_bytes, "image/jpeg")},
        headers=normal_user["headers"],
    )
    assert r_id.status_code == 201
    body = r_id.json()
    assert body["provider"] == "gemini"
    assert body["waste_type"] == "Plastic"
    assert body["fine_class"] == "plastic_bottle_pet"
    assert body["india_bin"] == "Dry Recyclable (Blue Bin)"
    assert body["object_name"] == "PET Water Bottle"
    assert body["confidence"] is None
    assert body["is_low_confidence"] is False
    assert body["kb_match"] is not None
    assert body["guidance"]["recommended_bin"] == "Dry Waste / Plastic Recycling"

    # Feedback endpoint still works cleanly on Gemini-created reports
    r_fb = client.post(
        f"/api/waste/reports/{body['id']}/feedback",
        json={"corrected_fine_class": "plastic_container_hdpe", "notes": "HDPE bottle test"},
        headers=normal_user["headers"],
    )
    assert r_fb.status_code == 201
    assert r_fb.json()["corrected_category"] == "Plastic"


def test_live_gemini_smoke_when_api_key_configured():
    """Runs against the real Gemini Vision API ONLY when explicitly opted in via RUN_LIVE_GEMINI_TEST=1."""
    if os.environ.get("RUN_LIVE_GEMINI_TEST", "0") != "1":
        pytest.skip("Live Gemini API smoke test disabled by default (offline mode; set RUN_LIVE_GEMINI_TEST=1 to run).")
    from app.config import get_settings
    key = (os.environ.get("GEMINI_API_KEY") or get_settings().GEMINI_API_KEY or "").strip()
    if not key or any(m in key.lower() for m in ("<set_", "your_api_key", "placeholder", "replace_with", "changeme")):
        pytest.skip("GEMINI_API_KEY not configured cleanly; skipping live Gemini API smoke test.")

    bottle_path = Path(__file__).parent / "fixtures" / "images" / "test_plastic_bottle.jpg"
    model = get_settings().GEMINI_MODEL or "gemini-2.5-flash"
    clf = GeminiVisionClassifier(api_key=key, model=model)
    res = clf.classify(bottle_path, original_filename="test_plastic_bottle.jpg")
    assert res["waste_type"] == "Plastic"
    assert res["fine_class"] == "plastic_bottle_pet"
    assert res["india_bin"] == "Dry Recyclable (Blue Bin)"
