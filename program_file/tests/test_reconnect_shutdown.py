"""模拟 SSH 和重试时钟，使用真实的 Qt 工作线程验证退出。"""
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic
from unittest.mock import patch

from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

import hardware_bridge as bridge
import main_threads as app


def response(output="", code=0):
    return subprocess.CompletedProcess(["ssh"], code, output)


class ReconnectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        state = patch.multiple(bridge, USE_REAL_HARDWARE=True,
                               _connected_cache=None, _retry_at=0.0)
        state.start()
        self.addCleanup(state.stop)
        process = patch.object(bridge.subprocess, "run")
        self.ssh = process.start()
        self.addCleanup(process.stop)
        clock = patch.object(bridge, "monotonic", return_value=100.0)
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    def test_offline_then_online(self):
        self.ssh.side_effect = [response(code=255), response("OK"), response("DATA 25 55 400")]
        self.assertFalse(bridge.read_sensors()[-1])
        self.clock.return_value = 104.9
        self.assertEqual(bridge.read_gesture(), (None, False))
        self.ssh.assert_called_once()
        self.clock.return_value = 105
        self.assertEqual(bridge.read_sensors(), (25, 55, 400, True))
        self.assertEqual(self.ssh.call_count, 3)

    def test_connection_lost_then_recovered(self):
        self.ssh.side_effect = [response("OK"), subprocess.TimeoutExpired("ssh", 5),
                                response("OK"), response("GESTURE Up")]
        self.assertEqual(bridge.control_device("led", "on"), (False, True))
        self.assertFalse(bridge.is_box_online())
        self.clock.return_value += bridge.RETRY_SECONDS
        self.assertEqual(bridge.read_gesture(), ("Up", True))
        # 恢复后没有自动重放此前超时的开灯请求。
        self.assertEqual(self.ssh.call_count, 4)

    def test_script_error_does_not_disconnect_other_sensors(self):
        self.ssh.side_effect = [response("OK"), response(code=1), response("DATA 24 55 300")]
        self.assertEqual(bridge.read_gesture(), (None, False))
        self.assertTrue(bridge.read_sensors()[-1])

    def test_concurrent_probe(self):
        entered, release = Event(), Event()

        def probe(*args, **kwargs):
            entered.set()
            release.wait(3)
            return response("OK")

        self.ssh.side_effect = probe
        with ThreadPoolExecutor(max_workers=3) as pool:
            requests = [pool.submit(bridge.is_box_online) for _ in range(3)]
            try:
                self.assertTrue(entered.wait(2))
            finally:
                release.set()
            self.assertTrue(all(f.result(timeout=2) for f in requests))
        self.ssh.assert_called_once()

    def open_window(self):
        # 延迟启动，方便在工作线程进入等待前布置观察点。
        with patch.object(app.QThread, "start"):
            window = app.MainApp()
        self.addCleanup(self.finish_window, window)
        window.show()
        return window

    def finish_window(self, window):
        window.close()
        for worker in window.workers:
            self.assertTrue(worker.wait(4000))
        window.close()

    def assert_closed(self, window):
        # 让主线程继续处理计时器和信号，给异常情况设定测试截止时间。
        deadline = monotonic() + 2
        while window.isVisible() and monotonic() < deadline:
            QTest.qWait(10)
        self.assertFalse(window.isVisible())
        self.assertFalse(window.close_timer.isActive())
        for worker in window.workers:
            self.assertFalse(worker.isRunning())

    def test_shutdown_with_empty_queue(self):
        bridge.USE_REAL_HARDWARE = False
        window = self.open_window()
        waiting = Event()
        condition = window.control_thread.condition
        original = condition.wait

        def observe(timeout=None):
            waiting.set()
            return original(timeout)

        with patch.object(condition, "wait", side_effect=observe):
            for worker in window.workers:
                worker.start()
            self.assertTrue(waiting.wait(2))
            window.close()
            self.assert_closed(window)
        self.ssh.assert_not_called()

    def test_shutdown_during_ssh(self):
        window = self.open_window()
        bridge._connected_cache = True
        release = Event()
        entered = {key: Event() for key in ("box_sensor_read", "box_gesture_read", "digitalWrite")}

        def blocked(cmd, **kwargs):
            for key, flag in entered.items():
                if key in cmd[-1]:
                    flag.set()
            release.wait(4)
            raise subprocess.TimeoutExpired("ssh", 5)

        self.ssh.side_effect = blocked
        window.set_mode("手势")
        window.on_command("手势", "开灯", True)
        window.on_command("手势", "关灯", True)
        for worker in window.workers:
            worker.start()
        try:
            self.assertTrue(all(flag.wait(1) for flag in entered.values()))
            self.assertFalse(window.close())
            self.assertFalse(window.close())
            self.assertTrue(window.isVisible())
            self.assertTrue(window.close_timer.isActive())
            window.on_data(30, 40, 200, True)
            self.assertFalse(window.control_thread.pending)
        finally:
            release.set()
        self.assert_closed(window)
        self.assertEqual(self.ssh.call_count, 3)

    def test_shutdown_during_probe_skips_followup_reads(self):
        window = self.open_window()
        entered, release = Event(), Event()

        def probe(*args, **kwargs):
            entered.set()
            release.wait(3)
            return response("OK")

        self.ssh.side_effect = probe
        for worker in window.workers:
            worker.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertFalse(window.close())
        finally:
            release.set()
        self.assert_closed(window)
        self.ssh.assert_called_once()
