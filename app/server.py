import asyncio
import re
import uuid
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import contract as C
from app.assistant_api import router as assistant_router
from app.config_manager import (
    get_api_config_path,
    get_bundle_root,
    load_api_config,
    save_api_config,
)
from app.domain_data import (
    DIALECT_REGISTRY,
    GRAPHRAG_TERMS,
    SEMANTIC_CACHE,
    STAFF_QUICK_TEMPLATES,
    UPLINK_DEMO_PRESETS,
    retrieve_graphrag_terms,
)
from app.local_model_bridge import is_local_model_available, local_model_name
from app.ollama_client import invoke_ollama_service, test_ollama_connection
from app.privacy_audit import privacy_manager, ticket
from app.vision_recognizer import recognize_base64

app = FastAPI(title="指语连心 · 双向连续中国手语识别与数字人交互系统", version="1.0.0")

app.include_router(assistant_router)

# -------------------- Pydantic 请求模型 --------------------


class UplinkDecodeRequest(BaseModel):
    gloss_sequence: List[str] = Field(default_factory=list)
    nmf_features: Dict[str, float] = Field(default_factory=dict)
    scene: str = "hospital"
    dialect_hints: List[str] = Field(default_factory=list)


class DownlinkGlossRequest(BaseModel):
    spoken_text: str = Field(min_length=1, pattern=r"\S")
    scene: str = "hospital"
    candidate: Optional[List[str]] = None
    noise_db: int = 68
    hotword_boost: bool = True
    inject_adversarial: Optional[str] = None  # None | "dose_drift" | "negation_drop"


class AntiHallucinationRequest(BaseModel):
    source_text: str
    gloss_tokens: List[str]
    nmf_markers: List[str] = Field(default_factory=list)
    scene: str = "hospital"


class TriagePolicyRequest(BaseModel):
    mode: str = "hospital_triage"  # hospital_triage | gov_policy
    user_input: str
    pain_parts: List[str] = Field(default_factory=list)
    pain_level: int = 0
    submitted_docs: List[str] = Field(default_factory=list)


class DialectAdaptRequest(BaseModel):
    term_name: str
    region_dialect: str
    sample_count: int = Field(default=5, ge=5, le=16)
    gesture_description: str
    nmf_notes: str = "平稳神态"


class PrivacyAuditRequest(BaseModel):
    session_summary: str = ""
    scene: str = "hospital"


class ConsentRequest(BaseModel):
    signed: bool


class OfflineRequest(BaseModel):
    offline: bool


class VisionRecognizeRequest(BaseModel):
    image: str = Field(max_length=150000)


# -------------------- 六大服务本地回退逻辑 --------------------


def _fallback_downlink_gloss(p):
    text = p["spoken_text"].strip()
    # Only reuse exact reversible sequences. Legacy paraphrases are demonstration data.
    tokens = SEMANTIC_CACHE.get(text, {}).get("gloss_tokens", [])
    hit = p["scene"] == "hospital" and C.valid_tokens(tokens) and "".join(t["gloss"] for t in tokens) == text
    return dict(gloss_tokens=[dict(t) for t in tokens] if hit else C.literal(text), semantic_cache_hit=hit)


def _fallback_dialect_adapt(p):
    return dict(
        canonical_gloss=p["term_name"],
        prototype_summary=f"映射草案 · 填报 {p['sample_count']} 份，未读取样本、未训练。",
    )


