"""Native shell, lazy page registry and main-thread dispatch."""

import queue
import sys
import threading
import time
from typing import Any, Callable, Dict, Optional

from desktop_app import fastui as ctk

from app.config_manager import load_api_config
from app.contract import decision
from app.privacy_audit import privacy_manager, ticket, preview
from desktop_app import theme as T
from desktop_app.components import (
    NavItem,
    StatusPill,
    TechScrollableFrame,
    apply_windows_titlebar,
    choices,
    dialog,
    large,
    make_primary_button,
    make_secondary_button,
    make_textbox,
    make_tone_button,
    open_ai_inspect_modal,
    open_consent_modal,
    open_interpreter_modal,
    set_textbox_content,
)
from desktop_app.pages import (
    AntiHallucinationPage,
    AvatarStagePage,
    DialectStudioPage,
    DownlinkAsrPage,
    GovPlainPage,
    MedicalTriagePage,
    OllamaConfigPage,
    OverviewPage,
    PrivacyAuditPage,
    UplinkSignPage,
)

from desktop_app.pages.page_ai_hub import Assistant, AIHubPage

NAV_GROUPS = {
    "工作台": [
        ("overview", "\ue80f", "首页", OverviewPage),
        ("uplink-sign", "\ue714", "手语转文字", UplinkSignPage),
        ("downlink-asr", "\ue8bd", "文字转手语", DownlinkAsrPage),
        ("avatar-stage", "\ue77b", "动作示例", AvatarStagePage),
    ],
    "场景助手": [
        ("medical-triage", "\ue95e", "医院导诊", MedicalTriagePage),
        ("gov-plain", "\ue7c3", "政务解读", GovPlainPage),
    ],
    "工具与设置": [
        ("anti-hallucination", "\ue73e", "译文校验", AntiHallucinationPage),
        ("dialect-studio", "\ue8c1", "方言工坊", DialectStudioPage),
        ("privacy-audit", "\ue72e", "隐私审计", PrivacyAuditPage),
        ("ollama-config", "\ue713", "模型设置", OllamaConfigPage),
    ],
}


