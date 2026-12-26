"""设备工具白名单。只有控制线程传入的写入函数能接触设备。"""
from rule_agent import ActionResult


COMMANDS = {
    "开灯": ("led", "on"), "关灯": ("led", "off"),
    "加湿": ("humidifier", "on"), "停止加湿": ("humidifier", "off"),
    "制冷": ("aircon", "on"), "停止制冷": ("aircon", "off"),
}


def validate_tool(tool, action):
    if type(tool) is not str or tool not in ("led", "humidifier", "aircon"):
        raise ValueError("未知工具")
    if type(action) is not str or action not in ("on", "off"):
        raise ValueError("非法动作参数")


def validate_text_plan(actions):
    """先检查整个计划，再冻结为元组，保证预览和执行使用同一份动作。"""
    if type(actions) not in (tuple, list) or len(actions) > 3:
        raise ValueError("动作列表格式或数量无效")
    seen = set()
    for command in actions:
        if type(command) is not str or command not in COMMANDS:
            raise ValueError("未知文本指令")
        tool, action = COMMANDS[command]
        validate_tool(tool, action)
        if tool in seen:
            raise ValueError("同一设备出现重复或冲突动作")
        seen.add(tool)
    return tuple(actions)


def validate_request(request):
    """入队前和执行前共用校验，拒绝指令与实际写入目标不一致的请求。"""
    if type(request.source) is not str or request.source not in ("自动", "手势", "语音", "文本"):
        raise ValueError("未知输入来源")
    if type(request.real_input) is not bool:
        raise ValueError("输入来源标记无效")
    if request.source == "语音" and request.real_input:
        raise ValueError("尚未接入真实语音")
    if request.source == "文本" and request.real_input and request.confirmed is not True:
        raise ValueError("真机文本动作尚未确认")
    validate_tool(request.tool, request.action)
    if type(request.command) is not str or COMMANDS.get(request.command) != (request.tool, request.action):
        raise ValueError("指令与工具参数不匹配")


def execute(request, write_device):
    """模拟请求直接返回，真实请求最多调用一次硬件桥接层。"""
    validate_request(request)
    if not request.real_input:
        return ActionResult(request.command, True, False)
    ok, attempted = write_device(request.tool, request.action)
    return ActionResult(request.command, ok, attempted)