def _fallback_privacy_pia(payload: Dict[str, Any]) -> Dict[str, Any]:
    summary = payload.get("session_summary") or ""
    disk_audit = payload.get("disk_audit") or {}
    val_fails = int(payload.get("validation_failures") or 0)

    high_risk_keywords = ["手术", "知情同意", "急救", "抢救", "司法", "调解", "公证", "遗嘱", "大额"]
    hit_kw = [k for k in high_risk_keywords if k in summary]
    escalate = bool(hit_kw) or val_fails >= 2

    reason = ""
    if hit_kw:
        reason = f"检测到高危医疗/法律业务边界词（{'、'.join(hit_kw)}），按伦理与合规底线需立即转接持证真人手语译员兜底。"
    elif val_fails >= 2:
        reason = "译文逆向校验连续两次未通过，请安排真人译员协助。"

    pii_risk = "none" if disk_audit.get("zero_retention_verified", True) else "high"
    recs = ["媒体索引只按扩展名统计；图片不等于人脸，未检出不代表无敏感信息。"]
    escalate = escalate or privacy_manager.human
    return {
        "pia_compliant": None,
        "pii_leak_risk": pii_risk,
        "escalate_to_human_interpreter": escalate,
        "escalation_reason": reason or ("请现场人员核对" if escalate else "未触发人工复核条件"),
        "audit_recommendations": recs,
        "retention_note": "本次运行最多保留 80 条内存审计事件，退出后不保存。",
    }


# -------------------- API 路由 --------------------


@app.get("/api/bootstrap")
async def get_bootstrap() -> Dict[str, Any]:
    cfg = load_api_config()
    services_summary = {}
    for sid, svc in cfg.get("ai_services", {}).items():
        eff_ep = (svc.get("endpoint") or "").strip() or (cfg.get("default_ollama_endpoint") or "").strip()
        services_summary[sid] = {
            "id": sid,
            "name": svc.get("name", sid),
            "purpose": svc.get("purpose", ""),
            "configured": bool(eff_ep and (svc.get("model") or "").strip()),
            "model": svc.get("model", ""),
            "endpoint": eff_ep,
            "training_guide": svc.get("training_guide", {}),
            "call_points": svc.get("call_points", []),
            "local_model_available": is_local_model_available(sid),
            "local_model_file": local_model_name(sid) if is_local_model_available(sid) else "",
        }
    return {
        "api_config_path": str(get_api_config_path()),
        "services": services_summary,
        "uplink_presets": UPLINK_DEMO_PRESETS,
        "staff_templates": STAFF_QUICK_TEMPLATES,
        "graphrag_terms": GRAPHRAG_TERMS,
        "dialect_registry": DIALECT_REGISTRY,
        "privacy_status": privacy_manager.get_status(),
    }


def public_config(cfg):
    # A blank key input means unchanged; raw keys never travel back to the browser.
    result = {**cfg, "ai_services": {sid: dict(svc) for sid, svc in cfg["ai_services"].items()}}
    result.pop("default_api_key", None)
    for svc in result["ai_services"].values():
        svc.pop("api_key", None)
    return result


@app.get("/api/config")
async def api_get_config() -> Dict[str, Any]:
    return {"path": str(get_api_config_path()), "config": public_config(load_api_config())}


@app.post("/api/config")
async def api_save_config(payload: Dict[str, Any]) -> Dict[str, Any]:
    if "ai_services" not in payload or not isinstance(payload["ai_services"], dict):
        raise HTTPException(status_code=400, detail="无效配置：缺少 ai_services 字段")
    current = load_api_config()
    services = payload["ai_services"]
    if set(services) != set(current["ai_services"]):
        raise HTTPException(status_code=400, detail="服务清单不完整，请重新读取")
    for sid, svc in services.items():
        if not isinstance(svc, dict) or not all(
            isinstance(svc.get(k, ""), str) for k in ("model", "endpoint", "api_path", "api_key")
        ):
            raise HTTPException(status_code=400, detail="无效的服务配置")
        t = svc.get("temperature", 0.2)
        if type(t) not in (float, int) or not 0 <= t <= 1:
            raise HTTPException(status_code=400, detail="温度必须在 0 至 1 之间")
        if "api_key" not in svc:
            svc["api_key"] = current["ai_services"][sid].get("api_key", "")
    if "default_api_key" not in payload:
        payload["default_api_key"] = current.get("default_api_key", "")
    if not all(isinstance(payload.get(k, ""), str) for k in ("default_api_key", "default_ollama_endpoint")):
        raise HTTPException(status_code=400, detail="无效的默认设置")
    saved = save_api_config(payload)
    privacy_manager.set_consent(False)
    privacy_manager.add_pia_log("API_CONFIG_SAVED", "已更新根目录 api.json 中的 Ollama 模型服务配置")
    return {"ok": True, "path": str(get_api_config_path()), "config": public_config(saved)}


