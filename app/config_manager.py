import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Dict


def get_runtime_root() -> Path:
    """
    获取运行时根目录：
    - 当通过 PyInstaller 打包为 .exe 运行时，返回 .exe 所在目录（确保外部读写根目录 api.json）。
    - 当以 Python 源码运行时，返回项目根目录。
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bundle_root() -> Path:
    """
    获取静态资源（web/）所在目录：
    - 打包态位于 sys._MEIPASS 临时解压目录；
    - 源码态位于项目根目录。
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def get_api_config_path() -> Path:
    return get_runtime_root() / "api.json"


DEFAULT_CONFIG: Dict[str, Any] = {
    "_comment": "《指语连心》模型服务配置文件（Ollama REST API 标准格式，默认接口与模型为空）",
    "protocol": "ollama",
    "default_ollama_endpoint": "",
    "default_api_key": "",
    "ai_services": {},
}


def load_api_config() -> Dict[str, Any]:
    path = get_api_config_path()
    if not path.exists():
        # 如果打包运行且外部暂无 api.json，尝试从打包内置模板释放一份到 exe 同级根目录
        bundled = get_bundle_root() / "api.json"
        if bundled.exists():
            data = json.loads(bundled.read_text(encoding="utf-8"))
            try:
                save_api_config(data)
            except OSError:
                pass
            return data
        save_api_config(DEFAULT_CONFIG)
        return json.loads(json.dumps(DEFAULT_CONFIG))
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_api_config(config: Dict[str, Any]) -> Dict[str, Any]:
    path = get_api_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Serialize completely before replacing the last valid configuration.
    raw = json.dumps(config, ensure_ascii=False, indent=2, allow_nan=False)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        stage = Path(tmp.name)
    try:
        stage.write_text(raw, encoding="utf-8")
        stage.replace(path)
    finally:
        stage.unlink(missing_ok=True)
    return config


def get_service_config(service_id: str) -> Dict[str, Any]:
    cfg = load_api_config()
    services = cfg.get("ai_services", {})
    svc = services.get(service_id, {})
    effective_endpoint = (svc.get("endpoint") or "").strip() or (cfg.get("default_ollama_endpoint") or "").strip()
    effective_api_key = (svc.get("api_key") or "").strip() or (cfg.get("default_api_key") or "").strip()
    return {
        **svc,
        "id": service_id,
        "effective_endpoint": effective_endpoint,
        "effective_api_key": user_protect(effective_api_key, True),
        "configured": bool(effective_endpoint and (svc.get("model") or "").strip()),
    }


# Windows user-bound protection. Legacy plain strings are accepted until the next desktop save.
def user_protect(value, restore=False):
    import base64
    import ctypes as c

    if not value:
        return ""
    tag = "dpapi-v1:"
    if value.startswith(tag) != restore:
        return value

    class Blob(c.Structure):
        _fields_ = [("size", c.c_uint32), ("buffer", c.c_void_p)]

    payload = base64.b64decode(value[len(tag) :], validate=True) if restore else value.encode("utf8")
    buf = c.create_string_buffer(payload)
    incoming = Blob(len(payload), c.addressof(buf))
    result = Blob()
    fn = c.windll.crypt32.CryptUnprotectData if restore else c.windll.crypt32.CryptProtectData
    if not fn(c.byref(incoming), None, None, None, None, 1, c.byref(result)):
        raise OSError("无法使用 Windows 当前用户保护此设置")
    try:
        out = c.string_at(result.buffer, result.size)
        return out.decode("utf8") if restore else tag + base64.b64encode(out).decode("ascii")
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(result.buffer))


def save_desktop(cfg):
    from copy import deepcopy

    safe = deepcopy(cfg)
    safe["default_api_key"] = user_protect(safe.get("default_api_key", ""))
    for svc in safe["ai_services"].values():
        svc["api_key"] = user_protect(svc.get("api_key", ""))
    save_api_config(safe)
