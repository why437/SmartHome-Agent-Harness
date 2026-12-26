"""主线程中的调度器。只校验并提交计划，不在这里执行设备操作。"""
from dataclasses import dataclass
from itertools import count

from home_tools import COMMANDS, validate_request, validate_text_plan
from rule_agent import Action, RuleAgent


@dataclass(frozen=True)
class ToolRequest:
    """入队时固定输入来源、动作和原因，执行期间不随界面变化。"""
    request_id: int
    source: str
    real_input: bool
    command: str
    tool: str
    action: str
    reason: str
    confirmed: bool = False  # 仅由本地界面提供，模型无权声明已确认


class AgentHarness:
    def __init__(self, enqueue, log):
        # 注入队列和日志函数，独立测试时可直接传入普通 Python 函数。
        self.enqueue = enqueue
        self.log = log
        self.ids = count(1)

    def handle_sensor_tick(self, context, limits):
        for candidate in RuleAgent.decide(context, limits):
            self.submit(context.mode, "自动", context.real_input, candidate)

    def handle_command(self, mode, source, cmd, real_input):
        # 识别入口不能伪装成自动采集。真实标记由识别线程提供。
        if source not in ("手势", "语音"):
            return self.reject("识别来源无效")
        return self.submit(mode, source, real_input, Action(cmd, "当前模式匹配"))

    def handle_text_plan(self, mode, actions, real_input, *, confirmed=False):
        """先整批校验，避免前一条已入队才发现后一条非法。"""
        if mode != "文本" or type(real_input) is not bool:
            return self.reject("文本模式或来源无效")
        if real_input and confirmed is not True:
            return self.reject("真机文本动作尚未确认")
        try:
            plan = validate_text_plan(actions)
        except ValueError as error:
            return self.reject(str(error))
        if not plan:
            self.log("未识别到明确的可用动作，未执行")
            return False
        reason = "文本建议已确认" if real_input else "文本模拟演示"
        for command in plan:
            if not self.submit(mode, "文本", real_input, Action(command, reason),
                               confirmed=confirmed):
                return False
        return True

    def reject(self, reason):
        self.log(f"拒绝指令 · {reason}")
        return False

    def submit(self, mode, source, real_input, candidate, *, confirmed=False):
        if type(mode) is not str or mode != source:
            return self.reject("来源与当前模式不匹配")
        if not isinstance(candidate, Action) or type(candidate.command) is not str:
            return self.reject("动作格式无效")
        target = COMMANDS.get(candidate.command)
        if target is None:
            return self.reject("未知指令")
        if type(target) is not tuple or len(target) != 2:
            return self.reject("工具参数格式无效")
        request = ToolRequest(next(self.ids), source, real_input, candidate.command,
                              *target, candidate.reason, confirmed=confirmed)
        try:
            validate_request(request)
        except ValueError as error:
            return self.reject(str(error))
        # 去重和入队在控制线程的同一把锁内完成，避免重复提交。
        if not self.enqueue(request):
            return False
        tag = "真实" if real_input else "模拟"
        self.log(f"#{request.request_id} {source} · {tag} · {request.command} · "
                 f"{request.reason} · 已入队")
        return True
