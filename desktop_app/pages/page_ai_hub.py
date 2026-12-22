"""Single private chat session shared by the global assistant and the full AI workspace."""
import queue
import threading
import weakref
from app import copilot as ai
from app.privacy_audit import privacy_manager as policy
from desktop_app import fastui as ui, theme as T
from desktop_app.components import (
    BasePage, TechCard, caption, make_primary_button as primary,
    make_secondary_button as secondary, make_textbox, set_textbox_content,
)
USER_INK=T.ACCENT_CYAN
SELECTED=T.NAV_ACTIVE_BG


def source_text(app, key):
    """Explicit allowlist, never inspect settings, audit events or unconfirmed player data."""
    p=app.pages.get(key)
    if p is None:return ""
    def read(box):return box.get("1.0","end-1c").strip()
    if key=="downlink-asr":return read(p.txt_spoken)
    if key=="uplink-sign":return p.ent_gloss.get().strip()
    if key in ("medical-triage","gov-plain"):return read(p.input)
    if key=="dialect-studio":return p.ent_term.get().strip()
    if key=="anti-hallucination":return read(p.fields[0])
    if key=="avatar-stage" and p.allowed() and not p.demo_id:return p.current_spoken
    return ""


class Assistant:
    def __init__(self,app):
        self.app=app
        self.views=weakref.WeakSet()
        self.pane=None
        self.source="overview"
        self.mode="ask"
        self.draft=""
        self.status=""
        self.turns=[]
        self.partial=""
        self.job=None
        self.events=queue.SimpleQueue()
        self.warming=False
        self.pending=None

    def warm(self):
        if self.warming or ai.ready() or not ai.allowed(policy):return
        self.warming=True
        def run():
            try:ai.warm()
            finally:
                if not ai.ready():self.warming=False
        threading.Thread(target=run,daemon=True,name="assistant-resources").start()

    def publish(self):
        for view in list(self.views):
            if view.winfo_exists() and (view.winfo_ismapped() or view is self.pane or self.app.active_page_id=="ai-hub"):
                view.refresh()

    def close(self):
        if self.pane is not None and self.pane.winfo_manager():
            self.pane.remember()
            self.pane.place_forget()
            self.app.focus_set()

    def open(self):
        if self.app.grab_current() is not None:return "break"
        if self.app.active_page_id=="ai-hub":
            self.app.pages["ai-hub"].panel.entry.focus_set()
            return "break"
        if self.pane is not None and self.pane.winfo_manager():
            self.close()
            return "break"
        self.source=self.app.active_page_id
        if self.pane is None:self.pane=Panel(self.app,self,True)
        self.pane.restore()
        scale=self.app._get_window_scaling()
        self.pane.place(relx=1,rely=0,x=-round(12*scale),y=round(62*scale),width=round(485*scale),
                        relheight=1,height=-round(74*scale),anchor="ne")
        self.pane.lift()
        self.pane.entry.focus_set()
        self.warm()
        return "break"

    def from_page(self):
        """Choose a communication task without transmitting page data or overriding an existing draft."""
        self.open()
        if self.pane is None or self.job or self.draft:return
        self.mode=ai.GUIDES.get(self.source,ai.GUIDES["overview"])[0]
        self.status="本机 Qwen · 可手动带入原文，核对后再发送"
        self.publish()

    def full(self):
        self.close()
        self.app.select_view("ai-hub")

    def permission_change(self):
        self.stop()
        self.status=""
        if ai.allowed(policy):
            self.warm()
        else:
            self.turns.clear()
            self.draft=self.partial=""
            self.erase_views()
        self.publish()

    def stop(self):
        if self.job is not None:
            self.job.set()
            self.events=queue.SimpleQueue()
            self.job=None
            self.partial=""
            if self.pending:
                self.draft=self.pending[1]
            self.pending=None
            self.status="已停止 · 此轮不会作为追问上下文"
            self.publish()

    def erase_views(self):
        for v in list(self.views):
            if v.winfo_exists():
                v.clear_log()
                v.last=None
                set_textbox_content(v.entry,self.draft,True)

    def clear(self):
        self.stop()
        self.draft=self.partial=self.status=""
        self.turns.clear()
        self.mode="ask"
        self.erase_views()
        self.publish()

    def reset(self):
        self.close()
        self.clear()
        self.source="overview"
        if self.pane is not None:
            self.pane.destroy()
            self.pane=None

    def ask(self,question):
        if self.job is not None:return
        q=question.strip()
        if not q:
            self.status="先写下问题，或点「填入示例」。"
            self.publish()
            return
        if not ai.allowed(policy):
            self.status="请在授权窗口选择「仅设备内推理」，再点击发送。"
            self.publish()
            self.app.open_consent_modal()
            return
        key=self.mode
        ticket=policy.epoch
        previous=[(x,y) for k,x,y,_ in self.turns if k==key][-3:]
        self.draft=""
        self.pending=(key,q)
        self.job=cancel=threading.Event()
        self.partial=""
        self.status="正在生成 · 可随时停止" if ai.ready() else "正在加载本机模型 · 不会外发"
        self.publish()
        pipe=self.events
        def stale():
            return cancel.is_set() or ticket!=policy.epoch
        def worker():
            def update(text):
                if not stale():pipe.put((cancel,"partial",text))
            try:
                reply=ai.generate(key,q,previous,update,stale)
                if not stale():pipe.put((cancel,"done",reply))
            except InterruptedError:
                return
            except OverflowError:
                pipe.put((cancel,"error","内容过长，请拆成更短的问题。"))
            except Exception:
                pipe.put((cancel,"error","本机模型未能完成，请重试或检查资源文件。原文仍可编辑。"))
        threading.Thread(target=worker,daemon=True,name="assistant-decode").start()
        self.app.after(16,lambda:self.drain(cancel,ticket))

    def drain(self,job,epoch):
        if self.job is not job:return
        if epoch!=policy.epoch or not ai.allowed(policy):
            self.stop()
            return
        changed=False
        while not self.events.empty():
            key,kind,data=self.events.get()
            if key is not job:continue
            changed=True
            if kind=="partial":
                self.partial=data
                self.status="生成中 · 草稿尚未核对"
            else:
                if kind=="done":
                    reply,self.status=data
                    self.turns.append((*self.pending,reply,self.status))
                    del self.turns[:-24]
                else:
                    self.draft=self.pending[1]
                    self.status=data
                self.pending=None
                self.job=None
                self.partial=""
                break
        if changed:self.publish()
        if self.job is job:self.app.after(30,lambda:self.drain(job,epoch))


