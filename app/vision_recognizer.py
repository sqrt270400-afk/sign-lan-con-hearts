"""Local MobileNetV3 hand-sign letter recognizer used by the web UI."""

from __future__ import annotations

import base64
import io
import threading
from typing import Any, Dict

from app.config_manager import get_bundle_root

_model = None
_lock = threading.Lock()


def model_path():
    return get_bundle_root() / "model" / "sign_language_mobilenet_v3_small.pt"


def _get_model():
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                import torch

                torch.set_num_threads(min(torch.get_num_threads(), 4))
                with open(model_path(), "rb") as f:
                    _model = torch.jit.load(io.BytesIO(f.read()), map_location="cpu").eval()
    return _model


def recognize_bytes(image_bytes: bytes) -> Dict[str, Any]:
    """128x128 RGB image bytes -> top-3 letters and confidence."""
    import numpy as np
    import torch
    from PIL import Image

    img = Image.open(io.BytesIO(image_bytes))
    if max(img.size) > 4096:
        raise ValueError("Image too large")
    img = img.convert("RGB").resize((128, 128), Image.Resampling.BILINEAR)
    arr = np.asarray(img, dtype=np.float32) / 255.0
    tensor = torch.from_numpy(arr).permute(2, 0, 1).contiguous().unsqueeze(0)
    model = _get_model()
    with torch.inference_mode():
        logits = model(tensor)[0]
        probs = torch.softmax(logits, dim=0)
        conf, idx = torch.topk(probs, k=3)
    labels = [str(v) for v in model.labels]
    top3 = [
        {"label": labels[int(i)], "confidence": round(float(c), 4)} for c, i in zip(conf.tolist(), idx.tolist())
    ]
    return {
        "label": top3[0]["label"],
        "confidence": top3[0]["confidence"],
        "top3": top3,
        "model": "sign_language_mobilenet_v3_small.pt",
        "input_size": 128,
    }


def recognize_base64(data: str) -> Dict[str, Any]:
    raw = data.split(",", 1)[1] if "," in data else data
    return recognize_bytes(base64.b64decode(raw, validate=True))
