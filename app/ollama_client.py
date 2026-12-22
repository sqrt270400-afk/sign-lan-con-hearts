import json
import re
import time
from typing import Any, Callable, Dict, Optional

import httpx

from app.config_manager import get_service_config
from app.local_model_bridge import (
    is_local_model_available,
    local_model_name,
    predict_local_model,
)
from app.privacy_audit import privacy_manager, masked_payload, preview


def _extract_json_object(text: str) -> Optional[Dict[str, Any]]:
    text = text.strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            return None
    return None


async def invoke_ollama_service(
    service_id: str, user_payload: Dict[str, Any], fallback_fn: Callable[[Dict[str, Any]], Dict[str, Any]]
) -> Dict[str, Any]:
    """
    统一的 Ollama REST API 调用器：
    - 读取根目录 api.json 中对应 service_id 的配置。
    - 按标准 Ollama `/api/chat` 格式组装请求报文。
    - 若接口/模型为空值或处于离线模式，自动无缝切换至本地回退函数，
      同时在响应中附带完整的 Ollama 请求报文预览、用途说明（purpose）及调优建议（training_guide）。
    """
    t0 = time.perf_counter()
    svc = get_service_config(service_id)
    endpoint = svc.get("effective_endpoint", "")
    api_path = svc.get("api_path", "/api/chat") or "/api/chat"
    model = (svc.get("model") or "").strip()
    api_key = svc.get("effective_api_key", "")
    temperature = svc.get("temperature", 0.2)
    timeout_s = svc.get("timeout_seconds", 30)
    system_prompt = svc.get("system_prompt", "")

    ollama_request_body = {
        "model": model or "<未配置模型，请在根目录 api.json 中填写>",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
        "stream": False,
        "format": "json",
        "options": {"temperature": temperature},
    }

    ai_meta = {
        "service_id": service_id,
        "service_name": svc.get("name", service_id),
        "purpose": svc.get("purpose", ""),
        "training_guide": svc.get("training_guide", {}),
        "configured": bool(endpoint and model),
        "ollama_endpoint": f"{endpoint.rstrip('/')}{api_path}" if endpoint else "",
        "ollama_model": model,
        "input_fields": list(user_payload),
    }

    local_ready = is_local_model_available(service_id)
    ai_meta["local_model_available"] = local_ready
    ai_meta["local_model_file"] = local_model_name(service_id) if local_ready else ""

    # 已授权的本地成品模型：未配置外部 Ollama 或离线时直接推理
    external = privacy_manager.external(service_id, endpoint, api_path, model)
    if (
        (privacy_manager.consent_signed or privacy_manager.device_only)
        and local_ready
        and not (external and endpoint and model)
    ):
        try:
            prediction = predict_local_model(service_id, user_payload)
            return {
                "ok": True,
                "mode": "local_model",
                "mode_notice": f"已通过本地成品模型 {local_model_name(service_id)} 推理",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "ai_meta": ai_meta,
                "data": prediction,
            }
        except Exception as exc:
            result = fallback_fn(user_payload)
            return {
                "ok": True,
                "mode": "offline_edge_engine" if privacy_manager.offline_mode else "simulation_fallback",
                "degraded": True,
                "mode_notice": f"本地模型推理失败（{type(exc).__name__}），已回退至本地内置规则",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "ai_meta": ai_meta,
                "data": result,
            }

    # 离线模式或未配置接口/模型 -> 本地回退
    if not external or not (endpoint and model):
        result = fallback_fn(user_payload)
        elapsed_ms = round((time.perf_counter() - t0) * 1000)
        mode_reason = (
            "离线模式，仅使用本地内置规则"
            if privacy_manager.offline_mode
            else "未授权或未配置模型，仅使用本地内置规则"
        )
        return {
            "ok": True,
            "mode": "offline_edge_engine" if privacy_manager.offline_mode else "simulation_fallback",
            "mode_notice": mode_reason,
            "latency_ms": elapsed_ms,
            "ai_meta": ai_meta,
            "data": result,
        }

    confirm = preview.get()
    if confirm is not None:
        from urllib.parse import urlsplit

        # Only the masked body shown by the desktop can leave the device, never the original.
        shown = json.dumps(masked_payload(user_payload), ensure_ascii=False, indent=2)
        target = urlsplit(endpoint).netloc.rsplit("@", 1)[-1]
        if not confirm(target, svc.get("name", service_id), shown):
            return dict(ok=True, mode="simulation_fallback", mode_notice="未发送本次内容，使用本地规则",
                        latency_ms=round((time.perf_counter()-t0)*1000), ai_meta=ai_meta,
                        data=fallback_fn(user_payload))
        ollama_request_body["messages"][1]["content"] = shown
        if not privacy_manager.external(service_id, endpoint, api_path, model):
            raise InterruptedError("授权已变更")
    # 真实 Ollama HTTP 调用
    url = f"{endpoint.rstrip('/')}{api_path}"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            if not privacy_manager.external(service_id, endpoint, api_path, model):
                raise PermissionError()
            resp = await client.post(url, json=ollama_request_body, headers=headers)
            resp.raise_for_status()
            raw_json = resp.json()

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        # 兼容 Ollama /api/chat 与 /api/generate 返回结构
        content = ""
        if isinstance(raw_json, dict):
            if "message" in raw_json and isinstance(raw_json["message"], dict):
                content = raw_json["message"].get("content", "")
            elif "response" in raw_json:
                content = raw_json.get("response", "")

        parsed = _extract_json_object(content)
        if not parsed:
            raise ValueError("模型未返回有效对象")

        return {
            "ok": True,
            "mode": "ollama_live",
            "mode_notice": f"已通过 Ollama 实时调用模型 {model}",
            "latency_ms": elapsed_ms,
            "ai_meta": ai_meta,
            "data": parsed,
        }
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        if local_ready and not isinstance(exc, PermissionError) and (
            privacy_manager.consent_signed or privacy_manager.device_only
        ):
            try:
                return {
                    "ok": True,
                    "mode": "local_model_fallback",
                    "mode_notice": (
                        f"Ollama 接口请求失败（{type(exc).__name__}），"
                        f"已切换本地成品模型 {local_model_name(service_id)}"
                    ),
                    "latency_ms": elapsed_ms,
                    "ai_meta": ai_meta,
                    "data": predict_local_model(service_id, user_payload),
                }
            except Exception:
                pass
        fallback_data = fallback_fn(user_payload)
        return {
            "ok": True,
            "mode": "ollama_error_fallback",
            "mode_notice": f"Ollama 接口请求失败（{type(exc).__name__}），已安全回退至本地引擎",
            "latency_ms": elapsed_ms,
            "ai_meta": ai_meta,
            "data": fallback_data,
        }


