#!/usr/bin/env python3
"""Local context ledger for Codex threads.

This tool stores compact, recoverable project context in this tool directory,
without relying on the remote Codex compact endpoint. Context is isolated by
thread ID so multiple Codex threads can share one store without mixing state.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


STORE_DIR_NAME = "thread_contexts"
THREADS_DIR_NAME = "threads"
DEFAULT_THREAD_ID = "default"
SCHEMA_VERSION = 3
EXCLUDED_DIRS = {
    ".git",
    ".codex-context",
    ".hvigor",
    ".idea",
    ".omc",
    "__pycache__",
    "build",
    "node_modules",
    "oh_modules",
    "thread_contexts",
}
PLACEHOLDER_LINES = {
    "Add durable technical decisions here when they matter.",
    "Keep this short. Put only active next steps here.",
}


@dataclass(frozen=True)
class Paths:
    root: Path
    vault: Path
    threads: Path
    thread_id: str
    thread_dir: Path
    timeline: Path
    thread: Path
    handoff: Path
    decisions: Path
    todo: Path
    files: Path
    config: Path
    index: Path
    readme: Path


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def timestamp_id() -> str:
    return datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")


def slugify(value: str, fallback: str = "thread") -> str:
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9._-]+", "-", value)
    value = re.sub(r"-{2,}", "-", value).strip(".-_")
    return value[:80] or fallback


def run_command(argv: list[str], cwd: Path, timeout: int = 10) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            argv,
            cwd=str(cwd),
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return 127, "", str(exc)
    return completed.returncode, completed.stdout.rstrip("\r\n"), completed.stderr.rstrip("\r\n")


def git_output(root: Path, args: list[str], timeout: int = 10) -> str:
    code, stdout, _stderr = run_command(["git", *args], root, timeout=timeout)
    if code != 0:
        return ""
    return stdout


def resolve_root(start: Path) -> Path:
    start = start.resolve()
    code, stdout, _stderr = run_command(["git", "rev-parse", "--show-toplevel"], start)
    if code == 0 and stdout:
        return Path(stdout).resolve()
    return start


def tool_dir() -> Path:
    return Path(__file__).resolve().parent


def build_paths(root: Path, thread_id: str | None = None) -> Paths:
    vault = tool_dir() / STORE_DIR_NAME
    threads = vault / THREADS_DIR_NAME
    safe_thread_id = slugify(thread_id or DEFAULT_THREAD_ID, DEFAULT_THREAD_ID)
    thread_dir = threads / safe_thread_id
    return Paths(
        root=root,
        vault=vault,
        threads=threads,
        thread_id=safe_thread_id,
        thread_dir=thread_dir,
        timeline=thread_dir / "timeline.jsonl",
        thread=thread_dir / "thread.md",
        handoff=thread_dir / "handoff.md",
        decisions=thread_dir / "decisions.md",
        todo=thread_dir / "todo.md",
        files=thread_dir / "files.json",
        config=thread_dir / "config.json",
        index=vault / "index.json",
        readme=vault / "README.md",
    )


def write_if_missing(path: Path, content: str) -> None:
    if not path.exists():
        path.write_text(content, encoding="utf-8")


def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError:
        return default
    return data if isinstance(data, dict) else default


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


def ensure_vault_root(paths: Paths) -> None:
    paths.vault.mkdir(parents=True, exist_ok=True)
    paths.threads.mkdir(parents=True, exist_ok=True)
    write_if_missing(
        paths.index,
        json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "created_at": now_iso(),
                "store_path": str(paths.vault),
                "threads": {},
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
    )
    write_if_missing(
        paths.readme,
        "# Codex Thread Context Vault\n\n"
        "This directory stores local recovery context for Codex threads.\n"
        "The store lives next to the Codex Thread Context Vault tool, not inside each project.\n\n"
        "Thread contexts are isolated under `threads/<thread-id>/`.\n\n"
        "Default resume flow for a new Codex thread:\n\n"
        "1. Run `ctx restore <thread-id>` or read `threads/<thread-id>/handoff.md`.\n"
        "2. Read `thread.md` only when the handoff is not enough.\n"
        "3. Search `timeline.jsonl` only for a specific missing detail.\n\n"
        "Do not read every thread directory by default; that defeats thread isolation and wastes context.\n",
    )


def upsert_thread_index(paths: Paths, title: str | None = None) -> None:
    index = load_json(
        paths.index,
        {
            "schema_version": SCHEMA_VERSION,
            "created_at": now_iso(),
            "store_path": str(paths.vault),
            "threads": {},
        },
    )
    threads = index.setdefault("threads", {})
    if not isinstance(threads, dict):
        threads = {}
        index["threads"] = threads
    entry = threads.get(paths.thread_id)
    if not isinstance(entry, dict):
        entry = {
            "created_at": now_iso(),
            "title": title or paths.thread_id,
        }
    elif title:
        entry["title"] = title
    entry["updated_at"] = now_iso()
    entry["path"] = str(paths.thread_dir)
    entry["project_root"] = str(paths.root)
    threads[paths.thread_id] = entry
    index["schema_version"] = SCHEMA_VERSION
    index["store_path"] = str(paths.vault)
    save_json(paths.index, index)


def ensure_thread(paths: Paths, title: str | None = None) -> None:
    ensure_vault_root(paths)
    paths.thread_dir.mkdir(parents=True, exist_ok=True)
    write_if_missing(
        paths.config,
        json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "created_at": now_iso(),
                "project_root": str(paths.root),
                "thread_id": paths.thread_id,
                "title": title or paths.thread_id,
                "strategy": "local layered context ledger with per-thread isolation",
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
    )
    write_if_missing(paths.timeline, "")
    write_if_missing(paths.thread, "# Thread Summary\n\nNo checkpoints yet.\n")
    write_if_missing(paths.decisions, "# Decisions\n\nAdd durable technical decisions here when they matter.\n")
    write_if_missing(paths.todo, "# Todo\n\n- Keep this short. Put only active next steps here.\n")
    write_if_missing(paths.files, json.dumps({"schema_version": SCHEMA_VERSION, "files": []}, indent=2) + "\n")
    write_if_missing(paths.handoff, render_handoff(paths, []))
    upsert_thread_index(paths, title)


def read_jsonl_tail(path: Path, limit: int = 5) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    events: list[dict[str, Any]] = []
    for line in lines[-limit:]:
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def append_jsonl(path: Path, event: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def parse_changed_paths(status_lines: list[str]) -> list[str]:
    changed: list[str] = []
    for line in status_lines:
        if len(line) < 4:
            continue
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1].strip()
        if path:
            changed.append(path.strip('"'))
    return changed


def collect_git_snapshot(root: Path) -> dict[str, Any]:
    branch = git_output(root, ["rev-parse", "--abbrev-ref", "HEAD"]) or "unknown"
    commit = git_output(root, ["rev-parse", "--short", "HEAD"]) or "unknown"
    status_text = git_output(root, ["status", "--short", "--untracked-files=all"])
    status_lines = [line for line in status_text.splitlines() if line.strip()]
    changed_paths = parse_changed_paths(status_lines)
    staged_stat = git_output(root, ["diff", "--cached", "--stat", "--no-ext-diff"])
    unstaged_stat = git_output(root, ["diff", "--stat", "--no-ext-diff"])
    return {
        "branch": branch,
        "commit": commit,
        "changed_count": len(status_lines),
        "changed_paths": changed_paths[:50],
        "status": status_lines[:100],
        "staged_stat": staged_stat,
        "unstaged_stat": unstaged_stat,
    }


def collect_recent_files(root: Path, limit: int = 25) -> list[dict[str, Any]]:
    candidates: list[tuple[float, Path, int]] = []
    for current_root, dirnames, filenames in os.walk(root):
        current_path = Path(current_root)
        dirnames[:] = [name for name in dirnames if name not in EXCLUDED_DIRS]
        for filename in filenames:
            path = current_path / filename
            try:
                stat = path.stat()
            except OSError:
                continue
            candidates.append((stat.st_mtime, path, stat.st_size))
    candidates.sort(key=lambda item: item[0], reverse=True)
    files: list[dict[str, Any]] = []
    for mtime, path, size in candidates[:limit]:
        try:
            relative = path.relative_to(root).as_posix()
        except ValueError:
            relative = str(path)
        files.append(
            {
                "path": relative,
                "size": size,
                "modified_at": datetime.fromtimestamp(mtime).astimezone().isoformat(timespec="seconds"),
            }
        )
    return files


def update_files_index(paths: Paths, git_snapshot: dict[str, Any]) -> None:
    data = {
        "schema_version": SCHEMA_VERSION,
        "updated_at": now_iso(),
        "thread_id": paths.thread_id,
        "changed_paths": git_snapshot.get("changed_paths", []),
        "recent_files": collect_recent_files(paths.root),
    }
    paths.files.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def first_meaningful_lines(path: Path, max_lines: int = 8) -> list[str]:
    if not path.exists():
        return []
    lines = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        normalized = stripped.lstrip("-* ").strip()
        if normalized in PLACEHOLDER_LINES:
            continue
        lines.append(normalized if stripped[:2] in {"- ", "* "} else stripped)
        if len(lines) >= max_lines:
            break
    return lines


def format_bullets(items: list[str], empty: str = "- None recorded.") -> str:
    if not items:
        return empty
    return "\n".join(f"- {item}" for item in items)


def render_handoff(paths: Paths, events: list[dict[str, Any]] | None = None) -> str:
    events = events if events is not None else read_jsonl_tail(paths.timeline, limit=5)
    git_snapshot = collect_git_snapshot(paths.root)
    latest_message = "No checkpoint saved yet."
    if events:
        latest_message = str(events[-1].get("message") or latest_message)

    latest_events = []
    for event in events[-5:]:
        timestamp = str(event.get("timestamp", "unknown time"))
        message = str(event.get("message", ""))
        latest_events.append(f"{timestamp}: {message}")

    changed_paths = [str(path) for path in git_snapshot.get("changed_paths", [])[:20]]
    decisions = first_meaningful_lines(paths.decisions)
    todo = first_meaningful_lines(paths.todo)

    diff_summary = []
    staged_stat = str(git_snapshot.get("staged_stat") or "").strip()
    unstaged_stat = str(git_snapshot.get("unstaged_stat") or "").strip()
    if staged_stat:
        diff_summary.append("Staged diff:\n" + staged_stat)
    if unstaged_stat:
        diff_summary.append("Unstaged diff:\n" + unstaged_stat)

    return (
        "# Handoff\n\n"
        f"Last updated: {now_iso()}\n"
        f"Thread ID: `{paths.thread_id}`\n\n"
        "## Current Goal\n"
        f"- {latest_message}\n\n"
        "## Current State\n"
        f"- Project root: `{paths.root}`\n"
        f"- Context store: `{paths.vault}`\n"
        f"- Thread directory: `{paths.thread_dir}`\n"
        f"- Branch: `{git_snapshot.get('branch', 'unknown')}`\n"
        f"- Commit: `{git_snapshot.get('commit', 'unknown')}`\n"
        f"- Working tree entries: {git_snapshot.get('changed_count', 0)}\n\n"
        "## Recent Checkpoints\n"
        f"{format_bullets(latest_events)}\n\n"
        "## Relevant Files\n"
        f"{format_bullets(changed_paths)}\n\n"
        "## Decisions\n"
        f"{format_bullets(decisions, '- No decisions recorded in `decisions.md`.')}\n\n"
        "## Open Tasks\n"
        f"{format_bullets(todo, '- No explicit tasks recorded in `todo.md`.')}\n\n"
        "## Diff Summary\n"
        f"{format_bullets(diff_summary, '- No tracked diff summary available.')}\n\n"
        "## Known Risks\n"
        "- This handoff is generated locally without a model, so it captures state but not deep intent unless checkpoints are specific.\n"
        "- Read only this thread directory by default; do not read sibling thread directories unless explicitly asked.\n\n"
        "## Resume Prompt\n"
        f"Run `ctx restore {paths.thread_id}` or read `{paths.handoff}` first. "
        "Continue from the Current Goal and Open Tasks. "
        f"Only inspect `{paths.thread}` or `{paths.timeline}` if the handoff is insufficient.\n"
    )


def update_handoff(paths: Paths) -> None:
    events = read_jsonl_tail(paths.timeline, limit=5)
    paths.handoff.write_text(render_handoff(paths, events), encoding="utf-8")


def update_thread(paths: Paths, event: dict[str, Any]) -> None:
    current = paths.thread.read_text(encoding="utf-8", errors="replace") if paths.thread.exists() else ""
    if "No checkpoints yet." in current:
        current = current.replace("No checkpoints yet.\n", "")
    git_snapshot = event.get("git", {})
    changed_paths = [str(path) for path in git_snapshot.get("changed_paths", [])[:15]]
    checkpoint = (
        f"\n## {event['timestamp']}\n\n"
        f"{event['message']}\n\n"
        f"- Thread ID: `{paths.thread_id}`\n"
        f"- Branch: `{git_snapshot.get('branch', 'unknown')}`\n"
        f"- Commit: `{git_snapshot.get('commit', 'unknown')}`\n"
        f"- Working tree entries: {git_snapshot.get('changed_count', 0)}\n"
    )
    if changed_paths:
        checkpoint += "\nChanged files:\n" + "\n".join(f"- {path}" for path in changed_paths) + "\n"
    paths.thread.write_text(current.rstrip() + checkpoint + "\n", encoding="utf-8")


def get_paths(args: argparse.Namespace) -> Paths:
    return build_paths(resolve_root(Path(args.root)), getattr(args, "thread", None))


def read_thread_config(paths: Paths) -> dict[str, Any]:
    return load_json(paths.config, {})


def cmd_new_thread(args: argparse.Namespace) -> int:
    root = resolve_root(Path(args.root))
    title = " ".join(args.title).strip() or "Codex thread"
    thread_id = slugify(args.id or f"{timestamp_id()}-{title}", f"{timestamp_id()}-thread")
    paths = build_paths(root, thread_id)
    if paths.thread_dir.exists() and any(paths.thread_dir.iterdir()):
        print(f"Thread already exists: {paths.thread_id}", file=sys.stderr)
        return 1
    ensure_thread(paths, title)
    update_handoff(paths)
    print(f"Created thread: {paths.thread_id}")
    print(f"Thread directory: {paths.thread_dir}")
    print(f"Handoff: {paths.handoff}")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    paths = build_paths(Path.cwd(), args.thread_id)
    if not paths.thread_dir.exists():
        print(f"No thread context found for ID: {paths.thread_id}", file=sys.stderr)
        print(f"Expected: {paths.thread_dir}", file=sys.stderr)
        return 1
    config = read_thread_config(paths)
    project_root = config.get("project_root")
    print(f"Thread: {paths.thread_id}")
    if project_root:
        print(f"Project root: {project_root}")
    print(f"Thread directory: {paths.thread_dir}")
    print("")
    if paths.handoff.exists():
        print(paths.handoff.read_text(encoding="utf-8", errors="replace"))
    else:
        print(f"No handoff.md found at {paths.handoff}", file=sys.stderr)
        return 1
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    title = " ".join(args.title).strip() if getattr(args, "title", None) else None
    ensure_thread(paths, title)
    update_handoff(paths)
    print(f"Initialized context store: {paths.vault}")
    print(f"Thread: {paths.thread_id}")
    print(f"Thread directory: {paths.thread_dir}")
    print(f"New-thread entry point: {paths.handoff}")
    return 0


def cmd_save(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    title = " ".join(args.title).strip() if getattr(args, "title", None) else None
    ensure_thread(paths, title)
    message = " ".join(args.message).strip() or "Manual checkpoint."
    git_snapshot = collect_git_snapshot(paths.root)
    event = {
        "type": "checkpoint",
        "timestamp": now_iso(),
        "message": message,
        "tags": args.tag or [],
        "root": str(paths.root),
        "thread_id": paths.thread_id,
        "git": git_snapshot,
    }
    append_jsonl(paths.timeline, event)
    update_thread(paths, event)
    update_files_index(paths, git_snapshot)
    update_handoff(paths)
    upsert_thread_index(paths, title)
    print(f"Saved checkpoint to thread: {paths.thread_id}")
    print(f"Checkpoint: {message}")
    print(f"Handoff updated: {paths.handoff}")
    return 0


def cmd_handoff(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    ensure_thread(paths)
    update_files_index(paths, collect_git_snapshot(paths.root))
    update_handoff(paths)
    upsert_thread_index(paths)
    if args.print:
        print(paths.handoff.read_text(encoding="utf-8", errors="replace"))
    else:
        print(f"Handoff updated: {paths.handoff}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    if not paths.thread_dir.exists():
        print(f"No thread context found at {paths.thread_dir}")
        print(f"Run: ctx --thread {paths.thread_id} init")
        return 1
    events = read_jsonl_tail(paths.timeline, limit=1)
    latest = events[-1].get("message") if events else "No checkpoint saved yet."
    git_snapshot = collect_git_snapshot(paths.root)
    print(f"Context store: {paths.vault}")
    print(f"Thread: {paths.thread_id}")
    print(f"Thread directory: {paths.thread_dir}")
    print(f"Branch: {git_snapshot.get('branch', 'unknown')}")
    print(f"Commit: {git_snapshot.get('commit', 'unknown')}")
    print(f"Working tree entries: {git_snapshot.get('changed_count', 0)}")
    print(f"Latest checkpoint: {latest}")
    print(f"Handoff: {paths.handoff}")
    return 0


def iter_search_files(paths: Paths, search_all: bool) -> list[Path]:
    suffixes = {".md", ".json", ".jsonl"}
    if not search_all:
        if not paths.thread_dir.exists():
            return []
        return [path for path in sorted(paths.thread_dir.iterdir()) if path.suffix in suffixes and path.is_file()]
    if not paths.vault.exists():
        return []
    return [path for path in sorted(paths.vault.rglob("*")) if path.suffix in suffixes and path.is_file()]


def cmd_search(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    if not paths.vault.exists():
        print(f"No context store found at {paths.vault}")
        return 1
    query = args.query.lower()
    matches = 0
    for path in iter_search_files(paths, args.all):
        for line_number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
            if query in line.lower():
                try:
                    relative = path.relative_to(paths.vault)
                except ValueError:
                    relative = path
                print(f"{relative}:{line_number}: {line.strip()}")
                matches += 1
                if matches >= args.limit:
                    return 0
    if matches == 0:
        print("No matches.")
    return 0


def cmd_threads(args: argparse.Namespace) -> int:
    root = resolve_root(Path(args.root))
    paths = build_paths(root)
    if not paths.index.exists():
        print(f"No context store found at {paths.vault}")
        return 1
    index = load_json(paths.index, {})
    threads = index.get("threads", {})
    if not isinstance(threads, dict) or not threads:
        print("No threads recorded.")
        return 0
    for thread_id, entry in sorted(threads.items()):
        if not isinstance(entry, dict):
            continue
        title = entry.get("title", thread_id)
        updated_at = entry.get("updated_at", "unknown time")
        print(f"{thread_id}\t{updated_at}\t{title}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctx",
        description="Store and retrieve local Codex thread context in the tool directory.",
    )
    parser.add_argument(
        "--root",
        default=".",
        help="Project directory to inspect for Git/file state. Context is stored in the tool directory.",
    )
    parser.add_argument(
        "--thread",
        default=DEFAULT_THREAD_ID,
        help="Thread ID to read or write. Defaults to 'default'. Use new-thread for isolated Codex threads.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    restore_parser = subparsers.add_parser("restore", help="Print the handoff for a thread ID from the central store.")
    restore_parser.add_argument("thread_id", help="Thread ID to restore.")
    restore_parser.set_defaults(func=cmd_restore)

    new_thread_parser = subparsers.add_parser("new-thread", help="Create a new isolated thread context.")
    new_thread_parser.add_argument("title", nargs="*", help="Human-readable thread title.")
    new_thread_parser.add_argument("--id", help="Explicit thread ID. Must be unique within the project vault.")
    new_thread_parser.set_defaults(func=cmd_new_thread)

    init_parser = subparsers.add_parser("init", help="Create the local context vault and selected thread.")
    init_parser.add_argument("--title", nargs="*", help="Optional title for the selected thread.")
    init_parser.set_defaults(func=cmd_init)

    save_parser = subparsers.add_parser("save", help="Save a checkpoint to the selected thread and refresh handoff.md.")
    save_parser.add_argument("message", nargs="*", help="Checkpoint text.")
    save_parser.add_argument("--tag", action="append", help="Optional tag. Can be repeated.")
    save_parser.add_argument("--title", nargs="*", help="Optional title for the selected thread.")
    save_parser.set_defaults(func=cmd_save)

    status_parser = subparsers.add_parser("status", help="Show selected thread context and git state.")
    status_parser.set_defaults(func=cmd_status)

    handoff_parser = subparsers.add_parser("handoff", help="Regenerate selected thread handoff.md.")
    handoff_parser.add_argument("--print", action="store_true", help="Print the generated handoff.")
    handoff_parser.set_defaults(func=cmd_handoff)

    search_parser = subparsers.add_parser("search", help="Search the selected thread context.")
    search_parser.add_argument("query", help="Case-insensitive query.")
    search_parser.add_argument("--all", action="store_true", help="Search all thread directories explicitly.")
    search_parser.add_argument("--limit", type=int, default=50, help="Maximum matches to print.")
    search_parser.set_defaults(func=cmd_search)

    threads_parser = subparsers.add_parser("threads", help="List recorded thread IDs.")
    threads_parser.set_defaults(func=cmd_threads)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
