# Context Vault

Language: [中文](./README.zh.md) | English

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
  README.en.md
  README.zh.md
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

powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project --thread $thread save "Current goal: design thread-isolated context storage. Done: the tool now stores context centrally in the tool directory and separates sessions by thread ID. Next: restore it in a new thread with restore <thread-id>."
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
Please save the current thread context. Use thread ID 20260408-context-vault-design and project directory D:\Data\Projects-zh\nimble-widget_edit-master\new_nimbleWidget.
```

Restore in a new thread:

```text
Please use Context Vault to restore thread ID 20260408-context-vault-design.
Only read the context for that thread ID and do not read other threads.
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
