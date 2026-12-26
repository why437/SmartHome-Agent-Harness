"""在同一线程内逐轮运行工作循环，使用真实 Qt 信号，替换所有 SSH 调用。"""
import unittest
from unittest.mock import patch

from PyQt5.QtWidgets import QApplication

import main_threads as app
from home_config import HomeConfig


class InputIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        # 固定默认阈值，避免个人配置影响回归测试。
        config = patch.object(app, "CONFIG", HomeConfig())
        config.start()
        self.addCleanup(config.stop)
        bridge = app.hardware_bridge
        self.ssh = self.replace(bridge, "_ssh")
        self.replace(bridge, "_connected_cache", True)
        self.replace(bridge, "_retry_at", 0.0)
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
        # 让本轮等待正常结束（包含模拟语音），下一轮检查时退出。
        with patch.object(thread.stop_event, "wait", side_effect=lambda _: thread.stop()):
            thread.run()

    def run_control_once(self):
        # 边界温度可能没有动作，非阻塞取队避免等待下一次采集。
        self.window.control_thread.process_next()

    def test_cooling_boundaries(self):
        for temp, action, state in [
            (29, "on", "● 开"), (28, None, "● 开"),
            (26, None, "● 开"), (24, None, "● 开"),
            (23, "off", "○ 关"), (24, None, "○ 关"),
            (26, None, "○ 关"), (28, None, "○ 关"),
        ]:
            with self.subTest(temp=temp, state=state):
                self.write.reset_mock()
                # 光照取滞回区中间值，避免同时触发自动关灯。
                self.window.on_data(temp, 55, 400, True)
                self.run_control_once()
                if action is None:
                    self.write.assert_not_called()
                else:
                    self.write.assert_called_once_with("aircon", action)
                self.assertIn(state, self.window.st_air_l.text())

    def test_simulated_cooling(self):
        for temp, state in [(29, "● 开"), (23, "○ 关")]:
            self.window.on_data(temp, 55, 400, False)
            self.run_control_once()
            self.assertIn(state + "（模拟）", self.window.st_air_l.text())
        self.write.assert_not_called()
        self.ssh.assert_not_called()

    def test_failed_cooling_stop(self):
        self.window.on_data(29, 55, 400, True)
        self.run_control_once()
        self.assertIn("● 开", self.window.st_air_l.text())
        self.write.reset_mock()
        self.write.return_value = (False, True)
        self.window.on_data(23, 55, 400, True)
        self.run_control_once()
        self.write.assert_called_once_with("aircon", "off")
        self.assertIn("状态未知", self.window.st_air_l.text())

    def test_cooling_only_in_auto_mode(self):
        for mode in ("手势", "语音"):
            self.window.set_mode(mode)
            for temp in (23, 29):
                self.window.on_data(temp, 55, 400, True)
                self.run_control_once()
                self.write.assert_not_called()

    def check_light(self, simulated):
        self.run_control_once()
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
