"""离屏运行真实的文本线程，模拟百炼服务和设备写入。"""
import os
import unittest
from threading import Event
from time import monotonic
from unittest.mock import Mock, call, patch

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

import main_threads as app
from home_config import Hardware, HomeConfig
from llm_agent import LlmAgent


class TextControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def replace(self, replacement):
        self.addCleanup(replacement.stop)
        return replacement.start()

    def setUp(self):
        self.replace(patch.dict(os.environ, {"DASHSCOPE_API_KEY": ""}))
        self.replace(patch("llm_agent.HTTPSConnection", side_effect=AssertionError))
        self.replace(patch.object(app, "CONFIG", HomeConfig()))
        self.write = self.replace(patch.object(app.hardware_bridge, "control_device", return_value=(True, True)))
        self.request = Mock(return_value='{"actions":["开灯","加湿"]}')
        self.factory = self.replace(patch.object(app, "LlmAgent", return_value=LlmAgent(self.request)))
        # 仅禁用启动时的三个后台线程。发送按钮仍会启动真实的 IntentThread。
        with patch.object(app.QThread, "start"):
            self.window = app.MainApp()
        self.addCleanup(self.cleanup_window)
        self.window.show()
        self.window.btn_text.click()
        self.assertTrue(self.window.text_input.isVisible())
        self.window.text_input.setText("请开灯并加湿")
        self.control = self.window.control_thread

    def cleanup_window(self):
        self.window.close()
        self.wait_for_reply()
        self.window.close()

    def wait_for_reply(self):
        deadline = monotonic() + 4
        while self.window.intent_thread is not None and monotonic() < deadline:
            QTest.qWait(10)
        self.assertIsNone(self.window.intent_thread)

    def send(self):
        self.window.btn_send.click()
        self.wait_for_reply()

    def use_hardware(self):
        app.CONFIG = HomeConfig(hardware=Hardware(use_real_hardware=True))
        self.window.set_mode("自动")
        self.window.set_mode("文本")

    def test_simulation_never_writes(self):
        self.send()
        self.assertFalse(self.window.btn_confirm.isVisible())
        self.assertEqual(len(self.control.pending), 2)
        self.assertTrue(self.control.process_next())
        self.assertTrue(self.control.process_next())
        self.write.assert_not_called()
        self.assertIn("模拟输入", self.window.text_log.toPlainText())

    def test_real_requires_one_confirmation(self):
        self.use_hardware()
        self.send()
        self.assertIn("开灯、加湿", self.window.text_hint.text())
        self.assertTrue(self.window.btn_confirm.isVisible())
        self.assertTrue(self.window.btn_cancel.isVisible())
        self.assertFalse(self.control.pending)
        self.window.btn_confirm.click()
        self.window.confirm_text()
        self.assertEqual(len(self.control.pending), 2)
        self.assertTrue(self.control.process_next())
        self.assertTrue(self.control.process_next())
        self.assertEqual(self.write.call_args_list, [call("led", "on"), call("humidifier", "on")])

    def test_cancel_and_mode_switch_discard_confirmation(self):
        self.use_hardware()
        self.send()
        self.window.btn_cancel.click()
        self.window.confirm_text()
        self.send()
        self.window.set_mode("手势")
        self.window.set_mode("文本")
        self.window.confirm_text()
        self.assertFalse(self.control.pending)
        self.write.assert_not_called()

    def test_missing_key_does_not_affect_auto(self):
        self.factory.return_value = LlmAgent()
        self.send()
        self.assertIn("未配置", self.window.text_log.toPlainText())
        self.assertFalse(self.control.pending)
        self.window.set_mode("自动")
        self.window.on_data(29, 38, 260, False)
        self.assertEqual(len(self.control.pending), 3)
        self.factory.assert_called_once()

    def test_timeout_or_bad_output_no_actions(self):
        self.request.side_effect = [TimeoutError(), '{"actions":["开灯","未知"]}', '{"actions":[]}']
        for _ in range(3):
            self.send()
            self.assertFalse(self.control.pending)
            self.assertFalse(self.window.pending_plan)
        self.write.assert_not_called()

    def start_blocked_request(self):
        started, release = Event(), Event()
        self.addCleanup(release.set)

        def wait_for_service(*args, **kwargs):
            started.set()
            release.wait(3)
            return '{"actions":["开灯"]}'

        self.request.side_effect = wait_for_service
        self.window.send_text()
        self.assertTrue(started.wait(2))
        return release

    def test_mode_roundtrip_ignores_late_reply(self):
        release = self.start_blocked_request()
        self.window.send_text()
        self.window.set_mode("自动")
        self.window.set_mode("文本")
        release.set()
        self.wait_for_reply()
        self.request.assert_called_once()
        self.assertFalse(self.control.pending)
        self.assertTrue(self.window.btn_send.isEnabled())

    def test_close_during_request(self):
        release = self.start_blocked_request()
        self.assertFalse(self.window.close())
        release.set()
        self.wait_for_reply()
        QTest.qWait(100)
        self.assertFalse(self.window.isVisible())
        self.assertFalse(self.control.pending)
        self.write.assert_not_called()
