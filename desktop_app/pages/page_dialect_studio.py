import tkinter as tk
from copy import deepcopy

from desktop_app import fastui as ctk

from app.ai_services import call_dialect_adapt
from app.domain_data import DIALECT_REGISTRY
from desktop_app import theme as T
from desktop_app.components import (
    BasePage,
    Notice,
    StatusPill,
    TechScrollableFrame,
    caption,
    heading,
    make_entry,
    make_primary_button,
    make_secondary_button,
    set_textbox_content,
    slot,
    text_area,
)

REGION_OPTIONS = [
    "华南 / 粤语区自然手语",
    "华东 / 上海南部方言",
    "华北 / 烟台北部方言",
    "西南 / 川渝地方手语",
    "医院专科自定义词库",
]


class DialectStudioPage(BasePage):
    page_id = "dialect-studio"

    def __init__(self, master, app):
        super().__init__(master, app)
        actions, left, right = self.workspace(
            "方言工坊",
            "记录地方手语与专科词汇，查看标准词序映射。",
            "方言适配",
            "dialect_fewshot_adapter",
            "仅整理文字映射，不读样本、不训练。请勿登记私人对话。",
        )
        StatusPill(actions, "本次运行有效").pack()
        heading(left, "新增词条")
        slot(caption(left, "词条名称", anchor="w"), 1, gap=2)
        self.ent_term = slot(make_entry(left), 2)
        self.proposal = None
        self.undo = None
        self.editing = None
        row = slot(ctk.CTkFrame(left, fg_color="transparent"), 3)
        row.grid_columnconfigure(0, weight=1)
        for i, title in enumerate(("所属片区", "填报样本数 5–16")):
            caption(row, title).grid(row=0, column=i, sticky="w", pady=(0, 3))
        self.opt_region = ctk.CTkOptionMenu(
            row,
            values=REGION_OPTIONS,
            height=36,
            fg_color=T.BG_INPUT,
            button_color=T.BORDER_SECONDARY,
            button_hover_color=T.BG_HOVER,
            text_color=T.TEXT_PRIMARY,
            font=T.FONT_SMALL,
        )
        self.opt_region.grid(row=1, column=0, sticky="ew", padx=(0, 12))
        self.ent_samples = make_entry(row, width=126)
        self.ent_samples.insert(0, "5")
        self.ent_samples.grid(row=1, column=1)
        slot(caption(left, "动作描述及来源（仅作预览，不保存原始描述）", anchor="w"), 4, gap=2)
        self.txt_desc = text_area(left, 5, "", editable=True, height=76)
        self.btn_adapt = slot(make_primary_button(left, "预览映射草案", self._run_adapt), 6)
        self.txt_out = text_area(left, 7, "先预览，再登记。结束接待将移除自建词条。", mono=True, height=96)
        self.count = StatusPill(heading(right, "方言词库"), "")
        self.count.pack(side="right")
        self.registry = slot(TechScrollableFrame(right), 1, expand=True)
        row = slot(ctk.CTkFrame(left, fg_color="transparent"), 8)
        make_secondary_button(row, "确认登记", self.confirm).pack(side="left")
        make_secondary_button(row, "撤销更改", self.restore).pack(side="right")
        tk.Frame.configure(self.opt_region, takefocus=True)
        for key, direction in (("Left", -1), ("Right", 1)):
            tk.Frame.bind(
                self.opt_region,
                "<" + key + ">",
                lambda e, d=direction: self.opt_region.set(
                    REGION_OPTIONS[(REGION_OPTIONS.index(self.opt_region.get()) + d) % len(REGION_OPTIONS)]
                ),
            )
        self._render_registry(DIALECT_REGISTRY)

    def _render_registry(self, items):
        self.count.set_status(f"{len(items)} 条")
        for w in self.registry.winfo_children():
            w.destroy()
        for item in items:
            detail = f"映射草案：{item['canonical_gloss']}\n{item['region_dialect']}  ·  填报 {item['sample_count']} 份\n{item['method']} · {item['status']}"
            Notice(self.registry, item["term_name"], detail).pack(fill="x", pady=4)

            if not item["id"].startswith("dl_"):
                bar = ctk.CTkFrame(self.registry, fg_color="transparent")
                bar.pack()
                for label, fn in [("编辑", self.edit), ("删除", self.remove), ("标记已核对", self.review)]:
                    make_secondary_button(bar, label, lambda x=item, f=fn: f(x), width=118).pack(
                        side="left", padx=4
                    )

    def refresh(self):
        self.app.invalidate()
        self.proposal = None
        self.editing = None
        self._render_registry(DIALECT_REGISTRY)

    def edit(self, item):
        self.editing = item["id"]
        self.proposal = None
        self.ent_term.delete(0, "end")
        self.ent_term.insert(0, item["term_name"])
        self.opt_region.set(item["region_dialect"])
        self.ent_samples.delete(0, "end")
        self.ent_samples.insert(0, str(item["sample_count"]))
        set_textbox_content(self.txt_out, "编辑后请再次预览。")

    def remove(self, item):
        self.undo = deepcopy(DIALECT_REGISTRY)
        DIALECT_REGISTRY.remove(item)
        self.refresh()

    def review(self, item):
        self.undo = deepcopy(DIALECT_REGISTRY)
        item["status"] = "文字已核对 · 动作未验证"
        self.refresh()

    def restore(self):
        if self.undo is not None:
            DIALECT_REGISTRY[:] = self.undo
            self.undo = None
            self.refresh()

    def snapshot(self):
        return (
            self.ent_term.get().strip(),
            self.opt_region.get(),
            self.ent_samples.get().strip(),
            self.txt_desc.get("1.0", "end").strip(),
            self.editing,
        )

    def confirm(self):
        if not self.proposal or self.proposal[0] != self.snapshot():
            set_textbox_content(self.txt_out, "请先预览当前输入。")
            return
        item = self.proposal[1]
        if any(
            x["term_name"] == item["term_name"]
            and x["region_dialect"] == item["region_dialect"]
            and x["id"] != self.editing
            for x in DIALECT_REGISTRY
        ):
            set_textbox_content(self.txt_out, "相同地区已有同名词条，请选择编辑。")
            return
        self.undo = deepcopy(DIALECT_REGISTRY)
        DIALECT_REGISTRY[:] = [x for x in DIALECT_REGISTRY if x["id"] != self.editing]
        item["registered"] = True
        DIALECT_REGISTRY.insert(0, item)
        self.refresh()
        set_textbox_content(self.txt_out, "已登记文字映射，尚未校验手势。")

    def _run_adapt(self):
        snap = self.snapshot()
        term, region = self.ent_term.get().strip(), self.opt_region.get()
        value = self.ent_samples.get().strip()
        if not term or not value.isdecimal() or len(value) > 2 or not 5 <= int(value) <= 16:
            set_textbox_content(self.txt_out, "请填写词条名称，并输入 5 到 16 之间的整数。")
            return
        desc = self.txt_desc.get("1.0", "end").strip()

        def show(res):
            if snap != self.snapshot():
                set_textbox_content(self.txt_out, "草案已过期，请重新预览。")
                return
            self.proposal = (snap, res["registered_entry"])
            set_textbox_content(self.txt_out, region + " · " + term + "\n" + res["data"]["prototype_summary"])

        self.run_service(self.btn_adapt, lambda: call_dialect_adapt(term, region, int(value), desc), show)
