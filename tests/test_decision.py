"""Synthetic alignment, fail-closed and permission regressions."""

import asyncio
import unittest
from unittest.mock import patch
from app import ai_services as ai, contract as C, server
from app.privacy_audit import privacy_manager as pm, PrivacyAuditManager
from app.domain_data import UPLINK_DEMO_PRESETS as presets, DIALECT_REGISTRY
from desktop_app.portrait import expression


class TestDecision(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(pm.__dict__, vars(PrivacyAuditManager())))
        self.enterContext(patch("app.ollama_client.get_service_config", return_value={}))

    def test_contrast(self):
        self.assertEqual(presets[0]["gloss_sequence"], presets[1]["gloss_sequence"])
        for p in presets[:2]:
            data = ai.call_sign_nmf_decode(p["gloss_sequence"], p["nmf_features"])["data"]
            self.assertNotIn("confidence", data)
            self.assertNotIn("现在", data["normalized_chinese"])
        self.assertIn("点头", ai.call_sign_nmf_decode(["甲"], {"head_nod": 1})["data"]["nmf_tags"])

    def test_scope(self):
        for original, candidate in [
            ("甲禁用，乙使用", "甲使用，乙禁用"),
            ("先甲后乙", "先乙后甲"),
            ("甲1.5毫升乙2毫升", "乙1.5毫升甲2毫升"),
            ("两片", "二十片"),
            ("甲1-2片", "甲12片"),
            ("三天内付四十元", "四十天内付三元"),
            ("每日两次", "每周两次"),
            ("若发热不得使用", "发热使用"),
            ("无需证明", "需要证明"),
            ("截止星期四", "截止星期五"),
            ("甲每周三次", "甲每周两次"),
        ]:
            with self.subTest(original=original):
                r = ai.call_downlink_pipeline(original, candidate=[candidate])
                self.assertNotIn("play_text", r["actions"])

    def test_two_strikes(self):
        self.assertEqual(ai.call_downlink_pipeline("甲", candidate=["乙"])["decision"], "blocked")
        self.assertEqual(ai.call_downlink_pipeline("甲", candidate=["丙"])["decision"], "human")
        self.assertEqual(pm.consecutive_validation_failures, 2)

    def test_surgery(self):
        r = ai.call_downlink_pipeline("手术知情同意")
        self.assertEqual(r["decision"], "human")
        self.assertTrue(r["audit_result"]["data"]["content_consistent"])
        self.assertFalse(r["audit_result"]["data"]["passed"])

    def test_demo_separate(self):
        for mode in ["dose_drift", "negation_drop"]:
            r = ai.call_downlink_pipeline("一次两片，禁止重复", inject_adversarial=mode)
            self.assertEqual(r["decision"], "blocked")
            self.assertFalse(pm.ram_ephemeral_sessions)
        self.assertEqual(pm.consecutive_validation_failures, 0)

    def test_bad_data(self):
        for tokens in (
            None,
            {},
            [{}],
            [{"gloss": "我"}],
            [],
            [{**C.literal("甲")[0], "duration_ms": float("nan")}],
        ):
            self.assertFalse(C.valid_tokens(tokens))
        for error in (TimeoutError(), ValueError()):
            with patch.object(server, "invoke_ollama_service", side_effect=error):
                self.assertNotEqual(ai.call_downlink_pipeline("好")["decision"], "ready")
        self.assertFalse(ai.call_anti_hallucination("甲乙", ["甲", "乙"], ["否定"])["data"]["passed"])

    def test_late(self):
        default = server.invoke_ollama_service

        async def slow(**kw):
            data = await default(**kw)
            if kw["service_id"] == "medical_gov_gloss_engine":
                pm.burn_session()
            return data

        with patch.object(server, "invoke_ollama_service", side_effect=slow):
            self.assertEqual(ai.call_downlink_pipeline("私人A")["decision"], "expired")
        self.assertFalse(pm.ram_ephemeral_sessions)

    def test_out_of_order(self):
        async def go():
            default = server.invoke_ollama_service
            pending = asyncio.Event()

            async def hold(**kw):
                if kw["user_payload"].get("spoken_text") == "A":
                    await pending.wait()
                return await default(**kw)

            with patch.object(server, "invoke_ollama_service", side_effect=hold):
                a = asyncio.create_task(
                    server.api_downlink_pipeline(server.DownlinkGlossRequest(spoken_text="A"))
                )
                await asyncio.sleep(0)
                b = await server.api_downlink_pipeline(server.DownlinkGlossRequest(spoken_text="手术B"))
                pending.set()
                self.assertEqual((b["decision"], (await a)["decision"]), ("human", "expired"))

        asyncio.run(go())

    def test_no_outbound(self):
        cfg = {"effective_endpoint": "https://synthetic.invalid", "model": "test", "api_path": "/api/chat"}
        with (
            patch("app.ollama_client.get_service_config", return_value=cfg),
            patch("app.ollama_client.httpx.AsyncClient") as http,
            patch("app.ollama_client.is_local_model_available", return_value=False),
        ):
            for mode in ("local", "revoked", "offline"):
                if mode == "local":
                    pm.set_consent(False)
                else:
                    pm.set_consent(True)
                    if mode == "offline":
                        pm.set_offline_mode(True)
                    else:
                        pm.set_consent(False)
                ai.call_downlink_pipeline("A")
                print(mode, "http clients", http.call_count)
                http.assert_not_called()

    def test_handoff(self):
        t = "请带材料。核对原件。不需要复印件。若代办须周五前。"
        h = ai.call_triage_policy("gov_policy", t, [], 0, [])["data"]
        self.assertEqual("".join(h["plain_sign_script"]), t)
        self.assertNotIn("免费", str(h))
        self.assertNotIn("3 号", str(h))
        self.assertEqual(len(h["handoff"]["sentences"]), 4)

    def test_long(self):
        t = "甲乙" * 400 + "不需要" + ("123456789" * 5)
        r = ai.call_downlink_pipeline(t)
        tokens = r["gloss_result"]["data"]["gloss_tokens"]
        self.assertEqual("".join(x["gloss"] for x in tokens), t)
        self.assertTrue(all(x["action_id"] == "text" for x in tokens))

    def test_numeric(self):
        for w in ["十二", "二十", "第二", "二楼", "二", "2", "两片", "两粒"]:
            self.assertEqual(expression(dict(gloss=w, **C.action(w)), 0.5)[0], 0)

    def test_draft(self):
        n = len(DIALECT_REGISTRY)
        draft = ai.call_dialect_adapt("甲", "乙", 5, "丙")
        self.assertFalse(draft["registered_entry"]["registered"])
        self.assertEqual(n, len(DIALECT_REGISTRY))
