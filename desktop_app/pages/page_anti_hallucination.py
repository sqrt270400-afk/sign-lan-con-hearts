"""
页面 7：译文校验工作台
分区 1（左）：正常 / 剂量漂移 / 否定漏译红队对抗参数输入面板
分区 2（右）：双闸门裁决横幅 + 关键实体槽位比对可视化矩阵
"""

from app.ai_services import call_anti_hallucination
from desktop_app import theme as T
from desktop_app.components import (
    BasePage,
    Notice,
    StatusPill,
    TechScrollableFrame,
    caption,
    diff_table,
    heading,
    make_primary_button,
    make_tone_button,
    set_textbox_content,
    slot,
    text_area,
    watch,
)


class AntiHallucinationPage(BasePage):
    page_id = "anti-hallucination"

    def __init__(self, master, app):
        super().__init__(master, app)
        actions, left, right = self.workspace(
            "译文校验",
            "演示工具 · 合成错误不计入业务，不发送至舞台。",
            "译文校验",
            "anti_hallucination_auditor",
            "示例检查药名、单次剂量与否定标记，不能代替人工核对。",
        )
        for name, key, tone in [
            ("正常示例", "safe", "neutral"),
            ("剂量偏差", "dose", "warning"),
            ("否定漏译", "neg", "danger"),
        ]:
            make_tone_button(actions, name, lambda k=key: self._load_preset(k), tone, width=96).pack(
                side="left", padx=4
            )
        heading(left, "待核对内容")
        self.fields = []
        for i, title in enumerate(["原文", "手语词序  ·  空格分隔", "表情标记  ·  空格分隔"]):
            slot(caption(left, title, anchor="w", text_color=T.TEXT_SECONDARY), 2 * i + 1, gap=2)
            self.fields.append(text_area(left, 2 * i + 2, editable=True, height=76))
        self.btn_audit = slot(make_primary_button(left, "开始校验", self._run_audit), 7)
        self.polarity_pill = StatusPill(heading(right, "校验结果"), "等待校验", "neutral")
        self.polarity_pill.pack(side="right")
        self.verdict = slot(Notice(right, "待校验", "选择示例，或编辑左侧内容后开始校验。"), 1)
        self.slot_scroll = slot(TechScrollableFrame(right), 2, expand=True)
        self.slot_scroll.grid_columnconfigure(0, weight=1)
        self.demo_button = slot(make_tone_button(right, "查看合成错误拦截态", self.inspect_lock), 3)
        self.demo_button.configure(state="disabled")
        self._load_preset("dose", run=False)
        for box in self.fields:
            watch(box, self.changed)

    def inspect_lock(self):
        if self.demo_button.cget("state") == "disabled":
            return
        self.app.select_view("avatar-stage", {"demo_lock": self.demo_reason})

    def changed(self):
        if getattr(self, "snapshot", None) != [box.get("1.0", "end").strip() for box in self.fields]:
            self.demo_button.configure(state="disabled")
            self.verdict.show("待复核", "内容变更，请重新核验。", "neutral")
            self.polarity_pill.set_status("尚未核验", "neutral")
            diff_table(self.slot_scroll, [])

    def _load_preset(self, kind, run=True):
        dose = "四片" if kind == "dose" else "两片"
        gloss = f"阿莫西林克拉维酸钾， 饭后口服， 一次{dose}， 青霉素过敏" + ("禁用" if kind != "neg" else "")
        nmf = "平稳 平稳 强调 " + ("否定" if kind != "neg" else "平稳")
        for box, text in zip(self.fields, ("阿莫西林克拉维酸钾，饭后口服，一次两片，青霉素过敏禁用", gloss, nmf)):
            set_textbox_content(box, text, editable=True)
        if run:
            self._run_audit()

    def _run_audit(self):
        if self.btn_audit.cget("state")=="disabled":
            self.changed()
            return
        self.demo_button.configure(state="disabled")
        src, gloss, nmf = [box.get("1.0", "end").strip() for box in self.fields]
        scene = self.app.current_scene
        if not src or not gloss or not nmf:
            self.verdict.show("待复核","请补齐原文、词序和表情标记，再开始校验。","warning")
            return

        self.snapshot = [src, gloss, nmf]

        def show(res):
            if self.snapshot != [box.get("1.0", "end").strip() for box in self.fields]:
                return
            data = res["data"]
            passed = data.get("passed") is True and not data.get("require_human_fallback")
            ok = data.get("polarity_consistent")
            self.polarity_pill.set_status(
                "否定极性一致" if ok else "请核对否定词", "success" if ok else "warning"
            )
            title = (
                "字面一致 · 未授权播放"
                if passed
                else "需人工"
                if data.get("require_human_fallback")
                else "已拦截"
            )
            lines = [data.get(key) for key in ("block_reason", "back_translation", "suggested_fix")]
            self.verdict.show(
                title,
                "\n".join(filter(None, lines)),
                "success" if passed else "danger",
            )
            self.demo_reason = data.get("block_reason") or title
            self.demo_button.configure(state="disabled" if passed else "normal")
            diff_table(self.slot_scroll, data["differences"])

        self.run_service(
            self.btn_audit, lambda: call_anti_hallucination(src, gloss.split(), nmf.split(), scene), show
        )
