#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Smoke/contract tests for all seven models in model/.

Run from anywhere:
    python model/test_all_models.py

Exit code 0 == every check passed.  No dataset or network access is needed.
"""
from __future__ import annotations

import io
import sys
import time
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import model_runtime as mr  # noqa: E402

_results: list[tuple[bool, str]] = []


def check(cond: bool, msg: str) -> None:
    _results.append((bool(cond), msg))
    print(("[PASS] " if cond else "[FAIL] ") + msg)


# ---------------------------------------------------------------------------
# 1. sign_language_mobilenet_v3_small.pt (the vision model, TorchScript)
# ---------------------------------------------------------------------------
def test_vision() -> None:
    path = HERE / "sign_language_mobilenet_v3_small.pt"
    check(path.is_file() and path.stat().st_size > 1_000_000, "vision: file exists and >1MB")
    with open(path, "rb") as f:
        model = torch.jit.load(io.BytesIO(f.read()), map_location="cpu")
    model.eval()
    check([str(x) for x in list(model.labels)[:3]] == ["A", "B", "C"] and len(list(model.labels)) == 26,
          "vision: labels are A..Z (26 classes)")
    check(int(model.input_size) == 128, "vision: input_size == 128x128 RGB")
    torch.manual_seed(0)
    x = torch.rand(4, 3, 128, 128)
    with torch.no_grad():
        y = model(x)
    check(tuple(y.shape) == (4, 26), "vision: forward [4,3,128,128] -> [4,26] logits")
    check(bool(torch.isfinite(y).all()), "vision: logits finite")
    p = y.softmax(dim=1).sum(dim=1)
    check(bool(torch.allclose(p, torch.ones(4), atol=1e-4)), "vision: softmax rows sum to 1")
    check(len(list(model.named_parameters())) > 20, "vision: has trainable backbone parameters")


# ---------------------------------------------------------------------------
# 2. sign_nmf_translator: uplink gloss + NMF -> normalized Chinese
# ---------------------------------------------------------------------------
_UPLINK_CASES = [
    dict(gloss_sequence=["降压药", "我", "吃", "过"],
         nmf_features=dict(brow_raise=.12, brow_furrow=.08, head_shake=.05, head_nod=.78, lip_tension=.22),
         expected_chinese="我吃过降压药。", expected_polarity="statement", scene="hospital"),
    dict(gloss_sequence=["降压药", "我", "吃", "过", "现在", "吃"],
         nmf_features=dict(brow_raise=.86, brow_furrow=.89, head_shake=.92, head_nod=.04, lip_tension=.68),
         expected_chinese="我没吃过降压药，现在需要吃吗？", expected_polarity="urgent_question", scene="hospital"),
    dict(gloss_sequence=["胸口", "闷", "发烧", "两天", "挂号", "哪个科室"],
         nmf_features=dict(brow_raise=.81, brow_furrow=.64, head_shake=.11, head_nod=.1, lip_tension=.59),
         expected_chinese="我胸口闷、发烧两天了，请问应该挂哪个科室？", expected_polarity="question", scene="hospital"),
    dict(gloss_sequence=["医保卡", "外地", "看病", "备案", "材料", "什么"],
         nmf_features=dict(brow_raise=.79, brow_furrow=.24, head_shake=.09, head_nod=.15, lip_tension=.35),
         expected_chinese="请问办理医保异地就医备案需要准备哪些材料？", expected_polarity="question", scene="government"),
]


def test_sign_nmf_translator() -> None:
    for i, c in enumerate(_UPLINK_CASES):
        payload = {k: c[k] for k in ("gloss_sequence", "nmf_features", "scene")}
        o = mr.predict_sign_nmf(payload)
        ok = (o["normalized_chinese"] == c["expected_chinese"] and
              o["polarity"] == c["expected_polarity"] and o["confidence"] >= 0.7)
        check(ok, f"sign_nmf_translator: case {i} -> {o['normalized_chinese']!r} [{o['polarity']}]")
        check(isinstance(o.get("nmf_tags"), list) and len(o["nmf_tags"]) >= 1 and
              isinstance(o.get("explanation"), str), f"sign_nmf_translator: case {i} has nmf_tags+explanation")


# ---------------------------------------------------------------------------
# 3. medical_gov_gloss_engine: spoken Chinese -> downlink Gloss tokens
# ---------------------------------------------------------------------------
_GLOSS_CASES = [
    ("阿莫西林克拉维酸钾，饭后口服，一次两片，青霉素过敏禁用", "hospital", "med_amoxicillin"),
    ("明天早上空腹抽血查糖化血红蛋白，请不要吃早饭，在二楼检验科抽血", "hospital", "med_fasting"),
    ("您对青霉素不过敏吧？每天早晚饭后各吃两粒降压药", "hospital", "med_allergy_ask"),
    ("医保异地备案需要身份证和医保电子凭证，线上提交后两个工作日内审核生效", "government", "gov_medicare"),
    ("残疾人证换领目前缺少两寸白底照片两张，请补齐后十个工作日内免费领证", "government", "gov_cert_renew"),
    ("接下来的微创手术存在麻醉与出血风险，需要您签署手术知情同意书", "hospital", "surgery_consent"),
]


def test_gloss_engine() -> None:
    for text, scene, intent in _GLOSS_CASES:
        o = mr.predict_gloss({"spoken_text": text, "scene": scene,
                              "graphrag_terms": [], "semantic_cache_hint": ""})
        check(o["intent"] == intent and o["confidence"] >= 0.5,
              f"medical_gov_gloss_engine: {intent} (got {o['intent']} {o['confidence']})")
        toks = o.get("gloss_tokens") or []
        ok_tok = bool(toks) and all(set(("gloss", "duration_ms", "coarticulation_ms",
                                         "finger_spell", "nmf_expression")).issubset(t) for t in toks)
        check(ok_tok, f"medical_gov_gloss_engine: {intent} token schema")
        total = sum(int(t["duration_ms"]) for t in toks)
        check(o["nmf_timeline"]["total_ms"] == total and
              len(o["nmf_timeline"]["tracks"]) == len(toks), f"medical_gov_gloss_engine: {intent} timeline")
        card = o["structured_card"]
        check(isinstance(card.get("title"), str) and len(card.get("items", [])) == 3,
              f"medical_gov_gloss_engine: {intent} structured_card")
        check(o["causal_negation_checked"] is True, f"medical_gov_gloss_engine: {intent} causal_negation_checked")
    # the semantic cache is part of the checkpoint (3 known cached utterances)
    o = mr.predict_gloss({"spoken_text": _GLOSS_CASES[0][0], "scene": "hospital"})
    check(o.get("semantic_cache_hit") is True, "medical_gov_gloss_engine: semantic cache hit works")


# ---------------------------------------------------------------------------
# 4. anti_hallucination_auditor: source-vs-gloss safety gate
# ---------------------------------------------------------------------------
def test_anti_hallucination() -> None:
    for text, scene, _intent in _GLOSS_CASES:
        toks = mr._simple_gloss_tokens(text, scene, [])
        p = {"source_text": text, "gloss_tokens": [t["gloss"] for t in toks],
             "nmf_markers": [t["nmf_expression"] for t in toks], "scene": scene}
        o = mr.predict_anti_hallucination(p)
        check(o["passed"] is True and o["model_passed"] is True and o["risk_level"] == "safe",
              f"anti_hallucination_auditor: safe pass for {text[:14]}")
    # a dose is dropped from the gloss -> must be blocked
    bad = {"source_text": "阿莫西林克拉维酸钾，饭后口服，一次两片，青霉素过敏禁用",
           "gloss_tokens": ["阿莫西林克拉维酸钾", "饭后", "口服"], "nmf_markers": ["口型同步+平稳陈述"],
           "scene": "hospital"}
    o = mr.predict_anti_hallucination(bad)
    check(o["passed"] is False and o["risk_level"] == "blocked" and
          o["polarity_consistent"] is False, "anti_hallucination_auditor: missing negation/dose is blocked")
    check(len(o["slot_checks"]) >= 2 and isinstance(o["block_reason"], str) and o["block_reason"],
          "anti_hallucination_auditor: slot_checks + block_reason present")


# ---------------------------------------------------------------------------
# 5. triage_policy_copilot: hospital triage / gov policy paraphrasing
# ---------------------------------------------------------------------------
_TRIAGE_CASES = [
    ("hospital_triage", "我胸闷两天了", "hospital_cardio"),
    ("hospital_triage", "最近一直咳嗽发烧", "hospital_resp"),
    ("hospital_triage", "胃痛拉肚子", "hospital_gi"),
    ("hospital_triage", "腰痛扭伤", "hospital_ortho"),
    ("hospital_triage", "头晕手麻", "hospital_neuro"),
    ("hospital_triage", "皮肤痒起疹子", "hospital_derm"),
    ("hospital_triage", "不知道挂什么科", "hospital_default"),
    ("gov_policy", "医保异地备案怎么办", "gov_medicare"),
    ("gov_policy", "门诊慢特病申报", "gov_chronic"),
    ("gov_policy", "残疾人证换领", "gov_disability"),
    ("gov_policy", "两项补贴", "gov_subsidy"),
    ("gov_policy", "政务大厅几点上班", "gov_default"),
]


def test_triage_policy() -> None:
    for mode, text, intent in _TRIAGE_CASES:
        o = mr.predict_triage({"mode": mode, "user_input": text, "pain_parts": [],
                               "pain_level": 4, "submitted_docs": []})
        check(o["intent"] == intent and o.get("recommended_department"),
              f"triage_policy_copilot: {text} -> {o['intent']}")
        check(isinstance(o.get("plain_sign_script"), list) and len(o["plain_sign_script"]) >= 1 and
              isinstance(o.get("checklist"), list) and len(o["checklist"]) >= 1,
              f"triage_policy_copilot: {text} contract fields")
    o = mr.predict_triage({"mode": "gov_policy", "user_input": "医保异地备案怎么办",
                           "submitted_docs": ["身份证原件"]})
    check(o["checklist"][0]["status"] == "已齐", "triage_policy_copilot: submitted_docs reflected in checklist")


# ---------------------------------------------------------------------------
# 6. dialect_fewshot_adapter: local-dialect term -> canonical gloss
# ---------------------------------------------------------------------------
_DIALECT_CASES = [
    ("挂号（粤语区自然打法）", "西南 / 川渝地方手语", "registration", "挂号-取号"),
    ("医保统筹（川渝地方变体）", "西南 / 川渝地方手语", "insurance_pool", "医保-国家报销"),
    ("残疾人证换领", "西南 / 川渝地方手语", "disability_renewal", "残疾证-到期-换新"),
    ("阿莫西林克拉维酸钾", "西南 / 川渝地方手语", "amoxicillin", "药-消炎-阿莫西林(指拼)"),
]


def test_dialect() -> None:
    for term, region, intent, canonical in _DIALECT_CASES:
        o = mr.predict_dialect({"term_name": term, "region_dialect": region, "sample_count": 6,
                                "gesture_description": "", "nmf_notes": ""})
        check(o["intent"] == intent and o["canonical_gloss"] == canonical,
              f"dialect_fewshot_adapter: {term} -> {o['canonical_gloss']}")
        check(len(o.get("dialect_aliases", [])) >= 2 and len(o.get("augmentation_plan", [])) >= 2
              and "lora_config" in o and "estimated_minutes" in o,
              f"dialect_fewshot_adapter: {term} contract fields")


# ---------------------------------------------------------------------------
# 7. privacy_pia_compliance_ai: PIA and human-interpreter escalation
# ---------------------------------------------------------------------------
def test_privacy() -> None:
    base = {"disk_audit": {"zero_retention_verified": True}, "consent_signed": True, "validation_failures": 0}
    o = mr.predict_privacy({**base, "session_summary": "患者咨询医保异地备案流程"})
    check(o["escalate_to_human_interpreter"] is False and o["pia_compliant"] is True and
          o["pii_leak_risk"] == "none", "privacy_pia_compliance_ai: normal window case")
    o = mr.predict_privacy({**base, "session_summary": "患者要做手术签署知情同意书"})
    check(o["escalate_to_human_interpreter"] is True and "真人" in o["escalation_reason"],
          "privacy_pia_compliance_ai: high-risk surgery escalates")
    o = mr.predict_privacy({**base, "session_summary": "普通咨询", "consent_signed": False})
    check(o["pia_compliant"] is False, "privacy_pia_compliance_ai: missing consent -> not compliant")
    o = mr.predict_privacy({**base, "session_summary": "普通咨询",
                            "disk_audit": {"zero_retention_verified": False}})
    check(o["pii_leak_risk"] == "high", "privacy_pia_compliance_ai: disk audit fail -> pii high")


def main() -> int:
    t0 = time.time()
    for fn in (test_vision, test_sign_nmf_translator, test_gloss_engine,
               test_anti_hallucination, test_triage_policy, test_dialect, test_privacy):
        part = len(_results)
        try:
            fn()
        except Exception as e:  # a crashing test is a failed test, not a crash of the runner
            check(False, f"{fn.__name__}: EXCEPTION {type(e).__name__}: {e}")
        n = len(_results) - part
        print(f"-- {fn.__name__}: {n} checks --")
    passed = sum(1 for ok, _ in _results if ok)
    total = len(_results)
    print(f"\nRESULT {passed}/{total} passed in {time.time()-t0:.1f}s")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