@app.post("/api/ai/test/{service_id}")
async def api_test_ollama(service_id: str) -> Dict[str, Any]:
    return await test_ollama_connection(service_id)


# 服务 1: 上行手语 + 微表情解码
@app.post("/api/ai/sign-nmf-decode")
async def api_sign_nmf_decode(req: UplinkDecodeRequest) -> Dict[str, Any]:
    p = req.model_dump()
    res = await invoke_ollama_service("sign_nmf_translator", p, C.uplink)
    data = C.uplink(p)
    if res.get("mode") in ("local_model", "ollama_live", "local_model_fallback"):
        value = res["data"].get("normalized_chinese")
        if (
            isinstance(value, str)
            and value.strip()
            and re.sub(r"\s+", "", value) == re.sub(r"\s+", "", "".join(req.gloss_sequence))
        ):
            data["normalized_chinese"] = value
            data["explanation"] = "模型候选，未校准；请本人核对肯否与时间。"
        else:
            data["explanation"] = "模型候选无法逐字对齐，改用规则。" + data["explanation"]
    res["data"] = data
    with privacy_manager.lock:
        privacy_manager.record_ephemeral_turn("uplink", "", res["latency_ms"], "sign_nmf_translator")
    return res


def valid_response(r):
    return (
        isinstance(r, dict)
        and r.get("ok") is True
        and isinstance(r.get("data"), dict)
        and r.get("mode") in {"simulation_fallback", "offline_edge_engine", "local_model", "ollama_live"}
        and not r.get("degraded")
        and type(r.get("latency_ms")) in (float, int)
        and 0 <= r["latency_ms"] < float("inf")
    )


async def guarded(sid, p, fn):
    try:
        r = await invoke_ollama_service(service_id=sid, user_payload=p, fallback_fn=fn)
        if valid_response(r):
            return r
    except Exception:
        pass
    return dict(ok=False, data={}, mode="failed", latency_ms=0, mode_notice="返回无效或已超时，请重试")


@app.post("/api/ai/anti-hallucination")
async def api_anti_hallucination(req: AntiHallucinationRequest):
    p = req.model_dump()
    result = await guarded("anti_hallucination_auditor", p, C.compare)
    local = C.compare(p)
    d = result["data"]
    if (
        d.get("passed") is not True
        or d.get("risk_level") != "safe"
        or d.get("block_reason") != ""
        or not isinstance(d.get("slot_checks"), list)
        or not d["slot_checks"]
        or not all(isinstance(a, dict) and a.get("match") is True for a in d["slot_checks"])
        or d.get("polarity_consistent") is not True
        or d.get("require_human_fallback", False) is not False
        or result.get("require_human_fallback", False) is not False
    ):
        local.update(
            passed=False,
            risk_level="blocked",
            block_reason=local["block_reason"] or "校验缺项、结果冲突或服务异常，请重新核验",
        )
    local["require_human_fallback"] = bool(
        C.RISK.search(re.sub(r"\s", "", req.source_text))
        or d.get("require_human_fallback")
        or result.get("require_human_fallback")
    )
    result["data"] = local
    return result


