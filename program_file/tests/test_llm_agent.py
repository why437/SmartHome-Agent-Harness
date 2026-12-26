"""只用标准库测试模型协议，所有网络请求均被替换。"""
import json
import os
import unittest
from unittest.mock import Mock, patch

from agent_harness import AgentHarness
from home_tools import execute
from llm_agent import IntentError, LlmAgent, parse_actions


class LlmAgentTests(unittest.TestCase):
    def test_missing_key_never_connects(self):
        with patch.dict(os.environ, {"DASHSCOPE_API_KEY": ""}), patch("llm_agent.HTTPSConnection") as conn:
            with self.assertRaisesRegex(IntentError, "未配置"):
                LlmAgent().interpret("开灯")
            conn.assert_not_called()

    def test_request_and_response(self):
        # 模拟官方接口的外层响应，内部 content 仍是一段 JSON 字符串。
        with patch.dict(os.environ, {"DASHSCOPE_API_KEY": "dummy"}), patch("llm_agent.HTTPSConnection") as conn:
            client = conn.return_value
            response = client.getresponse.return_value
            response.status = 200
            choice = {"finish_reason": "stop", "message": {"content": '{"actions":["开灯","加湿"]}'}}
            response.read.return_value = json.dumps({"choices": [choice]}).encode()
            self.assertEqual(LlmAgent().interpret("开灯并加湿"), ("开灯", "加湿"))
            payload = json.loads(client.request.call_args.kwargs["body"])
            self.assertEqual(payload["model"], "qwen-flash")
            self.assertFalse(payload["enable_thinking"])
            self.assertEqual(payload["messages"][-1]["content"], "开灯并加湿")
            self.assertNotIn("dummy", str(payload))
            client.close.assert_called_once()
            choice["finish_reason"] = "length"
            response.read.return_value = json.dumps({"choices": [choice]}).encode()
            with self.assertRaises(IntentError):
                LlmAgent().interpret("开灯")

    def test_reject_entire_invalid_plan(self):
        self.assertEqual(parse_actions('{"actions":[]}'), ())
        for text in ("bad", "[]", '{"actions":"开灯"}', '{"actions":["开灯"],"confirmed":true}',
                     '{"actions":["开灯","未知"]}', '{"actions":["开灯","关灯"]}',
                     '{"actions":["加湿","加湿"]}', '{"actions":[{}]}',
                     '{"actions":[],"actions":["开灯"]}'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_actions(text)

    def test_timeout_and_late_response(self):
        with self.assertRaisesRegex(IntentError, "超时"):
            LlmAgent(Mock(side_effect=TimeoutError)).interpret("关灯")
        with patch("llm_agent.monotonic", side_effect=[0, 9]), self.assertRaisesRegex(IntentError, "超时"):
            LlmAgent(Mock(return_value='{"actions":["开灯"]}')).interpret("开灯")

    def test_no_partial_enqueue_or_unconfirmed_write(self):
        enqueue = Mock(return_value=True)
        harness = AgentHarness(enqueue, Mock())
        for plan in (["开灯", "未知"], ["加湿", "停止加湿"], ["开灯", "开灯"]):
            self.assertFalse(harness.handle_text_plan("文本", plan, True, confirmed=True))
        self.assertFalse(harness.handle_text_plan("文本", ["开灯"], True))
        self.assertFalse(harness.handle_text_plan("自动", ["开灯"], True, confirmed=True))
        self.assertFalse(harness.handle_command("文本", "文本", "开灯", True))
        enqueue.assert_not_called()
        self.assertTrue(harness.handle_text_plan("文本", ["开灯"], False))
        request = enqueue.call_args.args[0]
        from dataclasses import replace
        write = Mock()
        with self.assertRaises(ValueError):
            execute(replace(request, real_input=True), write)
        write.assert_not_called()
