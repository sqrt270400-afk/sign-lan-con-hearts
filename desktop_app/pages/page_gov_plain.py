from app.ai_services import call_triage_policy
from desktop_app.pages.service_desk import ServiceDesk

GOV_DOCS = [
    "身份证原件",
    "医保电子凭证",
    "异地居住/转诊证明",
    "原残疾人证",
    "第二代/三代残疾人证",
    "本人社保卡/银行卡",
    "2寸白底证件照2张",
]

POLICY_PRESETS = [
    ("医保备案示例", "需要身份证和医保电子凭证。请确认是否需要异地居住证明。"),
    ("换领示例", "请核对身份证原件、原残疾人证和证件照。"),
    ("补贴示例", "请核对身份证、残疾人证及本人社保卡。"),
]


class GovPlainPage(ServiceDesk):
    page_id, page_title, scene = "gov-plain", "政务解读", "government"
    subtitle = "将办事要求转为短句，核对已带证件和待补材料。"
    brief = "示例清单供参考，办理要求以受理窗口为准。"
    boundary = "办事材料核对"
    input_title, field_name, choice_title = "办事材料与原文", "公文条款或办事指南", "点击切换：已带 / 待补 / 未知"
    choices, columns, default_selection = GOV_DOCS, 2, set()
    presets, action = POLICY_PRESETS, "整理原文与材料"
    output_title, empty_title, empty_hint = "一次性告知单", "等待生成", "核对待补材料后，可将说明转为手语。"

    def extra_fields(self, options):
        from desktop_app import fastui as ctk

        from desktop_app.components import caption, slot

        self.detail = ctk.StringVar()
        self.detail.trace_add("write", self.mark_stale)
        slot(caption(options, "地区 / 事项 / 版本 / 生效时间 / 本人或代办（可选）"), 2)
        slot(ctk.CTkEntry(options, textvariable=self.detail), 3)
        self.applicable = set(GOV_DOCS[:3])
        self.paint()

    def apply_example(self, text):
        i = [p[1] for p in self.presets].index(text)
        self.applicable = {GOV_DOCS[j] for j in [(0, 1, 2), (0, 3, 6), (0, 4, 5)][i]}
        self.selected.intersection_update(self.applicable)
        self.missing.intersection_update(self.applicable)
        self.detail.set("")
        self.paint()
        super().apply_example(text)
        self.banner.show("事项示例已切换", "仅保留通用材料的状态。清单不是正式要求。", "warning")

    def request(self, text, docs, level):
        return call_triage_policy("gov_policy", text, [], 0, docs)

    _run_gov_plain = ServiceDesk.generate