@app.post("/api/ai/downlink-pipeline")
async def api_downlink_pipeline(req: DownlinkGlossRequest):
    pm = privacy_manager
    demo = req.inject_adversarial
    with pm.lock:
        if not pm.valid():
            raise HTTPException(409, "会话已过期")
        if not demo:
            pm.turn += 1
        epoch, turn = pm.epoch, pm.turn
    context = ticket.set(epoch)
    try:
        hits = [
            {"term": item["term"]}
            for item in retrieve_graphrag_terms(req.spoken_text)
            if item["domain"] == req.scene
        ]
        p = dict(spoken_text=req.spoken_text, scene=req.scene, graphrag_terms=hits)
        if req.candidate is not None:
            g = dict(
                ok=True,
                mode="simulation_fallback",
                data={"gloss_tokens": C.candidates(req.candidate)},
                latency_ms=0,
            )
        else:
            g = await guarded("medical_gov_gloss_engine", p, _fallback_downlink_gloss)
        raw = g["data"].get("gloss_tokens")
        tokens = [dict(t) for t in raw] if C.valid_tokens(raw) else []
        if demo == "dose_drift":
            for t in tokens:
                if re.search("两[片粒]", t["gloss"]):
                    t["gloss"] = t["gloss"].replace("两", "四")
                    break
            else:
                tokens.extend(C.literal("四片"))
        elif demo == "negation_drop":
            tokens = [t for t in tokens if not C.NEG.search(t["gloss"])]
        tokens = [
            {k: t[k] for k in ("gloss", "duration_ms", "coarticulation_ms", "finger_spell", "nmf_expression")}
            for t in tokens
        ]
        for t in tokens:
            t.update(C.action(t["gloss"], t["nmf_expression"]))
            t.update(finger_spell=False, duration_ms=max(t["duration_ms"], 700, len(t["gloss"]) * 210))
        human_flag = (
            g["data"].get("require_human_fallback", False) is not False
            or g.get("require_human_fallback", False) is not False
        )
        g["data"] = dict(
            gloss_tokens=tokens,
            structured_card=C.as_card(req.spoken_text),
            semantic_cache_hit=g["data"].get("semantic_cache_hit") is True,
        )
        audit = await api_anti_hallucination(
            AntiHallucinationRequest(
                source_text=req.spoken_text,
                scene=req.scene,
                gloss_tokens=[t["gloss"] for t in tokens],
                nmf_markers=[t["nmf_expression"] for t in tokens],
            )
        )
        a = audit["data"]
        latency = g["latency_ms"] + audit["latency_ms"]
        with pm.lock:
            stale = turn != pm.turn or not pm.valid()
            passed = a["passed"] is True and bool(tokens) and not demo and req.scene in ("hospital", "government")
            if not stale and not demo:
                pm.consecutive_validation_failures = 0 if passed else pm.consecutive_validation_failures + 1
            human = (
                a["require_human_fallback"]
                or human_flag
                or audit.get("require_human_fallback", False) is not False
                or (not demo and pm.consecutive_validation_failures >= 2)
            )
            state = "expired" if stale else "human" if human else "ready" if passed else "blocked"
            reason = (
                "会话或输入已变更"
                if stale
                else "需现场人员核对，禁止播放"
                if human
                else "仅可播放原文字幕，未标定手语"
                if passed
                else a["block_reason"] or "合成错误或场景无效"
            )
            verdict = C.decision(state, reason)
            # A candidate is an audit input. Presentation is bound to the original, not a reformatted number.
            if state == "ready" and "".join(t["gloss"] for t in tokens) != req.spoken_text.strip():
                tokens = C.literal(req.spoken_text.strip())
                for t in tokens:
                    t.update(C.action(t["gloss"], t["nmf_expression"]))
                g["data"]["gloss_tokens"] = tokens
            a.update(
                **verdict,
                content_consistent=a["passed"],
                passed=state == "ready",
                require_human_fallback=human,
                risk_level="safe" if state == "ready" else "blocked",
                block_reason="" if state == "ready" else reason,
            )
            if not stale and not demo:
                pm.human = human
                pm.add_pia_log("DECISION", verdict["label"], "safe" if state == "ready" else "warning")
                pm.record_ephemeral_turn("downlink", "", latency, "downlink")
            return dict(
                **verdict,
                ok=not stale,
                gloss_result=g,
                audit_result=audit,
                require_human_fallback=human,
                consecutive_failures=pm.consecutive_validation_failures,
                graphrag_hits=hits,
                adversarial_applied="合成错误 · 不计入业务" if demo else None,
                total_latency_ms=latency,
            )
    finally:
        ticket.reset(context)


@app.post("/api/ai/triage-policy")
async def api_triage_policy(req: TriagePolicyRequest):
    p = req.model_dump()
    res = await invoke_ollama_service("triage_policy_copilot", p, C.handoff)
    # Never use ungrounded generative claims as navigation, diagnosis or a public-service promise.
    res["data"] = C.handoff(p)
    res["mode_notice"] = "仅展示可溯源原句；不采纳未核实建议"
    with privacy_manager.lock:
        privacy_manager.record_ephemeral_turn("downlink", "", res["latency_ms"], "triage_policy_copilot")
    return res


