"""替换 SSH 子进程，验证远程执行结果如何传到离屏窗口。"""
import subprocess
import unittest
from unittest.mock import patch

from PyQt5.QtWidgets import QApplication

import main_threads as app


class ControlResultTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        with patch.object(app.QThread, "start"):
            self.window = app.MainApp()
        self.addCleanup(self.window.close)
        ssh = patch.object(subprocess, "run")
        self.run_ssh = ssh.start()
        self.addCleanup(ssh.stop)

    def run_light(self, online=True):
        thread = self.window.control_thread
        self.window.set_mode("手势")
        self.window.on_command("手势", "开灯", True)
        with patch.multiple(app.hardware_bridge, USE_REAL_HARDWARE=True,
                            _connected_cache=online, _retry_at=0.0 if online else float("inf")):
            # 同步消费一次，直接检查结果信号更新后的界面。
            self.assertTrue(thread.process_next())
        if online:
            self.run_ssh.assert_called_once()
        else:
            self.run_ssh.assert_not_called()

    def test_timeout(self):
        self.check_failure(subprocess.TimeoutExpired("ssh", 5))

    def test_nonzero_exit(self):
        self.check_failure(subprocess.CompletedProcess(["ssh"], 1, ""))

    def test_empty_stdout(self):
        self.run_ssh.return_value = subprocess.CompletedProcess(["ssh"], 0, "")
        self.run_light()
        self.assertIn("● 开", self.window.st_led_l.text())
        self.assertIn("未回读", self.window.st_led_l.text())

    def test_offline(self):
        self.run_light(online=False)
        self.assertIn("状态未知", self.window.st_led_l.text())
        self.assertIn("未下发硬件", self.window.text_log.toPlainText())

    def check_failure(self, failure):
        # 先完成一次成功写入，再验证后续失败会清除旧状态。
        self.run_ssh.side_effect = [subprocess.CompletedProcess(["ssh"], 0, ""), failure]
        self.run_light()
        self.assertIn("● 开", self.window.st_led_l.text())
        self.run_ssh.reset_mock()
        self.run_light()
        self.assertNotIn("● 开", self.window.st_led_l.text())
        self.assertIn("状态未知", self.window.st_led_l.text())
        self.assertIn("执行失败", self.window.text_log.toPlainText())
        self.assertIn("远程命令失败或超时", self.window.text_log.toPlainText())
