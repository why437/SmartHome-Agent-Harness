# 智能家居 Agent Harness 框架技术报告

## 一、项目背景

本项目来源于智能家居实训课题，已有基础版本通过 PyQt5 实现了环境数据显示、阈值联动、手势控制和硬件桥接。为了将其升级为更完整、更适合简历展示的工程项目，系统计划引入 Agent Harness 架构。

Agent Harness 的核心思想是：将智能家居系统中的传感器读取、设备控制、手势识别、语音文本理解等能力封装为标准工具，由 Agent 根据当前环境状态、用户意图和控制策略统一调度工具。

该设计既保留实验箱真实硬件联动能力，又使系统具备更好的可扩展性、可解释性和智能化表达。

## 二、设计目标

系统升级后的目标如下：

- 支持温湿度、光照等环境数据采集。
- 支持 LED、继电器、舵机等设备控制。
- 支持自动模式、手势模式、自然语言模式。
- 支持规则 Agent 离线运行，保证现场演示稳定。
- 支持可选 LLM Agent，用于自然语言理解和复杂场景决策。
- 支持工具调用日志，记录 Agent 的输入、决策、动作和结果。
- 支持硬件在线读取，离线时自动退回模拟数据。
- 支持后续扩展摄像头、语音识别、数据可视化和历史记录。

## 三、总体架构

系统采用“上位机 + Agent Harness + 硬件桥接 + 实验箱”的分层结构。

```text
┌─────────────────────────────────────────┐
│ PyQt5 上位机界面                         │
│ 数据展示 / 模式切换 / 日志显示 / 用户输入 │
└───────────────────┬─────────────────────┘
                    │
                    v
┌─────────────────────────────────────────┐
│ Agent Harness                            │
│ 上下文构建 / Agent 选择 / 工具调度 / 日志 │
└───────────────────┬─────────────────────┘
                    │
        ┌───────────┴───────────┐
        v                       v
┌───────────────┐       ┌────────────────┐
│ RuleAgent      │       │ LlmAgent         │
│ 本地规则决策   │       │ 自然语言决策     │
└───────┬───────┘       └────────┬───────┘
        │                        │
        └───────────┬────────────┘
                    v
┌─────────────────────────────────────────┐
│ Tools 工具层                             │
│ read_sensors / read_gesture / control_*  │
└───────────────────┬─────────────────────┘
                    │
                    v
┌─────────────────────────────────────────┐
│ hardware_bridge.py                       │
│ SSH 调用实验箱脚本 / 离线模拟兜底         │
└───────────────────┬─────────────────────┘
                    │
                    v
┌─────────────────────────────────────────┐
│ RK3588 实验箱                             │
│ DHT11 / 光敏 / 手势 / LED / 继电器 / 舵机 │
└─────────────────────────────────────────┘
```

## 四、核心模块设计

### 4.1 PyQt5 上位机界面

界面负责与用户交互，并展示系统状态。它不直接写死所有控制逻辑，而是把传感器状态和用户输入交给 Agent Harness。

主要职责：

- 显示温度、湿度、光照数据。
- 显示当前数据源是真实硬件还是模拟数据。
- 提供自动、手势、自然语言等模式切换。
- 显示 Agent 决策日志。
- 显示设备状态，例如照明灯、加湿器、空调舵机。

当前已有文件：

- `main_threads.py`
- `smarthome.ui`
- `Ui_smarthome.py`

后续改造方向：

- 在自动模式中调用 `RuleAgent.decide()`。
- 在自然语言模式中调用 `LlmAgent.decide()`。
- 在日志区显示工具调用链路。

### 4.2 Agent Harness

Agent Harness 是项目的中间调度层，负责把界面、Agent 和工具连接起来。

核心职责：

- 构建统一上下文 `HomeContext`。
- 根据当前模式选择 RuleAgent 或 LlmAgent。
- 调用 Agent 获取动作计划。
- 根据动作计划调用对应工具。
- 记录每次决策和执行结果。
- 处理异常和硬件离线兜底。

建议接口：

