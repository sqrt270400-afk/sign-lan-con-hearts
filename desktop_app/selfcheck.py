"""Optional fresh-copy diagnostic. No real user data, credentials, camera or external services."""
import json
import sys
import time
import traceback
from app.config_manager import get_runtime_root
from app.privacy_audit import privacy_manager
from desktop_app.main_window import ZhiYuLianXinApp


def capture(app, path):
    import ctypes as c
    from PIL import Image
    user, gdi = c.windll.user32, c.windll.gdi32
    hwnd = user.GetAncestor(app.winfo_id(), 2)
    for f in user.GetDC, gdi.CreateCompatibleDC, gdi.CreateCompatibleBitmap, gdi.SelectObject:
        f.restype = c.c_void_p
    w, h = app.winfo_width(), app.winfo_height()
    dc = c.c_void_p(user.GetDC(hwnd))
    buf = c.c_void_p(gdi.CreateCompatibleDC(dc))
    bmp = c.c_void_p(gdi.CreateCompatibleBitmap(dc, w, h))
    prev = c.c_void_p(gdi.SelectObject(buf, bmp))
    try:
        if not user.PrintWindow(hwnd, buf, 3) and not user.PrintWindow(hwnd, buf, 1):
            raise RuntimeError("PrintWindow")
        gdi.SelectObject(buf, prev)
        info = (c.c_int * 10)(40, w, -h, 32 * 65536 + 1)
        raw = c.create_string_buffer(w * h * 4)
        if gdi.GetDIBits(buf, bmp, 0, h, raw, c.byref(info), 0) != h:
            raise RuntimeError("GetDIBits")
        Image.frombytes("RGB", (w, h), raw.raw, "raw", "BGRX").save(path)
    finally:
        gdi.SelectObject(buf, prev)
        gdi.DeleteObject(bmp)
        gdi.DeleteDC(buf)
        user.ReleaseDC(hwnd, dc)


def run():
    root = get_runtime_root()
    # Require an unused distribution, never test a visitor's session or modify an existing config.
    if not getattr(sys, 'frozen', False) or (root/"api.json").exists():
        return 3
    out = root/"selfcheck"
    out.mkdir(exist_ok=False)
    report = {"visits": [], "errors": [], "ok": False}
    app = ZhiYuLianXinApp()
    app.geometry("1280x720+0+0")
    clock = time.perf_counter

    def errors(*exc):
        report['errors'].append(''.join(traceback.format_exception(*exc)))

    def wait(seconds, until=lambda: False):
        start = clock()
        while True:
            app.update()
            if report["errors"]:
                raise RuntimeError("Tk callback failed")
            if until() or clock() - start >= seconds:
                return
            time.sleep(.005)

    def click(widget):
        widget.event_generate("<ButtonPress-1>", x=8, y=8)
        widget.event_generate("<ButtonRelease-1>", x=8, y=8)

    def visit(key):
        start = clock()
        click(app.nav_items[key])
        requested = clock()
        app.update_idletasks()
        app.update()
        app.update_idletasks()
        finish = clock()
        assert app.active_page_id == key and app.pages[key].winfo_viewable(), key
        report["visits"].append([key, round((requested-start)*1000,2), round((finish-start)*1000,2)])
        wait(.09)

    app.report_callback_exception = errors
    try:
        wait(12, lambda: app.grab_current() is not None)
        modal = app.grab_current()
        assert modal is not None
        app.update_idletasks()
        # Select local inference on a test fixture only. No network permission.
        buttons = modal.winfo_children()[-1].winfo_children()
        local = next(b for b in buttons if b.cget('text') == '仅设备内推理')
        click(local)
        assert privacy_manager.device_only and not privacy_manager.consent_signed
        wait(10, lambda: app._warm_index >= 8)
        wait(.2)
        assert app.active_page_id == "overview"
        report["client"] = [app.winfo_width(),app.winfo_height()]
        capture(app, out/"overview.png")
        routes = [k for k in app.routes if k not in ("overview", "ai-hub")] + ["overview"]
        for r in range(2):
            for key in routes:
                visit(key)
                if not r:
                    capture(app, out/(key+".png"))
        visit("ai-hub")
        ctrl = app.copilot
        panel = app.pages["ai-hub"].panel
        capture(app, out/"hub.png")
        panel.sample()
        wait(.08)
        start = clock()
        click(panel.submit)
        assert ctrl.job is not None
        wait(75, lambda: ctrl.job is None)
        report["answer_seconds"] = round(clock()-start,3)
        report["answer_status"] = ctrl.status
        capture(app, out/"answer.png")
        assert len(ctrl.turns)==1 and ctrl.turns[0][2] and ctrl.turns[0][0]=="ask", ctrl.status
        visit("downlink-asr")
        click(app.ask_ai)
        wait(.2)
        assert ctrl.pane.winfo_viewable() and not ctrl.draft
        ctrl.pane.suggest()
        assert ctrl.mode=="plain"
        ctrl.pane.free()
        assert ctrl.mode=="ask"
        capture(app,out/"drawer.png")
        ctrl.full()
        wait(.15)
        assert app.active_page_id=="ai-hub" and panel.entry.get("1.0","end-1c")
        app.burn_session(True)
        wait(.25)
        assert not ctrl.draft and not ctrl.turns and app.active_page_id=="overview"
        report["ok"] = True
    except Exception:
        errors(*sys.exc_info())
    finally:
        app._on_close()
        (out/"result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),"utf8")
    return 0 if report["ok"] and not report["errors"] else 1
