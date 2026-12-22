"""Independent permission, dialogue and file-extension summaries."""

from app.ai_services import call_privacy_pia
from app.privacy_audit import privacy_manager as pm
from desktop_app.components import (
    BasePage,
    Notice,
    heading,
    make_primary_button,
    make_secondary_button,
    set_textbox_content,
    slot,
    text_area,
)


class PrivacyAuditPage(BasePage):
    page_id = "privacy-audit"

    def __init__(self, master, app):
        super().__init__(master, app)
        actions, left, right = self.workspace(
            "隐私与接待",
            "仅在本次运行中记录事件，不记录对话原文。",
            "接待检查",
            "privacy_pia_compliance_ai",
            "扫描、授权和人工协助分别判断，不出具合规证明。",
        )
        make_secondary_button(actions, "管理本次运行词库", lambda: app.select_view("dialect-studio")).pack()
        heading(left, "本次接待")
        self.permission = slot(Notice(left, "外部处理", ""), 1)
        self.review = slot(Notice(left, "人工协助", ""), 2)
        self.pia = slot(make_primary_button(left, "复查接待状态", self._run_pia), 3)
        slot(make_secondary_button(left, "隐私与授权", app.open_consent_modal), 4)
        slot(make_secondary_button(left, "清空或结束接待", app.prompt_clear), 5)
        heading(right, "程序目录 · 仅按扩展名统计")
        self._scanning = False
        self.files = slot(Notice(right, "未扫描", ""), 1)
        self.scan = slot(make_secondary_button(right, "扫描程序目录", self.start), 2)
        heading(right, "最近事件 · 退出后不保存", 3)
        self.events = text_area(right, 4, height=142)

    def start(self):
        if self._scanning:
            return
        self._scanning = True
        self.scan.configure(state="disabled", text="扫描中，可切换页面")

        def done(result, err):
            self._scanning = False
            self.scan.configure(state="normal", text="重新扫描")
            if err:
                self.files.show("读取失败", "检查目录权限后重试", "danger")
            else:
                pm.scan = result
                self.app.refresh_privacy_all()

        self.app.run_bg(pm.scan_disk_zero_media, done)

    def _run_pia(self):
        self.run_service(self.pia, lambda: call_privacy_pia(), lambda res: self.app.refresh_privacy_all())

    def on_privacy_updated(self, s):
        d = s["disk_audit"]
        if not self._scanning:
            self.scan.configure(state="normal", text="扫描程序目录" if d["verified_at"] == "未扫描" else "重新扫描")
        self.files.show(
            d["scanned_root"] + "   " + d["verified_at"],
            f"检查 {d['scanned_files']} 个文件 · 跳过 {d['skipped']} 项 · 失败 {d['failed']} 项\n"
            f"视频 {d['raw_video_count']}   图片 {d['raw_face_image_count']}   音频 {d['raw_audio_count']}\n"
            "不含构建目录与内置插画。图片不一定是人脸；未检出不代表无留存。",
            "neutral",
        )
        self.permission.show(
            "外发：" + ("允许" if pm.consent_signed and not pm.offline_mode else "禁止"),
            pm.choice + " · 未启用摄像头或麦克风。已发出的内容无法收回。",
            "neutral",
        )
        self.review.show(
            "请现场人员协助" if pm.human else "未触发强制人工复核",
            ("高风险表达或连续核验失败。" if pm.human else "")
            + f"连续失败 {pm.consecutive_validation_failures} 次 · {self.app.help_state}。",
            "warning" if pm.human else "neutral",
        )
        set_textbox_content(
            self.events, "\n".join(x["timestamp"] + "   " + x["detail"] for x in s["pia_logs"]) or "暂无事件"
        )