class Panel(ui.CTkFrame):
    def __init__(self,parent,controller,compact=False):
        super().__init__(parent,fg_color=T.BG_CARD,border_width=1,border_color=T.BORDER_DEFAULT,corner_radius=T.RADIUS_LG)
        self.ctrl=controller
        self.compact=compact
        self.last=None
        self.buttons={}
        self.grid_columnconfigure(0,weight=1)
        self.grid_rowconfigure(2,weight=1)
        top=ui.CTkFrame(self)
        top.grid(row=0,column=0,sticky="ew",padx=16,pady=(11,5))
        self.title=caption(top,"自由问答",T.FONT_H3)
        self.title.pack(side="left")
        if compact:
            secondary(top,"关闭",controller.close,width=66).pack(side="right")
            primary(top,"AI 主页",controller.full,width=94).pack(side="right",padx=6)
        else:
            secondary(top,"新对话",controller.clear,width=98).pack(side="right")
            secondary(top,"隐私与授权",controller.app.open_consent_modal,width=120).pack(side="right",padx=8)
        tools=ui.CTkFrame(self)
        tools.grid(row=1,column=0,sticky="ew",padx=16,pady=(1,7))
        self.context=secondary(tools,"本页灵感",self.suggest,width=108,font=T.FONT_SMALL_BOLD)
        self.context.pack(side="left")
        self.pull=secondary(tools,"带入原文",self.pull_text,width=102)
        self.pull.pack(side="left",padx=6)
        if compact:
            secondary(tools,"自由问答",self.free,width=104).pack(side="left")
            secondary(tools,"新对话",controller.clear,width=84).pack(side="right")
        else:
            secondary(tools,"填入示例",self.sample,width=102).pack(side="left")
        self.log=make_textbox(self,height=100,font=T.FONT_BODY,fg_color=T.BG_INPUT)
        self.log.grid(row=2,column=0,sticky="nsew",padx=16)
        box=self.log._textbox
        box.configure(spacing1=3,spacing3=4,padx=16,pady=12,state="disabled",takefocus=True)
        box.tag_configure("person",foreground=USER_INK,spacing1=6)
        box.tag_configure("bot",foreground=T.ACCENT_PRIMARY,spacing1=10)
        box.tag_configure("quiet",foreground=T.TEXT_MUTED,spacing3=7)
        self.notice=caption(self,"",T.FONT_CAPTION_BOLD,T.TEXT_MUTED,anchor="w",justify="left",
                            wraplength=430 if compact else 660)
        self.notice.grid(row=3,column=0,sticky="ew",padx=18,pady=(6,2))
        self.entry=make_textbox(self,height=72 if compact else 85,font=T.FONT_BODY)
        self.entry.grid(row=4,column=0,sticky="ew",padx=16)
        self.entry._textbox.bind("<Control-Return>",self.send)
        self.entry._textbox.bind("<Control-KP_Enter>",self.send)
        self.entry._textbox.bind("<Escape>",lambda e:controller.close() if compact else None)
        row=ui.CTkFrame(self)
        row.grid(row=5,column=0,sticky="ew",padx=16,pady=(9,14))
        self.submit=primary(row,"发送",self.send,width=124)
        self.submit.pack(side="right")
        self.retry=secondary(row,"再问一次",self.again,width=98)
        self.retry.pack(side="right",padx=(0,8))
        caption(row,"Ctrl + Enter 发送",T.FONT_CAPTION,T.TEXT_MUTED).pack(side="left")
        self.ctrl.views.add(self)
        self.restore()

    def destroy(self):
        self.ctrl.views.discard(self)
        super().destroy()

    def remember(self):
        if not self.ctrl.job:self.ctrl.draft=self.entry.get("1.0","end-1c")

    def restore(self):
        set_textbox_content(self.entry,self.ctrl.draft,True)
        self.last=None
        self.refresh()

    def clear_log(self):
        t=self.log._textbox
        t.configure(state="normal")
        t.delete("1.0","end")
        t.edit_reset()
        t.configure(state="disabled")

    def fill(self,text):
        if self.ctrl.job:return
        self.ctrl.draft=text
        set_textbox_content(self.entry,text,True)
        self.entry.focus_set()
        self.ctrl.status="可以直接修改 · 不会自动发送"
        self.refresh()

    def free(self):
        if self.ctrl.job:return
        self.ctrl.mode="ask"
        self.ctrl.status=""
        self.refresh()
        self.entry.focus_set()

    def sample(self):
        self.fill(ai.TASKS[self.ctrl.mode].example)

    def suggest(self):
        if self.ctrl.job:return
        mode,sample=ai.GUIDES.get(self.ctrl.source,ai.GUIDES["overview"])
        self.ctrl.mode=mode
        self.fill(sample)

    def pull_text(self):
        if self.ctrl.job:return
        text=source_text(self.ctrl.app,self.ctrl.source)
        if text:
            current=self.entry.get("1.0","end-1c").strip()
            self.fill(current+"\n"+text if current else text)
        else:
            self.ctrl.status="这里没有可带入的原文。可直接输入，设置和审计内容不会被读取。"
            self.refresh()

    def again(self):
        if self.ctrl.turns and not self.ctrl.job:
            self.ctrl.mode,q,_,_=self.ctrl.turns[-1]
            self.fill(q)

    def send(self,event=None):
        if self.ctrl.job:
            self.ctrl.stop()
            self.restore()
        else:
            self.remember()
            self.ctrl.ask(self.ctrl.draft)
        return "break"

    def refresh(self):
        ctrl=self.ctrl
        task=ai.TASKS[ctrl.mode]
        busy=bool(ctrl.job)
        # Only replace the trailing assistant text during decode. Never relayout the toolbar per token.
        if busy and self.last and self.last[-1] and ctrl.pending==self.last[2]:
            box=self.log._textbox
            box.configure(state="normal")
            box.delete("response","end-1c")
            box.insert("end",ctrl.partial or "正在准备回答…")
            box.edit_reset()
            box.see("end")
            box.configure(state="disabled")
            self.notice.configure(text=ctrl.status)
            return
        self.title.configure(text=task.title if self.compact else task.title+"   /   Qwen · llama.cpp")
        state="disabled" if busy else "normal"
        self.submit.configure(text="停止生成" if busy else "发送" if ai.allowed(policy) else "启用端侧 AI")
        for b in [self.pull,self.context,*self.buttons.values()]:b.configure(state=state)
        self.retry.configure(state="normal" if ctrl.turns and not busy else "disabled")
        for name,b in self.buttons.items():
            b.configure(fg_color=SELECTED if ctrl.mode==name else T.BG_CARD,
                        text_color=USER_INK if ctrl.mode==name else T.TEXT_SECONDARY)
        self.entry.configure(state=state)
        if self.last is not None and self.last[-1] and not busy:
            set_textbox_content(self.entry,ctrl.draft,True)
        if busy and self.entry.get("1.0","end-1c"):
            set_textbox_content(self.entry,"")
        origin=ctrl.app.routes.get(ctrl.source,("","首页"))[1]
        self.notice.configure(text=ctrl.status or ("来自"+origin+" · 仅主动带入原文，问答不写入文件" if ai.allowed(policy)
                                               else "请选「仅设备内推理」启用问答 · 无需联网"))
        stamp=(len(ctrl.turns),ctrl.mode,ctrl.pending,ctrl.turns[-1] if ctrl.turns else None,busy)
        t=self.log._textbox
        t.configure(state="normal")
        if stamp!=self.last:
            t.delete("1.0","end")
            if not ctrl.turns and not ctrl.pending:
                t.insert("end","想和对方说什么？\n","bot")
                t.insert("end",task.prompt+"\n\n","quiet")
                t.insert("end","试试这样问\n","person")
                t.insert("end",task.example+"\n")
            for k,q,a,msg in ctrl.turns:
                t.insert("end","我   /   "+ai.TASKS[k].title+"\n","person")
                t.insert("end",q+"\n")
                t.insert("end","指语助手\n","bot")
                t.insert("end",a+"\n")
                t.insert("end",msg+"\n\n","quiet")
            if ctrl.pending:
                t.insert("end","我\n","person")
                t.insert("end",ctrl.pending[1]+"\n")
                t.insert("end","指语助手\n","bot")
                t.mark_set("response","end-1c")
                t.mark_gravity("response","left")
            self.last=stamp
        if ctrl.pending:
            t.delete("response","end-1c")
            t.insert("end",ctrl.partial or "正在准备回答…")
        t.edit_reset()
        t.see("end")
        t.configure(state="disabled")