async def test_ollama_connection(service_id: str, draft=None) -> Dict[str, Any]:
    svc = draft or get_service_config(service_id)
    endpoint = svc.get("effective_endpoint", "")
    model = (svc.get("model") or "").strip()
    api_key = svc.get("effective_api_key", "")
    if privacy_manager.offline_mode:
        return {"ok": False, "status": "offline", "message": "离线模式下不发起连接测试"}
    if not endpoint and is_local_model_available(service_id):
        return {
            "ok": True,
            "status": "local_model",
            "local_model": local_model_name(service_id),
            "message": "检测到本地权重，尚未验证推理",
        }
    if not endpoint:
        return {
            "ok": False,
            "status": "unconfigured",
            "message": "当前接口地址为空，请在根目录 api.json 或下方表单填入 Ollama 地址（如 http://127.0.0.1:11434）与模型名。",
        }
    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    t0 = time.perf_counter()
    try:
        if (
            (draft and not (privacy_manager.valid() and privacy_manager.consent_signed))
            or not draft
            and not privacy_manager.external(service_id, endpoint, svc.get("api_path", "/api/chat"), model)
        ):
            return {"ok": False, "message": "请先核对接收方并授权"}
        async with httpx.AsyncClient(timeout=8) as client:
            # 调用 Ollama 标准 /api/tags 检查连通性与模型列表
            resp = await client.get(f"{endpoint.rstrip('/')}/api/tags", headers=headers)
            resp.raise_for_status()
            tags_data = resp.json()
            models = [m.get("name", "") for m in tags_data.get("models", [])]
            latency_ms = int((time.perf_counter() - t0) * 1000)
            model_found = model in models if model else False
            return {
                "ok": True,
                "status": "connected",
                "latency_ms": latency_ms,
                "available_models": models,
                "configured_model": model,
                "model_found": model_found,
                "message": (
                    f"Ollama 连通成功（{latency_ms} ms），已发现模型 {model}"
                    if model_found
                    else f"Ollama 服务连通成功（{latency_ms} ms），共发现 {len(models)} 个本地模型"
                ),
            }
    except Exception as exc:
        return {
            "ok": False,
            "status": "unreachable",
            "message": f"无法连接 Ollama 服务（{endpoint}）：{type(exc).__name__}",
        }
