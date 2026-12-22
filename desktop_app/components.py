"""Shared native UI controls and dialogs."""

import ctypes
import tkinter as tk
from typing import Any, Callable, Dict, Optional

from desktop_app import fastui as ctk

from app.config_manager import load_api_config
from app.privacy_audit import privacy_manager
from desktop_app import theme as T


def apply_windows_titlebar(win: tk.Misc) -> None:
    """在 Windows 10/11 上为窗体与弹窗启用深色标题栏。"""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        val = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def set_textbox_content(tb: ctk.CTkTextbox, text: str, editable: bool = False) -> None:
    """安全更新 CTkTextbox 文本内容。"""
    tb.configure(state="normal")
    tb.delete("1.0", "end")
    tb.insert("1.0", text)
    tb._textbox.edit_reset()
    if not editable:
        tb.configure(state="disabled")


def bind_responsive_wrap(container: tk.Misc, label: ctk.CTkLabel, pad: int = 28, min_w: int = 160) -> None:
    """根据父容器实时宽度自动调整 Label 换行宽度，杜绝 1280x720 下的文字截断。"""

    def _on_cfg(event) -> None:
        w = max(min_w, int(event.width / label._get_widget_scaling()) - pad)
        try:
            if abs(int(label.cget("wraplength") or 0) - w) > 4:
                label.configure(wraplength=w)
        except Exception:
            pass

    container.bind("<Configure>", _on_cfg, add="+")


def scene_switch(master, command):
    switch = ctk.CTkSegmentedButton(
        master,
        values=["医院就医窗口", "政务办事大厅"],
        font=T.FONT_SMALL_BOLD,
        height=36,
        corner_radius=T.RADIUS_SM,
        fg_color=T.BG_INPUT,
        selected_color=T.NAV_ACTIVE_HOVER,
        selected_hover_color=T.NAV_ACTIVE_BG,
        unselected_color=T.BG_INPUT,
        unselected_hover_color=T.BG_HOVER,
        text_color=T.TEXT_PRIMARY,
        command=command,
    )
    for b in switch._buttons_dict.values():
        keyable(b)
    switch.set("医院就医窗口")
    switch.pack(side="right")
    return switch


def caption(master, text, font=T.FONT_SMALL, text_color=T.TEXT_PRIMARY, **kwargs):
    return ctk.CTkLabel(master, text=text, font=font, text_color=text_color, **kwargs)


class BasePage(ctk.CTkFrame):
    """所有独立功能页面的基类，统一跨页联动与生命周期接口。"""

    page_id: str = ""
    page_title: str = ""
    page_group: str = ""

    def __init__(self, master, app: Any) -> None:
        super().__init__(master, fg_color="transparent", corner_radius=0)
        self.app = app

    def workspace(self, title, subtitle, engine, service, brief, split=(1, 1)):
        """Common heading and engine bar above a pair of independently sized panels."""
        self.grid_rowconfigure(2, weight=1)
        head = PageHeader(self, title, subtitle)
        head.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        self.ai_bar = AiEngineBar(self, engine, service, brief, self.app.open_ai_inspect_modal)
        self.ai_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        panels = []
        for col, weight in enumerate(split):
            self.grid_columnconfigure(col, weight=weight, uniform="panel")
            card = TechCard(self)
            card.grid(row=2, column=col, sticky="nsew", padx=(8, 0) if col else (0, 8))
            card.grid_columnconfigure(0, weight=1)
            panels.append(card)
        return head.actions, *panels

    def run_service(self, button, request, show):
        """Ignore late replies from earlier presets and restore controls on failure."""
        if button.cget("state") == "disabled":
            return
        self._revision = getattr(self, "_revision", 0) + 1
        rev = self._revision
        self.pending_button = button
        button.configure(state="disabled")
        self.ai_bar.status_pill.set_status("处理中…")

        def done(res, error):
            if rev != self._revision:
                return
            button.configure(state="normal")
            if error or not res:
                self.ai_bar.status_pill.set_status("请求失败，请重试", "danger")
                return
            self.app.record_ai_response(self.ai_bar.service_id, res)
            show(res)
            self.app.refresh_privacy_all()

        self.app.run_bg(request, done)

    def on_enter(self, payload: Optional[Dict[str, Any]] = None) -> None:
        """页面激活时触发，可选接收来自其他页面的联动数据。"""

    def on_leave(self) -> None:
        """离开页面时触发。"""

    def on_privacy_updated(self, status: Dict[str, Any]) -> None:
        """全局隐私/离线/延迟/会话状态变更时回调。"""

    def on_ai_status_updated(self, configured_map: Dict[str, bool], live_modes: Dict[str, str]) -> None:
        if hasattr(self, "ai_bar"):
            self.ai_bar.update_mode(live_modes.get(self.ai_bar.service_id, "idle"))

    def on_render_tick(self) -> None:
        """仅当页面处于激活态时由主循环调度渲染帧。"""


