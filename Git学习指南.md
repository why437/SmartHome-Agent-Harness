# 用智能家居项目学 Git

## 先看一次真实的红绿对比

在 VS Code 中打开项目根目录，用终端运行下面的 PowerShell 命令。它们只读取历史，随时可以练习。

```powershell
Set-Location 'D:\项目_1'
git status -sb
git log --oneline --reverse
git diff --color=always main~1 main -- AGENTS.md
```

刚建库时，第一条提交保存 P0-1 完成后的程序，第二条提交增加人工审查规则和本教程。此时 `main~1` 表示 main 的上一个版本。以后继续提交后，可以用日志中最早的两个提交编号代替 `main~1 main`。例如把命令写成 `git diff 旧编号 新编号 -- AGENTS.md`，将两个编号替换成实际值。

这次给 AGENTS.md 增加了一节，所以正文主要是绿色的 `+` 行。删除的行用红色 `-` 标记。要观察反方向的效果，可以调换两个版本的位置，文件内容不会改变。若终端进入分页浏览，按 Q 退出。

## 三个位置怎么区分

| 位置 | 里面有什么 | 怎样查看 |
|---|---|---|
| 工作区 | 编辑器里实际保存到磁盘的文件 | `git diff` 查看已跟踪文件中尚未暂存的改动 |
| 暂存区 | 已选好、准备放进下一次提交的内容 | `git diff --cached` |
| 本地仓库 | 已保存的版本，HEAD 通常指向当前分支最新提交 | `git log --oneline`、`git show HEAD` |

例如你改了三行，执行 `git add` 后又改了第四行。此时前三行在暂存区，第四行只在工作区。直接执行 `git commit` 只会提交前三行。新文件在首次暂存前显示为 `??`，普通 `git diff` 不显示它的正文。

## 这次怎样建立仓库

以下是本项目的建库步骤，已经执行过，无需重做。

1. 用 `git --version` 确认 Git 已安装。用 `git status` 检查目录是否已有仓库。建库前提示 `not a git repository` 是正常的。
2. 执行 `git init -b main`，在根目录创建隐藏的 `.git` 目录，初始分支名为 main。执行 `git config --local core.quotepath false` 让本仓库的中文路径更易读。
3. 写入 [.gitignore](.gitignore)，让 Git 忽略课程资料、工具、缓存和本地配置。忽略规则保留磁盘文件，已经跟踪的文件不会自动退出版本管理。换电脑时需另行准备老师的硬件驱动。
4. 选择首批文件，检查清单并提交。

```powershell
git add -- .gitignore AGENTS.md TASKS.md CHANGELOG.md program_file
git diff --cached --name-only
git diff --cached --check
git commit -m "建立智能家居 P0-1 完成后的版本基线"
```

首批共 17 个文件。检查时两份原有报告末尾各有多余空行，为保留基线原样未改。Windows 提示 LF 可能转成 CRLF 指换行符转换。初次提交之前已经完成的 P0-1 没有独立的改前版本，Git 无法据此还原它的历史差异。

5. 将指南和开发约定单独保存为第二个版本，再检查状态。

```powershell
git add -- AGENTS.md TASKS.md CHANGELOG.md Git学习指南.md
git diff --cached --stat
git diff --cached --check
git commit -m "补充源码审查流程和 Git 学习指南"
git status -sb
git log --oneline -2
```

如果状态只有 `## main`，说明当前分支为 main，工作区没有待提交的变更。提交只保存到这台电脑。可用 `git remote -v` 查看远程仓库，本次没有配置远程地址。公开发布前要检查历史中的作者邮箱、实验室网络信息、密钥和课程资料授权。

## 下一次做 P0-2 怎么用

**写入前**，先在对话中看 AI 提议的 Diff，理解远程命令失败会怎样影响界面。接受方案后才写入源码。这是 [AGENTS.md](AGENTS.md) 中的协作约定，Git 自身不会拦截文件写入。

**写入后**，在 VS Code 按 Ctrl+Shift+G 打开源代码管理，点击“更改”里的文件查看差异。通常左侧是旧内容，右侧是当前内容。文件旁的加号用于暂存。“暂存的更改”可以再次点开检查。撤销暂存会保留编辑，“放弃更改”可能丢失编辑。

**准备提交时**，下面用桥接文件演示。按实际修改范围选择文件，确认测试、任务记录也已纳入。命令中的 `--` 分隔选项和文件路径。

```powershell
git status --short
git diff -- program_file/hardware_bridge.py
git add -p -- program_file/hardware_bridge.py
git diff --cached
git diff --cached --check
```

`git add -p` 逐段询问，按 y 暂存该段，n 跳过，q 退出。新建测试文件可用 `git add -- 文件路径` 单独暂存。若选错，运行以下命令，仅撤销这个文件的暂存，编辑内容还在。

```powershell
git restore --staged -- program_file/hardware_bridge.py
```

**测试通过且暂存内容确认无误后**，再执行类似 `git commit -m "P0-2 修正远程执行失败时的状态显示"` 的命令。最后用 `git show --stat HEAD` 检查提交包含哪些文件，用 `git status -sb` 看有没有遗漏。

## 想找回旧代码时

先用 `git log --oneline -- program_file/hardware_bridge.py` 找到版本，再用 `git show 提交编号:program_file/hardware_bridge.py` 查看旧内容。只需要几行时，复制所需部分回来并重新审查即可。这样可以保留当前文件中的其他修改。
