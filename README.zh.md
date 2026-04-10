# Codex Thread Context Vault

语言：中文 | [English](./README.en.md)

Codex Thread Context Vault 是一个轻量级本地 CLI，用于在 Codex 远程
compact 不可用时，保存、恢复和交接线程上下文。它把上下文统一保存在
工具目录中，通过 thread ID 隔离不同会话，并记录 Git 状态、变更文件和
handoff 信息，方便在新线程中快速续接工作。

现在它还支持建立在线程检查点之上的结构化状态：任务、决策和风险会作为
带类型的事件写入 `timeline.jsonl`，并直接出现在 `snapshot.md` 和
`handoff.md` 中。

上下文存储位于工具目录，而不是各个项目目录内部：

```text
C:\tools\codex-thread-context-vault\
  context_vault.py
  ctx.ps1
  README.md
  README.en.md
  README.zh.md
  thread_contexts/
    index.json
    README.md
    search.sqlite3   # 自动刷新的 SQLite FTS 搜索索引。
    threads/
      <thread-id>/
        snapshot.md      # 默认恢复快照，内含 session guide。
        handoff.md       # snapshot 不够用时再看这个更完整的交接文档。
        thread.md        # 仅该线程的按时间顺序检查点摘要。
        timeline.jsonl   # 仅该线程的原始检查点事件。
        decisions.md     # 可选：重要决策记录。
        todo.md          # 可选：下一步待办事项。
        files.json       # 已变更和最近修改文件的索引。
        config.json      # 线程元数据，包括 project_root。
```

`--root` 仍然有用，但它只用于采集项目信息。它告诉工具需要记录哪个项目的
Git 状态、变更文件和 diff 统计；它不再决定上下文保存到哪里。

`todo.md` 和 `decisions.md` 仍然可以继续作为手工笔记使用，但更推荐用
结构化的 `task`、`decision`、`risk` 命令来记录状态，这样 handoff 会更稳。

## Codex 工作流

当你对 Codex 说“记录当前线程上下文”时，Codex 应该：

1. 如果当前对话还没有 thread ID，就为它选择一个唯一的 thread ID。
2. 把简洁的阶段性总结保存到这个 thread ID 下。
3. 在同一对话的后续保存中复用同一个 thread ID。
4. 把 thread ID 告诉你，以便之后恢复。

示例：

```powershell
$ctx = "C:\tools\codex-thread-context-vault\ctx.ps1"
$project = "C:\projects\sample-app"
$thread = "20260408-context-vault-design"

powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project --thread $thread init --title "Codex Thread Context Vault design thread"

powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project --thread $thread save "当前目标：设计按线程隔离的上下文记录。已完成：工具将上下文集中存储在工具目录，并通过 thread ID 区分。下一步：新线程用 restore <thread-id> 恢复。"
```

Codex 也可以自动生成 thread ID：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project new-thread "Codex Thread Context Vault design thread"
```

该命令会输出新生成的 ID。后续的 `--thread` 调用都使用这个 ID 即可。

## 恢复上下文

在新的 Codex 线程中，使用 thread ID：

```powershell
$ctx = "C:\tools\codex-thread-context-vault\ctx.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File $ctx restore 20260408-context-vault-design
```

该命令现在默认打印保存好的 `snapshot.md`，其中包含精简的恢复快照和
session guide。若你需要更完整的上下文，可使用 `restore --handoff`。
只有当 `snapshot.md` 和 `handoff.md` 仍然不够用时，才继续查看同一线程
目录下的 `thread.md` 或 `timeline.jsonl`。

## 命令

```powershell
.\ctx.ps1 --root <project> new-thread "Readable title"
.\ctx.ps1 --root <project> --thread <thread-id> init --title "Readable title"
.\ctx.ps1 --root <project> --thread <thread-id> save "Checkpoint text"
.\ctx.ps1 --root <project> --thread <thread-id> status
.\ctx.ps1 --root <project> --thread <thread-id> snapshot --print
.\ctx.ps1 --root <project> --thread <thread-id> handoff --print
.\ctx.ps1 --root <project> --thread <thread-id> search "keyword"
.\ctx.ps1 --root <project> --thread <thread-id> doctor
.\ctx.ps1 --root <project> --thread <thread-id> prune
.\ctx.ps1 --root <project> --thread <thread-id> prune --apply
.\ctx.ps1 --root <project> --thread <thread-id> task add "实现 FTS 搜索" --status in_progress
.\ctx.ps1 --root <project> --thread <thread-id> task done <task-id> "完成第一版实现"
.\ctx.ps1 --root <project> --thread <thread-id> task list --all
.\ctx.ps1 --root <project> --thread <thread-id> decision add "先做结构化事件，再接 SQLite"
.\ctx.ps1 --root <project> --thread <thread-id> decision list
.\ctx.ps1 --root <project> --thread <thread-id> risk add "手工笔记可能与结构化状态漂移"
.\ctx.ps1 --root <project> --thread <thread-id> risk close <risk-id> "新版 handoff 已覆盖该问题"
.\ctx.ps1 --root <project> --thread <thread-id> risk list --all
.\ctx.ps1 restore <thread-id>
.\ctx.ps1 restore <thread-id> --handoff
.\ctx.ps1 threads
```

`search` 默认只搜索当前选中的线程。现在它会按需刷新 SQLite FTS
索引，而不是逐文件逐行扫描。只有在你明确想跨线程搜索时，才使用
`--all`。

## 建议的用户提示词

保存当前线程：

```text
请记录当前线程上下文，thread ID 使用 20260408-context-vault-design，项目目录是 C:\projects\sample-app。
```

在新线程中恢复：

```text
请使用 Codex Thread Context Vault 恢复 thread ID：20260408-context-vault-design。
只读取该 thread ID 对应的上下文，不要读取其他线程。
```

在同一线程里持续记录任务：

```text
请在 Context Vault 里记录一个任务：“实现基于 FTS 的搜索”，将它标记为进行中，并让后续 handoff 始终反映这个任务状态。
```

## 说明

- 该工具离线运行，只依赖 Python 标准库。
- `thread_contexts/` 是本地生成的数据目录，不建议提交到仓库。
- 它不调用，也不依赖 Codex 的远程 compact 能力。
- 它会记录 Git 分支、提交、变更路径和 diff 统计信息。
- 结构化的 `task`、`decision`、`risk` 命令会把带类型的事件写入 `timeline.jsonl`。
- `snapshot.md` 是默认恢复入口，里面会带一个轻量的 session guide。
- `search` 会在 `thread_contexts/search.sqlite3` 中维护一个按需刷新的 SQLite FTS 索引。
- `doctor` 会检查线程文件、恢复文档和搜索索引的健康状态。
- `prune` 默认只预览可清理的派生元数据；加上 `--apply` 才会真正删除。
- 检查点消息尽量写得具体；本地生成器无法推断从未保存过的隐含意图。
- 线程隔离依赖于同一对话持续复用同一个 `--thread` ID，并为其他对话使用不同的 ID。
