"""
页面 2：上行手语识别与微表情解码
分区 1（左）：女性数字人 + 微表情大画布与四通道滑块
分区 2（右）：同手势异表情对比测试预设 + Gloss 输入与句法极性解码结果面板
"""

from typing import Any, Dict, Optional

from desktop_app import fastui as ctk

from app.ai_services import call_sign_nmf_decode
from app.domain_data import UPLINK_DEMO_PRESETS
from desktop_app import theme as T
from desktop_app.canvas_widgets import SkeletonNmfCanvas
from desktop_app.components import (
    BasePage,
    Notice,
    StatusPill,
    TechInset,
    caption,
    heading,
    keyboard_slider,
    large,
    make_entry,
    make_primary_button,
    make_secondary_button,
    scene_switch,
    set_textbox_content,
    slot,
    stale,
    text_area,
)


class UplinkSignPage(BasePage):
    page_id = "uplink-sign"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.last_normalized_text = ""
        self.decoded_for = None
        actions, left, right = self.workspace(
            "手语转文字",
            "示例 / 手动输入词序 · 视频与摄像头可在网页识别",
            "上行解码",
            "sign_nmf_translator",
            "根据所选示例和滑块推演 · 不代表采集结果",
            split=(13, 10),
        )
        self.scene_seg = scene_switch(actions, self._on_scene_change)

        def open_web():
            import sys
            import subprocess
            from app.config_manager import get_runtime_root
            root = get_runtime_root()
            cmd = [sys.executable]
            if not getattr(sys, "frozen", False):
                cmd.extend(["-B", str(root / "launcher.py")])
            subprocess.Popen([*cmd, "--web"], cwd=root)

        make_secondary_button(actions, "视频 / 摄像头", open_web, width=114).pack(side="right", padx=8)
        StatusPill(heading(left, "动作与表情波形"), "女性数字人 · 示意").pack(side="right")
        self.skeleton_canvas = slot(SkeletonNmfCanvas(left, height=276), 1, expand=True)
        # 底部四通道 NMF 微表情调节凹槽
        nmf_inset = TechInset(left)
        nmf_inset.grid(row=2, column=0, sticky="ew", padx=T.PAD_CARD, pady=(0, T.PAD_CARD))
        nmf_inset.grid_columnconfigure(0, weight=1)
        nmf_inset.grid_columnconfigure(1, weight=1)

        caption(
            nmf_inset,
            "拖动滑块调整表情强度，再点击「转为文字」",
            font=T.FONT_CAPTION,
            text_color=T.TEXT_MUTED,
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="ew", padx=14, pady=(10, 4))

        self.nod = 0
        self.nmf_sliders: Dict[str, ctk.CTkSlider] = {}
        self.nmf_val_labels: Dict[str, ctk.CTkLabel] = {}
        nmf_defs = [
            ("brow_raise", "扬眉 · 疑问", 0.12, T.ACCENT_CYAN),
            ("brow_furrow", "皱眉 · 强调", 0.08, T.WARNING),
            ("head_shake", "摇头 · 否定", 0.05, T.DANGER),
            ("lip_tension", "唇动 · 急切", 0.22, T.SUCCESS),
        ]
        for idx, (key, label, init_v, color) in enumerate(nmf_defs):
            cell = ctk.CTkFrame(nmf_inset, fg_color="transparent")
            cell.grid(row=1 + idx // 2, column=idx % 2, sticky="ew", padx=14, pady=6)
            cell.grid_columnconfigure(1, weight=1)
            caption(cell, label, text_color=T.TEXT_SECONDARY, width=76, anchor="w").grid(row=0, column=0)
            sl = ctk.CTkSlider(
                cell,
                from_=0.0,
                to=1.0,
                width=90,
                number_of_steps=100,
                height=16,
                fg_color=T.BORDER_SECONDARY,
                progress_color=color,
                button_color=color,
                button_hover_color=T.TEXT_PRIMARY,
                command=lambda val, k=key: self._on_nmf_slide(k, val),
            )
            keyboard_slider(sl, lambda val, k=key: self._on_nmf_slide(k, val))
            sl.set(init_v)
            sl.grid(row=0, column=1, sticky="ew", padx=8)
            vl = caption(cell, f"{init_v:.2f}", font=T.FONT_MONO_SM_BOLD, text_color=color, width=38)
            vl.grid(row=0, column=2)
            self.nmf_sliders[key] = sl
            self.nmf_val_labels[key] = vl

        row = slot(ctk.CTkFrame(left, fg_color="transparent"), 3)
        make_secondary_button(row, "暂停 / 继续波形", self.freeze).pack(side="left")
        make_secondary_button(row, "重置", self.reset_wave, width=80).pack(side="left", padx=5)
        make_secondary_button(row, "收起 / 展开", self.fold, width=100).pack(side="left")
        slot(
            caption(
                left,
                "同词序：降压药 / 我 / 吃 / 过\n平静：肯否待确认    ｜    扬眉摇头：可能是否定疑问",
                justify="left",
            ),
            4,
        )
        self.polarity_pill = StatusPill(heading(right, "词序输入与候选"), "待解码", "neutral")
        self.polarity_pill.pack(side="right")
        presets = slot(ctk.CTkFrame(right, fg_color="transparent"), 1)
        # The editable result should not be pushed below all examples.
        presets.grid_configure(row=9)
        for preset in UPLINK_DEMO_PRESETS:
            make_secondary_button(
                presets, preset["label"], lambda p=preset: self._apply_preset(p), anchor="w"
            ).pack(fill="x", pady=3)
        slot(caption(right, "手语词序  ·  空格分隔", anchor="w", text_color=T.TEXT_SECONDARY), 2, gap=3)
        row = slot(ctk.CTkFrame(right, fg_color="transparent"), 3)
        self.ent_gloss = make_entry(row, height=38)
        self.words = ctk.StringVar(value="你好")
        self.ent_gloss.configure(textvariable=self.words)
        self.ent_gloss.bind("<KeyRelease>", lambda e: setattr(self, "nod", 0), add="+")
        self.words.trace_add("write", self.mark_stale)
        self.ent_gloss.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.btn_decode = make_primary_button(row, "转为文字", self._run_decode, width=106)
        self.btn_decode.pack(side="right")
        self.result = slot(Notice(right, "等待解码", "选择上方示例或输入手语词序。"), 4, expand=True)
        slot(caption(right, "示例体验 · 仅填入词序和滑块", anchor="w"), 8)
        self.output = text_area(right, 5, "", editable=True, height=86)
        self.output.configure(font=(T.FONT_FAMILY_ZH, 22))
        self.options = slot(ctk.CTkFrame(right, fg_color="transparent", height=1), 6)
        row = slot(ctk.CTkFrame(right, fg_color="transparent"), 7)
        make_secondary_button(row, "给对方看", lambda: large(app, self.output.get("1.0", "end"))).pack(
            side="left"
        )
        make_secondary_button(row, "确认并转交", self._send_to_assistant).pack(side="right")

    def mark_stale(self, *_):
        if self.decoded_for is not None:
            self.decoded_for = None
            self.result.show("旧译文已过期", "输入变化，请重新生成。", "warning")
            self.polarity_pill.set_status("已过期", "warning")
            self.app.invalidate()

    def freeze(self):
        self.skeleton_canvas.paused = not getattr(self.skeleton_canvas, "paused", False)

    def reset_wave(self):
        c = self.skeleton_canvas
        c.history = {k: [v] * 90 for k, v in c.nmf.items()}
        c.paused = False

    def fold(self):
        c = self.skeleton_canvas
        if c.winfo_ismapped():
            c.grid_remove()
        else:
            c.grid()

    def on_enter(self, payload: Optional[Dict[str, Any]] = None) -> None:
        self.scene_seg.set("医院就医窗口" if self.app.current_scene == "hospital" else "政务办事大厅")

    def on_render_tick(self) -> None:
        if self.skeleton_canvas.winfo_ismapped():
            self.skeleton_canvas.render_frame()

    def _on_scene_change(self, val: str) -> None:
        self.app.set_scene("hospital" if "医院" in val else "government")

    def _on_nmf_slide(self, key: str, val: float) -> None:
        if key == "head_shake" and float(val) >= 0.55:
            self.nod = 0
        self.mark_stale()
        self.nmf_val_labels[key].configure(text=f"{val:.2f}")
        self.skeleton_canvas.set_nmf({key: float(val)})

    def _apply_preset(self, preset: Dict[str, Any]) -> None:
        scene = preset.get("scene", "hospital")
        self.app.set_scene(scene)
        self.scene_seg.set("医院就医窗口" if scene == "hospital" else "政务办事大厅")
        self.ent_gloss.delete(0, "end")
        self.ent_gloss.insert(0, " ".join(preset["gloss_sequence"]))
        for k in ("brow_raise", "brow_furrow", "head_shake", "lip_tension"):
            v = float(preset["nmf_features"].get(k, 0.1))
            self.nmf_sliders[k].set(v)
            self.nmf_val_labels[k].configure(text=f"{v:.2f}")
            self.skeleton_canvas.set_nmf({k: v})
        self.nod = preset["nmf_features"].get("head_nod", 0)
        self.result.show("示例已填入", "请选择转为文字。", "neutral")

    def snapshot(self):
        return (
            self.ent_gloss.get().strip(),
            {**{k: slider.get() for k, slider in self.nmf_sliders.items()}, "head_nod": self.nod},
            self.app.current_scene,
        )

    def _run_decode(self):
        text, nmf, scene = self.snapshot()
        if not text:
            self.result.show("请输入手语词序", "也可以选择上方示例。", "warning")
            return

        def show(res):
            if self.snapshot() != (text, nmf, scene):
                self.result.show("输入已变化", "请重新解码。", "warning")
                return
            data = res["data"]
            self.last_normalized_text = data.get("normalized_chinese", "")
            self.decoded_for = (text, nmf, scene)
            self.polarity_pill.set_status("肯否待确认", "warning")
            self.result.show("候选译文 · 可编辑", data["explanation"], "neutral")
            set_textbox_content(self.output, self.last_normalized_text, True)
            for w in self.options.winfo_children():
                w.destroy()
            for x in [*data["candidates"], "不确定"]:
                make_secondary_button(
                    self.options,
                    x if len(x) < 10 else ("请再确认" if x.startswith("请再确认") else "选用原词序"),
                    lambda t=x: set_textbox_content(self.output, t, True),
                    width=86,
                ).pack(side="left", expand=True, fill="x")

        self.run_service(self.btn_decode, lambda: call_sign_nmf_decode(text.split(), nmf, scene), show)

    def _send_to_assistant(self):
        current = self.snapshot()
        target = "medical-triage" if current[2] == "hospital" else "gov-plain"

        def send(text):
            if text:
                self.app.select_view(target, payload={"prefill_text": text})

        if current != self.decoded_for:
            return stale(self.app, self._run_decode, lambda: send(current[0]))
        send(self.output.get("1.0", "end").strip())