class TechCard(ctk.CTkFrame):
    """L2 悬浮深空卡片容器，内置 1px 科技细边框。"""

    def __init__(self, master, **kwargs) -> None:
        kwargs.setdefault("fg_color", T.BG_CARD)
        kwargs.setdefault("corner_radius", T.RADIUS_LG)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", T.BORDER_DEFAULT)
        super().__init__(master, **kwargs)


class TechInset(ctk.CTkFrame):
    """L3 次级凹槽容器，用于表单分组、滑块区与嵌套高亮块。"""

    def __init__(self, master, **kwargs) -> None:
        kwargs.setdefault("fg_color", T.BG_INPUT)
        kwargs.setdefault("corner_radius", T.RADIUS_MD)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", T.BORDER_SUBTLE)
        super().__init__(master, **kwargs)


class TechScrollableFrame(ctk.CTkScrollableFrame):
    """统一深色滚动条的平滑滚动容器。"""

    def __init__(self, master, **kwargs) -> None:
        kwargs.setdefault("fg_color", "transparent")
        kwargs.setdefault("scrollbar_fg_color", T.SCROLL_TRACK)
        kwargs.setdefault("scrollbar_button_color", T.SCROLL_THUMB)
        kwargs.setdefault("scrollbar_button_hover_color", T.SCROLL_THUMB_HOVER)
        super().__init__(master, **kwargs)


class StatusPill(ctk.CTkLabel):
    def __init__(self, master, text, tone="info", mono=False, **kwargs):
        super().__init__(
            master, corner_radius=T.RADIUS_PILL, height=26, padx=10, font=T.FONT_CAPTION_BOLD, **kwargs
        )
        self.set_status(text, tone)

    def set_status(self, text, tone="info"):
        if getattr(self, "_status", None) != (text, tone):
            self._status = (text, tone)
            ink, bg, _ = T.STATUS_TONES.get(tone, T.STATUS_TONES["info"])
            self.configure(text=text, text_color=ink, fg_color=bg)


def make_primary_button(
    master, text: str, command: Callable[[], None], height: int = 38, **kwargs
) -> ctk.CTkButton:
    kwargs.setdefault("corner_radius", T.RADIUS_SM)
    kwargs.setdefault("fg_color", T.ACCENT_PRIMARY)
    kwargs.setdefault("hover_color", T.ACCENT_PRIMARY_HOVER)
    kwargs.setdefault("text_color", T.ACCENT_PRIMARY_TEXT)
    kwargs.setdefault("font", T.FONT_BODY_BOLD)
    return keyable(ctk.CTkButton(master, text=text, height=max(44, height), command=command, **kwargs))


def make_secondary_button(
    master, text: str, command: Callable[[], None], height: int = 34, **kwargs
) -> ctk.CTkButton:
    kwargs.setdefault("corner_radius", T.RADIUS_SM)
    kwargs.setdefault("fg_color", T.BG_INPUT)
    kwargs.setdefault("hover_color", T.BG_HOVER)
    kwargs.setdefault("border_width", 1)
    kwargs.setdefault("border_color", T.BORDER_SECONDARY)
    kwargs.setdefault("text_color", T.TEXT_PRIMARY)
    kwargs.setdefault("font", T.FONT_SMALL)
    return keyable(ctk.CTkButton(master, text=text, height=max(44, height), command=command, **kwargs))


