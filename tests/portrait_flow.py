"""Exercise both renderers, compare NMF and gesture frames, save actual previews if requested."""
import ctypes
from pathlib import Path
import sys

from PIL import Image, ImageChops, ImageStat
from playwright.sync_api import sync_playwright

from web_flow import local_server
from desktop_app.portrait import engine, expression
from desktop_app.canvas_widgets import SkeletonNmfCanvas, SignAvatarCanvas
import tkinter as tk

DEST = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if DEST:
    DEST.mkdir(exist_ok=True, parents=True)


def native():
    lib = engine()
    assert not lib.render(5000, 5000, 0, *expression(None, 0))

    def frame(t, params):
        ptr = lib.render(512, 512, t, *params)
        assert ptr
        return Image.frombytes("RGBA", (512, 512), ctypes.string_at(ptr, 512*512*4)).convert("RGB")

    baseline = frame(1.1, expression(None, 0))
    assert len(baseline.getcolors(512*512)) > 2000
    ref = [-1, 0, 0, 0, 0, 0, 0]
    normal = frame(1.1, ref)
    for channel in range(2, 6):
        controls = ref.copy()
        controls[channel] = 1
        delta = ImageChops.difference(normal, frame(1.1, controls))
        score = sum(ImageStat.Stat(delta.crop((176, 60, 336, 220))).sum)
        print("face delta", channel, score)
        assert score > 5000
    poses = set()
    for word in ["请", "卡", "禁止", "两片", "吃饭", "你好", "拼"]:
        token = dict(gloss=word, nmf_expression="指向" if word == "卡" else "", finger_spell=word == "拼")
        controls = expression(token, .45)
        poses.add(controls[0])
        delta = ImageChops.difference(baseline, frame(1.1, controls))
        assert sum(ImageStat.Stat(delta.crop((0, 220, 512, 500))).sum) > 500000
    assert len(poses) == 7

    root = tk.Tk()
    root.withdraw()
    root.geometry("700x440")
    root.attributes("-alpha", 0)
    root.deiconify()
    try:
        for cls in (SkeletonNmfCanvas, SignAvatarCanvas):
            canvas = cls(root)
            canvas.pack(fill="both", expand=True)
            root.update()
            canvas.render_frame()
            assert canvas._portrait.width() > 100
            if cls is SignAvatarCanvas:
                canvas.play_sequence([dict(gloss="两片", nmf_expression="扬眉提示方向")])
                canvas.token_elapsed_ms = 245
                canvas.render_frame()
                assert canvas.current_idx == 0
                canvas.block_and_stop("test")
                canvas.render_frame()
                assert not any(canvas.type(i) == "image" for i in canvas.find_all())
            canvas.destroy()
    finally:
        root.destroy()
    print("PASS: native controls, seven gesture profiles, both Tk canvases and blocking")


def browser():
    with local_server() as (url, _), sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_page(viewport={"width":1440,"height":950})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.goto(url+'/#dual-screen')
        page.locator("#btn-consent-decline").click()
        page.locator('[data-view="text-to-sign"]').first.click()
        assert page.evaluate("Portrait.ready"), errors
        page.wait_for_timeout(350)
        assert page.locator("#skeleton-canvas").count() == 0
        name = "avatar"
        canvas = page.locator(f"#{name}-canvas")
        colors = canvas.evaluate("""c => {
            const a = c.getContext("2d").getImageData(0,0,c.width/2,c.height-36);
            return new Set(new Uint32Array(a.data.buffer)).size
        }""")
        assert colors > 1200, (name, colors, errors)
        print(name, colors, "colors")
        if DEST:
            canvas.screenshot(path=DEST / f"{name}.png")
        page.fill("#staff-spoken-input", "禁止重复")
        page.wait_for_function("state.avatarRenderer.queue[0]?.action_id === 'pose.3'")
        page.evaluate("state.avatarRenderer.tokenElapsed = 500")
        page.wait_for_timeout(220)
        if DEST:
            page.locator("#avatar-canvas").screenshot(path=DEST / "negative.png")
        assert not errors, errors
        print("PASS: WebAssembly, local model, single inline player")
        b.close()


if __name__ == "__main__":
    native()
    browser()
