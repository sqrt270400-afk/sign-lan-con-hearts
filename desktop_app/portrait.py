"""Native bridge to the same MPFB renderer used in the browser. Tk thread only."""

import ctypes as ct
import gzip
import math
import re
import time
from functools import lru_cache

from app.contract import SAMPLES

LOAD_MS = 0

from PIL import Image, ImageTk

from app.config_manager import get_bundle_root


@lru_cache(maxsize=1)
def read_model():
    root = get_bundle_root()
    raw = root / "web/avatar/female.bin"
    opener = raw.open("rb") if raw.is_file() else gzip.open(root / "web/avatar/female.bin.gz")
    with opener as f:
        model = f.read(36 * 1024**2 + 1)
    if len(model) > 36 * 1024**2:
        raise ValueError("角色文件过大")
    return model


@lru_cache(maxsize=1)
def engine():
    global LOAD_MS
    start = time.perf_counter()
    root = get_bundle_root()
    dll = ct.CDLL(str(root / "desktop_app/portrait.dll"))
    dll.buffer.restype = ct.c_void_p
    dll.load.argtypes = [ct.c_uint]
    dll.render.restype = ct.c_void_p
    dll.render.argtypes = [ct.c_int, ct.c_int, ct.c_float, ct.c_int] + [ct.c_float] * 6
    model = read_model()
    read_model.cache_clear()
    ct.memmove(dll.buffer(), model, len(model))
    if not dll.load(len(model)):
        raise ValueError("角色文件损坏")
    LOAD_MS = (time.perf_counter() - start) * 1000
    return dll


def expression(token, progress):
    if not token or token.get("action_id") == "text":
        return 0, 0, 0.04, 0, 0, 0.01, 0.04
    text = str(token.get("nmf_expression", ""))
    gloss = str(token.get("gloss", ""))
    negative = bool(re.search("摇头|否定|禁止", text + gloss))
    ask = bool(re.search("扬眉|疑问|提问", text))
    warn = bool(re.search("皱眉|警示|强调", text))
    pose = SAMPLES.get(gloss, 0)
    ramp = min(1, max(0, math.sin(progress * math.pi) * 2))
    return (
        pose,
        progress,
        0.08 + 0.85 * ask * ramp,
        (0.87 if warn else 0.55 if negative else 0) * ramp,
        0.95 * negative * ramp,
        (0.8 if "口型" in text else 0.42) * ramp,
        0.04 * (1 - ramp),
    )


def portrait(canvas, width, height, controls):
    if width < 2 or height < 2:
        return
    try:
        # Limit supersampling on large monitors. The renderer owns the RGBA buffer.
        # Tall panels crop the sides, never expose the waist cut of the mesh.
        left = 0
        if hasattr(canvas, "clock"):
            frame_width = min(width, int(height * 1.8))
            left = (width - frame_width) // 2
            width = frame_width
        scale = min(1 if height >= 420 else 1.4, 1000 / width, 650 / height, 530 / min(width, height))
        w, h = max(2, round(width * scale)), max(2, round(height * scale))
        lib = engine()
        start = time.perf_counter()
        ptr = lib.render(w, h, getattr(canvas, "clock", time.monotonic() % 3600), *controls)
        rendered = time.perf_counter()
        if not ptr:
            raise ValueError("画面尺寸无效")
        frame = Image.frombytes("RGBA", (w, h), ct.string_at(ptr, 4 * w * h))
        copied = time.perf_counter()
        if frame.size != (width, height):
            frame = frame.resize((width, height), Image.Resampling.BILINEAR)
        scaled = time.perf_counter()
        if getattr(canvas, "_photo_size", None) != frame.size:
            canvas._portrait = ImageTk.PhotoImage(frame, master=canvas)
            canvas._photo_size = frame.size
        else:
            canvas._portrait.paste(frame)
        if canvas.type(getattr(canvas, "_pic", 0)):
            canvas.coords(canvas._pic, left, 0)
            canvas.itemconfigure(canvas._pic, image=canvas._portrait)
        else:
            canvas._pic = canvas.create_image(left, 0, anchor="nw", image=canvas._portrait)
        canvas.cost = [
            1000 * (b - a)
            for a, b in zip(
                (start, rendered, copied, scaled), (rendered, copied, scaled, time.perf_counter())
            )
        ]
    except (OSError, ValueError, AttributeError, EOFError):
        canvas.delete("all")
        canvas.create_text(
            width / 2,
            height / 2,
            fill="white",
            width=width - 10,
            text="角色资源不可用 · 请使用文字或请求现场协助",
        )