def make_tone_button(
    master, text: str, command: Callable[[], None], tone: str = "danger", height: int = 34, **kwargs
) -> ctk.CTkButton:
    fg_txt, bg_col, bd_col = T.STATUS_TONES.get(tone, T.STATUS_TONES["info"])
    hover_map = {
        "success": T.SUCCESS_HOVER,
        "warning": T.WARNING_HOVER,
        "danger": T.DANGER_HOVER,
        "info": T.INFO_HOVER,
        "neutral": T.BG_HOVER,
    }
    kwargs.setdefault("corner_radius", T.RADIUS_SM)
    kwargs.setdefault("fg_color", bg_col)
    kwargs.setdefault("hover_color", hover_map.get(tone, T.BG_HOVER))
    kwargs.setdefault("border_width", 1)
    kwargs.setdefault("border_color", bd_col)
    kwargs.setdefault("text_color", fg_txt)
    kwargs.setdefault("font", T.FONT_SMALL_BOLD)
    return keyable(ctk.CTkButton(master, text=text, height=max(44, height), command=command, **kwargs))


def make_textbox(master, height: int = 100, mono: bool = False, **kwargs) -> ctk.CTkTextbox:
    kwargs.setdefault("corner_radius", T.RADIUS_MD)
    kwargs.setdefault("fg_color", T.BG_INPUT)
    kwargs.setdefault("border_width", 1)
    kwargs.setdefault("border_color", T.BORDER_DEFAULT)
    kwargs.setdefault("text_color", T.TEXT_PRIMARY)
    kwargs.setdefault("scrollbar_button_color", T.SCROLL_THUMB)
    kwargs.setdefault("scrollbar_button_hover_color", T.SCROLL_THUMB_HOVER)
    kwargs.setdefault("font", T.FONT_MONO if mono else T.FONT_BODY)
    return ctk.CTkTextbox(master, height=height, **kwargs)


def make_entry(master, height: int = 36, mono: bool = False, **kwargs) -> ctk.CTkEntry:
    kwargs.setdefault("corner_radius", T.RADIUS_SM)
    kwargs.setdefault("fg_color", T.BG_INPUT)
    kwargs.setdefault("border_width", 1)
    kwargs.setdefault("border_color", T.BORDER_DEFAULT)
    kwargs.setdefault("text_color", T.TEXT_PRIMARY)
    kwargs.setdefault("placeholder_text_color", T.TEXT_MUTED)
    kwargs.setdefault("font", T.FONT_MONO if mono else T.FONT_BODY)
    return ctk.CTkEntry(master, height=height, **kwargs)


def slot(widget, row, *, expand=False, pad=16, gap=12):
    """Place one control in a vertical form; only flexible rows absorb extra height."""
    if expand:
        widget.master.grid_rowconfigure(row, weight=1)
    widget.grid(row=row, column=0, sticky="nsew" if expand else "ew", padx=pad, pady=(0, gap))
    return widget


def heading(parent, text, row=0):
    bar = ctk.CTkFrame(parent, fg_color="transparent")
    bar.grid(row=row, column=0, sticky="ew", padx=16, pady=(14 if row == 0 else 0, 10))
    caption(bar, text, T.FONT_H2).pack(side="left")
    return bar


def text_area(parent, row, initial="", *, editable=False, height=110, mono=False):
    field = slot(make_textbox(parent, height=height, mono=mono), row, expand=True)
    set_textbox_content(field, initial, editable)
    return field


class Notice(TechInset):
    def __init__(self, parent, title, detail):
        super().__init__(parent)
        self.title = caption(self, "", T.FONT_H3, justify="left", wraplength=340)
        bind_responsive_wrap(self, self.title, pad=32)
        self.title.pack(anchor="w", padx=14, pady=(10, 2))
        self.detail = caption(
            self, "", text_color=T.TEXT_SECONDARY, anchor="w", justify="left", wraplength=340
        )
        self.detail.pack(fill="x", padx=14, pady=(0, 12))
        bind_responsive_wrap(self, self.detail, pad=32)
        self.show(title, detail, "neutral")

    def show(self, title, detail, tone="info"):
        ink, bg, border = T.STATUS_TONES[tone]
        self.configure(fg_color=bg, border_color=border)
        self.title.configure(text=title, text_color=ink)
        self.detail.configure(text=detail)


