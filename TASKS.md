# 智能家居项目任务清单

开发约定见 [AGENTS.md](AGENTS.md)，已完成的变更见 [CHANGELOG.md](CHANGELOG.md)。每项后半句给出验收条件。建议先做 P0，防止调试时误操作真实设备。

## 已完成的准备工作

- [x] 整理[技术选型说明](program_file/技术选型说明.md)和[Agent Harness 框架技术报告](program_file/Agent_Harness框架技术报告.md)。
- [x] 编写[第七章源码导读](program_file/第七章源码导读.md)，跟踪读数、决策和设备调用。
- [x] 建立开发指南、任务清单和变更记录。
- [x] 建立本地 Git 版本基线，约定源码写入前先审查 Diff，整理 [Git 学习指南](Git学习指南.md)。

## P0　先保证演示和真实执行可区分

- [x] **P0-1 隔离模拟输入。** 采集和识别指令保留来源标记。[离线测试](program_file/tests/test_input_isolation.py)验证 SSH 在线时传感器读取失败、手势脚本异常和随机语音均不会调用真实设备写入接口。
- [x] **P0-2 修正执行结果。** 桥接层检查 SSH 返回值，控制线程传递 `ok`。[离线测试](program_file/tests/test_control_result.py)验证超时、非零退出和离线未下发时显示状态未知，正常无输出时显示命令成功、未回读。
- [x] **P0-3 核对制冷方向。** 自动模式高于 28℃ 开、低于 24℃ 关。[离线测试](program_file/tests/test_input_isolation.py)覆盖 23、24、26、28、29℃，验证 24～28℃ 含边界时保持原状态。

## P1　完善现有三线程程序

- [x] **P1-1 指令队列。** 用线程安全队列替换单个 `self.command`。[离线测试](program_file/tests/test_command_queue.py)验证开灯、加湿、制冷按顺序各执行一次，切换模式清除旧模式待处理动作。
- [x] **P1-2 状态和滞回控制。** 区分未知、排队中、执行中和执行结果，补全关闭加湿和制冷。[状态测试](program_file/tests/test_device_state.py)验证灯初始关闭时输入 260、270、370、460、370，只产生一次开灯和一次关灯。
- [x] **P1-3 配置管理。** 提取连接参数、模拟开关和阈值。提供无密钥的[配置示例](program_file/config.example.json)，[离线测试](program_file/tests/test_home_config.py)验证更换工作目录仍可加载，配置无效时不误连真机。
  - [x] 支持项目根目录的 [.env 模板](.env.example)，[离线测试](program_file/tests/test_env_config.py)覆盖密钥读取、设备路径覆盖和配置优先级。
- [x] **P1-4 重连与退出。** [离线测试](program_file/tests/test_reconnect_shutdown.py)模拟首次离线再上线，验证无需重启即可恢复。关闭窗口时验证三个工作线程均能退出，包括等待队列和等待 SSH 的情况。

## P2　实现 Agent Harness

- [x] **P2-1 提取本地规则。** [RuleAgent](program_file/rule_agent.py) 定义输入、动作和结果结构，将阈值判断移出 `on_data()`。[独立测试](program_file/tests/test_rule_agent.py)无需 Qt 和实验箱即可验证多条件触发和模式互斥。
- [x] **P2-2 接入 Harness 和工具层。** [调度与工具测试](program_file/tests/test_agent_harness.py)覆盖来源、模式、工具和参数校验。[队列测试](program_file/tests/test_command_queue.py)验证单次入队、原因与执行结果关联、切换模式取消和异常恢复。
- [x] **P2-3 可选自然语言控制。** 接入 [LlmAgent](program_file/llm_agent.py)。[协议测试](program_file/tests/test_llm_agent.py)和[离屏测试](program_file/tests/test_text_control.py)验证缺密钥不影响自动控制，超时、无效或过期回复不触发动作，真机文本计划需确认。实际云端识别效果待验证。
- [ ] **P2-4 真实语音识别。** 接入音频输入和语音转文字，明确区分录音识别与随机演示。验证无麦克风或识别失败时不会生成控制动作。

## P3　联调与展示

- [ ] **P3-1 真机验证。** 对照[接线清单](program_file/实验室接线操作清单.md)记录温湿度、遮光和照亮时的读数、手势及 D7、D6、D3 动作。确认光照单位与阈值，注明舵机模拟空调。
- [ ] **P3-2 复现与交付。** 整理依赖、README、离线测试命令和真机部署步骤。在干净环境复现演示，记录测试结果和已知限制。
- [ ] **P3-3 简历与答辩。** 准备架构图和演示视频，展示一次多设备联动和一次失败处理。简历中的指标附测量条件与记录。
