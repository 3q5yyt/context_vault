# Codex Thread Context Vault

Language: [中文](./README.zh.md) | English

Codex Thread Context Vault is a lightweight local CLI for saving, restoring,
and handing off Codex thread context when remote compacting is unavailable. It
keeps context in a central tool directory, isolates sessions by thread ID, and
captures Git state, changed files, and handoff notes so work can resume
quickly in a new thread.

It now also supports structured thread state on top of plain checkpoints:
tasks, decisions, and risks are recorded as typed events in `timeline.jsonl`
and surfaced directly in `snapshot.md` and `handoff.md`.

The context store lives in the tool directory, not inside each project:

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
    search.sqlite3   # Auto-refreshed SQLite FTS search index.
    threads/
      <thread-id>/
        snapshot.md      # Default resume snapshot with session guide.
        handoff.md       # Broader handoff when snapshot is not enough.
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

`todo.md` and `decisions.md` still work as optional manual notes, but the
recommended flow is to use the structured `task`, `decision`, and `risk`
commands so the handoff can reflect current state more reliably.

## Codex Workflow

When you tell Codex "记录当前线程上下文", Codex should:

1. Pick a unique thread ID for the current conversation if one has not already
   been assigned.
2. Save a concise summary into that thread ID.
3. Reuse the same thread ID for later saves in the same conversation.
4. Tell you the thread ID so you can restore it later.

Example:

```powershell
$ctx = "C:\tools\codex-thread-context-vault\ctx.ps1"
$project = "C:\projects\sample-app"
$thread = "20260408-context-vault-design"

powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project --thread $thread init --title "Codex Thread Context Vault design thread"

powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project --thread $thread save "Current goal: design thread-isolated context storage. Done: the tool now stores context centrally in the tool directory and separates sessions by thread ID. Next: restore it in a new thread with restore <thread-id>."
```

Codex can also create a generated thread ID:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File $ctx --root $project new-thread "Codex Thread Context Vault design thread"
```

The command prints the new ID. Use that ID in later `--thread` calls.

## Restore

In a new Codex thread, use the thread ID:

```powershell
$ctx = "C:\tools\codex-thread-context-vault\ctx.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File $ctx restore 20260408-context-vault-design
```

The command now prints the saved `snapshot.md` by default, including a concise
resume snapshot and session guide. Use `restore --handoff` when you want the
broader handoff document instead. Only inspect the same thread directory's
`thread.md` or `timeline.jsonl` if the snapshot and handoff are still not
enough.

## Commands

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
.\ctx.ps1 --root <project> --thread <thread-id> task add "Implement FTS search" --status in_progress
.\ctx.ps1 --root <project> --thread <thread-id> task done <task-id> "Completed initial implementation"
.\ctx.ps1 --root <project> --thread <thread-id> task list --all
.\ctx.ps1 --root <project> --thread <thread-id> decision add "Prefer structured events before SQLite"
.\ctx.ps1 --root <project> --thread <thread-id> decision list
.\ctx.ps1 --root <project> --thread <thread-id> risk add "Manual notes may drift from structured state"
.\ctx.ps1 --root <project> --thread <thread-id> risk close <risk-id> "Structured handoff now covers this"
.\ctx.ps1 --root <project> --thread <thread-id> risk list --all
.\ctx.ps1 restore <thread-id>
.\ctx.ps1 restore <thread-id> --handoff
.\ctx.ps1 threads
```

`search` only searches the selected thread by default. It now refreshes a
SQLite FTS index on demand instead of scanning files line by line. Use `--all`
only when you explicitly want to search across thread boundaries.

## Suggested User Prompts

Save the current thread:

```text
Please save the current thread context. Use thread ID 20260408-context-vault-design and project directory C:\projects\sample-app.
```

Restore in a new thread:

```text
Please use Codex Thread Context Vault to restore thread ID 20260408-context-vault-design.
Only read the context for that thread ID and do not read other threads.
```

Track active work inside the same thread:

```text
Please record a task in Context Vault: "Implement FTS-backed search", mark it in progress, and keep future handoffs aligned with that task.
```

## Notes

- The tool is offline and uses only the Python standard library.
- `thread_contexts/` is generated locally and is not intended to be committed.
- It does not call or depend on Codex remote compacting.
- It records Git branch, commit, changed paths, and diff stats.
- Structured `task`, `decision`, and `risk` commands write typed events into `timeline.jsonl`.
- `snapshot.md` is the default resume surface and includes a lightweight session guide.
- `search` maintains an auto-refreshed SQLite FTS index in `thread_contexts/search.sqlite3`.
- `doctor` checks thread files, derived resume docs, and search index health.
- `prune` previews stale derived metadata by default; use `--apply` to remove it.
- Keep checkpoint messages specific; the local generator cannot infer hidden
  intent that was never saved.
- Thread isolation depends on consistently reusing the same `--thread` ID for
  one conversation and using a different ID for other conversations.
