"""Native end-to-end regression; uses an isolated model provider, no real camera or network."""

import sys
import time
import traceback
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.privacy_audit import privacy_manager
from desktop_app.components import set_textbox_content
from desktop_app.main_window import ZhiYuLianXinApp


def run():
    errors = []
    app = ZhiYuLianXinApp(False)
    app.report_callback_exception = lambda *args: errors.append("".join(traceback.format_exception(*args)))
    app.geometry("1280x720")

    def settle():
        deadline = time.monotonic() + 15
        while True:
            app.update()
            assert not errors, errors
            if not app._pending:
                break
            assert time.monotonic() < deadline, "UI did not settle"
            time.sleep(0.03)

    def go(key):
        app.select_view(key)
        settle()
        assert app.active_page_id == key
        print("page", key, flush=True)
        return app.pages[key]

    try:
        assert len(app.pages) == 1
        go("overview")
        app.toggle_offline_mode()
        assert privacy_manager.offline_mode
        up = go("uplink-sign")
        up._run_decode()
        settle()
        assert up.last_normalized_text
        up._send_to_assistant()
        med = go("medical-triage")
        med._run_triage()
        settle()
        assert med.last_plain_script
        med._send_to_downlink()
        settle()
        down = go("downlink-asr")
        assert down.last_spoken == med.last_plain_script
        set_textbox_content(down.txt_spoken, "一次两片，禁止重复", True)
        def wait_for_play():
            until = time.monotonic() + 3
            while not down.last_tokens:
                settle()
                assert time.monotonic() < until
                time.sleep(.02)

        settle()
        wait_for_play()
        assert down.last_spoken == "一次两片，禁止重复"
        assert down.last_tokens[-1]["gloss"] == "禁止"
        assert not app.gate.get("confirmed_revision")
        stage = go("avatar-stage")
        stage._replay_current()
        assert stage.avatar_canvas.blocked_mode and not stage.current_tokens
        go("downlink-asr")
        set_textbox_content(down.txt_spoken, "你好，请出示卡", True)
        settle()
        wait_for_play()
        c = down.avatar_canvas
        assert app.active_page_id == "downlink-asr"
        assert [t["action_id"] for t in c.queue] == ["pose.7","pose.1","text","pose.2"]
        assert c.playback_speed == 1
        down.speed._buttons_dict["0.5×"].invoke()
        assert c.playback_speed == 0.5
        down.pause()
        elapsed = c.token_elapsed_ms
        c.render_frame()
        assert c.paused and elapsed == c.token_elapsed_ms
        down.pause()
        down.toggle_loop()
        assert down.loop_replay
        down.play()
        assert c.current_idx == 0 and not c.paused
        down.toggle_loop()
        down.fill("")
        assert not c.queue and not down.last_tokens
        gov = go("gov-plain")
        gov._run_gov_plain()
        settle()
        assert gov.last_plain_script
        gov._send_to_downlink()
        settle()
        assert down.last_scene == "government" and down.last_spoken == gov.last_plain_script
        lab = go("anti-hallucination")
        for case in ("safe", "dose", "neg"):
            lab._load_preset(case)
            settle()
            assert app.last_ai_responses["anti_hallucination_auditor"]["data"]["passed"] == (case == "safe")
        dialect = go("dialect-studio")
        dialect.ent_term.insert(0, "示例")
        dialect._run_adapt()
        settle()
        go("privacy-audit")._run_pia()
        settle()
        go("ollama-config")
        assert "medical_gov_gloss_engine" not in app.last_ai_responses
        assert len(app.last_ai_responses) == 5, list(app.last_ai_responses)
        app.burn_session()
        settle()
        assert app.active_page_id == "overview" and not app.shared_state and not app.last_ai_responses
        assert not privacy_manager.ram_ephemeral_sessions
        assert not go("downlink-asr").last_tokens
        assert not go("avatar-stage").avatar_canvas.blocked_mode
        assert not errors, errors
        print("PASS: ten routes, five services, local playback, stale input, blocked replay, reset and reopen")
    finally:
        app._on_close()


if __name__ == "__main__":
    with patch("app.ollama_client.get_service_config", return_value={}):
        run()