```python
class AgentHarness:
    def __init__(self, tool_registry, rule_agent, llm_agent=None):
        ...

    def handle_sensor_tick(self, context):
        """自动模式下处理传感器刷新"""
        ...

    def handle_user_text(self, text, context):
        """自然语言模式下处理用户输入"""
        ...

    def execute_actions(self, actions):
        """执行 Agent 返回的工具调用计划"""
        ...
```

### 4.3 Context 上下文模型

上下文用于统一描述当前智能家居状态。

建议字段：

```python
class HomeContext:
    temperature: float
    humidity: float
    light: int
    mode: str
    is_hardware_real: bool
    device_states: dict
    user_text: str | None
    gesture_name: str | None
```

上下文的作用：

- 避免各模块到处传散乱参数。
- 方便 Agent 统一判断。
- 方便日志记录和测试。
- 后续可以扩展空气质量、人体检测、火焰检测等字段。

### 4.4 Tools 工具层

工具层封装具体动作。Agent 不直接调用 `hardware_bridge`，而是调用工具。

推荐工具：

| 工具名 | 功能 |
|---|---|
| `read_sensors` | 读取温湿度和光照 |
| `read_gesture` | 读取手势 |
| `turn_light_on` | 开灯 |
| `turn_light_off` | 关灯 |
| `turn_humidifier_on` | 开启加湿器 |
| `turn_humidifier_off` | 关闭加湿器 |
| `turn_aircon_on` | 开启空调舵机 |
| `turn_aircon_off` | 关闭空调舵机 |
| `log_event` | 记录事件 |

工具返回统一结构：

```python
{
    "ok": True,
    "tool": "turn_light_on",
    "real_hardware": True,
    "message": "照明灯已开启"
}
```

### 4.5 RuleAgent

RuleAgent 是本地规则智能体，不依赖网络和 API。它用于处理稳定、可解释、低延迟的自动控制。

推荐规则：

| 条件 | 动作 | 原因 |
|---|---|---|
| 光照 < 350 | 开灯 | 环境偏暗 |
| 光照 > 450 | 关灯 | 光照恢复正常 |
| 湿度 < 50 | 开加湿器 | 空气偏干 |
| 湿度 > 60 | 关加湿器 | 湿度恢复正常 |
| 温度 > 28 | 开空调 | 温度偏高 |
| 温度 < 24 | 关空调 | 温度较低 |

RuleAgent 输出动作计划：

```python
[
    {
        "tool": "turn_light_on",
        "reason": "当前光照 260 lux，低于阈值 350 lux"
    },
    {
        "tool": "turn_humidifier_on",
        "reason": "当前湿度 38%，低于阈值 50%"
    }
]
```

### 4.6 LlmAgent

LlmAgent 是可选扩展，用于处理自然语言和复杂场景。

适合处理的输入：

- “屋里有点暗”
- “我想睡觉了”
- “打开舒适模式”
- “家里没人了，关掉不必要设备”

不建议处理的场景：

- 每秒一次的传感器自动控制。
- 紧急硬件安全控制。
- 必须离线稳定运行的基础逻辑。

LlmAgent 推荐输出结构化动作，而不是直接执行命令：

```json
{
  "actions": [
    {
      "tool": "turn_light_off",
      "reason": "用户进入睡眠场景，应关闭照明"
    },
    {
      "tool": "turn_humidifier_on",
      "reason": "当前湿度较低，开启加湿器提升舒适度"
    }
  ]
}
```

## 五、数据流设计

### 5.1 自动模式数据流

```text
采集线程读取传感器
        ↓
构建 HomeContext
        ↓
AgentHarness.handle_sensor_tick()
        ↓
RuleAgent.decide(context)
        ↓
返回 actions
        ↓
Tools 执行动作
        ↓
hardware_bridge 控制实验箱
        ↓
界面显示日志和设备状态
```

### 5.2 手势模式数据流

```text
识别线程读取手势
        ↓
手势名映射为用户意图或工具动作
        ↓
AgentHarness 生成动作计划
        ↓
Tools 执行
        ↓
更新界面状态
```

### 5.3 自然语言模式数据流

```text
用户输入文字或语音识别结果
        ↓
构建 HomeContext + user_text
        ↓
LlmAgent 分析意图
        ↓
输出结构化 actions
        ↓
AgentHarness 校验动作
        ↓
Tools 执行动作
        ↓
界面显示解释和结果
```

