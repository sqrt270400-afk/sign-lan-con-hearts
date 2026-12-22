"""Local, editable text and a single inline gesture player."""
import re

from app.contract import SAMPLES
from desktop_app import fastui as ctk, theme as T
from desktop_app.canvas_widgets import SignAvatarCanvas
from desktop_app.components import (
    BasePage, PageHeader, TechCard, caption, heading, keyable, large,
    make_primary_button, make_secondary_button, set_textbox_content, slot, text_area, watch,
)

# Keep phrases intact: do not sign the positive part of a negated instruction.
WORDS = re.compile("(" + "|".join(sorted(SAMPLES, key=len, reverse=True)) + ")")
CLAUSES = re.compile(r"[^，,。！？!?；;、\n]+")
NEGATIVE = re.compile("不|勿|未|没|别|无|免|拒|禁")
NUMBER = re.compile("[零一二三四五六七八九十百千万亿点0-9]")


def gestures(text):
    for match in CLAUSES.finditer(text):
        clause = match.group().strip()
        if not clause:
            continue
        negative = NEGATIVE.search(clause)
        parts = [clause] if negative else WORDS.split(clause)
        pos = 0
        for part in parts:
            before = clause[pos-1:pos] if pos else ""
            pos += len(part)
            word = part.strip()
            if not word:
                continue
            pose = SAMPLES.get(word)
            if negative:
                pose = SAMPLES["禁止"] if clause.startswith("禁止") else None
            if word == "二" and NUMBER.search(before + clause[pos:pos+1]):
                pose = None
            # Long passages stay legible, without discarding any characters.
            for start in range(0, len(word), 16):
                line = word[start:start+16]
                sign = ("禁止" if negative else word) if pose and not start else None
                yield dict(gloss=sign or line, subtitle=line,
                           action_id=f"pose.{pose}" if sign else "text",
                           duration_ms=max(1500 if sign else 1050, len(line)*245),
                           coarticulation_ms=0)


