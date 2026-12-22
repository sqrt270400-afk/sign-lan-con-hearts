"""
页面 10：模型设置（读写根目录 api.json）
分区 1（顶）：全局默认 Endpoint 与 API Key 配置条
分区 2（主）：6 个模型服务独立配置卡片（按需打开）+ 在线连通性测试
"""

from typing import Any, Dict, Optional

from desktop_app import fastui as ctk

from app.config_manager import get_api_config_path, load_api_config, save_desktop
from app.local_model_bridge import is_local_model_available
from app.privacy_audit import privacy_manager
from desktop_app import theme as T
from desktop_app.components import (
    BasePage,
    PageHeader,
    StatusPill,
    TechCard,
    bind_responsive_wrap,
    caption,
    make_entry,
    make_primary_button,
    make_secondary_button,
    make_tone_button,
)


class OllamaConfigPage(BasePage):
    page_id = "ollama-config"
    page_title = "模型设置"
    page_group = "系统与治理"

    def __init__(self, master, app: Any) -> None:
        super().__init__(master, app)
        self.api_config: Dict[str, Any] = load_api_config()
        self.cfg_inputs: Dict[str, Dict[str, ctk.CTkEntry]] = {}
        self.cfg_status_pills: Dict[str, StatusPill] = {}
        self.cfg_test_labels: Dict[str, ctk.CTkLabel] = {}

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # 页头
        hdr = PageHeader(
            self,
            "模型设置",
            f"同步根目录 {get_api_config_path().name} · 留空时使用本地规则，授权后可调用已配置的模型",
        )
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, T.GAP_SECTION))

        self.save_pill = StatusPill(hdr.actions, text="已同步 api.json", tone="info", mono=True)
        self.save_pill.pack(side="left", padx=(0, 8))

        make_secondary_button(
            hdr.actions, text="重新读取 api.json", width=140, height=34, command=self._reload_from_disk
        ).pack(side="left", padx=(0, 8))

        make_primary_button(
            hdr.actions,
            text="保存至根目录 api.json",
            width=172,
            height=34,
            font=T.FONT_SMALL_BOLD,
            command=self._save_to_disk,
        ).pack(side="left")

        # 分区 1：全局默认配置栏
        top_cfg = TechCard(self)
        top_cfg.grid(row=1, column=0, sticky="ew", pady=(0, T.GAP_SECTION))
        top_cfg.grid_columnconfigure(0, weight=1)
        top_cfg.grid_columnconfigure(1, weight=1)

        caption(
            top_cfg,
            "全局默认服务地址（可选，未单独配置的服务继承此项）",
            font=T.FONT_CAPTION,
            text_color=T.TEXT_MUTED,
        ).grid(row=0, column=0, sticky="w", padx=T.PAD_CARD, pady=(12, 4))
        caption(
            top_cfg,
            "默认密钥（空白保留 · 保存后绑定本机 Windows 用户）",
            font=T.FONT_CAPTION,
            text_color=T.TEXT_MUTED,
        ).grid(row=0, column=1, sticky="w", padx=T.PAD_CARD, pady=(12, 4))

        self.ent_def_ep = make_entry(
            top_cfg, height=36, mono=True, placeholder_text="例如 http://127.0.0.1:11434"
        )
        self.ent_def_ep.grid(row=1, column=0, sticky="ew", padx=(T.PAD_CARD, 8), pady=(0, 14))

        self.ent_def_key = make_entry(top_cfg, height=36, mono=True, show="•")
        self.ent_def_key.grid(row=1, column=1, sticky="ew", padx=(8, T.PAD_CARD), pady=(0, 14))

        # A single visible editor; untouched services keep their on-disk settings.
        body = ctk.CTkFrame(self)
        body.grid(row=2, column=0, sticky="nsew")
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)
        rail = TechCard(body)
        rail.grid(row=0, column=0, sticky="ns", padx=(0, 16))
        caption(rail, "选择服务", font=T.FONT_H3).pack(anchor="w", padx=18, pady=(14, 6))
        self.editor = ctk.CTkFrame(body)
        self.editor.grid(row=0, column=1, sticky="nsew")
        self.editor.grid_columnconfigure(0, weight=1)
        self.editor.grid_rowconfigure(0, weight=1)
        self._cards, self._selectors = {}, {}
        self._selected = None
        services = self.api_config.get("ai_services", {})
        for i, (sid, svc) in enumerate(services.items()):
            label = svc.get("name", sid)
            btn = make_secondary_button(
                rail, f"{i + 1:02d}     {label}", command=lambda k=sid: self._choose(k), width=196, height=43
            )
            btn.pack(fill="x", padx=12, pady=4)
            self._selectors[sid] = btn
        if services:
            self._choose(next(iter(services)))
        else:
            caption(self.editor, "未设置模型服务").grid(row=0, column=0)
        self._populate_inputs()
        for field in (self.ent_def_key, self.ent_def_ep):
            field.bind("<KeyRelease>", lambda e: self.save_pill.set_status("草稿未保存", "warning"), add="+")

    def _choose(self, sid):
        if self._selected == sid:
            return
        if sid not in self._cards:
            services = self.api_config["ai_services"]
            self._build_service_card(self.editor, list(services).index(sid), sid, services[sid])
            self._fill_service(sid)
        with ctk.present(self.editor):
            if self._selected is not None:
                self._cards[self._selected].grid_remove()
                self._selectors[self._selected].configure(fg_color=T.BG_INPUT, text_color=T.TEXT_PRIMARY)
            self._selected = sid
            self._selectors[sid].configure(fg_color=T.NAV_ACTIVE_BG, text_color=T.NAV_ACTIVE_TEXT)
            self._cards[sid].grid(row=0, column=0, sticky="nsew")

    def _build_service_card(self, parent, idx, sid, svc):
        card = self._cards[sid] = TechCard(parent)
        card.grid_columnconfigure(0, weight=1)
        card.grid_columnconfigure(1, weight=1)

        head = ctk.CTkFrame(card, fg_color="transparent")
        head.grid(row=0, column=0, columnspan=2, sticky="ew", padx=16, pady=(14, 4))
        head.grid_columnconfigure(0, weight=1)
        head.grid_columnconfigure(1, weight=0)
        raw_name = svc.get("name", sid)
        short_name = raw_name if len(raw_name) <= 20 else raw_name[:19] + "…"
        caption(head, f"服务 {idx + 1} · {short_name}", font=T.FONT_H3, anchor="w").grid(
            row=0, column=0, sticky="ew", padx=(0, 8)
        )
        pill = StatusPill(head, text="未配置", tone="warning", mono=True)
        pill.grid(row=0, column=1, sticky="e")
        self.cfg_status_pills[sid] = pill

        input_hints = ("词序和表情", "原文与场景", "原文与候选", "自述或材料", "术语与地区", "统计摘要")
        caption(
            card,
            "输入：" + (input_hints[idx] if 0 <= idx < len(input_hints) else "服务输入字段"),
            font=T.FONT_MONO_SM,
            text_color=T.ACCENT_CYAN,
            anchor="w",
        ).grid(row=1, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 4))

        purpose = svc.get("purpose", "")
        short_purpose = purpose if len(purpose) <= 72 else purpose[:72] + "…"
        lbl_purpose = caption(
            card,
            short_purpose,
            font=T.FONT_CAPTION,
            text_color=T.TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=390,
        )
        lbl_purpose.grid(row=2, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 10))
        bind_responsive_wrap(card, lbl_purpose, pad=36, min_w=240)

        self.cfg_inputs[sid] = {}
        for i, (key, label, hint) in enumerate(
            [
                ("endpoint", "服务地址", "留空继承默认地址"),
                ("model", "模型名称", "例如 qwen2.5:7b"),
                ("api_path", "接口路径", "/api/chat"),
                ("temperature", "温度", "0 到 1"),
            ]
        ):
            row, col = 3 + 2 * (i // 2), i % 2
            pad = (6, 16) if col else (16, 6)
            caption(card, label, T.FONT_CAPTION, T.TEXT_MUTED).grid(row=row, column=col, sticky="w", padx=pad)
            entry = make_entry(card, height=34, mono=True, placeholder_text=hint)
            entry.grid(row=row + 1, column=col, sticky="ew", padx=pad, pady=(2, 10))
            self.cfg_inputs[sid][key] = entry
            entry.bind("<KeyRelease>", lambda e: self.save_pill.set_status("草稿未保存", "warning"), add="+")

        # 操作按钮条
        bar = ctk.CTkFrame(card, fg_color="transparent")
        bar.grid(row=7, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 6))
        make_secondary_button(
            bar,
            text="数据与接口规范",
            width=126,
            height=30,
            font=T.FONT_CAPTION,
            command=lambda s=sid: self.app.open_ai_inspect_modal(s),
        ).pack(side="left")

        make_tone_button(
            bar,
            text="测试草稿",
            tone="info",
            width=138,
            height=30,
            font=T.FONT_CAPTION_BOLD,
            command=lambda s=sid: self._test_ollama(s),
        ).pack(side="right")

        tl = caption(
            card,
            "点击「测试草稿」探测 /api/tags",
            font=T.FONT_MONO_SM,
            text_color=T.TEXT_MUTED,
            anchor="w",
            justify="left",
            wraplength=460,
        )
        tl.grid(row=8, column=0, columnspan=2, sticky="ew", padx=16, pady=(2, 12))
        self.cfg_test_labels[sid] = tl

    # ==================== 配置同步与测试 ====================

    def _populate_inputs(self) -> None:
        self.api_config = load_api_config()
        def_ep = self.api_config.get("default_ollama_endpoint", "")
        self.ent_def_ep.delete(0, "end")
        self.ent_def_ep.insert(0, def_ep)
        self.ent_def_key.delete(0, "end")
        self.ent_def_key.configure(show="•")

        for sid in self.cfg_inputs:
            self._fill_service(sid)
        self.app.refresh_ai_status_all()

    def _fill_service(self, sid):
        fields = self.cfg_inputs[sid]
        def_ep = self.api_config.get("default_ollama_endpoint", "")
        svc = self.api_config.get("ai_services", {}).get(sid, {})
        for fk, ent in fields.items():
            ent.delete(0, "end")
            ent.insert(0, str(svc.get(fk, "")))
        ok = bool(
            ((svc.get("endpoint") or "").strip() or def_ep.strip()) and (svc.get("model") or "").strip()
        )
        if ok:
            self.cfg_status_pills[sid].set_status("模型已配置", "success")
        elif is_local_model_available(sid):
            self.cfg_status_pills[sid].set_status("权重存在 · 未试推理", "neutral")
        else:
            self.cfg_status_pills[sid].set_status("未配置", "warning")

    def _reload_from_disk(self) -> None:
        self._populate_inputs()
        self.save_pill.set_status("✓ 已重新加载", "info")

    def _save_to_disk(self):
        cfg = load_api_config()
        if cfg != self.api_config:
            self.save_pill.set_status("文件已变化，请重新读取", "warning")
            return False
        cfg["default_ollama_endpoint"] = self.ent_def_ep.get().strip()
        cfg["default_api_key"] = self.ent_def_key.get().strip() or cfg.get("default_api_key", "")
        for sid, fields in self.cfg_inputs.items():
            values = {k: field.get().strip() for k, field in fields.items()}
            try:
                temp = float(values["temperature"] or "0.2")
            except ValueError:
                temp = -1
            if not 0 <= temp <= 1:
                self.save_pill.set_status("温度须为 0 至 1", "danger")
                self._choose(sid)
                fields["temperature"].focus_set()
                return False
            values.update(temperature=temp, api_path=values["api_path"] or "/api/chat")
            cfg["ai_services"][sid].update(values)
        from urllib.parse import urlsplit

        try:
            for ep in [
                cfg["default_ollama_endpoint"],
                *[x.get("endpoint") for x in cfg["ai_services"].values()],
            ]:
                if not ep:
                    continue
                url = urlsplit(ep)
                if (
                    not url.hostname
                    or url.scheme not in ("http", "https")
                    or url.username
                    or url.query
                    or url.fragment
                ):
                    raise ValueError()
        except ValueError:
            self.save_pill.set_status("请修正地址", "danger")
            return False
        try:
            save_desktop(cfg)
        except OSError:
            self.save_pill.set_status("写入失败，请检查权限", "danger")
            return False
        privacy_manager.add_pia_log("API_CONFIG_SAVED", "已更新模型设置")
        privacy_manager.set_consent(False)
        self.app.boundary_changed()
        self.app.live_ai_modes.clear()
        self._reload_from_disk()
        self.save_pill.set_status("已保存", "success")
        self.app.refresh_privacy_all()
        return True

    def _test_ollama(self, sid: str) -> None:
        if privacy_manager.offline_mode:
            self.cfg_test_labels[sid].configure(text="离线模式下无法测试连接", text_color=T.WARNING)
            return
        import asyncio
        from urllib.parse import urlsplit

        from app.ollama_client import test_ollama_connection

        fields = self.cfg_inputs[sid]
        endpoint = fields["endpoint"].get().strip() or self.ent_def_ep.get().strip()
        model = fields["model"].get().strip()
        try:
            url = urlsplit(endpoint)
            if (
                url.scheme not in ("http", "https")
                or not url.hostname
                or url.username
                or url.query
                or url.fragment
            ):
                raise ValueError()
        except ValueError:
            self.cfg_test_labels[sid].configure(
                text="请检查草稿地址，使用 http 或 https。", text_color=T.WARNING
            )
            return
        if not privacy_manager.consent_signed:
            self.cfg_test_labels[sid].configure(text="请先打开隐私与授权。", text_color=T.WARNING)
            return
        draft = {
            "effective_endpoint": endpoint,
            "model": model,
            "effective_api_key": "",
            "api_path": fields["api_path"].get() or "/api/chat",
        }
        self.cfg_test_labels[sid].configure(text="正在探测 模型服务 /api/tags …", text_color=T.ACCENT_CYAN)

        def done(res: Optional[Dict[str, Any]], err: Optional[Exception]) -> None:
            if err or not res:
                self.cfg_test_labels[sid].configure(text="测试未完成，请检查地址后重试", text_color=T.DANGER)
                return
            ok = bool(res.get("ok"))
            self.cfg_test_labels[sid].configure(
                text=res.get("message", ""), text_color=T.SUCCESS if ok else T.WARNING
            )

        from desktop_app.components import choices

        choices(
            self.app,
            "仅测试此草稿",
            "接收方：" + url.netloc + "。仅获取模型列表，不发送业务内容或保存草稿，不代表试推理通过。",
            [
                (
                    "测试",
                    lambda: self.app.run_bg(lambda: asyncio.run(test_ollama_connection(sid, draft)), done),
                ),
                ("取消", None),
            ],
        )
