# Context Vault

语言：中文 | [English](./README.en.md)

Context Vault 是一个轻量级本地 CLI，用于在 Codex 远程 compact 不可用时，
保存、恢复和交接线程上下文。它把上下文统一保存在工具目录中，
通过 thread ID 隔离不同会话，并记录 Git 状态、变更文件和 handoff 信息，
方便在新线程中快速续接工作。

上下文存储位于工具目录，而不是各个项目目录内部：

```text
D:\Data\zhao-project\zhao-project\tools\context_vault\
  context_vault.py
  ctx.ps1
  README.md
  README.en.md
  README.zh.md
  thread_contexts/
    index.json
    README.md
    threads/
      <thread-id>/
        handoff.md       # 首先读取或恢复这个文件。
        thread.md        # 仅该线程的按时间顺序检查点摘要。
        timeline.jsonl   # 仅该线程的原始检查点事件。
        decisions.md     # 可选：重要决策记录。
        todo.md          # 可选：下一步待办事项。
        files.json       # 已变更和最近修改文件的索引。
        config.json      # 线程元数据，包括 project_root。
```

`--root` 仍然有用，但它只用于采集项目信息。它告诉工具需要记录哪个项目的
Git 状态、变更文件和 diff 统计；它不再决定上下文保存到哪里。

## Codex 工作流

当你对 Codex 说“记录当前线程上下文”时，Codex 应该：

1. 如果当前对话还没有 thread ID，就为它选择一个唯一的 thread ID。
2. 把简洁的阶段性总结保存到这个 thread ID 下。
3. 在同一对话的后续保存中复用同一个 thread ID。
4. 把 thread ID 告诉你，以便之后恢复。

示例：

```powershell
$ctx = "D:\Data\zhao-project\zhao-project\tools\context_vault\ctx.ps1"
$project = "D:\Data\Projects-zh\nimble-widget_edit-master\new_nimbleWidget"
$thread = "20260408-context-vault-design"

powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project --thread $thread init --title "Context Vault design thread"

powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project --thread $thread save "当前目标：设计按线程隔离的上下文记录。已完成：工具将上下文集中存储在工具目录，并通过 thread ID 区分。下一步：新线程用 restore <thread-id> 恢复。"
```

Codex 也可以自动生成 thread ID：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project new-thread "Context Vault design thread"
```

该命令会输出新生成的 ID。后续的 `--thread` 调用都使用这个 ID 即可。

## 恢复上下文

在新的 Codex 线程中，使用 thread ID：

```powershell
$ctx = "D:\Data\zhao-project\zhao-project\tools\context_vault\ctx.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File $ctx restore 20260408-context-vault-design
```

该命令会打印已保存的 `handoff.md`，其中包含原始项目根目录。
只有当 `handoff.md` 不够用时，才继续查看同一线程目录下的 `thread.md`
或 `timeline.jsonl`。

## 命令

```powershell
.\ctx.ps1 --root <project> new-thread "Readable title"
.\ctx.ps1 --root <project> --thread <thread-id> init --title "Readable title"
.\ctx.ps1 --root <project> --thread <thread-id> save "Checkpoint text"
.\ctx.ps1 --root <project> --thread <thread-id> status
.\ctx.ps1 --root <project> --thread <thread-id> handoff --print
.\ctx.ps1 --root <project> --thread <thread-id> search "keyword"
.\ctx.ps1 restore <thread-id>
.\ctx.ps1 threads
```

`search` 默认只搜索当前选中的线程。只有在你明确想跨线程搜索时，
才使用 `--all`。

## 建议的用户提示词

保存当前线程：

```text
请记录当前线程上下文，thread ID 使用 20260408-context-vault-design，项目目录是 D:\Data\Projects-zh\nimble-widget_edit-master\new_nimbleWidget。
```

在新线程中恢复：

```text
请使用 Context Vault 恢复 thread ID：20260408-context-vault-design。
只读取该 thread ID 对应的上下文，不要读取其他线程。
```

## 说明

- 该工具离线运行，只依赖 Python 标准库。
- `thread_contexts/` 是本地生成的数据目录，不建议提交到仓库。
- 它不调用，也不依赖 Codex 的远程 compact 能力。
- 它会记录 Git 分支、提交、变更路径和 diff 统计信息。
- 检查点消息尽量写得具体；本地生成器无法推断从未保存过的隐含意图。
- 线程隔离依赖于同一对话持续复用同一个 `--thread` ID，并为其他对话使用不同的 ID。
