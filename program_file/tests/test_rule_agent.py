"""独立验证本地规则，无需 Qt 窗口、SSH 或实验箱。"""
import unittest
from dataclasses import replace

from home_config import Thresholds
from rule_agent import Action, HomeContext, RuleAgent


class RuleAgentTests(unittest.TestCase):
    def setUp(self):
        # 使用固定默认值，个人 config.json 不影响预期结果。
        self.limits = Thresholds()
        self.sample = HomeContext("自动", 29, 38, 260, True)

    def test_multiple_actions_in_order(self):
        self.assertEqual(RuleAgent.decide(self.sample, self.limits), [
            Action("开灯", "光照 260 低于 350"),
            Action("加湿", "湿度 38% 低于 50%"),
            Action("制冷", "温度 29℃ 高于 28℃"),
        ])

    def test_opposite_actions(self):
        context = HomeContext("自动", 23, 61, 451, True)
        actions = RuleAgent.decide(context, self.limits)
        self.assertEqual([a.command for a in actions], ["关灯", "停止加湿", "停止制冷"])

    def test_threshold_boundaries(self):
        for values in [(24, 50, 350), (26, 55, 400), (28, 60, 450)]:
            with self.subTest(values=values):
                context = HomeContext("自动", *values, real_input=True)
                self.assertEqual(RuleAgent.decide(context, self.limits), [])

    def test_manual_modes_do_not_plan(self):
        for mode in ("手势", "语音", "未知"):
            with self.subTest(mode=mode):
                context = replace(self.sample, mode=mode)
                self.assertEqual(RuleAgent.decide(context, self.limits), [])

    def test_custom_thresholds(self):
        limits = Thresholds(light_low=250, humidity_low=35, temperature_high=28.5)
        self.assertEqual(RuleAgent.decide(self.sample, limits),
                         [Action("制冷", "温度 29℃ 高于 28.5℃")])

    def test_simulated_input_keeps_its_source(self):
        # 同样的读数生成同样的建议，来源由窗口随指令传给队列。
        simulated = replace(self.sample, real_input=False)
        self.assertEqual(RuleAgent.decide(simulated, self.limits),
                         RuleAgent.decide(self.sample, self.limits))
        self.assertIs(simulated.real_input, False)
