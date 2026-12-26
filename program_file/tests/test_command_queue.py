"""离线验证指令顺序、模式切换、输入来源和控制线程退出。"""
import unittest
from threading import Event
from unittest.mock import call, patch

from PyQt5.QtWidgets import QApplication

import main_threads as app
from home_config import HomeConfig


class CommandQueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        # 固定默认阈值，避免个人配置影响回归测试。
        config = patch.object(app, "CONFIG", HomeConfig())
        config.start()
        self.addCleanup(config.stop)
        # 禁止实际 SSH 访问。只在并发测试中显式启动控制线程。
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
        self.addCleanup(self.stop_window)

    def stop_window(self):
        # 在移除硬件替身之前等待控制线程结束。
        self.window.close()
        self.assertTrue(self.control.wait(2000))

    def test_one_sample_runs_three_actions_in_order(self):
        self.window.on_data(29, 40, 200, True)
        for _ in range(3):
            self.assertTrue(self.control.process_next())
        self.assertFalse(self.control.process_next())
        self.assertEqual(self.write.call_args_list, [
            call("led", "on"), call("humidifier", "on"), call("aircon", "on"),
        ])

    def test_switching_away_and_back_cancels_old_commands(self):
        self.window.on_data(29, 40, 200, True)
        self.window.set_mode("手势")
        self.window.set_mode("自动")
        self.assertFalse(self.control.process_next())
        self.write.assert_not_called()
        log = self.window.text_log.toPlainText()
        for label in ("#1 开灯", "#2 加湿", "#3 制冷"):
            self.assertIn(label + " · 切换模式，已取消", log)

    def test_reselecting_current_mode_keeps_commands(self):
        self.window.on_data(26, 55, 200, True)
        self.window.set_mode("自动")
        self.assertTrue(self.control.process_next())
        self.write.assert_called_once_with("led", "on")

    def test_mixed_sources_preserve_results(self):
        results = []
        self.control.action_ready.connect(
            lambda req, result: results.append((req.command, result.ok, result.attempted_remote))
        )
        self.window.set_mode("手势")
        self.window.on_command("手势", "开灯", False)
        self.window.on_command("手势", "加湿", True)
        self.window.on_command("手势", "制冷", False)
        for _ in range(3):
            self.assertTrue(self.control.process_next())
        self.write.assert_called_once_with("humidifier", "on")
        self.assertEqual(results, [
            ("开灯", True, False), ("加湿", True, True), ("制冷", True, False),
        ])

    def test_stop_discards_pending_and_rejects_late_commands(self):
        self.window.set_mode("手势")
        self.window.on_command("手势", "开灯", True)
        self.assertEqual(len(self.control.pending), 1)
        self.control.stop()
        self.window.on_command("手势", "制冷", True)
        self.assertFalse(self.control.pending)
        self.assertFalse(self.control.process_next())
        self.write.assert_not_called()

    def test_reason_and_result_share_request_id(self):
        self.window.on_data(26, 55, 260, True)
        self.window.on_data(26, 55, 270, True)
        self.assertTrue(self.control.process_next())
        self.assertFalse(self.control.process_next())
        lines = self.window.text_log.toPlainText().splitlines()
        records = [line for line in lines if "#1 " in line]
        self.assertEqual(len(records), 2)
        self.assertIn("光照 260 低于 350", records[0])
        self.assertIn("命令成功，未回读", records[1])
        self.assertEqual(sum("已入队" in line for line in lines), 1)

    def test_tool_failure_does_not_stop_next_request(self):
        self.write.side_effect = [RuntimeError("private detail"), (True, True)]
        self.window.on_data(26, 40, 200, True)
        self.assertTrue(self.control.process_next())
        self.assertTrue(self.control.process_next())
        self.assertEqual(self.control.snapshot(True)["led"], ("失败", None))
        self.assertEqual(self.control.snapshot(True)["humidifier"], ("成功", "on"))
        log = self.window.text_log.toPlainText()
        self.assertIn("#1 开灯 · 执行失败", log)
        self.assertIn("#2 加湿 · 命令成功", log)
        self.assertNotIn("private detail", log)

    def test_stop_wakes_idle_worker(self):
        # 用事件确认线程已经进入等待路径，避免用 sleep 猜测时序。
        waiting = Event()
        original_wait = self.control.condition.wait

        def observe_wait(timeout=None):
            waiting.set()
            return original_wait(timeout)

        with patch.object(self.control.condition, "wait", side_effect=observe_wait):
            self.control.start()
            self.assertTrue(waiting.wait(2))
            self.control.stop()
            self.assertTrue(self.control.wait(2000))
        self.write.assert_not_called()

    def test_switch_during_write_keeps_only_new_mode_pending(self):
        started, release, completed = Event(), Event(), Event()

        def write(device, action):
            # 开灯模拟一次阻塞的远程调用，手势关灯标志着新模式动作已执行。
            if (device, action) == ("led", "on"):
                started.set()
                release.wait(3)
            elif (device, action) == ("led", "off"):
                completed.set()
            return True, True

        self.write.side_effect = write
        self.control.start()
        self.window.on_data(29, 40, 200, True)
        try:
            self.assertTrue(started.wait(2))
            self.window.set_mode("手势")
            self.window.on_command("手势", "关灯", True)
        finally:
            release.set()
        self.assertTrue(completed.wait(2))
        self.control.stop()
        self.assertTrue(self.control.wait(2000))
        self.assertEqual(self.write.call_args_list, [call("led", "on"), call("led", "off")])