class DownlinkAsrPage(BasePage):
    page_id = "downlink-asr"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.last_scene = self.timer = None
        self.last_spoken = self.previous = ""
        self.last_tokens = []
        self.loop_replay = False
        self.grid_rowconfigure(1, weight=1)
        head = PageHeader(self, "文字转手语", "输入后自动播放，暂无动作的词显示字幕。")
        head.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        left, right = TechCard(self), TechCard(self)
        for i, card in enumerate((left, right)):
            self.grid_columnconfigure(i, weight=(4, 6)[i], uniform="player")
            card.grid(row=1, column=i, sticky="nsew", padx=(8, 0) if i else (0, 8))
            card.grid_columnconfigure(0, weight=1)

        row = heading(left, "想说的话")
        make_secondary_button(row, "清空", lambda: self.fill(""), width=66).pack(side="right")
        self.txt_spoken = text_area(left, 1, editable=True, height=118)
        watch(self.txt_spoken, self.changed)
        heading(left, "试一试", 2)
        row = slot(ctk.CTkFrame(left, fg_color="transparent"), 3)
        for text in ("你好", "请出示卡", "吃饭"):
            make_secondary_button(row, text, lambda t=text: self.fill(t), width=64).pack(
                side="left", expand=True, fill="x", padx=2)
        slot(make_primary_button(left, "立即播放", self.play, width=110), 4)
        slot(make_secondary_button(left, "大字显示", lambda: large(app, self.snapshot()[0])), 5)

        self.status = caption(heading(right, "动作示意"), "等待输入")
        self.status.pack(side="right")
        self.avatar_canvas = slot(SignAvatarCanvas(right, width=300, height=236), 1, expand=True)
        self.subtitle = slot(caption(right, " ", T.FONT_H2, anchor="center", wraplength=380), 2)
        row = slot(ctk.CTkFrame(right, fg_color="transparent"), 3)
        self.pause_btn = make_secondary_button(row, "暂停", self.pause, width=76)
        self.replay_btn = make_secondary_button(row, "重播", self.play, width=76)
        self.loop_btn = make_secondary_button(row, "循环：关", self.toggle_loop, width=100)
        for b in (self.pause_btn, self.replay_btn, self.loop_btn):
            b.pack(side="left", expand=True, fill="x", padx=3)
        speed = slot(ctk.CTkSegmentedButton(
            right, values=["0.25×", "0.5×", "0.75×", "1×"], height=40,
            command=lambda s: self.avatar_canvas.set_playback_speed(float(s[:-1])),
            selected_color=T.NAV_ACTIVE_HOVER, selected_hover_color=T.NAV_ACTIVE_HOVER,
            unselected_color=T.BG_INPUT, unselected_hover_color=T.BG_HOVER,
            text_color=T.TEXT_PRIMARY, font=T.FONT_SMALL_BOLD), 4)
        for b in speed._buttons_dict.values():
            keyable(b)
        speed.set("1×")
        self.speed = speed
        self.avatar_canvas.set_playback_speed(1)
        self.invalidate_view(None)

    def snapshot(self):
        return self.txt_spoken.get("1.0", "end-1c").strip(), self.app.current_scene, ""

    def fill(self, text):
        set_textbox_content(self.txt_spoken, text, True)
        self.play()
        self.txt_spoken.focus_set()

    def changed(self):
        text = self.snapshot()[0]
        if text == self.previous:
            return
        self.invalidate_view(None)
        self.previous = text
        if text and self.app.active_page_id == self.page_id:
            self.timer = self.after(450, self.play)

    def invalidate_view(self, _gate):
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None
        self.avatar_canvas.stop_to_idle()
        self.last_tokens = []
        self.last_spoken = ""
        self.status.configure(text="等待输入")
        self.subtitle.configure(text=" ")
        self.pause_btn.configure(text="暂停", state="disabled")
        self.replay_btn.configure(state="disabled")

    def on_enter(self, payload=None):
        if payload and payload.get("spoken_text"):
            self.fill(payload["spoken_text"])
        elif payload and payload.get("focus"):
            self.txt_spoken.focus_set()

    def on_leave(self):
        if self.timer is not None:
            self.invalidate_view(None)
        if self.avatar_canvas.current_idx >= 0 and not self.avatar_canvas.paused:
            self.pause()

    def play(self):
        self.invalidate_view(None)
        self.previous, self.last_scene, _ = self.snapshot()
        if not self.previous or self.app.active_page_id != self.page_id:
            return
        self.last_spoken = self.previous
        self.last_tokens = list(gestures(self.previous))
        if not self.last_tokens:
            self.status.configure(text="请输入文字")
            return
        self.pause_btn.configure(state="normal")
        self.replay_btn.configure(state="normal")
        self.avatar_canvas.play_sequence(self.last_tokens, self.show_word, self.finished)

    def show_word(self, index, token):
        self.subtitle.configure(text=token["subtitle"])
        mode = "字幕" if token["action_id"] == "text" else "播放中"
        self.status.configure(text=f"{mode}   {index + 1} / {len(self.last_tokens)}")

    def finished(self):
        if self.loop_replay and self.last_tokens:
            self.avatar_canvas.play_sequence(self.last_tokens)
        else:
            self.pause_btn.configure(state="disabled")
            self.status.configure(text="播放结束")

    def pause(self):
        c = self.avatar_canvas
        if c.current_idx < 0:
            return
        c.paused = not c.paused
        self.pause_btn.configure(text="继续" if c.paused else "暂停")
        if c.paused:
            self.status.configure(text="已暂停")
        else:
            self.show_word(c.current_idx, c.queue[c.current_idx])

    def toggle_loop(self):
        self.loop_replay = not self.loop_replay
        self.loop_btn.configure(text="循环：开" if self.loop_replay else "循环：关")

    def on_render_tick(self):
        self.avatar_canvas.render_frame()
