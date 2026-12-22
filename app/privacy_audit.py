import os
import re
from contextvars import ContextVar
from threading import RLock

ticket = ContextVar("worker_epoch", default=None)
preview = ContextVar("desktop_outbound_preview", default=None)

from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any, Dict, List

from app.config_manager import get_runtime_root


def redact(text: str) -> str:
    return re.sub(r"(?<!\d)(?:\d{17}[\dXx]|1[3-9]\d{9})(?!\d)", "[已隐藏]", text)


def masked_payload(value):
    """This is an aid, not a general anonymizer. Preserve numbers outside identifiable contexts."""
    if isinstance(value, dict):
        return {k: masked_payload(v) for k,v in value.items()}
    if isinstance(value, list):
        return [masked_payload(v) for v in value]
    if isinstance(value,str):
        clean = re.sub(r"[\w.+-]+@[\w.-]+\.\w+", "[已隐藏]", redact(value))
        return re.sub(r"(姓名|住址|家庭地址|联系人|联系电话|身份证号|证件号|电话)[：:\s]*[^，,。；;\n]+", r"\1：[已隐藏]",clean)
    return value


class PrivacyAuditManager:
    """Session summaries contain events, never utterances."""

    def __init__(self) -> None:
        self.lock = RLock()
        self.epoch = 0
        self.turn = 0
        self.choice = "未选择"
        self.human = False
        self.device_only = False
        self.destinations = set()
        self.scan = {
            "verified_at": "未扫描",
            "scanned_root": "未扫描",
            "scanned_files": 0,
            "raw_video_count": 0,
            "raw_face_image_count": 0,
            "raw_audio_count": 0,
            "media_files_found": [],
            "skipped": 0,
            "failed": 0,
            "zero_retention_verified": False,
        }
        self.consent_signed: bool = False
        self.consent_timestamp: str = ""
        self.offline_mode: bool = False
        self.ram_ephemeral_sessions: List[Dict[str, Any]] = []
        self.desensitized_pia_logs: List[Dict[str, Any]] = []
        self.consecutive_validation_failures: int = 0
        self.latency_samples: List[Dict[str, Any]] = []

    def valid(self):
        return ticket.get() in (None, self.epoch)

    def set_consent(self, signed, device_only=False):
        from app.config_manager import get_service_config, load_api_config

        with self.lock:
            self.epoch += 1
            self.choice = "已授权" if signed else ("已撤回" if self.consent_signed else "仅本地")
            self.consent_signed = signed
            self.device_only = device_only
            self.destinations = set()
            if signed:
                for sid in load_api_config().get("ai_services", {}):
                    cfg = get_service_config(sid)
                    self.destinations.add(
                        (sid, cfg["effective_endpoint"], cfg.get("api_path", "/api/chat"), cfg.get("model", ""))
                    )
            self.consent_timestamp = datetime.now().isoformat(timespec="seconds")
            self.add_pia_log("CONSENT_UPDATED", self.choice)
            return self.get_status()

    def set_offline_mode(self, offline):
        with self.lock:
            self.epoch += 1
            self.offline_mode = offline
            self.add_pia_log("OFFLINE_MODE_TOGGLE", "已关闭外发" if offline else "已退出离线，仍需授权")
            return self.get_status()

    def external(self, sid, url, path, model):
        return (
            self.valid()
            and self.consent_signed
            and not self.offline_mode
            and (sid, url, path, model) in self.destinations
        )

    def record_ephemeral_turn(self, direction: str, summary: str, latency_ms: int, ai_id: str) -> None:
        if not self.valid():
            return
        safe_summary = "表达整理" if direction == "uplink" else "内容核对"
        self.ram_ephemeral_sessions.append(
            {
                "ts": datetime.now().strftime("%H:%M:%S"),
                "direction": direction,
                "summary": safe_summary,
                "latency_ms": latency_ms,
                "ai_id": ai_id,
                "raw_media_retained": False,
            }
        )
        if len(self.ram_ephemeral_sessions) > 40:
            self.ram_ephemeral_sessions = self.ram_ephemeral_sessions[-40:]

        self.latency_samples.append(
            {"ts": datetime.now().strftime("%H:%M:%S"), "direction": direction, "latency_ms": latency_ms}
        )
        if len(self.latency_samples) > 30:
            self.latency_samples = self.latency_samples[-30:]

    def add_pia_log(self, event: str, detail: str, risk: str = "safe") -> None:
        if not self.valid():
            return
        self.desensitized_pia_logs.insert(
            0,
            {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "event": event,
                "detail": redact(detail),
                "risk": risk,
                "retention_policy": "本次运行内保留最近 80 条",
            },
        )
        if len(self.desensitized_pia_logs) > 80:
            self.desensitized_pia_logs = self.desensitized_pia_logs[:80]

    def burn_session(self) -> Dict[str, Any]:
        with self.lock:
            self.epoch += 1
            self.turn += 1
            self.human = False
            return self._clear()

    def _clear(self):
        cleared = len(self.ram_ephemeral_sessions)
        self.ram_ephemeral_sessions.clear()
        self.latency_samples.clear()
        self.consecutive_validation_failures = 0
        self.add_pia_log(event="SESSION_BURNED", detail=f"会话即焚完成：已清空 {cleared} 条临时摘要", risk="safe")
        return {"cleared_count": cleared, "status": self.get_status()}

    def scan_disk_zero_media(self) -> Dict[str, Any]:
        """
        扫描程序运行目录，验证磁盘零原始视频/人脸图像/音频文件落盘。
        """
        root: Path = get_runtime_root()
        types = {
            "video": {".mp4", ".avi", ".mov", ".mkv", ".webm"},
            "face_image": {".jpg", ".jpeg", ".png", ".bmp", ".webp"},
            "audio": {".wav", ".mp3", ".pcm", ".m4a", ".flac"},
        }
        counts = dict.fromkeys(types, 0)
        found_media = []
        scanned_files = 0
        errors = []
        skipped = 0
        builtin_media = {
            "web/hands.webm": "5b4dc78dce2fa3c84aed9a84a78cc8806493e83c944ab0197ae2170519780a9a",
            "web/hands.jpg": "0d515b8d34cd5d4e272cac4496eb66cd7aeeac21b2f5611c3555d096876a5be2",
            "web/hands.webp": "83e3d2271eaf64db01e175610e1e01e72f9992f2a19b3ca40c9d9a89bd9b72e3",
            "web/atlas.png": "5aeadca4fbe846d60007d22bda3c9c51405c1f6b39fea627c3ce5964bfb69762",
            "web/plate-0.jpg": "6b83c0a222fa5f224439ee999b9c5f0c1ad8d4c03d94cdff112a7e14c7a3479d",
            "web/plate-1.jpg": "6a6dcaea5c009baf9764491bf92d7075a1510b8e48d7ee87be8bdcadce3d0738",
            "web/plate-2.jpg": "7f225cea98075360a620f30af575f72a94a8d39bfc4b170a7cb719b94ee158b4",
            "test/doctor.mp4": "d6056c31c1acb1549b9654febf301c0a97d724dfa634bfe2531553573c886eb6",
            "test/help.mp4": "ced43a1191917ad7a654e89b43ba19db72f0bf07928231fd4ea705ab0b603c26",
        }
        for folder, dirs, files in os.walk(root, onerror=errors.append):
            keep = [
                d
                for d in dirs
                if d not in {"build", "dist", "__pycache__", ".git", ".review", "_internal"}
                and not (Path(folder) / d).is_symlink()
            ]
            skipped += len(dirs) - len(keep)
            dirs[:] = keep
            for name in files:
                p = Path(folder) / name
                rel = p.relative_to(root).as_posix()
                if rel in builtin_media:
                    try:
                        if sha256(p.read_bytes()).hexdigest() == builtin_media[rel]:
                            skipped += 1
                            continue
                    except OSError as e:
                        errors.append(e)
                scanned_files += 1
                for kind, extensions in types.items():
                    if p.suffix.lower() in extensions:
                        counts[kind] += 1
                        found_media.append(p.suffix.lower())
                        break
        return {
            "scanned_root": root.name,
            "skipped": skipped,
            "failed": len(errors),
            "scanned_files": scanned_files,
            "raw_video_count": counts["video"],
            "raw_face_image_count": counts["face_image"],
            "raw_audio_count": counts["audio"],
            "media_files_found": found_media,
            "zero_retention_verified": not found_media and not errors,
            "verified_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "legal_basis": "《个人信息保护法》第28条 & GB/T 40660-2021",
        }

    def get_status(self) -> Dict[str, Any]:
        uplink_lat = [s["latency_ms"] for s in self.latency_samples if s["direction"] == "uplink"]
        downlink_lat = [s["latency_ms"] for s in self.latency_samples if s["direction"] == "downlink"]
        return {
            "consent_signed": self.consent_signed,
            "consent_timestamp": self.consent_timestamp,
            "offline_mode": self.offline_mode,
            "ram_session_count": len(self.ram_ephemeral_sessions),
            "ram_sessions": self.ram_ephemeral_sessions[-10:],
            "consecutive_validation_failures": self.consecutive_validation_failures,
            "uplink_avg_ms": round(sum(uplink_lat) / len(uplink_lat)) if uplink_lat else 0,
            "downlink_avg_ms": round(sum(downlink_lat) / len(downlink_lat)) if downlink_lat else 0,
            "pia_logs": self.desensitized_pia_logs[:25],
            "disk_audit": self.scan.copy(),
            "choice": self.choice,
            "human": self.human,
        }


privacy_manager = PrivacyAuditManager()
