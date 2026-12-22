"""Real local FastAPI + Chromium. Configuration writes target a disposable fixture."""

import json
import socket
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uvicorn
from playwright.sync_api import sync_playwright

from app.config_manager import load_api_config
from app.server import app


@contextmanager
def local_server():
    with socket.socket() as sock, tempfile.TemporaryDirectory(dir=".") as tmp:
        path = Path(tmp) / "fixture.json"
        config = load_api_config()
        config.update(default_api_key="fixture-only", default_ollama_endpoint="")
        for service in config["ai_services"].values():
            service.update(model="", api_key="fixture-service", endpoint="")
        path.write_text(json.dumps(config), encoding="utf8")
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        with patch("app.config_manager.get_api_config_path", return_value=path):
            thread.start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(0.05)
                assert server.started
                yield f"http://127.0.0.1:{port}", path
            finally:
                server.should_exit = True
                thread.join(5)


def verify(browser, url, path, width, dest):
    page = browser.new_page(viewport={"width": width, "height": 910})
    errors = []
    page.set_default_timeout(5000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("response", lambda r: errors.append((r.url, r.status)) if r.status >= 400 else None)
    page.goto(url+'/#dual-screen')

    def shot(name):
        if dest:
            page.screenshot(path=dest / f"web-{width}-{name}.png")

    def click(selector):
        page.locator(selector).first.click()

    def wait(selector):
        page.locator(selector).first.wait_for()

    def view(key):
        click(f'[data-view="{key}"]')
        wait(f"#view-{key}.active")
        assert page.locator(".nav-item.active").get_attribute("data-view") == key
        page.wait_for_timeout(260)  # let the 160ms background transition settle before capture
        w = page.locator(".main-content").evaluate("el=>el.scrollWidth-el.clientWidth")
        print(width, key, "overflow", w, flush=True)
        shot(key)
        if w > 1:
            errors.append((key, "overflow", w))

    def post(trigger, endpoint):
        with page.expect_response(lambda r: r.url.endswith(endpoint) and r.request.method == "POST") as res:
            click(trigger)
        assert res.value.ok

    try:
        wait("#consent-modal.open")
        shot("consent")
        post("#btn-consent-decline", "/privacy/consent")
        click("#btn-camera-toggle")
        wait("#consent-modal.open")
        post("#btn-consent-decline", "/privacy/consent")
        view("dual-screen")
        post("#btn-run-uplink", "/ai/sign-nmf-decode")
        view("text-to-sign")
        assert page.locator("#skeleton-canvas, #downlink-audit-container").count() == 0
        assert page.locator("#view-text-to-sign canvas:visible").count() == 1
        assert page.input_value("#avatar-speed-select") == "1"
        assert page.evaluate("Portrait.ready")
        sent=[]
        page.on("request", lambda r: sent.append(r.url) if r.method=="POST" else None)
        page.fill("#staff-spoken-input", "你好，请出示卡")
        page.wait_for_function("state.avatarRenderer.currentIdx === 0")
        assert page.evaluate("state.avatarRenderer.queue.map(t=>t.action_id)") == ["pose.7","pose.1","text","pose.2"]
        page.select_option("#avatar-speed-select", "0.25")
        assert page.evaluate("state.avatarRenderer.playbackSpeed") == 0.25
        page.click("#btn-avatar-pause")
        elapsed = page.evaluate("state.avatarRenderer.tokenElapsed")
        page.wait_for_timeout(200)
        assert page.evaluate("state.avatarRenderer.tokenElapsed") == elapsed
        page.click("#btn-avatar-pause")
        page.wait_for_function("ms => state.avatarRenderer.tokenElapsed > ms", arg=elapsed)
        page.select_option("#avatar-speed-select", "0.5")
        page.click("#btn-avatar-replay")
        assert page.inner_text("#sign-subtitle") == "你好"
        assert page.evaluate("state.avatarRenderer.playbackSpeed") == 0.5
        page.click("#btn-avatar-loop")
        assert page.get_attribute("#btn-avatar-loop", "aria-pressed") == "true"
        page.click('[data-sign="吃饭"]')
        page.evaluate("state.avatarRenderer.tokenElapsed = 1499")
        page.wait_for_timeout(220)
        assert page.evaluate("state.avatarRenderer.currentIdx===0 && state.avatarRenderer.tokenElapsed < 1000")
        page.click("#btn-avatar-loop")
        page.evaluate("state.avatarRenderer.tokenElapsed = 1499")
        page.wait_for_function("state.avatarRenderer.currentIdx === -1")
        assert page.inner_text("#avatar-state-pill") == "播放结束"
        page.click("#btn-avatar-replay")
        assert page.evaluate("state.avatarRenderer.currentIdx === 0")
        page.fill("#staff-spoken-input", "请")
        page.fill("#staff-spoken-input", "不要吃饭")
        page.wait_for_function("state.avatarRenderer.queue[0]?.subtitle === '不要吃饭'")
        assert page.evaluate("state.avatarRenderer.queue[0].action_id") == "text"
        page.click("#sign-clear")
        assert not page.evaluate("state.avatarRenderer.queue.length")
        assert page.is_disabled("#btn-avatar-replay")
        assert not sent,sent
        # Legacy validation remains available separately, never on the automatic player path.
        for case in ("dose_drift", "negation_drop", None):
            response = page.request.post(url + "/api/ai/downlink-pipeline", data={
                "spoken_text": "一次两片，禁止重复", "inject_adversarial": case})
            assert response.ok and response.json()["audit_result"]["data"]["passed"] == (case is None)
        view("triage-policy")
        post("#btn-run-copilot", "/ai/triage-policy")
        click('[data-mode="gov_policy"]')
        post("#btn-run-copilot", "/ai/triage-policy")
        view("anti-hallucination")
        post("#btn-run-lab-audit", "/ai/anti-hallucination")
        post('button[onclick="loadLabPreset(\'safe\')"]', "/ai/anti-hallucination")
        wait("#lab-result-box .safe-pass-box")
        view("dialect-studio")
        page.fill("#dialect-term", "<b>测试</b>")
        post("#btn-run-dialect", "/ai/dialect-adapt")
        wait("#dialect-ai-output")
        assert not page.locator("#dialect-registry-list b").count()
        view("privacy-audit")
        post("#btn-refresh-audit", "/privacy/scan")
        assert "未扫描" not in page.locator("#disk-audit-json").inner_text()
        post("#btn-run-pia-ai", "/ai/privacy-pia")
        view("ollama-config")
        wait("[data-inspect]")
        click("[data-inspect]")
        wait("#ai-inspect-modal.open")
        page.keyboard.press("Escape")
        field = page.locator('[data-field="temperature"]').first
        assert page.locator("#cfg-default-key").input_value() == ""
        field.fill("0.35")
        click('[data-view="dual-screen"]')
        click('[data-view="ollama-config"]')
        assert field.input_value() == "0.35"
        post("#btn-save-config", "/api/config")
        assert next(iter(json.loads(path.read_text("utf-8"))["ai_services"].values()))["temperature"] == 0.35
        cfg = json.loads(path.read_text("utf8"))
        assert cfg["default_api_key"] == "fixture-only"
        assert all(s["api_key"] == "fixture-service" for s in cfg["ai_services"].values())
        post("#btn-offline-toggle", "/privacy/offline")
        post("#btn-burn-session", "/privacy/burn")
        assert page.request.get(url + "/api/privacy/status").json()["ram_session_count"] == 0
        wait("#consent-modal.open")
        assert not errors, errors
    except Exception:
        print("errors", errors)
        shot("failure")
        raise
    finally:
        page.close()


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    with local_server() as (url, path), sync_playwright() as p:
        browser = p.chromium.launch()
        for width in (1440, 390):
            verify(browser, url, path, width, dest)
        browser.close()
    print("PASS: web flows, isolated config, desktop + mobile")