class ZhiYuLianXinApp(ctk.CTk):
    def __init__(self, show_consent_on_start=True):
        super().__init__()
        # CTk.withdraw() also latches "stay hidden" for the first Windows mainloop.
        # Hide only the Tk client during layout; CTk maps it at the first mainloop/update.
        if sys.platform == "win32":
            self.wm_withdraw()
        ctk.set_appearance_mode("dark")
        self.title("指语连心  ·  无障碍沟通平台")
        self.configure(fg_color=T.BG_BASE)
        scale = self._get_window_scaling()
        sw, sh = int(self.winfo_screenwidth() / scale), int(self.winfo_screenheight() / scale)
        self.minsize(min(1120, sw), min(660, sh - 80))
        self.geometry(
            f"{min(1440, sw - 16)}x{min(880, sh - 88)}+{max(0, (sw - 1440) // 2)}+{max(0, (sh - 880) // 3)}"
        )
        self._drawing = False
        self._status_config = None
        self.current_scene = "hospital"
        self.gate = decision("draft")
        self.help_state = "尚未请求"
        self.conversation = []
        self.reduce_motion = False
        self.bind("<F9>", lambda e: self.chat())
        self.bind("<F1>", lambda e: self.open_interpreter_modal())
        self.bind("<Control-Key-1>", lambda e: self.select_view("uplink-sign"))
        self.bind("<Control-Key-2>", lambda e: self.select_view("downlink-asr"))
        self.bind("<Control-Key-3>", lambda e: self.select_view("avatar-stage"))
        self.active_page_id = ""
        self.shared_state, self.last_ai_responses, self.live_ai_modes = {}, {}, {}
        self.nav_items, self.pages, self.routes = {}, {}, {}
        self._ui_queue = queue.Queue()
        self._preview_queue = queue.Queue()
        self._closing = False
        self._pending = 0
        self.bind_all("<FocusIn>", self.reveal, add="+")
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self._build_topbar()
        self._build_sidebar()
        self._hosts = {}
        self._stacked=set()
        self._fast_focus=self._install_deck_focus()
        self.copilot = Assistant(self)
        self.bind("<F2>", lambda e: self.copilot.open())
        self.bind("<Control-k>", lambda e: self.copilot.open())
        self.bind("<Escape>", self._escape)
        self.bind("<F8>",lambda e:self.shield())
        self._warm_index=0
        self.select_view("overview")
        apply_windows_titlebar(self)
        self._start_render_loop()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        if show_consent_on_start:
            self.after(60, self.open_consent_modal)
            self.after(280, self._warm_services)
            self.after(450, self._prefetch)

    def _install_deck_focus(self):
        # Scope the filter to this Tk interpreter and the app's own page roots.
        # All native keyboard traversal (including reverse Tab) keeps the original policy.
        self.tk.call("auto_load","tk_focusNext")
        if not self.tk.call("info","commands","::tk::FocusOK"):
            return False
        self.tk.eval("""
            set ::zyFront {}
            array set ::zyPages {}
            rename ::tk::FocusOK ::tk::zyOriginalFocusOK
            proc ::tk::FocusOK {w} {
                set root .[lindex [split $w .] 1]
                if {[info exists ::zyPages($root)] && $root ne $::zyFront} {return 0}
                return [::tk::zyOriginalFocusOK $w]
            }
        """)
        return True

    def _mount(self, key, behind=False):
        host=self._hosts[key]
        if key not in self._stacked:
            if behind:host._shell.lower()
            host.grid(row=1,column=1,sticky="nsew",padx=(22,14),pady=20)
            if self._fast_focus and key not in ("privacy-audit","ollama-config","ai-hub"):
                self._stacked.add(key)
                self.tk.setvar("::zyPages("+str(host._shell)+")",1)
        if not behind:
            host._shell.lift()
            if self._fast_focus:self.tk.setvar("::zyFront",str(host._shell))

    def shield(self):
        self.copilot.close()
        large(self, "已遮屏", "隐私遮屏")

    def _escape(self,event):
        if self.copilot.pane is not None and self.copilot.pane.winfo_manager():
            self.copilot.close()
        elif self.active_page_id=="avatar-stage" and self.pages["avatar-stage"].is_full:
            self.pages["avatar-stage"].fullscreen()
        return "break"

    def _prefetch(self):
        # Idle-only construction. Never call on_enter or change a business decision for warm-up.
        todo=("ai-hub","uplink-sign","downlink-asr","medical-triage","gov-plain",
              "anti-hallucination","dialect-studio","privacy-audit")
        if self._closing or self._warm_index>=len(todo):return
        if self._drawing or self.active_page_id=="avatar-stage" or self.copilot.job or (self.copilot.pane and self.copilot.pane.winfo_manager()):
            self.after(500,self._prefetch)
            return
        k=todo[self._warm_index]
        self._warm_index+=1
        if k not in self.pages:
            self.pages[k]=self._create_page(k,self.routes[k][2])
            if self._fast_focus and k not in ("privacy-audit","ai-hub"):
                self._mount(k,behind=True)
        self.after(165,self._prefetch)

    def _warm_services(self):
        # Warm only local resources. Tk and the rendering buffer always stay on the UI thread.
        def load():
            try:
                from desktop_app.portrait import read_model

                read_model()
            except (OSError, EOFError, ValueError):
                pass
            import importlib

            importlib.import_module("app.server")

        threading.Thread(target=load, daemon=True, name="local-resources").start()

    def reveal(self, event):
        child = event.widget
        # Tk sends FocusIn to each ancestor as well. Only the actual focused
        # control may cause a scroll, never a tall ancestor card or page.
        if not hasattr(child, "winfo_rooty") or self.focus_get() is not child:
            return
        widget = child
        while widget:
            if isinstance(widget, TechScrollableFrame):
                canvas = widget._parent_canvas
                offset = child.winfo_rooty() - canvas.winfo_rooty()
                if offset < 0 or offset + child.winfo_height() > canvas.winfo_height():
                    total = max(1, widget.winfo_height())
                    canvas.yview_moveto(max(0, (child.winfo_rooty() - widget.winfo_rooty() - 32) / total))
            widget = getattr(widget, "master", None)

    def _build_topbar(self):
        bar = ctk.CTkFrame(self, fg_color=T.BG_SURFACE, corner_radius=0, height=T.TOPBAR_HEIGHT)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew")
        bar.pack_propagate(False)
        ctk.CTkLabel(
            bar,
            text="\ueb52",
            font=("Segoe Fluent Icons", 21),
            text_color=T.TEXT_PRIMARY,
            fg_color=T.BG_SURFACE,
            width=36,
            height=36,
            corner_radius=0,
        ).pack(side="left", padx=(23, 10))
        ctk.CTkLabel(bar, text="指语连心", font=T.FONT_BRAND, text_color=T.TEXT_PRIMARY).pack(side="left")
        self.lbl_breadcrumb = ctk.CTkLabel(bar, text="", font=T.FONT_BODY, text_color=T.TEXT_MUTED)
        self.lbl_breadcrumb.pack(side="left", padx=9)
        make_secondary_button(bar, "同屏对话", self.chat, width=92).pack(side="left")
        make_secondary_button(bar, "遮屏 F8", self.shield, width=84).pack(
            side="left", padx=6
        )
        self.ask_ai = make_primary_button(bar, "问 Qwen  F2", lambda: self.copilot.open(), width=106)
        self.ask_ai.pack(side="left",padx=(1,6))
        make_tone_button(bar, "请现场人员协助", self.open_interpreter_modal, width=142).pack(
            side="right", padx=(0, 22)
        )
        self.clear_button = make_secondary_button(bar, "清空会话", self.prompt_clear, width=92)
        self.clear_button.pack(side="right", padx=10)
        self.btn_offline = make_secondary_button(bar, "切换至离线", self.toggle_offline_mode, width=130)
        self.btn_offline.pack(side="right")
        self.pill_zero_retention = StatusPill(bar, "本地引擎")
        self.pill_zero_retention.pack(side="right", padx=16)

    def _build_sidebar(self):
        side = ctk.CTkFrame(self, width=T.SIDEBAR_WIDTH, corner_radius=0, fg_color=T.BG_SURFACE)
        side.grid(row=1, column=0, sticky="nsew")
        side.grid_propagate(False)
        side.grid_rowconfigure(0, weight=1)
        side.grid_columnconfigure(0, weight=1)
        nav = TechScrollableFrame(
            side, corner_radius=0, scrollbar_fg_color=T.BG_SURFACE, scrollbar_button_color=T.BG_SURFACE
        )
        nav.grid(row=0, column=0, sticky="nsew", padx=(12, 2))
        for group, items in NAV_GROUPS.items():
            ctk.CTkLabel(nav, text=group, font=T.FONT_CAPTION_BOLD, text_color=T.TEXT_MUTED, height=22).pack(
                anchor="w", padx=16, pady=(6, 2)
            )
            for key, icon, label, cls in items:
                self.routes[key] = (group, label, cls)
                item = NavItem(nav, key, icon, label, self.select_view)
                item.pack(fill="x", pady=1)
                self.nav_items[key] = item
        self.consent_button = make_secondary_button(side, "隐私与授权", self.open_consent_modal, height=40)
        self.consent_button.grid(row=2, column=0, sticky="ew", padx=14, pady=(4,7))
        self.routes["ai-hub"]=("智能助手","AI 工作台",AIHubPage)
        hub=NavItem(side,"ai-hub","\ue8bd","AI 工作台",self.select_view)
        hub.grid(row=1,column=0,sticky="ew",padx=14,pady=(2,0))
        self.nav_items["ai-hub"]=hub

    def _create_page(self, page_id, page_cls):
        if page_id == "avatar-stage":
            return page_cls(self, self)
        host = TechScrollableFrame(self, fg_color=T.BG_BASE)
        host.grid_rowconfigure(0, weight=1)
        host.grid_columnconfigure(0, weight=1)
        host._parent_canvas.bind(
            "<Configure>", lambda e: host.grid_rowconfigure(0, minsize=e.height), add="+"
        )
        try:
            page = page_cls(host, self)
            page.grid(row=0, column=0, sticky="nsew")
        except Exception:
            host._shell.destroy()
            raise
        self._hosts[page_id] = host
        return page

    def select_view(self, page_id, payload=None):
        if page_id not in self.routes:
            return
        if self._drawing or (page_id == self.active_page_id and not payload and page_id != "avatar-stage"):
            return
        self._drawing = True
        try:
            self.copilot.close()
            if page_id=="ai-hub" and self.active_page_id and self.active_page_id!="ai-hub":
                self.copilot.source=self.active_page_id
            group, label, page_cls = self.routes[page_id]
            if page_id not in self.pages:
                self.pages[page_id] = self._create_page(page_id, page_cls)
            # Map one cached native page. Avoid forcing the topbar, sidebar and
            # every child window through synchronous WM_PAINT on each navigation.
            self._display_page(page_id, group, label, payload)
        finally:
            self._drawing = False

    def _display_page(self, page_id, group, label, payload):
        if self.active_page_id and self.active_page_id != page_id:
            old = self.pages[self.active_page_id]
            old.on_leave()
            if self.active_page_id not in self._stacked:
                self._hosts.get(self.active_page_id, old).grid_remove()
            focus=self.focus_get()
            if focus and str(focus).startswith(str(old)+"."):
                self.nav_items[page_id].focus_set()
            if self.active_page_id in self.nav_items:
                self.nav_items[self.active_page_id].set_active(False)
        self.active_page_id = page_id
        self.nav_items[page_id].set_active(True)
        page = self.pages[page_id]
        if page_id == "avatar-stage":
            if self._fast_focus:self.tk.setvar("::zyFront","")
            page.grid(row=1, column=1, sticky="nsew", padx=14, pady=10)
            page.lift()
        else:
            host = self._hosts[page_id]
            if host._parent_canvas.yview()[0]>0:
                host._parent_canvas.yview_moveto(0)
            self._mount(page_id)
        self.lbl_breadcrumb.configure(text=f"{group}    /    {label}")
        page.on_enter(payload)
        if self._status_config is None:
            self.refresh_ai_status_all()
        else:
            page.on_ai_status_updated(self._status_config, self.live_ai_modes)
        self.refresh_privacy_all()
        if page_id in ("uplink-sign", "avatar-stage"):
            self.after_idle(lambda: self._render_visible(page_id,page))

    def _render_visible(self,key,page):
        if not self._closing and self.active_page_id==key and self.pages.get(key) is page:
            page.on_render_tick()

    def invalidate(self, state="expired", reason="内容已变化，请重新核验"):
        privacy_manager.turn += 1
        self.gate = decision(state, reason)
        self.shared_state.pop("latest_downlink", None)
        stage = self.pages.get("avatar-stage")
        if stage:
            stage.reset(self.gate)
        down = self.pages.get("downlink-asr")
        if down:
            down.invalidate_view(self.gate)

    def authorized(self, revision):
        # No sidebar, seek or loop may substitute for the user's confirmation.
        return self.gate.get("confirmed_revision") == revision and self.eligible(revision)

    def eligible(self, revision):
        g = self.gate
        page = self.pages.get("downlink-asr")
        return bool(
            page
            and g["decision"] == "ready"
            and revision == g["revision"]
            and "play_text" in g["actions"]
            and g.get("epoch") == privacy_manager.epoch
            and page.snapshot() == g["snapshot"]
            and page.last_tokens == g["tokens"]
            and not page.last_blocked
        )

    def push_to_avatar_stage(self, tokens, spoken_text="", blocked=False, block_reason=""):
        g = self.gate
        if (
            blocked
            or not self.eligible(g["revision"])
            or tokens != g["tokens"]
            or spoken_text != g["snapshot"][0]
        ):
            return
        g["confirmed_revision"] = g["revision"]
        self.select_view("avatar-stage", {"revision": g["revision"]})

    def set_scene(self, scene):
        if scene != self.current_scene:
            self.current_scene = scene
            self.invalidate()
            for page in self.pages.values():
                if hasattr(page, "mark_stale"):
                    page.mark_stale()

    def chat(self):
        win = dialog(self, "同屏对话", (810, 530))
        history = make_textbox(win, height=200)
        history.pack(fill="both", expand=True, padx=20, pady=14)

        def refresh():
            set_textbox_content(history, "\n".join(self.conversation) or "只显示本页主动加入的内容。")
            history.see("end")

        refresh()
        draft = make_textbox(win, height=86)
        draft.pack(fill="x", padx=20)
        buttons = ctk.CTkFrame(win, fg_color="transparent")
        buttons.pack(pady=10)
        for note in ["请再说一次", "我没看懂", "放慢一点", "改用文字"]:
            make_secondary_button(buttons, note, lambda n=note: set_textbox_content(draft, n, True)).pack(
                side="left", padx=5
            )

        def add(who):
            text = draft.get("1.0", "end").strip()
            if text:
                self.conversation.append(time.strftime("%H:%M  ") + who + "：" + text)
            refresh()
            set_textbox_content(draft, "", True)

        row = ctk.CTkFrame(win, fg_color="transparent")
        row.pack(pady=12)
        for who in ("我说的", "对方说的", "待确认"):
            make_secondary_button(row, who, lambda x=who: add(x)).pack(side="left", padx=4)

        def show():
            large(win, draft.get("1.0", "end"))

        make_primary_button(row, "只展示本句", show).pack(side="left")
        make_secondary_button(row, "返回", win.destroy, width=80).pack(side="left", padx=4)

    def record_ai_response(self, service_id: str, res: Dict[str, Any]) -> None:
        self.last_ai_responses[service_id] = res
        self.live_ai_modes[service_id] = res.get("mode", "simulation_fallback")
        self.refresh_ai_status_all()

    def refresh_ai_status_all(self) -> None:
        cfg = load_api_config()
        def_ep = (cfg.get("default_ollama_endpoint") or "").strip()
        svcs = cfg.get("ai_services", {})
        configured = {
            sid: bool(((svc.get("endpoint") or "").strip() or def_ep) and (svc.get("model") or "").strip())
            for sid, svc in svcs.items()
        }
        self._status_config = configured
        page = self.pages.get(self.active_page_id)
        if page:
            page.on_ai_status_updated(configured, self.live_ai_modes)

    def refresh_privacy_all(self):
        status = privacy_manager.get_status()
        signed = status["consent_signed"]
        offline = status["offline_mode"]
        # The business page still receives every event. Avoid painting the same three
        # global controls on every route transition when authorization is unchanged.
        state=(signed,offline,status["choice"])
        if state!=getattr(self,"_bar_state",None):
            self._bar_state=state
            self._paint_privacy_bar(signed,offline,status["choice"])
        page = self.pages.get(self.active_page_id)
        if page:
            page.on_privacy_updated(status)

    def _paint_privacy_bar(self,signed,offline,choice):
        self.consent_button.configure(text="授权 · " + choice)
        self.pill_zero_retention.set_status(
            "禁止外发" if offline or not signed else "允许外部处理",
            "warning" if signed and not offline else "neutral",
        )
        self.btn_offline.configure(text="离线  ·  恢复联网" if offline else "切换至离线")
 
    def toggle_offline_mode(self):
        privacy_manager.set_offline_mode(not privacy_manager.offline_mode)
        self.boundary_changed()

    def boundary_changed(self):
        self.copilot.permission_change()
        self.invalidate()
        for page in self.pages.values():
            if hasattr(page, "pending_button"):
                page.pending_button.configure(state="normal")
                page._revision += 1
            if hasattr(page, "mark_stale"):
                page.mark_stale()
        self.refresh_ai_status_all()
        self.refresh_privacy_all()

    def prompt_clear(self):
        choices(
            self,
            "清空范围",
            "两种操作均取消等待、清空页面草稿、播放队列、对话与摘要，保留已保存设置、内置示例与不含原文的事件。清空对话保留本次运行词库；结束接待另清自建词条和授权。",
            [
                ("清空本次对话", self.burn_session),
                ("结束接待并重置", lambda: self.burn_session(True)),
                ("取消", None),
            ],
        )

    def burn_session(self, end=False):
        from app.domain_data import DIALECT_REGISTRY

        self.copilot.reset()
        privacy_manager.burn_session()
        if end:
            DIALECT_REGISTRY[:] = [x for x in DIALECT_REGISTRY if x["id"] in ("dl_001", "dl_002")]
            privacy_manager.set_consent(False)
            privacy_manager.choice = "未选择"
        self.gate = decision("draft")
        self.conversation.clear()
        self.current_scene = "hospital"
        self.help_state = "尚未请求"
        self.last_ai_responses.clear()
        self.live_ai_modes.clear()
        self.shared_state.clear()
        if self.active_page_id == "avatar-stage":
            self.pages[self.active_page_id].on_leave()
        for key in list(self.pages):
            page = self.pages.pop(key)
            host = self._hosts.pop(key, None)
            (host._shell if host else page).destroy()
        self._stacked.clear()
        if self._fast_focus:self.tk.eval("array unset ::zyPages *")
        if self.active_page_id in self.nav_items:
            self.nav_items[self.active_page_id].set_active(False)
        self.active_page_id = ""
        # Finalize Tk variable and image cycles here instead of in a later service worker.
        import gc

        self.after_idle(gc.collect)
        self.select_view("overview")

    def open_consent_modal(self):
        if self.grab_current() is None:
            open_consent_modal(self, on_agreed=self.boundary_changed)

    def open_interpreter_modal(self) -> None:
        open_interpreter_modal(self, on_logged=self.refresh_privacy_all)

    def open_ai_inspect_modal(self, service_id: str) -> None:
        open_ai_inspect_modal(self, service_id, self.last_ai_responses.get(service_id))

    def run_bg(
        self, fn: Callable[[], Any], on_done: Callable[[Optional[Any], Optional[Exception]], None]
    ) -> None:
        """在后台线程执行耗时任务，并通过线程安全队列回到主线程更新 UI。"""
        self._pending += 1
        epoch = privacy_manager.epoch
        self.clear_button.configure(text="取消 / 清空")

        def _worker() -> None:
            try:
                ticket.set(epoch)
                preview.set(self._confirm_external)
                if epoch != privacy_manager.epoch:
                    raise InterruptedError()
                res = fn()
                if not self._closing:
                    self._ui_queue.put((epoch, on_done, res, None))
            except Exception as exc:
                if not self._closing:
                    self._ui_queue.put((epoch, on_done, None, exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _confirm_external(self, target, name, shown):
        # Worker never calls Tk. Each prompt is bound to a single request and permission epoch.
        done = threading.Event()
        answer = []
        self._preview_queue.put((ticket.get(), target, name, shown, done, answer))
        while not done.wait(0.12):
            if self._closing or not privacy_manager.valid():
                return False
        return answer == [True] and privacy_manager.valid() and not self._closing

    def _display_preview(self):
        if self._preview_queue.empty() or self.grab_current() is not None:
            return
        epoch, target, name, text, done, answer = self._preview_queue.get_nowait()
        if epoch != privacy_manager.epoch:
            done.set()
            return
        from desktop_app.components import caption

        win = dialog(self, "核对本次外发内容", (740, 520))
        win.bind("<Destroy>", lambda e: done.set() if e.widget == win else None, add="+")
        caption(
            win,
            "接收方：" + target + "   ·   用途：" + name,
            T.FONT_BODY_BOLD,
            wraplength=680,
            justify="left",
        ).pack(padx=24, pady=16, anchor="w")
        caption(
            win,
            "下方是将发送的业务字段。尝试遮盖手机号、证件号与带标签的姓名和地址，仍可能遗漏。"
            "如有隐私，请选本地。关闭仅拒绝本次发送，已发送的内容无法收回。",
            T.FONT_BODY,
            wraplength=680,
            justify="left",
        ).pack(padx=24, anchor="w")
        field = make_textbox(win, height=220)
        field.pack(fill="both", expand=True, padx=24, pady=16)
        set_textbox_content(field, text)
        row = ctk.CTkFrame(win, fg_color="transparent")
        row.pack(pady=(0, 18))

        def send():
            if epoch == privacy_manager.epoch:
                answer.append(True)
            win.destroy()

        make_secondary_button(row, "本次使用本地规则", win.destroy, width=220).pack(side="left", padx=8)
        make_secondary_button(row, "仅发送以上业务字段", send, width=220).pack(side="left", padx=8)

    def _drain_ui_queue(self) -> None:
        self._display_preview()
        while not self._closing:
            try:
                epoch, on_done, res, err = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            self._pending -= 1
            if not self._pending:
                self.clear_button.configure(state="normal", text="清空会话")
            try:
                if epoch == privacy_manager.epoch:
                    on_done(res, err)

            except Exception:
                self.report_callback_exception(*sys.exc_info())

    # ==================== 6. 按需渲染循环（仅渲染当前激活页 + 队列派发） ====================

    def _start_render_loop(self) -> None:
        def _tick() -> None:
            if self._closing:
                return
            self._drain_ui_queue()
            try:
                page = self.pages.get(self.active_page_id)
                if page is not None and self.state() != "iconic":
                    page.on_render_tick()
            except Exception:
                self.report_callback_exception(*sys.exc_info())
            if not self._closing:
                self._render_after_id = self.after(10 if self.active_page_id == "downlink-asr" else 2 if self.active_page_id == "avatar-stage" else 66, _tick)

        self._render_after_id = self.after(20, _tick)

    def _on_close(self) -> None:
        self._closing = True
        self.copilot.stop()
        privacy_manager.epoch += 1
        if self._render_after_id is not None:
            try:
                self.after_cancel(self._render_after_id)
            except Exception:
                self.report_callback_exception(*sys.exc_info())
        self.destroy()


def run_desktop_app() -> None:
    app = ZhiYuLianXinApp()
    app.mainloop()
