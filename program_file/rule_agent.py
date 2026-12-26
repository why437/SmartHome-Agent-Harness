"""智能家居本地规则。只根据输入生成计划，不访问界面、配置文件或设备。"""
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # 只借用类型提示，运行时由调用者提供阈值，避免导入时读取个人配置。
    from home_config import Thresholds


@dataclass(frozen=True)
class HomeContext:
    """一轮采集的快照。来源随读数传递，不能根据数值猜测来源。"""
    mode: str
    temperature: float
    humidity: float
    light: int
    real_input: bool


@dataclass(frozen=True)
class Action:
    """候选指令和触发原因，尚未入队。"""
    command: str
    reason: str


@dataclass(frozen=True)
class ActionResult:
    """一次执行的结果。远程命令成功仍不能证明设备已到位。"""
    command: str
    ok: bool
    attempted_remote: bool


class RuleAgent:
    @staticmethod
    def decide(context: HomeContext, limits: "Thresholds") -> list[Action]:
        """按灯、加湿器、空调的顺序生成计划，去重由控制队列负责。"""
        if context.mode != "自动":
            return []

        # 三组规则独立判断。等于阈值或处在滞回区时，保持原目标。
        actions = []
        light = context.light
        if light < limits.light_low:
            actions.append(Action("开灯", f"光照 {light} 低于 {limits.light_low}"))
        elif light > limits.light_high:
            actions.append(Action("关灯", f"光照 {light} 高于 {limits.light_high}"))

        humidity = context.humidity
        if humidity < limits.humidity_low:
            actions.append(Action("加湿", f"湿度 {humidity}% 低于 {limits.humidity_low}%"))
        elif humidity > limits.humidity_high:
            actions.append(Action("停止加湿", f"湿度 {humidity}% 高于 {limits.humidity_high}%"))

        temperature = context.temperature
        if temperature > limits.temperature_high:
            actions.append(Action("制冷", f"温度 {temperature}℃ 高于 {limits.temperature_high}℃"))
        elif temperature < limits.temperature_low:
            actions.append(Action("停止制冷", f"温度 {temperature}℃ 低于 {limits.temperature_low}℃"))
        return actions
