"""在同一线程内逐轮运行工作循环，使用真实 Qt 信号，替换所有 SSH 调用。"""
import unittest
from unittest.mock import patch

from PyQt5.QtWidgets import QApplication

import main_threads as app


class InputIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        bridge = app.hardware_bridge
        self.ssh = self.replace(bridge, "_ssh")
        self.replace(bridge, "_connected_cache", True)
        self.replace(bridge, "USE_REAL_HARDWARE", True)
        self.write = self.replace(bridge, "control_device")
        self.write.return_value = (True, True)
        self.replace(app.random, "choice").return_value = "开灯"
        with patch.object(app.QThread, "start"):
            self.window = app.MainApp()
        self.addCleanup(self.window.close)

    def replace(self, target, name, *args):
        replacement = patch.object(target, name, *args)
        self.addCleanup(replacement.stop)
        return replacement.start()

    def run_once(self, thread):
        with patch.object(app.time, "sleep", side_effect=lambda _: thread.stop()):
            thread.run()

    def check_light(self, simulated):
        self.run_once(self.window.control_thread)
        label = self.window.st_led_l.text()
        self.assertIn("● 开", label)  # 确保确实产生了动作
        if simulated:
            self.write.assert_not_called()
            self.assertIn("模拟", label)
            self.assertIn("未下发硬件", self.window.text_log.toPlainText())
        else:
            self.write.assert_called_once_with("led", "on")
            self.assertNotIn("模拟", label)
        self.ssh.assert_called_once()  # 只有读取请求

    def test_invalid_sensor_data_while_online(self):
        self.ssh.return_value = "DATA -- -- --"
        self.replace(app.random, "uniform").side_effect = [26.0, 55.0]
        self.replace(app.random, "randint").return_value = 200
        self.run_once(self.window.collect_thread)
        self.check_light(simulated=True)

    def test_failed_gesture_script_while_online(self):
        self.ssh.return_value = None
        self.window.set_mode("手势")
        self.run_once(self.window.recognize_thread)
        self.check_light(simulated=True)

    def test_random_voice_with_working_gesture_sensor(self):
        self.ssh.return_value = "GESTURE Up"
        self.window.set_mode("语音")
        self.run_once(self.window.recognize_thread)
        self.check_light(simulated=True)

    def test_real_gesture(self):
        self.ssh.return_value = "GESTURE Up"
        self.window.set_mode("手势")
        self.run_once(self.window.recognize_thread)
        self.check_light(simulated=False)

    def test_real_sensor_data(self):
        self.ssh.return_value = "DATA 26.0 55.0 200"
        self.run_once(self.window.collect_thread)
        self.check_light(simulated=False)
