"""Start with a conversation; keep technical status secondary."""

from desktop_app import fastui as ctk
import time
import math
from PIL import Image, ImageTk, ImageDraw, ImageChops

from app.config_manager import get_bundle_root
from desktop_app import theme as T
from desktop_app.components import (
    BasePage,
    TechCard,
    keyable,
    large,
    make_primary_button,
    make_secondary_button,
)

SCENES = [
    ("medical-triage", "\ue95e", "医院导诊", "标记疼痛部位，整理就诊主诉", T.NAV_ACTIVE_BG, T.ACCENT_CYAN),
    ("gov-plain", "\ue7c3", "政务解读", "把办事要求转成易读清单", T.NAV_ACTIVE_BG, T.ACCENT_CYAN),
    ("avatar-stage", "\ue77b", "动作示例", "查看字幕和姿态示意", T.NAV_ACTIVE_BG, T.ACCENT_CYAN),
]
TOOLS = [
    ("anti-hallucination", "译文校验", "检查数字、否定词与关键术语"),
    ("dialect-studio", "方言工坊", "管理地方手语样本"),
    ("privacy-audit", "隐私审计", "查看媒体扫描与会话记录"),
    ("ollama-config", "模型设置", "管理模型服务"),
]


def label(parent, text, size=14, ink=T.TEXT_PRIMARY, bold=False, family=T.FONT_FAMILY_ZH, **kw):
    font = (family, size, "bold" if bold else "normal")
    return ctk.CTkLabel(parent, text=text, text_color=ink, font=font, **kw)


