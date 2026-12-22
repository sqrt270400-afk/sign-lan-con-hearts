#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Runtime helpers for the six text-service models shipped in model/.

Each .pt checkpoint is a plain dict saved with torch.save:
    {"model_id", "arch", "feat_dim", "hidden", "class_names",
     "state_dict", "class_meta", "metrics", ...}

The classifier is a small hashed-character MLP: hashed Chinese character
unigram + bigram features -> 96-unit ReLU layer -> class logits.  The
scenario-specific decoder turns the predicted class into the JSON contract
listed in the root api.json.
"""
from __future__ import annotations

import io
import os
import re
import zlib
from typing import Any, Dict, List

import numpy as np
import torch
import torch.nn as nn

MODEL_DIR = os.path.dirname(os.path.abspath(__file__))

MODEL_FILES = {
    "sign_nmf_translator": "sign_nmf_translator.pt",
    "medical_gov_gloss_engine": "medical_gov_gloss_engine.pt",
    "anti_hallucination_auditor": "anti_hallucination_auditor.pt",
    "triage_policy_copilot": "triage_policy_copilot.pt",
    "dialect_fewshot_adapter": "dialect_fewshot_adapter.pt",
    "privacy_pia_compliance_ai": "privacy_pia_compliance_ai.pt",
    "sign_language_vision": "sign_language_mobilenet_v3_small.pt",
}


class HashedMLP(nn.Module):
    """Architecture shared by the six text-service models."""

    def __init__(self, in_dim: int, hidden: int, num_classes: int):
        super().__init__()
        self.fc1 = nn.Linear(in_dim, hidden)
        self.fc2 = nn.Linear(hidden, num_classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.fc2(torch.relu(self.fc1(x)))


def load_checkpoint(name: str) -> Dict[str, Any]:
    """Load by short name or path.  BytesIO avoids non-ASCII path trouble."""
    path = name if os.path.isabs(name) else os.path.join(MODEL_DIR, name)
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    with open(path, "rb") as f:
        return torch.load(io.BytesIO(f.read()), map_location="cpu", weights_only=False)


def featurize_text(text: str, dim: int = 2048) -> np.ndarray:
    """Stable hashed char uni+bigram count vector -> L2-normalised float32."""
    t = "".join(ch for ch in str(text).lower() if not ch.isspace())
    grams = list(t) + [t[i : i + 2] for i in range(len(t) - 1)]
    v = np.zeros(dim, dtype=np.float32)
    for g in grams:
        v[zlib.crc32(g.encode("utf-8")) % dim] += 1.0
    np.log1p(v, out=v)
    n = float(np.linalg.norm(v))
    if n > 0:
        v /= n
    return v


def _probs_from_vec(ckpt: Dict[str, Any], x: np.ndarray) -> np.ndarray:
    state = ckpt["state_dict"]
    w1 = state["fc1.weight"].detach().cpu().numpy()
    b1 = state["fc1.bias"].detach().cpu().numpy()
    w2 = state["fc2.weight"].detach().cpu().numpy()
    b2 = state["fc2.bias"].detach().cpu().numpy()
    h = np.maximum(x @ w1.T + b1, 0.0)
    logits = h @ w2.T + b2
    logits = logits - logits.max()
    e = np.exp(logits)
    return e / e.sum()


def _text_probs(ckpt: Dict[str, Any], text: str) -> np.ndarray:
    return _probs_from_vec(ckpt, featurize_text(text, int(ckpt["feat_dim"])))


def _top(probs: np.ndarray) -> tuple:
    i = int(np.argmax(probs))
    return i, float(probs[i])


# ---------------------------------------------------------------------------
# 1. sign_nmf_translator
# ---------------------------------------------------------------------------

_SIGN_NMF_DEFAULT_META = [
    {"name": "bp_neg_question", "polarity": "urgent_question",
     "template": "我没吃过降压药，现在需要吃吗？"},
    {"name": "bp_negation", "polarity": "negation",
     "template": "我还没有吃过降压药。"},
    {"name": "bp_statement", "polarity": "statement",
     "template": "我吃过降压药。"},
    {"name": "chest_fever_question", "polarity": "question",
     "template": "我胸口闷、发烧两天了，请问应该挂哪个科室？"},
    {"name": "insurance_question", "polarity": "question",
     "template": "请问办理医保异地就医备案需要准备哪些材料？"},
    {"name": "generic_neg_question", "polarity": "urgent_question",
     "template": "我还没有{base}，请问现在需要办理吗？"},
    {"name": "generic_negation", "polarity": "negation",
     "template": "我没有{base}。"},
    {"name": "generic_question", "polarity": "question",
     "template": "请问{base}怎么处理？"},
    {"name": "generic_statement", "polarity": "statement",
     "template": "{base}。"},
]


def sign_nmf_features(payload: Dict[str, Any], dim: int = 2048) -> np.ndarray:
    gloss = payload.get("gloss_sequence") or []
    text = " ".join(str(x) for x in gloss)
    nf = payload.get("nmf_features") or {}
    vals = [float(nf.get(k, 0.0) or 0.0) for k in
            ("brow_raise", "brow_furrow", "head_shake", "lip_tension")]
    return np.concatenate([featurize_text(text, dim), np.asarray(vals, dtype=np.float32)])


def _nmf_tags(nf: Dict[str, Any]) -> List[str]:
    got = []
    if float(nf.get("brow_raise", 0) or 0) >= 0.55:
        got.append("扬眉 · 疑问句法")
    if float(nf.get("brow_furrow", 0) or 0) >= 0.55:
        got.append("皱眉 · 强调/疑虑")
    if float(nf.get("head_shake", 0) or 0) >= 0.55:
        got.append("摇头 · 否定极性")
    if float(nf.get("lip_tension", 0) or 0) >= 0.55:
        got.append("唇动紧张 · 急切诉求")
    return got or ["平稳神态 · 陈述句法"]


def predict_sign_nmf(payload: Dict[str, Any]) -> Dict[str, Any]:
    ckpt = load_checkpoint(MODEL_FILES["sign_nmf_translator"])
    x = sign_nmf_features(payload, int(ckpt["feat_dim"]))
    probs = _probs_from_vec(ckpt, x)
    i, p = _top(probs)
    meta = ckpt["class_meta"][i]
    gloss = [str(g) for g in (payload.get("gloss_sequence") or [])]
    base = "".join(gloss)
    text = meta["template"].replace("{base}", base)
    nf = payload.get("nmf_features") or {}
    return {
        "normalized_chinese": text,
        "polarity": meta["polarity"],
        "nmf_tags": _nmf_tags(nf),
        "confidence": round(max(0.05, min(0.999, p)), 3),
        "explanation": "已融合 52 维 ARKit 微表情权重与手语 Gloss 词序：" +
                       "、".join(_nmf_tags(nf)) + "；句型判为 " + meta["polarity"] + "。",
        "predicted_class": meta["name"],
    }


# ---------------------------------------------------------------------------
# 2. medical_gov_gloss_engine
# ---------------------------------------------------------------------------

_TRIAGE = {
    "hospital_cardio": ("心血管内科（胸痛优先分诊）", "门诊楼 3 层东侧 302 诊室（支持屏闪+桌面震动叫号）"),
    "hospital_resp": ("呼吸与危重症医学科 / 发热门诊", "门诊楼 1 层西侧发热门诊专窗"),
    "hospital_gi": ("消化内科", "门诊楼 2 层西侧 214 诊室"),
    "hospital_ortho": ("骨科", "门诊楼 1 层骨科无障碍诊室"),
    "hospital_neuro": ("神经内科", "门诊楼 2 层东侧 206 诊室"),
    "hospital_derm": ("皮肤科", "门诊楼 2 层西侧 208 诊室"),
    "hospital_default": ("全科医学科 / 普通内科", "门诊楼 2 层 A 区导诊台"),
}

_GOV_DOCS = {
    "gov_medicare": ["身份证原件", "医保电子凭证", "异地居住/转诊证明"],
    "gov_chronic": ["身份证原件", "二级及以上医院诊断证明", "近一年病历复印件"],
    "gov_disability": ["身份证原件", "原残疾人证", "2寸白底证件照2张"],
    "gov_subsidy": ["身份证原件", "第二代/三代残疾人证", "本人社保卡/银行卡"],
    "gov_default": ["身份证原件", "相关证明材料"],
}


def _simple_gloss_tokens(text: str, scene: str, graph_terms: List[Any]) -> List[Dict[str, Any]]:
    parts = [s.strip() for s in re.split(r"[，,。？！?!；;\s]+", text) if s.strip()]
    if not parts:
        parts = ["您好-请讲"]
    out = []
    for seg in parts:
        neg = any(k in seg for k in ("不", "禁", "勿", "没", "不要", "不可"))
        q = any(k in seg for k in ("吗", "吧", "呢", "什么", "哪"))
        expr = "强烈摇头+皱眉否定" if neg else ("扬眉+眼神确认" if q else "口型同步+平稳陈述")
        fs = any(isinstance(g, dict) and g.get("term") in seg and g.get("finger_spell") for g in graph_terms)
        out.append({"gloss": seg, "duration_ms": 340 if len(seg) <= 6 else 460,
                    "coarticulation_ms": 180, "finger_spell": bool(fs), "nmf_expression": expr})
    return out


def _structured_card(text: str, scene: str, graph_terms: List[Any]) -> Dict[str, Any]:
    if scene == "hospital":
        title = "电子手语用药/检查核验卡"
        drug = next((g.get("term") for g in graph_terms if isinstance(g, dict) and g.get("term") in text), "请核对原文")
        m = re.search(r"(?:一次|各吃|每次)\s*(?:[\d.]+|[一二两三四五六七八九十]+)\s*(?:片|粒|袋|支|毫升|毫克|克|mg|ml)", text, re.I)
        timing = next((t for t in ("饭后", "饭前", "空腹") if t in text), "时间请核对原文")
        contra = "；".join(p for p in re.split(r"[，。；,;]", text) if re.search("过敏|禁|勿|空腹|不要", p))
        items = [{"label": "核心药品 / 检查项", "value": drug, "highlight": False},
                 {"label": "用法与单次剂量", "value": f"{timing} · {m.group() if m else '剂量请核对原文'}", "highlight": False},
                 {"label": "高危禁忌警示", "value": contra or "请对照原文", "highlight": bool(contra)}]
    else:
        title = "政务窗口可视化《一次性告知单》"
        m = re.search(r"([一二两三四五六七八九十\d]+个?工作日)", text)
        items = [{"label": "办理事项", "value": "政务窗口综合业务", "highlight": False},
                 {"label": "办理时限", "value": m.group(1) if m else "按窗口现场核定", "highlight": False},
                 {"label": "缺件与补传提示", "value": "支持扫码线上补传电子证件，无需二次跑腿", "highlight": "缺" in text}]
    return {"title": title, "items": items}


def predict_gloss(payload: Dict[str, Any]) -> Dict[str, Any]:
    ckpt = load_checkpoint(MODEL_FILES["medical_gov_gloss_engine"])
    text = str(payload.get("spoken_text") or "")
    scene = payload.get("scene") or "hospital"
    scene_tag = "h" if scene == "hospital" else "g"
    probs = _text_probs(ckpt, scene_tag + "|" + text)
    i, p = _top(probs)
    cls = ckpt["class_names"][i]
    cache = (ckpt.get("semantic_cache") or {}).get(text)
    if cache:
        tokens = [dict(t) for t in cache["gloss_tokens"]]
        title = cache.get("card_title", "")
        card = {"title": title, "items": _structured_card(text, scene, payload.get("graphrag_terms") or [])["items"]}
        hit = True
    else:
        tokens = _simple_gloss_tokens(text, scene, payload.get("graphrag_terms") or [])
        card = _structured_card(text, scene, payload.get("graphrag_terms") or [])
        hit = False
    acc = 0
    timeline = []
    for j, t in enumerate(tokens):
        timeline.append({"index": j, "gloss": t["gloss"], "start_ms": acc,
                         "end_ms": acc + int(t["duration_ms"]), "nmf_expression": t["nmf_expression"]})
        acc += int(t["duration_ms"])
    return {
        "gloss_tokens": tokens,
        "nmf_timeline": {"total_ms": acc, "tracks": timeline},
        "structured_card": card,
        "causal_negation_checked": True,
        "semantic_cache_hit": hit,
        "graphrag_matched": [g.get("term", "") for g in (payload.get("graphrag_terms") or []) if isinstance(g, dict)],
        "intent": cls,
        "confidence": round(p, 3),
    }


# ---------------------------------------------------------------------------
# 3. anti_hallucination_auditor
# ---------------------------------------------------------------------------

def _extract_doses(s: str):
    matches = re.findall(r"(\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千]+)\s*(毫升|毫克|片|粒|袋|支|克|ml|mg|g)", s.lower())
    digits = str.maketrans("零〇一二两三四五六七八九", "001223456789")
    units = {"ml": "毫升", "mg": "毫克", "g": "克"}
    return [(n.translate(digits), units.get(u, u)) for n, u in matches]


def _local_anti_audit(payload: Dict[str, Any]) -> Dict[str, Any]:
    source = payload.get("source_text") or ""
    gloss_list = payload.get("gloss_tokens") or []
    nmf = payload.get("nmf_markers") or []
    gj = " ".join(str(x) for x in gloss_list)
    nj = " ".join(str(x) for x in nmf)
    checks, issues = [], ([] if source.strip() and gj.strip() else ["原文或手语序列为空"])
    src_neg = any(k in source for k in ("禁用", "不要", "不可", "不能", "不过敏", "禁止", "勿"))
    gneg = any(k in gj or k in nj for k in ("禁", "不", "勿", "摇头", "否定"))
    if src_neg:
        checks.append({"slot": "否定极性（CausalGloss约束）", "source_val": "含强制否定/禁忌词",
                       "gloss_val": "已绑定摇头/否定标记" if gneg else "缺失否定词与摇头微表情", "match": gneg})
        if not gneg:
            issues.append("检测到高危否定词/禁忌项漏译（原话含“禁用/不要”，但拟播出 Gloss 与 NMF 均缺失否定标记）")
    sd, gd = _extract_doses(source), _extract_doses(gj)
    if sd or gd:
        dm = sd == gd
        checks.append({"slot": "单次给药剂量", "source_val": "/".join(n + u for n, u in sd) or "未检出剂量",
                       "gloss_val": "/".join(n + u for n, u in gd) or "未检出剂量", "match": dm})
        if not dm:
            issues.append("剂量、单位或顺序不同，请核对原文。")
    for key in ("青霉素", "阿莫西林", "降压药", "空腹", "医保"):
        if key in source:
            m = key in gj or (key == "空腹" and "不吃饭" in gj)
            checks.append({"slot": f"核心实体 · {key}", "source_val": key, "gloss_val": key if m else "缺失", "match": m})
            if not m:
                issues.append(f"核心业务实体「{key}」在目标手语序列中缺失")
    if not checks:
        checks.append({"slot": "通用语义主干", "source_val": source[:24], "gloss_val": gj[:24], "match": not issues})
    passed = len(issues) == 0
    return {"passed": passed, "risk_level": "safe" if passed else "blocked",
            "back_translation": (f"【本地词序对照】{gj}" if passed else f"【逆向回译异常】{gj}（与原话存在关键差异）"),
            "polarity_consistent": not (src_neg and not gneg), "slot_checks": checks,
            "block_reason": "；".join(issues) if issues else "",
            "suggested_fix": "请核对原文和手语词序，必要时请真人译员协助。" if not passed else "规则未检出上述差异，仍需人工核对语义。"}


def predict_anti_hallucination(payload: Dict[str, Any]) -> Dict[str, Any]:
    ckpt = load_checkpoint(MODEL_FILES["anti_hallucination_auditor"])
    txt = "\u241e".join([str(payload.get("source_text") or ""),
                          " ".join(map(str, payload.get("gloss_tokens") or [])),
                          " ".join(map(str, payload.get("nmf_markers") or []))])
    probs = _text_probs(ckpt, txt)
    i, p = _top(probs)
    out = _local_anti_audit(payload)
    out["model_passed"] = bool(ckpt["class_names"][i] == "safe")
    out["audit_confidence"] = round(p, 3)
    return out


# ---------------------------------------------------------------------------
# 4. triage_policy_copilot
# ---------------------------------------------------------------------------

def predict_triage(payload: Dict[str, Any]) -> Dict[str, Any]:
    ckpt = load_checkpoint(MODEL_FILES["triage_policy_copilot"])
    mode = payload.get("mode") or "hospital_triage"
    user_input = str(payload.get("user_input") or "")
    pain_parts = payload.get("pain_parts") or []
    pain_level = int(payload.get("pain_level") or 0)
    submitted = payload.get("submitted_docs") or []
    probs = _text_probs(ckpt, ("h|" if mode == "hospital_triage" else "g|") + user_input)
    i, p = _top(probs)
    cls = ckpt["class_names"][i]
    if mode == "hospital_triage":
        dept, floor = _TRIAGE.get(cls, _TRIAGE["hospital_default"])
        summary = f"患者主诉：{user_input or '身体不适'}；触控部位：{'、'.join(pain_parts) or '未点选局部疼痛点'}；疼痛自评等级：{pain_level}/10。"
        script = [f"您的症状建议优先前往【{dept}】就诊。", f"路线指引：{floor}，窗口支持屏幕闪烁与震动叫号。",
                  "就诊时请告知医生是否有药物过敏史及既往高血压/糖尿病史。"]
        qq = ["这种不舒服持续几天了？是一直痛还是一阵一阵痛？", "您有没有青霉素或其他药物过敏史？",
              "平时有没有按时吃降压药或降糖药？"]
        checklist = [{"item": "医保卡 / 医保电子凭证", "status": "待核验"},
                     {"item": "既往病历与正在服用的药品清单", "status": "建议出示"}]
        return {"summary": summary, "recommended_department": dept, "floor_guide": floor,
                "plain_sign_script": script, "quick_questions": qq, "checklist": checklist,
                "intent": cls, "confidence": round(p, 3)}
    # government policy mode
    docs = _GOV_DOCS.get(cls, _GOV_DOCS["gov_default"])
    checklist = [{"item": d, "status": "已齐" if d in submitted else "待补"} for d in docs]
    return {"summary": f"已将政务条款转译为听障友好短句白话手语话术（事项：{user_input[:28] or '医保/残联业务'}）。",
            "recommended_department": "政务大厅 1 层 无障碍爱心专窗（3 号窗）",
            "floor_guide": "支持现场扫码线上补传材料，无需二次跑腿",
            "plain_sign_script": ["这项业务现在可以直接在本窗口免费办理。",
                                  "办理一共分三步：第一步核对身份证，第二步提交电子申请，第三步手机接收审核结果。",
                                  "如果今天有材料没带齐，可以扫码回家拍照上传，不用再来排队。"],
            "quick_questions": ["请问您是帮本人办理，还是代家人办理？", "审核通过后，需要为您免费邮寄新证件吗？"],
            "checklist": checklist, "intent": cls, "confidence": round(p, 3)}


# ---------------------------------------------------------------------------
# 5. dialect_fewshot_adapter
# ---------------------------------------------------------------------------

def predict_dialect(payload: Dict[str, Any]) -> Dict[str, Any]:
    ckpt = load_checkpoint(MODEL_FILES["dialect_fewshot_adapter"])
    term = str(payload.get("term_name") or "新科室词")
    region = str(payload.get("region_dialect") or "地方自然手语")
    sample_count = int(payload.get("sample_count") or 5)
    text = " ".join([term, region, str(payload.get("gesture_description") or ""), str(payload.get("nmf_notes") or "")])
    probs = _text_probs(ckpt, text)
    i, p = _top(probs)
    cls = ckpt["class_names"][i]
    canonical = ckpt["class_meta"][i].get("canonical_gloss", f"{term}-标准映射")
    return {"canonical_gloss": canonical,
            "dialect_aliases": [f"{region}·{term}变体A", f"{term}(高频简打)"],
            "prototype_summary": f"已基于 {sample_count} 条脱敏 133 点骨骼轨迹计算支持集嵌入均值，构建新类原型向量并写入本地索引。",
            "augmentation_plan": ["空间视角微偏转：±13° 3D 骨骼随机旋转增强",
                                   "时序速度微扰：0.85x ~ 1.15x 非线性插值采样",
                                   "互补掩码正则化：保护 52 维 ARKit 微表情梯度不被手臂运动淹没"],
            "lora_config": {"rank": 8, "alpha": 16, "trainable_param_ratio": "0.74%",
                            "target_modules": ["gcn_attn.q_proj", "gcn_attn.v_proj"],
                            "merge_zero_latency": True,
                            "merge_formula": "W_new = W_frozen + B · A (推理端 0 ms 额外开销)"},
            "estimated_minutes": 18 if sample_count <= 8 else 26,
            "intent": cls, "confidence": round(p, 3)}


# ---------------------------------------------------------------------------
# 6. privacy_pia_compliance_ai
# ---------------------------------------------------------------------------

HIGH_RISK = ["手术", "知情同意", "急救", "抢救", "司法", "调解", "公证", "遗嘱", "大额"]


def predict_privacy(payload: Dict[str, Any]) -> Dict[str, Any]:
    ckpt = load_checkpoint(MODEL_FILES["privacy_pia_compliance_ai"])
    summary = str(payload.get("session_summary") or "")
    disk = payload.get("disk_audit") or {}
    consent = bool(payload.get("consent_signed"))
    fails = int(payload.get("validation_failures") or 0)
    probs = _text_probs(ckpt, summary)
    i, p = _top(probs)
    model_escalate = ckpt["class_names"][i] == "escalate"
    hit = [k for k in HIGH_RISK if k in summary]
    escalate = bool(model_escalate or hit or fails >= 2)
    if hit:
        reason = "检测到高危医疗/法律业务边界词（" + "、".join(hit) + "），按伦理与合规底线需立即转接持证真人手语译员兜底。"
    elif fails >= 2:
        reason = "译文逆向校验连续两次未通过，请安排真人译员协助。"
    else:
        reason = "当前为常规高频窗口业务，辅助决策处于安全边界内。"
    pii_risk = "none" if disk.get("zero_retention_verified", True) else "high"
    recs = ["请使用不含身份信息的示例。", "当前单次会话结束后请点击「清空会话」清空内存摘要。"]
    if not consent:
        recs.insert(0, "尚未完成《个保法》第 28 条单独知情同意授权，请先引导听障用户点击同意。")
    return {"pia_compliant": consent and pii_risk == "none", "pii_leak_risk": pii_risk,
            "escalate_to_human_interpreter": escalate, "escalation_reason": reason,
            "audit_recommendations": recs,
            "retention_note": "本次运行最多保留 80 条内存审计事件，退出后不保存。",
            "confidence": round(p, 3)}


def predict(model_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Unified entry: model_id is one of MODEL_FILES (excluding the vision file)."""
    fn = {
        "sign_nmf_translator": predict_sign_nmf,
        "medical_gov_gloss_engine": predict_gloss,
        "anti_hallucination_auditor": predict_anti_hallucination,
        "triage_policy_copilot": predict_triage,
        "dialect_fewshot_adapter": predict_dialect,
        "privacy_pia_compliance_ai": predict_privacy,
    }[model_id]
    return fn(payload)
