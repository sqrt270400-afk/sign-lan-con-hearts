"""Run with python -B -m unittest discover -s tests -v. No network or config writes."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import ai_services as ai
from app import ollama_client as client
from app import server
from app.privacy_audit import PrivacyAuditManager, privacy_manager


class Regression(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(privacy_manager.__dict__, vars(PrivacyAuditManager())))
        self.enterContext(patch.object(client, "get_service_config", return_value={}))
        self.http = self.enterContext(patch.object(client.httpx, "AsyncClient", side_effect=AssertionError("network")))

    def test_consent_gate(self):
        client.get_service_config.return_value = {"effective_endpoint": "http://localhost", "model": "mock"}
        ai.call_sign_nmf_decode(["我"], {})
        self.http.assert_not_called()

    def test_offline_probe(self):
        client.get_service_config.return_value = {"effective_endpoint": "http://localhost", "model": "mock"}
        privacy_manager.set_offline_mode(True)
        self.assertFalse(ai.call_test_ollama("mock")["ok"])
        self.http.assert_not_called()

    def test_media_counts(self):
        with (
            tempfile.TemporaryDirectory(dir=".") as d,
            patch("app.privacy_audit.get_runtime_root", return_value=Path(d)),
        ):
            for f in ("a.MOV", "b.mp3", "c.png", "d.JPEG"):
                (Path(d) / f).touch()
            a = privacy_manager.scan_disk_zero_media()
            self.assertFalse(a["zero_retention_verified"])
            self.assertEqual([a[f"raw_{k}_count"] for k in ("video", "face_image", "audio")], [1, 2, 1])

    def test_mask_and_clear(self):
        data = "号码13800001234 证件11010119900101001X"
        privacy_manager.record_ephemeral_turn("uplink", data, 10, "test")
        privacy_manager.add_pia_log("test", data)
        st = str(privacy_manager.get_status())
        self.assertNotIn("13800001234", st)
        self.assertNotIn("11010119900101001X", st)
        self.assertEqual(privacy_manager.burn_session()["cleared_count"], 1)
        self.assertFalse(privacy_manager.get_status()["ram_sessions"])

    def test_exact_slots(self):
        for src, target in [
            ("两片", "2片 四片"),
            ("两片", "2粒"),
            ("1.5毫升", "5毫升"),
            ("六片", "七片"),
            ("请勿使用", "使用"),
            ("正常", ""),
            ("一片 两片", "两片 一片"),
        ]:
            with self.subTest(target=target):
                self.assertFalse(ai.call_anti_hallucination(src, [target], [])["data"]["passed"])
        self.assertTrue(ai.call_anti_hallucination("两片", ["2片"], [])["data"]["passed"])

    def test_identical_stream(self):
        r = ai.call_downlink_pipeline("不要重复，正常", "hospital", "negation_drop")
        self.assertFalse(r["audit_result"]["data"]["passed"])
        self.assertNotIn("不要", str(r["gloss_result"]["data"]["gloss_tokens"]))

    def test_malformed_audit_never_passes(self):
        for bad in ({}, {"passed": "false"}, {"passed": 1}):
            with patch.object(server, "invoke_ollama_service", return_value={"data": bad, "latency_ms": 1}):
                r = asyncio.run(
                    server.api_anti_hallucination(
                        server.AntiHallucinationRequest(source_text="你好", gloss_tokens=["你好"])
                    )
                )
                self.assertIs(r["data"].get("passed"), False)

    def test_six_services(self):
        self.enterContext(patch.object(server, "DIALECT_REGISTRY", []))
        self.assertTrue(ai.call_sign_nmf_decode(["你好"], {})["data"]["normalized_chinese"])
        self.assertTrue(ai.call_downlink_pipeline("你好")["audit_result"]["data"]["passed"])
        self.assertTrue(ai.call_triage_policy("gov_policy", "办理", [], 0, [])["ok"])
        self.assertTrue(ai.call_dialect_adapt("你好", "本地", 5, "测试")["registered_entry"])
        self.assertTrue(ai.call_privacy_pia()["ok"])

    def test_config_roundtrip(self):
        cfg = {"default_api_key": "private", "ai_services": {"a": {"api_key": "secret"}}}
        self.enterContext(patch.object(server, "load_api_config", return_value=cfg))
        write = self.enterContext(patch.object(server, "save_api_config", side_effect=lambda obj: obj))
        public = asyncio.run(server.api_get_config())["config"]
        self.assertNotIn("api_key", str(public))
        res = asyncio.run(server.api_save_config(public))
        self.assertNotIn("api_key", str(res))
        self.assertEqual(write.call_args.args[0], cfg)
        cleared = server.public_config(cfg)
        cleared["default_api_key"] = ""
        asyncio.run(server.api_save_config(cleared))
        self.assertEqual(write.call_args.args[0]["default_api_key"], "")

    def test_invalid_config_not_saved(self):
        self.enterContext(patch.object(server, "load_api_config", return_value={"ai_services": {"a": {}}}))
        write = self.enterContext(patch.object(server, "save_api_config"))
        for services in (None, {}, {"a": []}, {"a": {"temperature": True}}, {"a": {"temperature": 1.5}}):
            with self.assertRaises(server.HTTPException):
                asyncio.run(server.api_save_config({"ai_services": services}))
        write.assert_not_called()

    def test_subsidy_checklist(self):
        docs = ["身份证原件", "第二代/三代残疾人证", "本人社保卡/银行卡"]
        out = ai.call_triage_policy("gov_policy", "残疾人补贴", [], 0, docs)
        self.assertEqual([d["status"] for d in out["data"]["checklist"]], ["已齐"] * 3)

    def test_cached_floor(self):
        self.assertTrue(ai.call_downlink_pipeline("空腹抽血在二楼")["audit_result"]["data"]["passed"])

    def test_privacy_scan_endpoint(self):
        with (
            tempfile.TemporaryDirectory(dir=".") as d,
            patch("app.privacy_audit.get_runtime_root", return_value=Path(d)),
        ):
            status = asyncio.run(server.api_privacy_scan())
            self.assertNotEqual(status["disk_audit"]["verified_at"], "未扫描")
            self.assertTrue(status["disk_audit"]["zero_retention_verified"])
            (Path(d) / "leak.png").touch()
            status2 = asyncio.run(server.api_privacy_scan())
            self.assertFalse(status2["disk_audit"]["zero_retention_verified"])
            self.assertEqual(status2["disk_audit"]["raw_face_image_count"], 1)

    def test_revoked_consent_no_local_model_fallback_on_permission_error(self):
        cfg = {"effective_endpoint": "https://synthetic.invalid", "model": "test", "api_path": "/api/chat"}
        client.get_service_config.return_value = cfg
        privacy_manager.consent_signed = True
        privacy_manager.destinations.add(("sign_nmf_translator", cfg["effective_endpoint"], "/api/chat", "test"))
        calls = 0

        def external_side_effect(*args):
            nonlocal calls
            calls += 1
            if calls == 2:
                privacy_manager.consent_signed = False
                return False
            return True

        with (
            patch.object(client, "is_local_model_available", return_value=True),
            patch.object(client, "predict_local_model", side_effect=AssertionError("should not run local model")),
            patch.object(privacy_manager, "external", side_effect=external_side_effect),
            patch.object(client.httpx, "AsyncClient") as http,
        ):
            http.return_value.__aenter__.return_value = object()
            res = asyncio.run(client.invoke_ollama_service("sign_nmf_translator", {}, lambda p: {"fallback": True}))
            self.assertEqual(res["mode"], "ollama_error_fallback")
            self.assertTrue(res["data"]["fallback"])

    def test_web_lab_safe_preset_passes(self):
        r = ai.call_anti_hallucination(
            "阿莫西林克拉维酸钾，饭后口服，一次两片，青霉素过敏禁用",
            ["阿莫西林克拉维酸钾，", "饭后口服，", "一次两片，", "青霉素过敏禁用"],
            ["平稳", "平稳", "强调", "否定"],
            "hospital",
        )
        self.assertTrue(r["data"]["passed"])
