"""Additional presentation and external disclosure contracts. Never sends real HTTP."""
import asyncio
import json
import unittest
from unittest.mock import patch
from app import ai_services as api, ollama_client as client, server
from app.privacy_audit import privacy_manager as pm, PrivacyAuditManager, preview, masked_payload


class Confirm(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(pm.__dict__, vars(PrivacyAuditManager())))
        self.enterContext(patch.object(client, "get_service_config", return_value={}))
        self.enterContext(patch.object(client, "is_local_model_available", return_value=False))

    def test_preview(self):
        sid = "sign_nmf_translator"
        cfg = {"effective_endpoint": "https://synthetic.invalid", "model": "test", "name": "候选"}
        client.get_service_config.return_value = cfg
        pm.consent_signed = True
        pm.destinations.add((sid,cfg["effective_endpoint"],"/api/chat","test"))
        payload = {"q":"姓名：示例甲，电话：13800001234，住址：测试路，周五前带两片。"}
        clean = masked_payload(payload)
        self.assertEqual(clean["q"],"姓名：[已隐藏]，电话：[已隐藏]，住址：[已隐藏]，周五前带两片。")
        for answer in (False,True):
            shown=[]
            def prompt(host,name,text):
                shown.append((host,name,text))
                return answer
            key = preview.set(prompt)
            try:
                with patch.object(client.httpx,"AsyncClient") as http:
                    post=http.return_value.__aenter__.return_value.post
                    class Fake:
                        def raise_for_status(self): pass
                        def json(self): return {"response":'{"test":"ok"}'}
                    post.return_value=Fake()
                    r=asyncio.run(client.invoke_ollama_service(sid,payload,lambda p:{"rule":True}))
                    self.assertEqual(len(shown),1)
                    self.assertEqual(json.loads(shown[0][2]),clean)
                    if answer:
                        self.assertEqual(r["mode"],"ollama_live")
                        self.assertEqual(post.call_args.kwargs["json"]["messages"][1]["content"],shown[0][2])
                        self.assertNotIn("13800001234",str(post.call_args))
                    else:
                        http.assert_not_called()
                        self.assertTrue(r["data"]["rule"])
            finally:
                preview.reset(key)

    def test_human_even_matching(self):
        original=server.invoke_ollama_service
        async def force(**kw):
            r=await original(**kw)
            if kw["service_id"]=="medical_gov_gloss_engine":
                r["data"]["require_human_fallback"]=True
            return r
        with patch.object(server,"invoke_ollama_service",side_effect=force):
            r=api.call_downlink_pipeline("核对材料")
            self.assertTrue(r["audit_result"]["data"]["content_consistent"])
            self.assertEqual(r["decision"],"human")
            self.assertNotIn("play_text",r["actions"])

    def test_empty_edit_fails(self):
        self.assertEqual(api.call_downlink_pipeline("甲",candidate=["甲",""])["decision"],"blocked")
        self.assertFalse(api.call_anti_hallucination("不要",["不要"],[])["data"]["passed"])

    def test_equal_number_keeps_source(self):
        r=api.call_downlink_pipeline("两片",candidate=["2片"])
        self.assertEqual(r["decision"],"ready")
        self.assertEqual(r["gloss_result"]["data"]["gloss_tokens"][0]["gloss"],"两片")

    def test_offline_during_confirmation(self):
        pm.consent_signed=True
        pm.destinations.add(("test","https://synthetic.invalid","/api/chat","test"))
        client.get_service_config.return_value={"effective_endpoint":"https://synthetic.invalid","model":"test"}
        def revoke(*args):
            pm.set_offline_mode(True)
            return True
        key=preview.set(revoke)
        try:
            with patch.object(client.httpx,"AsyncClient") as http:
                with self.assertRaises(InterruptedError):
                    asyncio.run(client.invoke_ollama_service("test",{},lambda p:{}))
                http.assert_not_called()
        finally:
            preview.reset(key)