## 六、与当前代码的对应关系

| 当前文件 | 当前作用 | Agent 化后的作用 |
|---|---|---|
| `main_threads.py` | 三线程 PyQt5 主程序 | 继续作为界面入口，调用 Harness |
| `hardware_bridge.py` | SSH 读写实验箱硬件 | 保留，作为工具层底层实现 |
| `box_sensor_read.py` | 实验箱端读取传感器 | 保留，输出标准 DATA 协议 |
| `box_gesture_read.py` | 实验箱端读取手势 | 保留，输出标准 GESTURE 协议 |
| `Ui_smarthome.py` | Qt UI 生成文件 | 保留，不建议手改 |
| `技术报告.md` | 当前项目报告 | 后续合并 Agent 架构说明 |

## 七、关键改造点

### 7.1 将阈值判断迁移到 RuleAgent

当前阈值判断在 `main_threads.py` 的 `on_data()` 中。后续应改为：

```python
context = HomeContext(temp, hum, light, mode, real, device_states)
actions = self.harness.handle_sensor_tick(context)
```

这样界面只负责传递状态，不负责写死业务规则。

### 7.2 将控制命令升级为队列

当前控制线程使用单个 `self.command` 保存指令。多个条件同时触发时，后来的命令可能覆盖前面的命令。后续应使用队列：

```python
from queue import Queue
self.command_queue = Queue()
```

这样可以保证一轮 Agent 决策生成的多个动作都能执行。

### 7.3 增加设备状态管理

系统需要维护设备当前状态，例如：

```python
device_states = {
    "light": False,
    "humidifier": False,
    "aircon": False,
}
```

这样 RuleAgent 可以避免重复开灯、重复加湿，也能实现恢复正常后自动关闭设备。

### 7.4 配置文件化

建议新增 `config.json`：

```json
{
  "hardware": {
    "host": "192.168.43.106",
    "user": "pi",
    "remote_dir": "/home/pi/python-sensor",
    "python": "/opt/archiconda3/envs/py38/bin/python",
    "use_real_hardware": true
  },
  "thresholds": {
    "light_low": 350,
    "light_high": 450,
    "humidity_low": 50,
    "humidity_high": 60,
    "temperature_high": 28,
    "temperature_low": 24
  },
  "agent": {
    "enable_llm": false
  }
}
```

## 八、测试设计

建议至少完成以下测试：

| 测试项 | 目标 |
|---|---|
| 模拟数据运行 | 不接实验箱时系统仍可启动 |
| 真实硬件读取 | SSH 返回 `DATA` 时正确解析 |
| 手势解析 | `GESTURE Up` 能映射到开灯动作 |
| RuleAgent 决策 | 输入低光照、低湿度时输出多条动作 |
| 指令队列 | 多条动作不会互相覆盖 |
| 离线兜底 | SSH 失败时退回模拟数据 |
| LlmAgent 关闭 | 不配置 API 时项目仍可运行 |

## 九、Vibe Coding 开发流程建议

本项目适合按 Vibe Coding 的流程推进，但需要保留清晰的规格文档，避免 AI 生成代码越来越散。

建议流程：

```text
1. 概要设计
   明确目标、技术选型、总体架构。

2. 模块级 Spec
   写清楚 Agent Harness、Tools、RuleAgent、UI 改造点。

3. 小步生成代码
   每次只让 AI 改一个模块，避免大面积重写。

4. 运行验证
   每次生成后执行语法检查和最小功能测试。

5. 记录决策
   把为什么这么设计写入文档，方便答辩和简历。

6. 项目包装
   README、截图、运行说明、演示脚本、简历描述。
```

## 十、总结

Agent Harness 不是为了让大模型替代所有代码，而是为智能家居系统提供一个清晰的调度框架。实验箱继续负责真实世界的采集和控制，PyQt5 负责展示和交互，RuleAgent 负责稳定的本地自动控制，LlmAgent 负责自然语言和复杂场景扩展。

通过该架构，项目可以从一个固定规则的智能家居 Demo，升级为一个具备工具调用、状态管理、决策解释和硬件联动能力的智能家居 Agent 系统，更适合作为简历项目和答辩展示项目。

