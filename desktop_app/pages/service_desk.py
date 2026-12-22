"""Shared input, selection, response and handoff for both service desks."""

from desktop_app import fastui as ctk

from desktop_app import theme as T
from desktop_app.components import (
    BasePage,
    Notice,
    StatusPill,
    TechInset,
    caption,
    heading,
    large,
    make_primary_button,
    make_secondary_button,
    set_textbox_content,
    slot,
    stale,
    text_area,
    watch,
)


class ServiceDesk(BasePage):
    page_group = "场景助手"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.last_plain_script = ""
        self.result_for = None
        self.handoff = {}
        self.missing = set()
        self.applicable = set()
        self.example = False
        self._applying_example = False
        self.selected = set(self.default_selection)
        actions, left, right = self.workspace(
            self.page_title, self.subtitle, "场景助手", "triage_policy_copilot", self.brief, split=(11, 13)
        )
        StatusPill(actions, self.boundary).pack()
        heading(left, self.input_title)
        options = slot(TechInset(left), 1)
        options.grid_columnconfigure(0, weight=1)
        self.count = caption(options, "", T.FONT_SMALL_BOLD, T.ACCENT_CYAN)
        self.count.grid(row=0, column=0, padx=14, pady=(8, 0), sticky="w")
        grid = slot(ctk.CTkFrame(options, fg_color="transparent"), 1, pad=10)
        self.buttons = {}
        for i, name in enumerate(self.choices):
            row, col = divmod(i, self.columns)
            grid.grid_columnconfigure(col, weight=1, uniform="choice")
            btn = make_secondary_button(grid, name, lambda key=name: self.toggle(key), width=80, height=38)
            btn.grid(row=row, column=col, sticky="ew", padx=4, pady=4)
            self.buttons[name] = btn
        self.paint()
        self.extra_fields(options)
        presets = slot(ctk.CTkFrame(left, fg_color="transparent"), 2)
        for i, (name, *args) in enumerate(self.presets):
            presets.grid_columnconfigure(i, weight=1, uniform="example")
            make_secondary_button(
                presets, name, lambda a=args: self.apply_example(*a), font=T.FONT_CAPTION, width=90
            ).grid(row=0, column=i, sticky="ew", padx=3)
        slot(caption(left, self.field_name, text_color=T.TEXT_SECONDARY, anchor="w"), 1, gap=3)
        self.input = text_area(left, 4, "", editable=True)
        watch(self.input, self.mark_stale)
        self.btn_run = slot(make_primary_button(left, self.action, self.generate, height=42), 5)
        self.input.grid_configure(row=2)
        left.grid_rowconfigure(4, weight=0)
        left.grid_rowconfigure(2, weight=1)
        self.btn_run.grid_configure(row=3)
        options.grid_configure(row=4)
        presets.grid_configure(row=5)
        head = heading(right, self.output_title)
        make_secondary_button(head, "转为手语", self._send_to_downlink, width=116).pack(side="right")
        make_secondary_button(head, "大字", lambda: large(app, self.txt_output.get("1.0", "end")), width=74).pack(
            side="right", padx=5
        )
        self.banner = slot(Notice(right, self.empty_title, self.empty_hint), 1)
        self.checklist = slot(ctk.CTkFrame(right, fg_color="transparent", height=1), 2, gap=6)
        self.txt_output = text_area(right, 3, "这里将逐句列出转交全文和来源。", height=176)

    def extra_fields(self, options):
        """Add any scene-specific controls."""

    def toggle(self, name):
        if self.scene == "government":
            if name in self.selected:
                self.selected.remove(name)
                self.missing.add(name)
            elif name in self.missing:
                self.missing.remove(name)
            else:
                self.selected.add(name)
        else:
            if name in ("没有疼痛", "不确定"):
                self.selected.intersection_update({name})
            else:
                self.selected.difference_update({"没有疼痛", "不确定"})
            self.selected.symmetric_difference_update({name})
            if name in ("没有疼痛", "不确定"):
                self.sl_pain.set(0 if name == "没有疼痛" and name in self.selected else -1)
                self._on_vas_change(self.sl_pain.get())
        self.mark_stale()
        self.paint()

    def paint(self):
        self.count.configure(text=f"{self.choice_title}   ·   已选 {len(self.selected)} 项")
        for name, button in self.buttons.items():
            if self.scene == "government" and name not in self.applicable:
                button.grid_remove()
                continue
            button.grid()
            on = name in self.selected
            button.configure(
                text=(
                    "已带 "
                    if on and self.scene == "government"
                    else "✓ "
                    if on
                    else "待补 "
                    if name in self.missing
                    else ""
                )
                + name,
                fg_color=T.NAV_ACTIVE_BG if on else T.BG_CARD,
                border_color=T.ACCENT_CYAN if on else T.BORDER_DEFAULT,
                text_color=T.NAV_ACTIVE_TEXT if on else T.TEXT_SECONDARY,
            )

    def mark_stale(self, *_):
        if not self._applying_example:
            self.example = False
        if self.result_for and (self.snapshot() != self.result_for or self.app.current_scene != self.scene):
            self.result_for = None
            self.banner.show("旧结果已过期", "请重新生成，或明确选择只传原文。", "warning")
            self.app.invalidate()

    def on_enter(self, payload=None):
        self.app.set_scene(self.scene)
        if payload and payload.get("prefill_text"):
            self.selected.clear()
            self.missing.clear()
            self.detail.set("")
            self.example = False
            self.paint()
            if self.scene == "hospital":
                self.sl_pain.set(-1)
                self._on_vas_change(-1)
                self.detail.set("")
            set_textbox_content(self.input, payload["prefill_text"], editable=True)
            self.mark_stale()

    def apply_example(self, text):
        self._applying_example = True
        try:
            self.example = True
            self.result_for = None
            self.app.invalidate()
            set_textbox_content(self.input, text, editable=True)
            self.banner.show("示例已填入", "仅演示，未核实指南。请核对后再生成。", "neutral")
        finally:
            self._applying_example = False

    def snapshot(self):
        return (
            self.input.get("1.0", "end").strip(),
            [x for x in self.choices if x in self.selected],
            self.level(),
            tuple(sorted(self.missing)),
            self.detail.get(),
            tuple(sorted(self.applicable)),
        )

    def level(self):
        return -1

    def generate(self):
        current = self.snapshot()
        text, selected, level, missing, detail, items = current
        hospital = self.scene == "hospital"
        if not text and not selected and not items and not detail and level < 0:
            self.banner.show("等待输入", "可跳过选项，直接输入原文。", "neutral")
            return

        def show(res):
            if current != self.snapshot():
                self.banner.show("输入已变化", "请重新生成后再核对。", "warning")
                return
            d = res["data"]
            source = d.get("handoff", {}).copy()
            script = list(source.get("sentences") or d.get("plain_sign_script", []))
            extras = []
            if selected:
                extras.append(("部位或感受：" if hospital else "已带：") + "、".join(selected))
            if detail:
                extras.append(detail)
            if hospital and level >= 0:
                extras.append(f"疼痛程度：{level}/10")
            if not hospital:
                if missing:
                    extras.append("待补：" + "、".join(missing))
                unknown = set(items) - set(selected) - set(missing)
                if unknown and not text:
                    extras.append("待确认：" + "、".join(sorted(unknown)))
            original = "".join(script)
            self.last_plain_script = "\n".join([x for x in [original, *extras] if x])
            if not self.last_plain_script:
                return
            self.handoff = dict(source, full=self.last_plain_script, extras=extras, example=self.example,
                missing=list(missing), unconfirmed=[] if hospital else sorted(unknown),
                detail=detail, pain_level=level if hospital and level >= 0 else None)
            self.result_for = current
            self.banner.show(
                "示例整理 · 非正式指南"
                if self.example
                else "本人自述 · 待医护核对"
                if hospital
                else "按输入整理 · 待窗口核对",
                d.get("floor_guide", "请现场确认"),
                "warning",
            )
            lines = ["将转交的全文", self.last_plain_script, "\n来源与限制（不加入原文）"]
            for i, sentence in enumerate(script, 1):
                kind = (
                    "本人输入"
                    if hospital
                    else (
                        "条件适用"
                        if any(x in sentence for x in ("如果", "若", "代办", "当", "仅限"))
                        else "非必需"
                        if "不需要" in sentence
                        else "任选"
                        if "任选" in sentence
                        else "要求"
                        if any(x in sentence for x in ("必须", "需", "应当"))
                        else "原文未说明"
                    )
                )
                lines.append(f"原句 {i} · {kind}：{sentence}")
            if not hospital:
                for label, values in [("已带", selected), ("待补", missing), ("待确认", sorted(unknown))]:
                    lines.append(label + "：" + ("、".join(values) or "无填报"))
                lines.append("请窗口核实材料是否适用于本次办理。")
            set_textbox_content(self.txt_output, "\n".join(lines))

        self.run_service(self.btn_run, lambda: self.request(text, selected, level), show)

    def _send_to_downlink(self):
        current = self.snapshot()

        def send(raw=False):
            self.app.set_scene(self.scene)
            text = current[0] if raw else self.last_plain_script
            if text:
                self.app.select_view(
                    "downlink-asr",
                    payload={
                        "spoken_text": text,
                        "auto_run": True,
                        "handoff": {"original": text} if raw else self.handoff,
                    },
                )

        if self.result_for != current:
            return stale(self.app, self.generate, lambda: send(True))
        send()
