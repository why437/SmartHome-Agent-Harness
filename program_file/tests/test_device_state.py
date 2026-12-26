"""离屏验证自动控制规则。硬件写入与 SSH 均替换为测试对象。"""
import unittest
from threading import Event
from unittest.mock import call, patch

from PyQt5.QtWidgets import QApplication

import main_threads as app
from home_config import HomeConfig


class DeviceStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        # 固定默认阈值，避免个人配置影响回归测试。
        config = patch.object(app, "CONFIG", HomeConfig())
        config.start()
        self.addCleanup(config.stop)
        ssh = patch.object(app.hardware_bridge, "_ssh", return_value=None)
        self.ssh = ssh.start()
        self.addCleanup(ssh.stop)
        self.addCleanup(self.ssh.assert_not_called)
        writer = patch.object(app.hardware_bridge, "control_device", return_value=(True, True))
        self.write = writer.start()
        self.addCleanup(writer.stop)
        with patch.object(app.QThread, "start"):
            self.window = app.MainApp()
        self.control = self.window.control_thread
        self.addCleanup(self.close_window)

    def close_window(self):
        self.window.close()
        self.assertTrue(self.control.wait(2000))

    def drain(self):
        # 在主线程同步执行已排队的指令，便于断言 Qt 标签。
        while self.control.process_next():
            pass

    def test_unknown_and_inclusive_boundaries(self):
        for temp, hum, light in [(24, 50, 350), (28, 60, 450), (26, 55, 400)]:
            self.window.on_data(temp, hum, light, True)
            self.assertFalse(self.control.process_next())
        for label in (self.window.st_led_l, self.window.st_hum_l, self.window.st_air_l):
            self.assertEqual(label.text(), "状态未知")
        self.write.assert_not_called()

    def test_light_hysteresis_from_off(self):
        self.window.on_data(26, 55, 520, True)
        self.drain()
        self.write.assert_called_once_with("led", "off")
        self.write.reset_mock()
        for light, state in [(260, "● 开"), (270, "● 开"), (370, "● 开"),
                             (460, "○ 关"), (370, "○ 关")]:
            self.window.on_data(26, 55, light, True)
            self.drain()
            self.assertIn(state, self.window.st_led_l.text())
        self.assertEqual(self.write.call_args_list, [call("led", "on"), call("led", "off")])

    def test_repeated_samples_before_and_after_completion(self):
        for _ in range(12):
            self.window.on_data(29, 40, 200, True)
        self.assertEqual(len(self.control.pending), 3)
        self.assertIn("排队中", self.window.st_hum_l.text())
        self.drain()
        for sample in [(29, 40, 200), (24, 60, 450), (23, 61, 451), (23, 61, 451)]:
            self.window.on_data(*sample, True)
            self.drain()
        self.assertEqual(self.write.call_args_list, [
            call("led", "on"), call("humidifier", "on"), call("aircon", "on"),
            call("led", "off"), call("humidifier", "off"), call("aircon", "off"),
        ])
        self.assertIn("○ 关", self.window.st_hum_l.text())
        self.assertIn("未回读", self.window.st_hum_l.text())

    def test_queued_opposite_target_is_not_lost(self):
        for light in [260, 460, 470, 260, 270]:
            self.window.on_data(26, 55, light, True)
        self.drain()
        self.assertEqual(self.write.call_args_list, [
            call("led", "on"), call("led", "off"), call("led", "on"),
        ])

    def test_cancel_restores_previous_result_and_allows_new_request(self):
        self.window.on_data(26, 55, 260, True)
        self.drain()
        self.window.on_data(26, 55, 460, True)
        self.window.set_mode("手势")
        self.assertIn("● 开", self.window.st_led_l.text())
        self.window.set_mode("自动")
        self.window.on_data(26, 55, 460, True)
        self.drain()
        self.assertEqual(self.write.call_args_list, [call("led", "on"), call("led", "off")])

    def test_failure_invalidates_previous_success_and_allows_retry(self):
        self.write.side_effect = [(True, True), (False, False), (True, True)]
        self.window.on_data(26, 40, 400, True)
        self.drain()
        self.window.on_data(26, 70, 400, True)
        self.drain()
        self.assertIn("状态未知", self.window.st_hum_l.text())
        self.window.on_data(26, 70, 400, True)
        self.drain()
        self.assertIn("○ 关", self.window.st_hum_l.text())
        self.assertEqual(self.write.call_count, 3)

    def test_real_and_simulated_states_are_independent(self):
        self.window.on_data(26, 55, 260, False)
        self.window.on_data(26, 55, 260, True)
        self.drain()
        self.assertIn("未回读", self.window.st_led_l.text())
        self.window.on_data(26, 55, 460, False)
        self.drain()
        self.assertIn("○ 关（模拟）", self.window.st_led_l.text())
        self.window.on_data(26, 55, 260, True)
        self.drain()
        self.assertIn("● 开", self.window.st_led_l.text())
        self.write.assert_called_once_with("led", "on")

    def test_manual_repeats_still_execute(self):
        self.window.set_mode("手势")
        for _ in range(2):
            self.window.on_command("手势", "开灯", True)
        self.drain()
        self.assertEqual(self.write.call_args_list, [call("led", "on")] * 2)

    def test_late_result_does_not_replace_new_mode_display(self):
        # 暂不处理主线程事件，确保真实开灯的结果信号晚于切换语音模式。
        started, release, completed = Event(), Event(), Event()

        def slow_write(device, action):
            started.set()
            release.wait(3)
            return True, True

        self.write.side_effect = slow_write
        # 直接连接只设置同步事件，不从工作线程访问窗口。
        self.control.action_ready.connect(
            lambda request, result: completed.set() if request.command == "关灯" else None,
            app.Qt.DirectConnection,
        )
        self.control.start()
        try:
            self.window.on_data(26, 55, 260, True)
            self.assertTrue(started.wait(2))
            self.window.set_mode("语音")
            self.window.on_command("语音", "关灯", False)
            self.assertIn("模拟", self.window.st_led_l.text())
            self.assertIn("排队中", self.window.st_led_l.text())
        finally:
            release.set()
        # 等模拟动作也完成后再统一处理窗口信号。
        self.assertTrue(completed.wait(2))
        self.control.stop()
        self.assertTrue(self.control.wait(2000))
        self.qt.processEvents()
        self.assertIn("○ 关（模拟）", self.window.st_led_l.text())
        self.assertEqual(self.control.snapshot(True)["led"], ("成功", "on"))
        self.write.assert_called_once_with("led", "on")

    def test_duplicate_during_remote_write(self):
        # 用事件固定时序，让第二轮采集发生在第一条写入尚未返回时。
        started, release = Event(), Event()

        def slow_write(device, action):
            started.set()
            release.wait(3)
            return True, True

        self.write.side_effect = slow_write
        self.control.start()
        try:
            self.window.on_data(26, 55, 260, True)
            self.assertTrue(started.wait(2))
            self.qt.processEvents()
            self.assertIn("执行中", self.window.st_led_l.text())
            self.window.on_data(26, 55, 270, True)
            self.assertEqual(self.control.snapshot(True)["led"], ("执行中", "on"))
        finally:
            release.set()
        with self.control.condition:
            self.assertFalse(self.control.pending)
        self.control.stop()
        self.assertTrue(self.control.wait(2000))
        self.qt.processEvents()
        self.assertIn("未回读", self.window.st_led_l.text())
        self.write.assert_called_once_with("led", "on")
