"""手语动作演示与表情波形，共享离线女性角色。"""

import time
import tkinter as tk
from typing import Any, Callable, Dict, List, Optional

from desktop_app import theme as T
from desktop_app.portrait import expression, portrait


class SkeletonNmfCanvas(tk.Canvas):
    def __init__(self, master, **kwargs) -> None:
        kwargs.setdefault("bg", T.CANVAS_BG)
        kwargs.setdefault("highlightthickness", 1)
        kwargs.setdefault("highlightbackground", T.CANVAS_BORDER)
        super().__init__(master, **kwargs)
        self.nmf: Dict[str, float] = {
            "brow_raise": 0.12,
            "brow_furrow": 0.08,
            "head_shake": 0.05,
            "lip_tension": 0.22,
        }
        self.history: Dict[str, List[float]] = {k: [v] * 90 for k, v in self.nmf.items()}
        self.t: float = 0.0

    def set_nmf(self, values: Dict[str, float]) -> None:
        self.nmf.update(values)

    def render_frame(self) -> None:
        w, h = self.winfo_width(), self.winfo_height()
        if min(w, h) < 80:
            return
        if getattr(self, "paused", False):
            return
        self.t += 0.065
        self.delete("all")
        sk_w = int(w * 0.47)
        n = self.nmf
        portrait(
            self,
            sk_w,
            h,
            (
                -1,
                0,
                n["brow_raise"],
                n["brow_furrow"],
                n["head_shake"],
                n["lip_tension"],
                0.42 * (1 - max(n["brow_furrow"], n["head_shake"])),
            ),
        )
        self.create_line(sk_w, 0, sk_w, h, fill=T.CANVAS_BORDER)
        gx = sk_w + 18
        gw = max(80, w - gx - 18)
        top_y = 38
        gh = max(15, h - top_y - 54)

        self.create_text(
            gx, 15, anchor="w", text="滑块输入 · 最近 90 次 →", fill=T.CANVAS_SECONDARY, font=T.FONT_MONO_XS_BOLD
        )

        # 波形网格与刻度标注
        for frac, lbl in ((0.0, "1.0"), (0.25, "0.75"), (0.5, "0.50"), (0.75, "0.25"), (1.0, "0.0")):
            yy = top_y + gh * frac
            self.create_line(
                gx,
                yy,
                gx + gw - 30,
                yy,
                fill=T.CANVAS_GRID_MAJOR if frac in (0.0, 0.5, 1.0) else T.CANVAS_GRID,
                width=1,
            )
            self.create_text(
                gx + gw,
                yy - 6 if frac == 1.0 else yy + 5,
                anchor="e",
                text=lbl,
                fill=T.CANVAS_MUTED,
                font=T.FONT_MONO_XS,
            )

        channels = [
            ("brow_raise", "扬眉", T.CANVAS_CYAN),
            ("brow_furrow", "皱眉", T.CANVAS_AMBER),
            ("head_shake", "摇头", T.CANVAS_ROSE),
            ("lip_tension", "唇动", T.CANVAS_EMERALD),
        ]
        for idx, (key, label, color) in enumerate(channels):
            val = max(0.0, min(1.0, self.nmf[key]))
            arr = self.history[key]
            arr.append(val)
            if len(arr) > 90:
                arr.pop(0)
            pts: List[float] = []
            for i, v in enumerate(arr):
                px = gx + (i / (len(arr) - 1)) * (gw - 34)
                py = top_y + gh - v * (gh - 8) - 4
                pts.extend([px, py])
            self.create_line(*pts, fill=color, width=2.2, dash=((), (5, 3), (2, 3), (7, 2, 2, 2))[idx])
            # 末端实时发光追踪点
            ex, ey = pts[-2], pts[-1]
            self.create_oval(ex - 3.2, ey - 3.2, ex + 3.2, ey + 3.2, fill=color, outline="")

            # 底部 2x2 实时读数图例（紧凑不拥挤）
            lx = gx + (idx % 2) * (gw * 0.52)
            ly = h - 32 + (idx // 2) * 17
            self.create_text(
                lx, ly, anchor="w", text=f"● {label} {val:.2f}", fill=color, font=T.FONT_MONO_XS_BOLD
            )


class SignAvatarCanvas(tk.Canvas):
    def __init__(self, master, **kwargs) -> None:
        kwargs.setdefault("bg", T.CANVAS_BG)
        kwargs.setdefault("highlightthickness", 1)
        kwargs.setdefault("highlightbackground", T.CANVAS_BORDER)
        super().__init__(master, **kwargs)
        self.clock = 0
        self.paused = False
        self.action_frames = 0
        self.queue: List[Dict[str, Any]] = []
        self.current_idx: int = -1
        self.token_elapsed_ms: float = 0.0
        self.last_ts: float = time.perf_counter()
        self.blocked_mode: bool = False
        self.block_reason: str = ""
        self.on_token_change: Optional[Callable[[int, Dict[str, Any]], None]] = None
        self.on_finish: Optional[Callable[[], None]] = None
        self.on_tick_state: Optional[Callable[[Dict[str, Any]], None]] = None
        self.fps_value: int = 0
        self._frames: int = 0
        self._fps_t0: float = time.perf_counter()
        self._is_coart: bool = False
        self._progress: float = 0.0
        self.playback_speed: float = 0.5

    def set_playback_speed(self, factor: float) -> None:
        """演示慢放系数：0.25 = 四分之一速，0.5 = 半速，1 = 标准。"""
        self.playback_speed = max(0.1, min(2.0, float(factor)))

    def play_sequence(
        self,
        tokens: List[Dict[str, Any]],
        on_token_change: Optional[Callable[[int, Dict[str, Any]], None]] = None,
        on_finish: Optional[Callable[[], None]] = None,
    ) -> None:
        self.blocked_mode = False
        self.block_reason = ""
        self.paused = False
        self.clock = 0
        self.queue = [dict(t) for t in (tokens or [])]
        self.current_idx = 0 if self.queue else -1
        self.token_elapsed_ms = 0.0
        self.last_ts = time.perf_counter()
        if on_token_change is not None:
            self.on_token_change = on_token_change
        if on_finish is not None:
            self.on_finish = on_finish
        if self.current_idx == 0 and self.on_token_change:
            self.on_token_change(0, self.queue[0])

    def stop_to_idle(self) -> None:
        self.queue = []
        self.delete("all")
        self.paused = False
        self.blocked_mode = False
        self.block_reason = ""
        self.current_idx = -1
        self.token_elapsed_ms = 0.0
        self._is_coart = False
        self._progress = 0.0

    def block_and_stop(self, reason: str = "") -> None:
        self.stop_to_idle()
        self.blocked_mode = True
        self.block_reason = reason
        self.queue = []
        self.current_idx = -1
        self._is_coart = False
        self._progress = 0.0

    def get_playback_state(self) -> Dict[str, Any]:
        active = self.queue[self.current_idx] if 0 <= self.current_idx < len(self.queue) else None
        return {
            "active_token": active,
            "current_idx": self.current_idx,
            "total": len(self.queue),
            "is_coart": self._is_coart,
            "progress": self._progress,
            "blocked": self.blocked_mode,
            "block_reason": self.block_reason,
            "fps": self.fps_value,
            "playback_speed": self.playback_speed,
        }

    def render_frame(self) -> None:
        now = time.perf_counter()
        dt_ms = min(125.0, max(0.0, (now - self.last_ts) * 1000.0))
        self.last_ts = now

        if self.paused:
            dt_ms = 0
        self.clock += dt_ms * self.playback_speed / 1000
        self._frames += 1
        if now - self._fps_t0 >= 0.55:
            self.fps_value = int(round(self._frames / (now - self._fps_t0)))
            self._frames = 0
            self._fps_t0 = now

        active_token: Optional[Dict[str, Any]] = None
        progress = 0.0
        is_coart = False

        if 0 <= self.current_idx < len(self.queue):
            active_token = self.queue[self.current_idx]
            dur_main = float(active_token.get("duration_ms", 360))
            dur_co = float(active_token.get("coarticulation_ms", 180))
            dur = dur_main + dur_co
            self.token_elapsed_ms += dt_ms * self.playback_speed
            progress = min(1.0, self.token_elapsed_ms / max(dur, 1.0))
            is_coart = self.token_elapsed_ms > dur_main
            if self.token_elapsed_ms >= dur:
                self.current_idx += 1
                self.token_elapsed_ms = 0.0
                if self.current_idx < len(self.queue):
                    active_token = self.queue[self.current_idx]
                    progress = 0.0
                    is_coart = False
                    if self.on_token_change:
                        self.on_token_change(self.current_idx, active_token)
                else:
                    self.current_idx = -1
                    active_token = None
                    progress = 0.0
                    is_coart = False
                    if self.on_finish:
                        self.on_finish()

        self._is_coart = is_coart
        self._progress = progress
        if self.on_tick_state:
            self.on_tick_state(self.get_playback_state())

        w, h = self.winfo_width(), self.winfo_height()
        if min(w, h) < 80:
            return
        if self.blocked_mode:
            self.delete("all")
            self.create_text(
                w / 2,
                h / 2,
                text="未播放：" + self.block_reason,
                fill="#FFE4DC",
                font=(T.FONT_FAMILY_ZH, 20, "bold"),
                width=w - 48,
                justify="center",
            )
            return
        if active_token and active_token.get("action_id") != "text":
            self.action_frames += 1
        portrait(self, w, h, expression(active_token, progress))
