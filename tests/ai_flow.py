"""Tk + llama.cpp flow: explicit import, never read settings, real generation, consent, stop, clear."""
from pathlib import Path
import sys,traceback,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from desktop_app.main_window import ZhiYuLianXinApp
from desktop_app.components import set_textbox_content
from desktop_app.pages.page_ai_hub import source_text
from app.privacy_audit import privacy_manager as pm
from app import copilot
from desktop_app.selfcheck import capture as screenshot
out=Path(sys.argv[1]) if len(sys.argv)>1 else None
if out:out.mkdir(parents=True,exist_ok=False)
app=ZhiYuLianXinApp(False)
app.geometry('1280x720+0+0')
errors=[]
app.report_callback_exception=lambda *e:errors.append(''.join(traceback.format_exception(*e)))
def settle(s=.1):
    start=time.perf_counter()
    while True:
        app.update()
        assert not errors,errors
        if time.perf_counter()-start>=s:break
        time.sleep(.008)
def capture(name):
    settle(.2)
    if out:screenshot(app,out/(name+".png"))
def gen():
    t=time.perf_counter()
    while c.job:
        settle(.016)
        assert time.perf_counter()-t<65
    settle()
    print('generated',len(c.turns),c.status,round(time.perf_counter()-t,2),flush=True)
    assert c.turns
try:
    app.focus_force()
    settle()
    c=app.copilot
    capture('home')
    assert not copilot.ready()
    app.select_view('ai-hub')
    capture('hub')
    page=app.pages['ai-hub']
    page.panel.fill("你好")
    page.panel.send()
    settle()
    assert not c.job and not c.turns and app.grab_current()
    app.grab_current().destroy()
    pm.set_consent(False,True)
    app.boundary_changed()
    settle()
    page.panel.fill("你好，请用一句话介绍你自己。")
    page.panel.send()
    gen()
    capture('answer')
    assert copilot.ready() and len(c.turns)==1
    app.select_view('downlink-asr')
    d=app.pages['downlink-asr']
    line="请在二楼等候，不要去一楼。"
    set_textbox_content(d.txt_spoken,line,True)
    settle()
    app.event_generate('<F2>')
    settle()
    assert c.pane.winfo_viewable()
    assert not c.pane.entry.get("1.0","end-1c")
    c.pane.pull_text()
    assert line==c.pane.entry.get("1.0","end-1c")
    capture("drawer")
    c.full()
    settle()
    assert page.panel.entry.get("1.0","end-1c")==line
    page.choose('plain')
    page.panel.send()
    gen()
    capture('plain')
    assert len(c.turns)==2 and not app.gate.get("confirmed_revision")
    assert d.snapshot()[0]==line
    page.choose("ask")
    page.panel.fill("请写一个长故事")
    page.panel.send()
    settle(.12)
    c.stop()
    settle(.45)
    assert len(c.turns)==2 and c.job is None
    for k in app.routes:
        if k=="ai-hub":continue
        app.select_view(k)
        settle()
        c.open()
        settle()
        assert c.pane.winfo_viewable() and c.source==k
        if k in ("privacy-audit","ollama-config"):
            assert source_text(app,k)==""
        c.close()
        settle()
    app.select_view("ai-hub")
    settle()
    page.panel.fill('请帮我整理一个段落')
    page.panel.send()
    settle(.08)
    pm.set_consent(False)
    app.boundary_changed()
    settle(.5)
    assert not c.turns and not c.job
    app.burn_session(True)
    settle()
    assert not c.turns and not c.draft and not c.pending and not c.partial and not errors
    print("PASS 11 pages, 10 drawers, 2 real inferences, no autoplay, stop/revoke and clear")
finally:app._on_close()
