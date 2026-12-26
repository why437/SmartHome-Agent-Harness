"""只使用 Python 标准库验证调度和工具层，不加载 Qt 或硬件桥接层。"""
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from agent_harness import AgentHarness, ToolRequest
from home_config import Thresholds
from home_tools import COMMANDS, execute
from rule_agent import HomeContext


class HarnessTests(unittest.TestCase):
    def setUp(self):
        self.enqueue = Mock(return_value=True)
        self.write = Mock(return_value=(True, True))
        self.logs = []
        self.harness = AgentHarness(self.enqueue, self.logs.append)

    def test_reject_unknown_tool_and_invalid_arguments(self):
        # 模拟映射配置出错，坏参数在入队前就要被拒绝。
        for target in [("unknown", "on"), ("led", "toggle"), ("led", 1), ([], "on"),
                       ("led",), ("led", "on", "extra")]:
            with self.subTest(target=target), patch.dict(COMMANDS, {"开灯": target}):
                self.assertFalse(self.harness.handle_command("手势", "手势", "开灯", True))
        self.enqueue.assert_not_called()
        self.assertIn("未知工具", self.logs[0])
        self.assertIn("非法动作参数", self.logs[1])

    def test_reject_invalid_source_and_mode_mismatch(self):
        for mode, source, cmd, real in [
            ("自动", "手势", "开灯", True), ("自动", "自动", "开灯", True),
            ("未知", "未知", "开灯", True), ("语音", "语音", "开灯", True),
            ("手势", "手势", "开灯", "false"), ("手势", "手势", "开灯", 1),
            ("手势", "手势", "未注册", True), ("手势", "手势", [], False),
        ]:
            with self.subTest(mode=mode, source=source, cmd=cmd, real=real):
                self.assertFalse(self.harness.handle_command(mode, source, cmd, real))
        self.enqueue.assert_not_called()
        self.assertTrue(all("拒绝" in line for line in self.logs))

    def test_simulated_input_never_writes_hardware(self):
        self.harness.handle_sensor_tick(HomeContext("自动", 29, 38, 260, False), Thresholds())
        for source in ("手势", "语音"):
            self.harness.handle_command(source, source, "开灯", False)
        self.assertEqual(self.enqueue.call_count, 5)
        for call in self.enqueue.call_args_list:
            result = execute(call.args[0], self.write)
            self.assertTrue(result.ok)
            self.assertFalse(result.attempted_remote)
        self.write.assert_not_called()

    def test_valid_request_enqueued_once(self):
        self.assertTrue(self.harness.handle_command("手势", "手势", "开灯", True))
        self.enqueue.assert_called_once()
        request = self.enqueue.call_args.args[0]
        self.assertEqual((request.tool, request.action), ("led", "on"))
        self.write.assert_not_called()
        self.assertTrue(execute(request, self.write).attempted_remote)
        self.write.assert_called_once_with("led", "on")

    def test_execution_checks_request_again(self):
        # 即使未来新增调用者绕过调度器，也不能直接把非法参数送往设备。
        request = ToolRequest(1, "手势", True, "开灯", "led", "on", "测试")
        for change in (dict(tool="other"), dict(action="off"), dict(command="未知"),
                       dict(source="语音"), dict(real_input=1), dict(action=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                execute(replace(request, **change), self.write)
        self.write.assert_not_called()

    def test_queue_declined_request_has_no_success_log(self):
        self.enqueue.return_value = False
        self.assertFalse(self.harness.handle_command("手势", "手势", "开灯", True))
        self.assertEqual(self.logs, [])