class OverviewPage(BasePage):
    page_id = "overview"
    page_title = "首页"
    page_group = "工作台"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.hero = ctk.CTkFrame(self, fg_color=T.BG_BASE, height=508)
        self.hero.grid(row=0, column=0, sticky="nsew")
        self.hero.grid_propagate(False)
        master._parent_canvas.bind("<Configure>", self.fit_height, add="+")
        self.asset = get_bundle_root() / "web"
        self.animation = self.last_size = None
        self.deadline = 0
        self.speed = 1
        self.hero.bind("<Configure>", lambda e: self.draw(True), add="+")
        self.start = make_primary_button(self.hero, "文字转手语   →", lambda: app.select_view("downlink-asr"), width=158)
        self.capture = make_secondary_button(self.hero, "手语转文字", lambda: app.select_view("uplink-sign"), width=138)
        self.mode = label(self.hero, "本机处理", 13, T.TEXT_MUTED)
        self.mode.place(relx=1, rely=1, y=-8, x=-10, anchor="se")
        self.motion = make_primary_button(self.hero, "暂停", self.reduce, width=78)
        self.replay = make_secondary_button(self.hero, "重播", self.restart, width=70)
        self.rate = make_secondary_button(self.hero, "1×", self.toggle_rate, width=70)
        label(self, "常用场景", 19, bold=True).grid(row=1, column=0, sticky="w", pady=(18, 10))
        cards = ctk.CTkFrame(self, fg_color="transparent")
        cards.grid(row=2, column=0, sticky="nsew")
        cards.grid_rowconfigure(0, weight=1)
        for i, (key, icon, title, desc, bg, ink) in enumerate(SCENES):
            cards.grid_columnconfigure(i, weight=1, uniform="scene")
            card = TechCard(cards, cursor="hand2")
            card.grid(row=0, column=i, padx=(8 if i else 0, 8 if i < 2 else 0), sticky="nsew")
            card.grid_columnconfigure(0, weight=1)
            card.grid_rowconfigure(0, weight=1)
            ctk.CTkLabel(
                card,
                text=icon,
                font=("Segoe Fluent Icons", 21),
                fg_color=bg,
                text_color=ink,
                width=40,
                height=40,
                corner_radius=0,
            ).grid(row=0, column=0, padx=20, pady=(14, 7), sticky="w")
            label(card, "↗", 22, T.TEXT_MUTED).grid(row=0, column=1, padx=20, sticky="e")
            label(card, title, 17, bold=True).grid(row=1, column=0, sticky="w", padx=20)
            label(card, desc, 13, T.TEXT_SECONDARY).grid(
                row=2, column=0, columnspan=2, sticky="w", padx=20, pady=(0, 13)
            )
            keyable(card, lambda k=key: app.select_view(k))
            for w in (card, *card.winfo_children()):
                w.bind("<Button-1>", lambda e, k=key: app.select_view(k))
                w.bind("<Enter>", lambda e, c=card: c.configure(border_color=T.ACCENT_CYAN))
                w.bind("<Leave>", lambda e, c=card: c.configure(border_color=T.BORDER_DEFAULT))

        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.grid(row=3, column=0, sticky="nsew", pady=(18, 0))
        bottom.grid_rowconfigure(0, weight=1)
        bottom.grid_columnconfigure(0, weight=2, uniform="panel")
        bottom.grid_columnconfigure(1, weight=1, uniform="panel")
        tools = TechCard(bottom)
        tools.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        label(tools, "窗口沟通", 17, bold=True).pack(anchor="w", padx=20, pady=(15, 4))
        label(tools, "F1  现场协助    F2  问 AI    F8  遮屏    F9  同屏对话", 15, T.TEXT_SECONDARY).pack(anchor="w", padx=20)
        row = ctk.CTkFrame(tools, fg_color="transparent")
        row.pack(anchor="w", padx=20, pady=10)
        make_secondary_button(
            row, "大字求助卡", lambda: large(app, "我希望改用文字交流。请帮我核对原意。"), width=138
        ).pack(side="left")

        make_primary_button(row, "开始同屏对话", app.chat).pack(side="left", padx=8)
        make_secondary_button(row, "AI 工作台", lambda: app.select_view("ai-hub"), width=112).pack(side="left",padx=8)
        panel = TechCard(bottom)
        panel.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        panel.grid_columnconfigure(1, weight=1)
        label(panel, "本次会话", 17, bold=True).grid(row=0, column=0, padx=20, pady=(14, 5), sticky="w")
        self.stats = []
        for i, name in enumerate(("临时摘要", "实际推理成功", "外部服务已配置", "发现本地权重"), 1):
            panel.grid_rowconfigure(i, weight=1)
            label(panel, name, 13, T.TEXT_MUTED).grid(row=i, column=0, padx=(20, 0), sticky="w")
            value = label(panel, "—", 13, bold=True)
            value.grid(row=i, column=1, padx=(0, 20), sticky="e")
            self.stats.append(value)
        self.configured = 0

    def fit_height(self, event):
        height = max(round(465 * self.hero.scale), event.height - 2)
        if self.hero.winfo_reqheight() != height:
            self.hero.configure(height=height)

    @staticmethod
    def aurora(base, lights, size):
        # Render a small light field once per layout, never per frame.
        field = Image.new("RGB", (96, 72), base)
        for x, y, color, radius in lights:
            ramp = Image.radial_gradient("L").point(lambda t: min(255, round(t*1.47))).resize((radius * 2, radius * 2))
            mask = Image.new("L", field.size, 255)
            mask.paste(ramp, (x-radius, y-radius))
            field.paste(color, mask=ImageChops.invert(mask))
        return field.resize(size, Image.Resampling.BILINEAR)

    def layout_player(self, w, h):
        c = self.hero
        c.delete("all")
        unit = min(w / 990, h / 535, 1.45 * c.scale)
        self.sky = ImageTk.PhotoImage(self.aurora(T.BG_BASE, [
            (11, 2, "#094035", 51), (88, 11, "#0B3D46", 55), (55, 86, "#10504C", 49)
        ], (w, h)), master=c)
        c.create_image(0, 0, anchor="nw", image=self.sky)
        def caption(x, y, value, size, color=T.TEXT_PRIMARY, font="Microsoft YaHei UI", style="normal"):
            c.create_text(x, y, anchor="w", text=value, fill=color, font=(font, -round(size*unit), style))

        left, mid = round(w*.052), h//2
        caption(left, mid-175*unit, "✧   指语连心   /   SIGN  LINK", 15, T.ACCENT_CYAN, "Consolas")
        caption(left, mid-97*unit, "让手语和", 58, font="SimSun")
        caption(left, mid-23*unit, "文字相遇。", 58, T.ACCENT_CYAN, "SimSun", "italic")
        caption(left, mid+56*unit, "输入文字看手语，或用摄像头识别手势。", 17, T.TEXT_SECONDARY)
        caption(left, mid+88*unit, "有疑问，按 F2 随时问 AI。", 17, T.TEXT_SECONDARY)
        self.start.configure(bg="#092021")
        self.capture.configure(bg="#092021")
        self.start.place(x=left, y=mid+166*unit, anchor="w")
        self.capture.place(x=left+self.start.winfo_reqwidth()+12, y=mid+166*unit, anchor="w")

        width = round(400*unit)
        height = round(width*.77)
        x, y = round(w*.735)-width//2, mid-round(222*unit)
        cx = x+width//2
        radius = round(16*unit)
        panel = self.aurora("#0C2123", [(15, 0, "#284B49", 102), (80, 8, "#1E3E42", 78)], (width+2*radius, height+round(157*unit)))
        surface = Image.new("RGBA", panel.size)
        shape = Image.new("L", panel.size)
        ImageDraw.Draw(shape).rounded_rectangle((0,0,panel.width-1,panel.height-1), radius=radius*2, fill=255)
        surface.paste(panel, mask=shape)
        ImageDraw.Draw(surface).rounded_rectangle((0,0,panel.width-1,panel.height-1), radius=radius*2, outline="#486965")
        self.glass = ImageTk.PhotoImage(surface, master=c)
        c.create_image(x-radius, y-radius, anchor="nw", image=self.glass)
        self.art = self.aurora("#082025", [(28, 17, "#438585", 56), (73, 56, "#197458", 56),
                                            (48, 36, "#53B3AE", 15)], (width,height))
        pens = ImageDraw.Draw(self.art)
        for r in (.88, .62, .38):
            a, b = width*(1-r)/2, height*(1-r)/2
            pens.ellipse((a,b,width-a,height-b),outline="#629A94")
        pens.ellipse((width/2-5,height/2-5,width/2+5,height/2+5),fill="#98FFEB")
        self.clip = Image.new("L", (width,height))
        ImageDraw.Draw(self.clip).rounded_rectangle((0,0,width-1,height-1), radius=radius, fill=255)
        self.backdrop = c.create_image(cx, y+height//2)
        caption(x+16*unit, y+25*unit, "▎▍▏   SIGN  LINK", 13, font="Consolas")
        caption(x+16*unit, y+height-30*unit, "指尖相遇", 22, font="SimSun")
        self.bars = []
        for i in range(58):
            tx = x+(i+.5)*width/58
            ty = y+height+34*unit
            length = unit*(3+math.sin(i*math.pi/57)*(1+abs(math.sin(i*1.27)*math.cos(i*.63)))*7)
            self.bars.append(c.create_line(tx,ty-length,tx,ty+length,width=max(2,4*unit),capstyle="round"))
        self.progress = -1
        for b, offset in ((self.replay,-94), (self.motion,0), (self.rate,94)):
            b.configure(bg="#122B2C")
            b.place(x=cx+offset*max(unit,c.scale), y=y+height+94*unit, anchor="center")

    def draw(self, resize=False):
        w, h = self.hero.winfo_width(), self.hero.winfo_height()
        if min(w,h) < 100 or (resize and self.last_size == (w,h)):
            return
        if self.animation is None:
            try:
                self.animation = Image.open(self.asset / "hands.webp")
            except OSError:
                self.animation = Image.open(self.asset / "hands.jpg")
                for b in (self.motion, self.replay, self.rate):
                    b.configure(state="disabled")
        if self.last_size != (w,h):
            self.last_size = (w,h)
            self.layout_player(w,h)
        elif not resize and getattr(self.animation, "is_animated", False):
            self.animation.seek((self.animation.tell()+1) % self.animation.n_frames)
        # Screen blend the local motion layer over the concentric rings.
        width,height = self.art.size
        frame = self.animation.resize((width, round(width*.5625)), Image.Resampling.BILINEAR)
        layer = Image.new("RGB", self.art.size)
        layer.paste(frame.convert("L"), (0, round(height/2-frame.height*.7)))
        preview = ImageChops.screen(self.art, layer)
        preview.putalpha(self.clip)
        if resize or not hasattr(self, "photo"):
            self.photo = ImageTk.PhotoImage(preview, master=self.hero)
            self.hero.itemconfigure(self.backdrop, image=self.photo)
        else:
            self.photo.paste(preview)
        progress = round(57*self.animation.tell()/max(1, getattr(self.animation,"n_frames",1)-1))
        if progress != self.progress:
            for i, bar in enumerate(self.bars):
                if self.progress < 0 or (i <= progress) != (i <= self.progress):
                    self.hero.itemconfigure(bar, fill=T.ACCENT_CYAN if i <= progress else "#476463")
            self.progress = progress

    def restart(self):
        if not self.animation:
            return
        if self.app.reduce_motion:
            self.reduce()
        self.animation.seek(0)
        self.deadline = 0

    def toggle_rate(self):
        self.speed = .5 if self.speed == 1 else 1
        self.rate.configure(text=f"{self.speed:g}×")

    def on_render_tick(self):
        now = time.monotonic()
        if self.app.reduce_motion or now < self.deadline or not self.hero.winfo_viewable():
            return
        if self.hero.winfo_rooty() + self.hero.winfo_height() < self.app.winfo_rooty():
            return
        if self.animation is not None and not getattr(self.animation, "is_animated", False):
            return
        self.deadline = max(now, self.deadline) + .040 / self.speed
        self.draw()

    def destroy(self):
        if self.animation is not None:
            self.animation.close()
        super().destroy()

    def on_privacy_updated(self, status):
        self.stats[0].configure(text=f"{status['ram_session_count']} 条")
        self.mode.configure(
            text=("已离线" if status["offline_mode"] else status["choice"])
        )

    def reduce(self):
        self.app.reduce_motion = not self.app.reduce_motion
        self.motion.configure(text="播放" if self.app.reduce_motion else "暂停")

    def on_ai_status_updated(self, configured_map, live_modes):
        from app.local_model_bridge import is_local_model_available

        self.stats[1].configure(
            text=str(
                sum(m in ("local_model", "local_model_fallback", "ollama_live") for m in live_modes.values())
            )
            + " 项服务"
        )
        self.stats[2].configure(text=f"{sum(configured_map.values())} / {len(configured_map)}")
        self.stats[3].configure(text=str(sum(is_local_model_available(s) for s in configured_map)) + " 个文件")
