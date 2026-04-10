# Context Vault

中文简介：

Context Vault 是一个轻量级本地 CLI，用于在 Codex 远程 compact 不可用时，
按线程保存、恢复和交接项目上下文。它把上下文统一保存在工具目录中，
通过 thread ID 隔离不同会话，并记录 Git 状态、变更文件和 handoff 信息，
方便在新线程里快速续接工作。

English Overview:

Context Vault is a lightweight local CLI for saving, restoring, and handing off
Codex thread context when remote compacting is unavailable. It keeps context in
a central tool directory, isolates sessions by thread ID, and captures Git
state, changed files, and handoff notes so work can resume quickly in a new
thread.

The context store lives in the tool directory, not inside each project:

```text
D:\Data\zhao-project\zhao-project\tools\context_vault\
  context_vault.py
  ctx.ps1
  README.md
  thread_contexts/
    index.json
    README.md
    threads/
      <thread-id>/
        handoff.md       # Read or restore this first.
        thread.md        # Chronological checkpoint summary for this thread only.
        timeline.jsonl   # Raw checkpoint events for this thread only.
        decisions.md     # Optional decisions for this thread.
        todo.md          # Optional next steps for this thread.
        files.json       # Changed and recently modified file index.
        config.json      # Thread metadata, including project_root.
```

`--root` is still useful, but only for inspection. It tells the tool which
project's Git state, changed files, and diff stats to record. It no longer
controls where the context is stored.

## Codex Workflow

When you tell Codex "记录当前线程上下文", Codex should:

1. Pick a unique thread ID for the current conversation if one has not already
   been assigned.
2. Save a concise summary into that thread ID.
3. Reuse the same thread ID for later saves in the same conversation.
4. Tell you the thread ID so you can restore it later.

Example:

```powershell
$ctx = "D:\Data\zhao-project\zhao-project\tools\context_vault\ctx.ps1"
$project = "D:\Data\Projects-zh\nimble-widget_edit-master\new_nimbleWidget"
$thread = "20260408-context-vault-design"

powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project --thread $thread init --title "Context Vault design thread"

powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project --thread $thread save "当前目标：设计按线程隔离的上下文记录。已完成：工具将上下文集中存储在工具目录，并通过 thread ID 区分。下一步：新线程用 restore <thread-id> 恢复。"
```

Codex can also create a generated thread ID:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project new-thread "Context Vault design thread"
```

The command prints the new ID. Use that ID in later `--thread` calls.

## Restore

In a new Codex thread, use the thread ID:

```powershell
$ctx = "D:\Data\zhao-project\zhao-project\tools\context_vault\ctx.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File $ctx restore 20260408-context-vault-design
```

The command prints the saved `handoff.md`, including the original project root.
Only inspect the same thread directory's `thread.md` or `timeline.jsonl` if the
handoff is not enough.

## Commands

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

`search` only searches the selected thread by default. Use `--all` only when
you explicitly want to search across thread boundaries.

## Suggested User Prompts

Save the current thread:

```text
请记录当前线程上下文，thread ID 使用 20260408-context-vault-design，项目目录是 D:\Data\Projects-zh\nimble-widget_edit-master\new_nimbleWidget。
```

Restore in a new thread:

```text
请使用 Context Vault 恢复 thread ID：20260408-context-vault-design。
只读取该 thread ID 对应的上下文，不要读取其他线程。
```

## Notes

- The tool is offline and uses only the Python standard library.
- `thread_contexts/` is generated locally and is not intended to be committed.
- It does not call or depend on Codex remote compacting.
- It records Git branch, commit, changed paths, and diff stats.
- Keep checkpoint messages specific; the local generator cannot infer hidden
  intent that was never saved.
- Thread isolation depends on consistently reusing the same `--thread` ID for
  one conversation and using a different ID for other conversations.
