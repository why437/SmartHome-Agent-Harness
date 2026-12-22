# 智能家居项目开发指南

本指南供在本目录工作的 AI 编程助手使用。项目用于课程实验和简历展示。用中文解释关键代码、设计取舍和验证结果，方便学生自己复现并在答辩时讲清楚。

## 从哪里开始

先看[任务清单](TASKS.md)和[变更记录](CHANGELOG.md)，再核对本次涉及的源码。按用户当前要求选择任务。用户只要求讲解时，保留程序行为。

| 文件 | 当前职责 |
|---|---|
| [main_threads.py](program_file/main_threads.py) | 主入口。PyQt5 窗口、采集、识别和控制线程，自动规则在 `MainApp.on_data()` |
| [main_app.py](program_file/main_app.py) | 早期模拟演示，独立入口 |
| [hardware_bridge.py](program_file/hardware_bridge.py) | 电脑端 SSH 通信、协议解析和设备控制 |
| [box_sensor_read.py](program_file/box_sensor_read.py) 和 [box_gesture_read.py](program_file/box_gesture_read.py) | 实验箱端脚本，分别输出 `DATA` 和 `GESTURE` |
| [smarthome.ui](program_file/smarthome.ui) | Qt Designer 源文件。修改后重新生成 `Ui_smarthome.py`，主窗口还会在 `_build_ui()` 中调整布局 |
| [python-sensor](python-sensor/) | 老师提供的驱动和示例，保留原始参考，项目适配代码放在 `program_file/` |

理解现有程序可读[第七章源码导读](program_file/第七章源码导读.md)。[技术选型](program_file/技术选型说明.md)和[框架报告](program_file/Agent_Harness框架技术报告.md)描述目标架构。写 README 或简历时，按实际代码和测试证据区分已实现、已验证和规划功能。

## 源码修改前的人工审查

1. 先执行 `git status --short`，查看相关文件已有差异，保留用户尚未提交的工作。
2. 写入或新增源码、测试、界面文件及影响运行行为的配置前，列出文件、原因和测试计划。在对话中用 `diff` 代码块展示拟议改动，解释关键行。新增文件用 `+` 标出。此时不写入这些文件。
3. 等用户明确接受预览后再写入获准部分。用户要求调整时先更新预览。已批准的范围无需重复确认。用户明确要求本次直接修改时按其要求执行。
4. 写入后运行相关测试，检查实际差异，报告验证范围并更新任务和变更记录。纯文档整理按用户要求直接完成。
5. 代码审查、Git 提交和远程发布是分开的操作。仅按用户要求提交指定文件或片段，不夹带其他改动。Git 操作示例见 [Git 学习指南](Git学习指南.md)。

## 开发约定

- 主线程更新界面，工作线程处理阻塞读写，通过 Qt 信号传回结果。修改线程时一并检查停止和退出路径。
- 当前主程序可能连接真实实验箱。离线测试替换 SSH 和设备调用，确保模拟读数、随机语音、模拟手势都不会触发真实输出。真机联调参考[实验室接线操作清单](program_file/实验室接线操作清单.md)。
- 区分输入来源、命令执行结果和设备回读。未回读时明确标注状态依据。密钥和密码不写入源码、共享配置或日志。
- 按计划逐步拆分决策和执行。RuleAgent 生成本地动作计划，Harness 校验来源、模式、允许的工具和参数，控制线程通过工具调用桥接层。可选大模型只提出候选动作，不生成可直接执行的远程命令。未配置 API 时保留本地功能。
- 修改采集协议时同步检查实验箱输出和电脑端解析，覆盖正常、无数据和异常响应。

## 验证和交接

从项目根目录运行以下 PowerShell 命令可检查现有 Python 文件语法，不会启动窗口或执行设备操作。

```powershell
python -m compileall -q program_file
```

按改动范围补充行为测试。语法检查无法验证多线程、硬件或动作规则。报告实际执行的检查、结果和未验证部分。任务满足验收条件后勾选 [TASKS.md](TASKS.md)，将有实际影响的变更和验证范围写入 [CHANGELOG.md](CHANGELOG.md)。
