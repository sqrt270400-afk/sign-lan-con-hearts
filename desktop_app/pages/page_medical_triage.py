from desktop_app import fastui as ctk

from app.ai_services import call_triage_policy
from desktop_app import theme as T
from desktop_app.components import StatusPill, slot
from desktop_app.pages.service_desk import ServiceDesk

PAIN_PARTS = ["头部", "咽喉", "胸部", "腹部", "腰背", "四肢关节", "其他部位", "没有疼痛", "不确定"]

SYMPTOM_PRESETS = [
    ("胸闷发烧两天", {"胸部"}, 6, "我胸口闷、发烧两天了，请问应该挂哪个科室？"),
    ("上腹胃痛反酸", {"腹部"}, 5, "饭后胃痛反酸三天，有时恶心，请问看什么科？"),
    ("脚踝扭伤肿痛", {"四肢关节"}, 7, "下楼梯踩空扭伤右脚踝，现在肿胀疼痛不敢着地。"),
]


class MedicalTriagePage(ServiceDesk):
    page_id, page_title, scene = "medical-triage", "医院导诊", "hospital"
    subtitle = "选择不适部位和疼痛程度，可跳过；下方可填侧别与持续时间。"
    brief = "侧别与持续时间可填入部位下方。未连接院内导航。"
    boundary = "辅助沟通 · 不替代诊断"
    input_title, field_name, choice_title = "症状与主诉", "症状描述", "疼痛部位（可多选）"
    choices, columns, default_selection = PAIN_PARTS, 3, set()
    presets, action = SYMPTOM_PRESETS, "生成导诊参考"
    output_title, empty_title, empty_hint = "导诊参考", "等待生成", "请核对自述；需要帮助时按 F1。"

    def extra_fields(self, options):
        bar = slot(ctk.CTkFrame(options, fg_color="transparent"), 2)
        self.vas_pill = StatusPill(bar, "")
        self.vas_pill.pack(side="left", padx=(0, 12))
        self.sl_pain = ctk.CTkSlider(
            bar,
            from_=-1,
            to=10,
            number_of_steps=11,
            width=90,
            fg_color=T.BORDER_SECONDARY,
            button_hover_color=T.TEXT_PRIMARY,
            command=self._on_vas_change,
        )
        self.sl_pain.pack(side="left", fill="x", expand=True)
        from desktop_app.components import keyboard_slider

        keyboard_slider(self.sl_pain, self._on_vas_change, 1)
        self.sl_pain.set(-1)
        self._on_vas_change(-1)
        self.detail = ctk.StringVar()
        slot(ctk.CTkEntry(options, textvariable=self.detail, placeholder_text="左/右侧、持续时间（可跳过）"), 3)
        self.detail.trace_add("write", self.mark_stale)

    def level(self):
        return round(self.sl_pain.get())

    def _on_vas_change(self, val: float) -> None:
        lv = int(round(val))
        self.mark_stale()
        if lv < 0:
            self.vas_pill.set_status("疼痛程度 · 未填", "neutral")
            self.sl_pain.configure(progress_color=T.BORDER_DEFAULT, button_color=T.TEXT_MUTED)
            return
        if lv > 0:
            self.selected.difference_update({"没有疼痛", "不确定"})
            self.paint()
        if lv == 0:
            tone, desc, col = "success", "无痛", T.SUCCESS
        elif lv <= 3:
            tone, desc, col = "success", "轻度", T.SUCCESS
        elif lv <= 6:
            tone, desc, col = "warning", "中度", T.WARNING
        else:
            tone, desc, col = "danger", "重度", T.DANGER
        self.vas_pill.set_status(f"疼痛程度 {lv} / 10 · {desc}", tone)
        self.sl_pain.configure(progress_color=col, button_color=col)

    def apply_example(self, parts, vas, text):
        self.detail.set("")
        self.selected = set(parts)
        self.paint()
        self.sl_pain.set(vas)
        self._on_vas_change(vas)
        super().apply_example(text)

    def request(self, text, parts, level):
        return call_triage_policy("hospital_triage", text, parts, level, [])

    _run_triage = ServiceDesk.generate
