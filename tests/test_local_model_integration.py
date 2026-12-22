"""Smoke tests for the six trained text models wired into the software."""

import io
import unittest

from PIL import Image

from app import ai_services
from app.local_model_bridge import is_local_model_available
from app.privacy_audit import privacy_manager
from app.vision_recognizer import recognize_bytes


SERVICE_IDS = [
    "sign_nmf_translator",
    "medical_gov_gloss_engine",
    "anti_hallucination_auditor",
    "triage_policy_copilot",
    "dialect_fewshot_adapter",
    "privacy_pia_compliance_ai",
]


def test_six_local_models_available():
    assert all(is_local_model_available(sid) for sid in SERVICE_IDS)


def test_local_model_modes_after_consent():
    old_consent, old_offline = privacy_manager.consent_signed, privacy_manager.offline_mode
    privacy_manager.consent_signed = True
    privacy_manager.offline_mode = False
    try:
        r = ai_services.call_sign_nmf_decode(
            ["降压药", "我", "吃", "过"],
            {"brow_raise": 0.1, "brow_furrow": 0.1, "head_shake": 0.05, "lip_tension": 0.1},
            "hospital",
        )
        assert r["mode"] == "local_model"
        assert r["data"]["normalized_chinese"]

        d = ai_services.call_downlink_pipeline("请问办理医保异地就医备案需要准备哪些材料？", "government")
        assert d["gloss_result"]["mode"] == "local_model"
        assert d["audit_result"]["mode"] in ("local_model", "local_model_fallback")

        a = ai_services.call_anti_hallucination("我吃过降压药。", ["我", "吃", "过", "降压药"], ["平稳"], "hospital")
        assert a["mode"] == "local_model"
        assert isinstance(a["data"].get("passed"), bool)

        t = ai_services.call_triage_policy("hospital_triage", "我胸口闷发烧两天了", ["胸口"], 5, [])
        assert t["mode"] == "local_model"
        assert t["data"].get("recommended_department")

        l = ai_services.call_dialect_adapt("冰雹", "四川", 5, "双手握拳")
        assert l["mode"] == "local_model"

        p = ai_services.call_privacy_pia("常规挂号导诊无高危项")
        assert p["mode"] == "local_model"
    finally:
        privacy_manager.consent_signed = old_consent
        privacy_manager.offline_mode = old_offline


def test_vision_recognizer_returns_top3():
    buf = io.BytesIO()
    Image.new("RGB", (128, 128), (120, 40, 70)).save(buf, "JPEG")
    out = recognize_bytes(buf.getvalue())
    assert out["label"] in list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    assert len(out["top3"]) == 3
    assert out["input_size"] == 128


class LocalModelIntegrationTest(unittest.TestCase):
    def test_models_available(self):
        test_six_local_models_available()

    def test_modes_after_consent(self):
        test_local_model_modes_after_consent()

    def test_vision_top3(self):
        test_vision_recognizer_returns_top3()