class AIHubPage(BasePage):
    page_id="ai-hub"
    def __init__(self,master,app):
        super().__init__(master,app)
        self.grid_columnconfigure(1,weight=1)
        self.grid_rowconfigure(1,weight=1)
        top=ui.CTkFrame(self)
        top.grid(row=0,column=0,columnspan=2,sticky="ew",pady=(0,12))
        caption(top,"AI 工作台",T.FONT_H1).pack(side="left")
        caption(top,"任意页面按 F2 随时提问 · 回答只作沟通草稿",T.FONT_SMALL,T.TEXT_MUTED).pack(side="left",padx=18)
        self.back=secondary(top,"返回来源页",lambda:app.select_view(app.copilot.source),width=132)
        self.back.pack(side="right")
        self.panel=Panel(self,app.copilot)
        self.panel.grid(row=1,column=1,sticky="nsew")
        rail=TechCard(self)
        rail.grid(row=1,column=0,sticky="ns",padx=(0,14))
        caption(rail,"选择沟通方式",T.FONT_H3).pack(anchor="w",padx=19,pady=(12,7))
        for i,(k,task) in enumerate(ai.TASKS.items()):
            b=secondary(rail,f"{i+1:02}    {task.title}",lambda key=k:self.choose(key),
                        width=188,anchor="w",border_width=0,fg_color=T.BG_CARD,font=T.FONT_SMALL_BOLD)
            b.pack(padx=10,pady=2)
            self.panel.buttons[k]=b
        caption(rail,"仅保留最近 24 轮\n切换任务只引用同类追问",T.FONT_CAPTION,T.TEXT_MUTED,justify="left").pack(
            anchor="w",padx=20,pady=12)

    def choose(self,mode):
        if self.app.copilot.job:return
        self.app.copilot.mode=mode
        self.app.copilot.status=""
        self.panel.refresh()
        self.panel.entry.focus_set()

    def on_enter(self,payload=None):
        self.app.copilot.warm()
        self.panel.restore()
        self.panel.entry.focus_set()

    def on_leave(self):
        self.panel.remember()