class PageHeader(ctk.CTkFrame):
    """页面统一顶部标题区：左侧主/副标题，右侧可扩展操作槽。"""

    def __init__(self, master, title: str, subtitle: str) -> None:
        super().__init__(master, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)

        left = ctk.CTkFrame(self, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(left, text=title, font=T.FONT_H1, text_color=T.TEXT_PRIMARY, anchor="w").pack(anchor="w")
        ctk.CTkLabel(left, text=subtitle, font=T.FONT_SMALL, text_color=T.TEXT_SECONDARY, anchor="w").pack(
            anchor="w", pady=(3, 0)
        )

        self.actions = ctk.CTkFrame(self, fg_color="transparent")
        self.actions.grid(row=0, column=1, sticky="e")


class AiEngineBar(ctk.CTkFrame):
    def __init__(self, master, engine_tag, service_id, brief, on_inspect):
        super().__init__(
            master, fg_color=T.BG_CARD, corner_radius=0, border_width=1, border_color=T.BORDER_ACCENT
        )
        self.service_id = service_id
        StatusPill(self, engine_tag).pack(side="left", padx=10, pady=8)
        self.status_pill = StatusPill(self, "尚未调用", "neutral")
        self.status_pill.pack(side="left")
        make_secondary_button(self, "技术详情", lambda: on_inspect(service_id), width=94, height=30).pack(
            side="right", padx=10
        )
        make_secondary_button(self, "问 Qwen", lambda: master.app.copilot.from_page(), width=98).pack(side="right")
        caption(self, brief, text_color=T.TEXT_SECONDARY).pack(side="left", padx=10)

    def update_mode(self, mode):
        states = {
            "idle": ("尚未调用", "neutral"),
            "simulation_fallback": ("本地规则", "neutral"),
            "failed": ("失败，请重试", "danger"),
            "configured": ("已配置 · 待调用", "info"),
            "ollama_live": ("外部服务", "info"),
            "local_model": ("本地模型", "success"),
            "local_model_fallback": ("本地模型", "success"),
            "offline_edge_engine": ("本地规则", "info"),
            "ollama_error_fallback": ("异常回退", "danger"),
        }
        self.status_pill.set_status(*states.get(mode, ("尚未调用", "neutral")))


class NavItem(ctk.CTkFrame):
    """One target for icon, text and whitespace, including keyboard activation."""

    def __init__(self, master, key, icon, label, on_click):
        super().__init__(master, fg_color=T.BG_SURFACE, corner_radius=18, cursor="hand2")
        self.symbol = ctk.CTkLabel(self, text=icon, width=22, font=("Segoe Fluent Icons", 17))
        self.symbol.pack(side="left", padx=(14, 10), pady=6)
        self.name = ctk.CTkLabel(self, text=label, font=T.FONT_BODY)
        self.name.pack(side="left")
        self.active = False
        def pressed(event):
            if not self.active:
                # Give the native control its selected fill before the first mount.
                self.configure(fg_color=T.NAV_ACTIVE_BG)
                self.update_idletasks()
            try:
                on_click(key)
            finally:
                if self.winfo_exists() and not self.active:self.paint(False)
        for item in (self, self.symbol, self.name):
            item.bind("<Button-1>", pressed)
            item.bind("<Enter>", lambda e: self.paint(True))
            item.bind("<Leave>", lambda e: self.paint(False))
        tk.Frame.configure(self, takefocus=True)
        for keypress in ("<Return>", "<space>"):
            tk.Frame.bind(self, keypress, lambda e: on_click(key))
        tk.Frame.bind(self, "<FocusIn>", lambda e: self.paint(True))
        tk.Frame.bind(self, "<FocusOut>", lambda e: self.paint(False))
        self.set_active(False)

    def paint(self, hover):
        self.configure(fg_color=T.NAV_ACTIVE_BG if self.active else T.BG_HOVER if hover else T.BG_SURFACE)

    def set_active(self, active):
        self.active = active
        self.paint(False)
        self.symbol.configure(text_color=T.NAV_ACTIVE_TEXT if active else T.TEXT_MUTED)
        self.name.configure(
            text_color=T.NAV_ACTIVE_TEXT if active else T.TEXT_SECONDARY,
            font=T.FONT_BODY_BOLD if active else T.FONT_BODY,
        )


def dialog(parent, title, size):
    win = ctk.CTkToplevel(parent)
    win.title(title)
    width, height = size
    scale = parent._get_window_scaling()
    x = max(0, parent.winfo_rootx() + int((parent.winfo_width() - width * scale) / 2))
    y = max(0, parent.winfo_rooty() + int((parent.winfo_height() - height * scale) / 2))
    win.geometry(f"{width}x{height}+{x}+{y}")
    win.configure(fg_color=T.BG_CARD)
    win.transient(parent)
    focus = parent.focus_get()
    win.grab_set()

    def restore(e):
        if e.widget == win and focus and focus.winfo_exists():
            focus.focus_set()

    win.bind("<Destroy>", restore)
    win.after(120, lambda: win.focus_set() if win.winfo_exists() else None)
    win.bind("<Escape>", lambda e: win.destroy())
    apply_windows_titlebar(win)
    return win


def keyable(btn, command=None):
    tk.Frame.configure(btn, takefocus=True)
    fn = command or btn.invoke
    for key in ("<Return>", "<space>"):
        tk.Frame.bind(btn, key, lambda e: (fn(), "break")[1])
    border = btn.cget("border_color")
    width = btn.cget("border_width")
    tk.Frame.bind(btn, "<FocusIn>", lambda e: btn.configure(border_width=3, border_color="#7DE3E0"))
    tk.Frame.bind(btn, "<FocusOut>", lambda e: btn.configure(border_width=width, border_color=border))
    return btn


def watch(box, callback):
    t = box._textbox
    t.edit_modified(False)

    def changed(_):
        if t.edit_modified():
            t.edit_modified(False)
            callback()

    t.bind("<<Modified>>", changed, add="+")


def diff_table(master, rows):
    for item in master.winfo_children():
        item.destroy()
    for i, row in enumerate([["原文", "候选译文", "差异", "影响", "修正建议"], *rows]):
        for j, value in enumerate(row):
            master.grid_columnconfigure(j, weight=1, uniform="diff")
            label = caption(
                master,
                value,
                T.FONT_SMALL_BOLD if not i else T.FONT_SMALL,
                T.DANGER if i and j == 2 and value != "字面一致" else T.TEXT_PRIMARY,
                wraplength=94,
                justify="left",
                anchor="nw",
                fg_color=T.BG_INPUT if not i else T.BG_CARD,
            )
            label.grid(row=i, column=j, sticky="nsew", padx=3, pady=3)
            label.bind(
                "<Configure>",
                lambda e, l=label: (
                    l.configure(wraplength=max(42, int(e.width / l._get_widget_scaling()) - 4))
                    if abs(l.cget("wraplength") - int(e.width / l._get_widget_scaling()) + 4) > 5
                    else None
                ),
            )


def choices(parent, title, desc, actions):
    win = dialog(parent, title, (610, 320))
    caption(win, title, T.FONT_H1).pack(anchor="w", padx=24, pady=20)
    caption(win, desc, T.FONT_BODY, wraplength=556, justify="left").pack(anchor="w", padx=24)
    row = ctk.CTkFrame(win, fg_color="transparent")
    row.pack(side="bottom", pady=24)

    def run(fn):
        win.destroy()
        if fn:
            fn()

    for label, fn in actions:
        make_secondary_button(row, label, lambda f=fn: run(f), width=150).pack(side="left", padx=5)
    return win


def stale(parent, regen, raw):
    return choices(
        parent,
        "旧结果已过期",
        "输入或选项有变化。仅传原文将不包含整理结果。",
        [("重新生成", regen), ("只传我输入的原文", raw), ("取消", None)],
    )


def large(parent, text, title="给对方看"):
    if not text.strip():
        return
    win = dialog(parent, title, (840, 560))
    win.attributes("-fullscreen", True)
    win.configure(fg_color="#091D20")
    make_secondary_button(win, "返回   Esc", win.destroy).pack(side="bottom", pady=24)
    area = tk.Text(
        win,
        wrap="char",
        font=(T.FONT_FAMILY_ZH, 32, "bold"),
        bg="#091D20",
        fg="white",
        relief="flat",
        padx=50,
        pady=48,
        spacing3=12,
    )
    area.insert("end", text)
    area.configure(state="disabled")
    area.pack(fill="both", expand=True)
    win.after(150, lambda: area.focus_set() if area.winfo_exists() else None)
    return win


def open_consent_modal(parent, on_agreed):
    from urllib.parse import urlsplit

    cfg = load_api_config()
    hosts = sorted(
        {
            host
            for s in cfg.get("ai_services", {}).values()
            if s.get("model")
            for host in [urlsplit(s.get("endpoint") or cfg.get("default_ollama_endpoint", "")).netloc.split("@")[-1]]
            if host
        }
    )
    win = dialog(parent, "隐私与授权", (660, 474))
    caption(win, "这次接待，在哪里处理？", T.FONT_H1).pack(padx=26, pady=21, anchor="w")
    for line in [
        "选择「仅设备内推理」即可使用 AI 问答。问答只在本机运行，不上传。",
        "外部接收方：" + ("、".join(hosts) or "未配置") + "。用于生成候选和核对原意。",
        "外发前将逐次预览词序、输入、勾选项或统计。请核对遮盖结果，选择发送或本地处理。",
        "打字不采集音视频。撤回可阻止新请求，不能收回已发信息。关闭不更改选择。",
    ]:
        caption(win, line, T.FONT_BODY, wraplength=594, justify="left").pack(anchor="w", padx=26, pady=7)

    def choose(allow, device):
        privacy_manager.set_consent(allow, device)
        win.destroy()
        on_agreed()

    row = ctk.CTkFrame(win, fg_color="transparent")
    row.pack(side="bottom", pady=22)
    for text, a, b in [
        ("撤回授权" if privacy_manager.consent_signed else "仅本地使用", False, False),
        ("仅设备内推理", False, True),
        ("允许外部处理", True, False),
    ]:
        make_secondary_button(row, text, lambda x=a, y=b: choose(x, y), width=184).pack(side="left", padx=7)
    return win


def open_interpreter_modal(parent, on_logged):
    win = dialog(parent, "请现场人员协助", (740, 456))
    caption(win, "请帮我核对这段话", (T.FONT_FAMILY_ZH, 34, "bold")).pack(pady=(35, 10))
    caption(win, "我希望改用文字交流，请放慢一点。", (T.FONT_FAMILY_ZH, 24)).pack(pady=10)
    caption(win, "未接入远程译员。请向现场人员出示此卡，不会发出消息。", T.FONT_BODY).pack()
    state = caption(win, "查看说明 · 未请求", T.FONT_H2)
    state.pack(pady=24)
    row = ctk.CTkFrame(win, fg_color="transparent")
    row.pack()
    steps = ["出示请求", "我已当面联系", "对方已确认"]

    def mark(i):
        state.configure(text="现场自报 · " + steps[i])
        privacy_manager.add_pia_log("ASSIST", "现场自报：" + steps[i])
        parent.help_state = steps[i]
        on_logged()
        if i == 2:
            btn.configure(state="disabled")
        else:
            btn.configure(text=steps[i + 1], command=lambda: mark(i + 1))

    def cancel():
        parent.help_state = "已取消"
        privacy_manager.add_pia_log("ASSIST", "已取消现场求助")
        win.destroy()
        on_logged()

    btn = make_primary_button(row, steps[0], lambda: mark(0))
    btn.pack(side="left", padx=6)
    make_secondary_button(row, "取消请求", cancel).pack(side="left", padx=6)
    make_secondary_button(row, "返回", win.destroy).pack(side="left", padx=6)
    return win


def open_ai_inspect_modal(parent, service_id, res):
    from app.local_model_bridge import is_local_model_available

    svc = load_api_config()["ai_services"].get(service_id, {})
    data = res or {}
    lines = [
        svc.get("name", service_id),
        "用途：" + svc.get("purpose", ""),
        "本地权重：" + ("文件存在，不代表曾推理" if is_local_model_available(service_id) else "未发现"),
        "上次执行：" + data.get("mode", "尚未调用"),
        data.get("mode_notice", ""),
        "耗时：" + (str(data["latency_ms"]) + " ms" if "latency_ms" in data else "无样本"),
        "输入字段：" + ", ".join(data.get("ai_meta", {}).get("input_fields", [])),
    ]
    return choices(parent, "技术详情", "\n".join(lines), [("返回", None)])


def keyboard_slider(slider, fn, step=0.01):
    tk.Frame.configure(slider, takefocus=True)

    def move(delta):
        slider.set(slider.get() + delta)
        fn(slider.get())
        return "break"

    for k, d in (("Left", -step), ("Right", step), ("Up", step), ("Down", -step)):
        tk.Frame.bind(slider, "<" + k + ">", lambda e, v=d: move(v))
    tk.Frame.bind(slider, "<FocusIn>", lambda e: slider.configure(button_color="#7DE3E0"))
    tk.Frame.bind(slider, "<FocusOut>", lambda e: slider.configure(button_color=T.ACCENT_PRIMARY))