@app.post("/api/ai/dialect-adapt")
async def api_dialect_adapt(req: DialectAdaptRequest):
    p = req.model_dump()
    res = await invoke_ollama_service("dialect_fewshot_adapter", p, _fallback_dialect_adapt)
    res["data"] = _fallback_dialect_adapt(p)
    # Compatibility field is a proposed record. It is never added by previewing.
    res["registered_entry"] = dict(
        id=uuid.uuid4().hex,
        term_name=req.term_name.strip(),
        region_dialect=req.region_dialect.strip(),
        canonical_gloss=req.term_name.strip(),
        sample_count=req.sample_count,
        status="待审核",
        method="手工填报",
        registered=False,
    )
    res["dialect_registry"] = list(DIALECT_REGISTRY)
    return res


@app.post("/api/ai/privacy-pia")
async def api_privacy_pia(req: PrivacyAuditRequest) -> Dict[str, Any]:
    status = privacy_manager.get_status()
    summary = (
        req.session_summary.strip()
        or " | ".join(s["summary"] for s in status["ram_sessions"])
        or "尚无对话样本"
    )
    payload = {
        "session_summary": summary,
        "disk_audit": {
            k: v
            for k, v in status["disk_audit"].items()
            if k.endswith("_count") or k == "zero_retention_verified"
        },
        "consent_signed": status["consent_signed"],
        "validation_failures": status["consecutive_validation_failures"],
    }
    res = await invoke_ollama_service(
        service_id="privacy_pia_compliance_ai", user_payload=payload, fallback_fn=_fallback_privacy_pia
    )
    res["data"] = _fallback_privacy_pia(payload)
    privacy_manager.add_pia_log(
        event="PIA_ASSESSMENT",
        detail="权限与人工协助条件已检查",
        risk="warning" if res["data"].get("escalate_to_human_interpreter") else "safe",
    )
    return res


# 隐私控制与磁盘审计端点
@app.get("/api/privacy/status")
async def api_privacy_status() -> Dict[str, Any]:
    return privacy_manager.get_status()


@app.post("/api/privacy/scan")
async def api_privacy_scan() -> Dict[str, Any]:
    result = await asyncio.to_thread(privacy_manager.scan_disk_zero_media)
    with privacy_manager.lock:
        privacy_manager.scan = result
        privacy_manager.add_pia_log(
            event="DISK_SCAN",
            detail=f"目录扩展名扫描完成：检查 {result['scanned_files']} 项，跳过 {result['skipped']} 项",
            risk="safe" if result["zero_retention_verified"] else "warning",
        )
        return privacy_manager.get_status()


@app.post("/api/privacy/consent")
async def api_privacy_consent(req: ConsentRequest) -> Dict[str, Any]:
    return privacy_manager.set_consent(req.signed)


@app.post("/api/privacy/offline")
async def api_privacy_offline(req: OfflineRequest) -> Dict[str, Any]:
    return privacy_manager.set_offline_mode(req.offline)


@app.post("/api/privacy/burn")
async def api_privacy_burn() -> Dict[str, Any]:
    return privacy_manager.burn_session()


@app.post("/api/ai/vision-recognize")
def api_vision_recognize(req: VisionRecognizeRequest) -> Dict[str, Any]:
    try:
        return {"ok": True, "data": recognize_base64(req.image)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"图片识别失败：{type(exc).__name__}: {exc}")


@app.get("/api/samples/{name}")
def sample_video(name: str) -> FileResponse:
    if name not in {"doctor", "help"}:
        raise HTTPException(status_code=404)
    path = get_bundle_root() / "test" / (name + ".mp4")
    if not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type="video/mp4")


# -------------------- 静态前端挂载 --------------------

WEB_DIR = get_bundle_root() / "web"
if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/")
async def index_page() -> FileResponse:
    return FileResponse(str(WEB_DIR / "index.html"))
