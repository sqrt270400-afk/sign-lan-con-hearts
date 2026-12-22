"""Single-clock presentation. Demo pose tests cannot acquire a business revision."""

import time
import tkinter as tk

from desktop_app import fastui as ctk

from app.contract import action
from desktop_app import theme as T
from desktop_app.canvas_widgets import SignAvatarCanvas
from desktop_app.components import (
    BasePage,
    StatusPill,
    caption,
    dialog,
    large,
    make_primary_button,
    make_secondary_button,
    make_textbox,
    make_tone_button,
    set_textbox_content,
)


class AvatarStagePage(BasePage):
    page_id = "avatar-stage"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        bar = ctk.CTkFrame(self, fg_color="transparent", height=46)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.state = StatusPill(bar, "待机", "neutral")
        self.state.pack(side="left")
        self.mode = caption(bar, "请选择示例", T.FONT_BODY_BOLD)
        self.mode.pack(side="left", padx=12)
        for label, fn in [("姿态示例", self.demo), ("队列与详情", self.details), ("全屏", self.fullscreen)]:
            make_secondary_button(bar, label, fn, width=110).pack(side="right", padx=3)
        self.avatar_canvas = SignAvatarCanvas(self, width=1, height=1, bg="#112B30", highlightthickness=0)
        self.avatar_canvas.grid(row=1, column=0, sticky="nsew")
        self.avatar_canvas.on_token_change = self.token
        self.avatar_canvas.on_finish = self._on_play_finish
        self.subtitle = caption(
            self,
            "",
            font=(T.FONT_FAMILY_ZH, 24, "bold"),
            fg_color="#112B30",
            text_color="white",
            height=70,
            wraplength=760,
            justify="center",
        )
        self.subtitle.grid(row=2, column=0, sticky="ew")
        self.position = tk.DoubleVar(self)
        self.rail = tk.Scale(
            self,
            variable=self.position,
            from_=0,
            to=1000,
            orient="horizontal",
            showvalue=False,
            takefocus=True,
            bg=T.BG_BASE,
            troughcolor=T.BG_HOVER,
            bd=0,
            highlightcolor=T.ACCENT_PRIMARY,
            command=self.seek,
        )
        self.rail.grid(row=3, column=0, sticky="ew", pady=3)
        self.ctrl = ctk.CTkFrame(self, fg_color="transparent")
        self.ctrl.grid(row=4, column=0, sticky="ew")
        self.buttons = []
        for i, (label, fn) in enumerate(
            [
                ("播放", self.toggle),
                ("上一词", lambda: self.step(-1)),
                ("重播本词", lambda: self.step(0)),
                ("下一词", lambda: self.step(1)),
                ("重播", self._replay_current),
                ("停止", self._stop_stage),
                ("循环：关", self._toggle_loop),
                ("0.5×", self.speed),
                ("原文", self.original),
            ]
        ):
            self.ctrl.grid_columnconfigure(i, weight=1, uniform="p")
            b = (make_primary_button if not i else make_secondary_button)(self.ctrl, label, fn, width=76)
            b.grid(row=0, column=i, sticky="ew", padx=2)
            self.buttons.append(b)
        self.recovery = ctk.CTkFrame(self, fg_color=T.DANGER_BG)
        for name, fn in [
            ("返回差异处", self.back),
            ("重新核验", self.retry),
            ("请现场人员协助", app.open_interpreter_modal),
        ]:
            make_tone_button(self.recovery, name, fn, width=190).pack(side="left", padx=12, pady=6)
        self.avatar_speed = 0.5
        self.loop_replay = False
        self.timer = None
        self.revision = None
        self.demo_id = False
        self.current_tokens = []
        self.current_spoken = ""
        self.last_draw = 0
        self.caption_cost = 0
        self.is_full = False
        self.bind("<Escape>", lambda e: self.fullscreen() if self.is_full else None, add="+")
        self.bind("<Unmap>", lambda e: self.pause(), add="+")
        self.reset(app.gate)

    def fullscreen(self):
        self.is_full = not self.is_full
        self.app.attributes("-fullscreen", self.is_full)
        if self.is_full:
            self.grid_remove()
            self.place(in_=self.app, relwidth=1, relheight=1)
            self.lift()
        else:
            self.place_forget()
            self.grid(row=1, column=1, sticky="nsew", padx=14, pady=10)

    def back(self):
        self.app.select_view(
            "anti-hallucination" if getattr(self, "preview", False) else "downlink-asr", {"focus": True}
        )

    def retry(self):
        self.back()
        if getattr(self, "preview", False):
            self.app.pages["anti-hallucination"]._run_audit()
        else:
            self.app.pages["downlink-asr"].play()

    def original(self):
        if self.allowed():
            large(self.app, self.current_spoken)

    def details(self):
        win = dialog(self.app, "队列与技术详情", (700, 440))
        c = self.avatar_canvas
        v = make_textbox(win, height=320)
        v.pack(fill="both", expand=True, padx=16, pady=16)
        lines = [f"当前采样 {c.fps_value} FPS · 瞬时值" if self.allowed() else "没有活动队列"]
        if self.allowed():
            lines.extend(
                f"{i}. {t['gloss']}   {t['action_id']} · {t['duration_ms']} ms · {t['review']} · {t['source']} · {t['region']}"
                for i, t in enumerate(self.current_tokens, 1)
            )
        set_textbox_content(v, "\n".join(lines))
        make_secondary_button(win, "返回", win.destroy).pack(pady=12)

    def cancel(self):
        if self.timer is not None:
            self.after_cancel(self.timer)
        self.timer = None

    def reset(self, g):
        self.cancel()
        self.revision = None
        self.demo_id = False
        self.current_tokens = []
        self.current_spoken = ""
        self.loop_replay = False
        self.buttons[6].configure(text="循环：关")
        self.buttons[0].configure(text="播放", fg_color=T.BG_INPUT)
        self.rail.configure(state="normal")
        self.position.set(0)
        self.rail.configure(state="disabled")
        self.avatar_canvas.stop_to_idle()
        self.subtitle.configure(text="")
        self.last_draw = 0
        for b in self.buttons:
            b.configure(state="disabled")
        self.recovery.grid_remove()
        bad = g["decision"] in ("human", "blocked", "expired", "checking", "review")
        if bad:
            self.avatar_canvas.block_and_stop(g["reason"] or g["label"])
            self.recovery.grid(row=5, column=0, pady=(4, 0))
            self.ctrl.grid_remove()
            self.rail.grid_remove()
        else:
            self.ctrl.grid()
            self.rail.grid()
        self.state.set_status(g["label"] if bad else "待机", "warning" if bad else "neutral")
        self.mode.configure(text="请先回到原文核对" if bad else "请选择示例，或从文字转手语页发送")

    def allowed(self):
        if not self.current_tokens:
            return False
        if self.demo_id:
            return self.revision == self.app.gate["revision"]
        return self.app.authorized(self.revision) and self.current_tokens == self.app.gate["tokens"]

    def on_enter(self, payload=None):
        g = self.app.gate
        self.reset(g)
        if payload and payload.get("demo_lock"):
            from app.contract import decision

            self.reset(decision("blocked", "合成错误 · " + payload["demo_lock"]))
            self.mode.configure(text="演示工具 · 合成错误")
            self.preview = True
            return
        self.preview = False
        if self.app.authorized(g["revision"]):
            self.revision = g["revision"]
            self.current_tokens = [dict(t) for t in g["tokens"]]
            self.current_spoken = g["snapshot"][0]
            self.prepare()
            if payload and payload.get("revision") == self.revision:
                self._replay_current()
        elif self.app.eligible(g["revision"]):
            self.reset({**g, "decision": "review", "label": "待复核", "reason": "请返回原文，核对后再播放字幕"})
        elif g["decision"] == "ready":
            self.app.invalidate()

    def prepare(self):
        self.buttons[0].configure(fg_color=T.ACCENT_PRIMARY)
        self.mode.configure(
            text="仅姿态示意 · 不是已验证手语" if self.demo_id else "仅文字提示 · 全句暂无标定动作"
        )
        for b in self.buttons:
            b.configure(state="normal")
        self.rail.configure(state="normal")
        self.token(0, self.current_tokens[0])

    def demo(self):
        if self.app.gate["decision"] in ("human", "blocked", "checking"):
            self.mode.configure(text="请先处理当前拦截，或清空本次对话")
            return
        self.app.invalidate("draft", "已切换到独立示例")
        self.revision = self.app.gate["revision"]
        self.preview = False
        self.demo_id = True
        words = ["你好", "请", "卡", "禁止", "二", "吃饭", "拼"]
        self.current_spoken = " · ".join(words)
        self.current_tokens = [
            dict(
                gloss=w,
                duration_ms=1050,
                coarticulation_ms=140,
                finger_spell=False,
                nmf_expression=m,
                **action(w, m, True),
            )
            for w, m in zip(words, ["平稳", "疑问", "指向", "摇头否定", "强调", "口型", "手指活动测试"])
        ]
        self.prepare()
        self._replay_current()

    def on_leave(self):
        if self.is_full:
            self.fullscreen()
        self.reset(self.app.gate)

    def _replay_current(self):
        self.cancel()
        if not self.allowed():
            return
        self.avatar_canvas.play_sequence(self.current_tokens)
        self.state.set_status("播放中")
        self.buttons[0].configure(text="暂停")

    def _toggle_loop(self):
        self.cancel()
        if not self.allowed():
            return
        self.loop_replay = not self.loop_replay
        self.buttons[6].configure(text="循环：开" if self.loop_replay else "循环：关")

    def _on_play_finish(self):
        if not self.allowed():
            return
        self.state.set_status("已结束", "neutral")
        self.buttons[0].configure(text="播放")
        self.position.set(1000)
        rev = self.revision

        def again():
            self.timer = None
            if self.revision == rev and self.loop_replay and self.app.active_page_id == self.page_id:
                self._replay_current()

        if self.loop_replay and self.allowed():
            self.timer = self.after(650, again)

    def _stop_stage(self):
        self.cancel()
        if self.loop_replay:
            self._toggle_loop()
        if not self.allowed():
            return
        self.avatar_canvas.stop_to_idle()
        self.subtitle.configure(text="")
        self.position.set(0)
        self.last_draw = 0
        self.buttons[0].configure(text="播放")
        self.state.set_status("已停止", "neutral")

    def pause(self):
        self.cancel()
        if self.avatar_canvas.current_idx >= 0:
            self.avatar_canvas.paused = True
            self.buttons[0].configure(text="继续")
            self.state.set_status("已暂停", "neutral")

    def toggle(self):
        if not self.allowed():
            return
        c = self.avatar_canvas
        if c.current_idx < 0:
            self._replay_current()
        elif c.paused:
            c.last_ts = time.perf_counter()
            c.paused = False
            self.buttons[0].configure(text="暂停")
            self.state.set_status("播放中")
        else:
            self.pause()

    def speed(self):
        self._on_speed_change({0.25: "0.5", 0.5: "1", 1.0: "0.25"}.get(self.avatar_speed, "0.5"))

    def _on_speed_change(self, value):
        self.avatar_speed = float(value.split("×")[0])
        self.avatar_canvas.set_playback_speed(self.avatar_speed)
        self.buttons[7].configure(text=f"{self.avatar_speed:g}×")

    def token(self, i, t):
        start = time.perf_counter()
        self.subtitle.configure(text=f"{i + 1} / {len(self.current_tokens)}     " + t["gloss"])
        self.caption_cost = 1000 * (time.perf_counter() - start)

    def seek(self, value):
        if not self.allowed():
            return
        at = float(value) * len(self.current_tokens) / 1000
        self.jump(len(self.current_tokens)-1, 0.999) if at >= len(self.current_tokens) else self.jump(int(at), at % 1)

    def step(self, delta):
        self.jump(max(0, self.avatar_canvas.current_idx) + delta, 0)

    def jump(self, i, fraction):
        if not self.allowed():
            return
        self.cancel()
        c = self.avatar_canvas
        if not c.queue:
            self._replay_current()
        c.current_idx = max(0, min(i, len(c.queue) - 1))
        t = c.queue[c.current_idx]
        c.token_elapsed_ms = fraction * (t["duration_ms"] + t["coarticulation_ms"])
        c.last_ts = time.perf_counter()
        self.token(c.current_idx, t)
        self.last_draw = 0
        if c.paused:
            c.render_frame()

    def on_render_tick(self):
        c = self.avatar_canvas
        if self.current_tokens and (not self.allowed() or (c.queue and c.queue != self.current_tokens)):
            self.app.invalidate()
            return
        now = time.perf_counter()
        active = c.current_idx >= 0 and not c.paused
        if not active and now - self.last_draw < (0.8 if self.app.reduce_motion else 0.18):
            return
        self.last_draw = now
        c.render_frame()
        if active and c.current_idx >= 0:
            self.position.set(round(1000 * (c.current_idx + c._progress) / len(c.queue)))
