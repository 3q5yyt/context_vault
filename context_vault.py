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
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4


STORE_DIR_NAME = "thread_contexts"
THREADS_DIR_NAME = "threads"
DEFAULT_THREAD_ID = "default"
SCHEMA_VERSION = 4
SEARCH_SCHEMA_VERSION = 1
SEARCH_DB_NAME = "search.sqlite3"
SEARCH_SUFFIXES = {".md", ".json", ".jsonl"}
SNAPSHOT_FILE_NAME = "snapshot.md"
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
    snapshot: Path
    thread: Path
    handoff: Path
    decisions: Path
    todo: Path
    files: Path
    config: Path
    index: Path
    readme: Path
    search_db: Path


@dataclass(frozen=True)
class DoctorFinding:
    level: str
    scope: str
    message: str


@dataclass(frozen=True)
class PruneAction:
    kind: str
    target: str
    detail: str


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def timestamp_id() -> str:
    return datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:8]}"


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
        snapshot=thread_dir / SNAPSHOT_FILE_NAME,
        thread=thread_dir / "thread.md",
        handoff=thread_dir / "handoff.md",
        decisions=thread_dir / "decisions.md",
        todo=thread_dir / "todo.md",
        files=thread_dir / "files.json",
        config=thread_dir / "config.json",
        index=vault / "index.json",
        readme=vault / "README.md",
        search_db=vault / SEARCH_DB_NAME,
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
        "1. Run `ctx restore <thread-id>` or read `threads/<thread-id>/snapshot.md`.\n"
        "2. Read `handoff.md` only when the snapshot is not enough.\n"
        "3. Read `thread.md` only when the handoff is still not enough.\n"
        "4. Search `timeline.jsonl` only for a specific missing detail.\n\n"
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
    write_if_missing(paths.snapshot, render_snapshot(paths, []))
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


def read_jsonl_all(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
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


def build_event(
    paths: Paths,
    event_type: str,
    message: str,
    *,
    git_snapshot: dict[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    event = {
        "event_id": new_id("evt"),
        "type": event_type,
        "timestamp": now_iso(),
        "message": message,
        "thread_id": paths.thread_id,
        "root": str(paths.root),
        "git": git_snapshot if git_snapshot is not None else collect_git_snapshot(paths.root),
    }
    event.update(extra)
    return event


def event_message(event: dict[str, Any]) -> str:
    message = str(event.get("message") or "").strip()
    if message:
        return message
    event_type = str(event.get("type") or "event")
    if event_type == "task":
        task_id = str(event.get("task_id") or "unknown-task")
        subject = str(event.get("subject") or task_id)
        status = str(event.get("status") or "pending")
        action = str(event.get("action") or "update")
        if action == "add":
            return f"Added task {task_id} [{status}]: {subject}"
        return f"Updated task {task_id} -> {status}: {subject}"
    if event_type == "decision":
        return f"Decision: {event.get('summary') or 'No summary provided.'}"
    if event_type == "risk":
        risk_id = str(event.get("risk_id") or "unknown-risk")
        summary = str(event.get("summary") or risk_id)
        action = str(event.get("action") or "add")
        if action == "close":
            resolution = str(event.get("resolution") or "resolved")
            return f"Closed risk {risk_id}: {resolution}"
        return f"Opened risk {risk_id}: {summary}"
    if event_type == "checkpoint":
        return "Checkpoint saved."
    return f"Recorded {event_type} event."


def collect_task_state(events: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    tasks: dict[str, dict[str, str]] = {}
    for event in events:
        if str(event.get("type")) != "task":
            continue
        task_id = str(event.get("task_id") or "").strip()
        if not task_id:
            continue
        timestamp = str(event.get("timestamp") or "")
        current = tasks.setdefault(
            task_id,
            {
                "task_id": task_id,
                "subject": str(event.get("subject") or task_id),
                "status": "pending",
                "created_at": timestamp,
                "updated_at": timestamp,
            },
        )
        subject = str(event.get("subject") or "").strip()
        if subject:
            current["subject"] = subject
        status = str(event.get("status") or "").strip()
        if status:
            current["status"] = status
        note = str(event.get("note") or "").strip()
        if note:
            current["note"] = note
        if timestamp:
            current["updated_at"] = timestamp
            current.setdefault("created_at", timestamp)
    return tasks


def active_tasks(tasks: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    items = [task for task in tasks.values() if task.get("status") not in {"completed", "cancelled"}]
    status_rank = {"in_progress": 0, "pending": 1, "blocked": 2}
    items.sort(key=lambda task: (status_rank.get(task.get("status", "pending"), 9), task.get("updated_at", ""), task["task_id"]))
    return items


def collect_decisions(events: list[dict[str, Any]]) -> list[dict[str, str]]:
    decisions: list[dict[str, str]] = []
    for event in events:
        if str(event.get("type")) != "decision" or str(event.get("action") or "add") != "add":
            continue
        summary = str(event.get("summary") or "").strip()
        if not summary:
            continue
        decisions.append(
            {
                "decision_id": str(event.get("decision_id") or ""),
                "summary": summary,
                "timestamp": str(event.get("timestamp") or ""),
            }
        )
    return decisions


def collect_risk_state(events: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    risks: dict[str, dict[str, str]] = {}
    for event in events:
        if str(event.get("type")) != "risk":
            continue
        risk_id = str(event.get("risk_id") or "").strip()
        if not risk_id:
            continue
        timestamp = str(event.get("timestamp") or "")
        current = risks.setdefault(
            risk_id,
            {
                "risk_id": risk_id,
                "summary": str(event.get("summary") or risk_id),
                "status": "open",
                "created_at": timestamp,
                "updated_at": timestamp,
            },
        )
        summary = str(event.get("summary") or "").strip()
        if summary:
            current["summary"] = summary
        action = str(event.get("action") or "add")
        if action == "close":
            current["status"] = "closed"
            resolution = str(event.get("resolution") or "").strip()
            if resolution:
                current["resolution"] = resolution
        else:
            current["status"] = str(event.get("status") or "open")
        if timestamp:
            current["updated_at"] = timestamp
            current.setdefault("created_at", timestamp)
    return risks


def open_risks(risks: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    items = [risk for risk in risks.values() if risk.get("status") != "closed"]
    items.sort(key=lambda risk: (risk.get("updated_at", ""), risk["risk_id"]))
    return items


def structured_task_lines(events: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for task in active_tasks(collect_task_state(events)):
        label = f"[{task.get('status', 'pending')}] {task['task_id']} - {task.get('subject', task['task_id'])}"
        note = task.get("note")
        if note:
            label += f" ({note})"
        lines.append(label)
    return lines


def structured_decision_lines(events: list[dict[str, Any]], limit: int = 8) -> list[str]:
    return [
        f"{decision['decision_id']} - {decision['summary']}".strip(" -")
        for decision in collect_decisions(events)[-limit:]
    ]


def structured_risk_lines(events: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for risk in open_risks(collect_risk_state(events)):
        label = f"{risk['risk_id']} - {risk.get('summary', risk['risk_id'])}"
        lines.append(label)
    return lines


def latest_goal_message(events: list[dict[str, Any]]) -> str:
    for event in reversed(events):
        if str(event.get("type")) == "checkpoint":
            return event_message(event)
    tasks = active_tasks(collect_task_state(events))
    if tasks:
        return tasks[0].get("subject", "Continue the active structured task.")
    if events:
        return event_message(events[-1])
    return "No checkpoint saved yet."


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


def format_numbered(items: list[str]) -> str:
    if not items:
        return "1. No guide steps recorded."
    return "\n".join(f"{index}. {item}" for index, item in enumerate(items, start=1))


def render_snapshot(paths: Paths, events: list[dict[str, Any]] | None = None) -> str:
    events = events if events is not None else read_jsonl_all(paths.timeline)
    git_snapshot = collect_git_snapshot(paths.root)
    current_goal = latest_goal_message(events)
    tasks = structured_task_lines(events)
    decisions = structured_decision_lines(events, limit=5) or first_meaningful_lines(paths.decisions, max_lines=5)
    risks = structured_risk_lines(events)
    changed_paths = [str(path) for path in git_snapshot.get("changed_paths", [])[:10]]
    recent_events = [
        f"{str(event.get('timestamp', 'unknown time'))}: {event_message(event)}"
        for event in events[-3:]
    ]
    guide_lines = [
        f"Resume from the Current Goal: {current_goal}",
        f"Keep work inside thread `{paths.thread_id}` and use `ctx --thread {paths.thread_id} search \"keyword\"` for missing details.",
        f"Read `{paths.handoff}` for broader context if this snapshot is not enough.",
        f"Only inspect `{paths.thread}` or `{paths.timeline}` for a specific missing detail.",
        "After meaningful progress, update structured task/decision/risk state and save a checkpoint.",
    ]

    return (
        "# Resume Snapshot\n\n"
        f"Last updated: {now_iso()}\n"
        f"Thread ID: `{paths.thread_id}`\n"
        f"Project root: `{paths.root}`\n"
        f"Branch: `{git_snapshot.get('branch', 'unknown')}`\n"
        f"Commit: `{git_snapshot.get('commit', 'unknown')}`\n\n"
        "## Current Goal\n"
        f"- {current_goal}\n\n"
        "## Active Work\n"
        f"{format_bullets(tasks, '- No open structured tasks recorded.')}\n\n"
        "## Recent Decisions\n"
        f"{format_bullets(decisions, '- No recent structured decisions recorded.')}\n\n"
        "## Open Risks\n"
        f"{format_bullets(risks, '- No open structured risks recorded.')}\n\n"
        "## Relevant Files\n"
        f"{format_bullets(changed_paths, '- No changed files recorded.')}\n\n"
        "## Recent Checkpoints\n"
        f"{format_bullets(recent_events, '- No recent checkpoints recorded.')}\n\n"
        "## Session Guide\n"
        f"{format_numbered(guide_lines)}\n"
    )


def render_handoff(paths: Paths, events: list[dict[str, Any]] | None = None) -> str:
    events = events if events is not None else read_jsonl_all(paths.timeline)
    git_snapshot = collect_git_snapshot(paths.root)
    latest_message = latest_goal_message(events)

    latest_events = []
    for event in events[-5:]:
        timestamp = str(event.get("timestamp", "unknown time"))
        message = event_message(event)
        latest_events.append(f"{timestamp}: {message}")

    changed_paths = [str(path) for path in git_snapshot.get("changed_paths", [])[:20]]
    task_lines = structured_task_lines(events)
    decision_lines = structured_decision_lines(events)
    has_structured_tasks = any(str(event.get("type")) == "task" for event in events)
    tasks = task_lines or first_meaningful_lines(paths.todo)
    decisions = decision_lines or first_meaningful_lines(paths.decisions)
    risks = structured_risk_lines(events)
    open_task_count = len(active_tasks(collect_task_state(events)))
    open_risk_count = len(open_risks(collect_risk_state(events)))
    task_empty = "- No open structured tasks recorded." if has_structured_tasks else "- No explicit tasks recorded in `todo.md`."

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
        f"- Working tree entries: {git_snapshot.get('changed_count', 0)}\n"
        f"- Open structured tasks: {open_task_count}\n"
        f"- Open structured risks: {open_risk_count}\n\n"
        "## Recent Checkpoints\n"
        f"{format_bullets(latest_events)}\n\n"
        "## Relevant Files\n"
        f"{format_bullets(changed_paths)}\n\n"
        "## Decisions\n"
        f"{format_bullets(decisions, '- No decisions recorded in `decisions.md`.')}\n\n"
        "## Open Tasks\n"
        f"{format_bullets(tasks, task_empty)}\n\n"
        "## Open Risks\n"
        f"{format_bullets(risks, '- No open structured risks recorded.')}\n\n"
        "## Diff Summary\n"
        f"{format_bullets(diff_summary, '- No tracked diff summary available.')}\n\n"
        "## Known Limits\n"
        "- This handoff is generated locally without a model, so it captures state but not deep intent unless checkpoints are specific.\n"
        "- Read only this thread directory by default; do not read sibling thread directories unless explicitly asked.\n\n"
        "## Resume Prompt\n"
        f"Run `ctx restore {paths.thread_id}` or read `{paths.snapshot}` first. "
        f"Use `{paths.handoff}` for the broader handoff when needed. "
        "Continue from the Current Goal, Open Tasks, and Open Risks. "
        f"Only inspect `{paths.thread}` or `{paths.timeline}` if the handoff is insufficient.\n"
    )


def update_snapshot(paths: Paths, events: list[dict[str, Any]] | None = None) -> None:
    events = events if events is not None else read_jsonl_all(paths.timeline)
    paths.snapshot.write_text(render_snapshot(paths, events), encoding="utf-8")


def update_handoff(paths: Paths) -> None:
    events = read_jsonl_all(paths.timeline)
    update_snapshot(paths, events)
    paths.handoff.write_text(render_handoff(paths, events), encoding="utf-8")
    refresh_search_index(paths, search_all=False)


def update_thread(paths: Paths, event: dict[str, Any]) -> None:
    current = paths.thread.read_text(encoding="utf-8", errors="replace") if paths.thread.exists() else ""
    if "No checkpoints yet." in current:
        current = current.replace("No checkpoints yet.\n", "")
    git_snapshot = event.get("git", {})
    changed_paths = [str(path) for path in git_snapshot.get("changed_paths", [])[:15]]
    message = event_message(event)
    checkpoint = (
        f"\n## {event['timestamp']}\n\n"
        f"{message}\n\n"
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


def persist_event(paths: Paths, event: dict[str, Any], title: str | None = None) -> None:
    append_jsonl(paths.timeline, event)
    update_thread(paths, event)
    update_files_index(paths, event.get("git", {}))
    update_handoff(paths)
    upsert_thread_index(paths, title)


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
    print(f"Snapshot: {paths.snapshot}")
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
    target = paths.handoff if getattr(args, "handoff", False) else paths.snapshot
    fallback = paths.handoff if target == paths.snapshot else paths.snapshot
    if target.exists():
        print(target.read_text(encoding="utf-8", errors="replace"))
    elif fallback.exists():
        print(f"Requested file missing: {target}", file=sys.stderr)
        print(f"Falling back to: {fallback}", file=sys.stderr)
        print("")
        print(fallback.read_text(encoding="utf-8", errors="replace"))
    else:
        print(f"No restore document found at {target}", file=sys.stderr)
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
    print(f"Snapshot: {paths.snapshot}")
    print(f"New-thread entry point: {paths.snapshot}")
    print(f"Handoff: {paths.handoff}")
    return 0


def cmd_save(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    title = " ".join(args.title).strip() if getattr(args, "title", None) else None
    ensure_thread(paths, title)
    message = " ".join(args.message).strip() or "Manual checkpoint."
    event = build_event(paths, "checkpoint", message, tags=args.tag or [])
    persist_event(paths, event, title)
    print(f"Saved checkpoint to thread: {paths.thread_id}")
    print(f"Checkpoint: {message}")
    print(f"Snapshot updated: {paths.snapshot}")
    print(f"Handoff updated: {paths.handoff}")
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    ensure_thread(paths)
    update_files_index(paths, collect_git_snapshot(paths.root))
    update_handoff(paths)
    upsert_thread_index(paths)
    if args.print:
        print(paths.snapshot.read_text(encoding="utf-8", errors="replace"))
    else:
        print(f"Snapshot updated: {paths.snapshot}")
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
    events = read_jsonl_all(paths.timeline)
    latest = event_message(events[-1]) if events else "No recorded events yet."
    git_snapshot = collect_git_snapshot(paths.root)
    tasks = collect_task_state(events)
    risks = collect_risk_state(events)
    decisions = collect_decisions(events)
    print(f"Context store: {paths.vault}")
    print(f"Thread: {paths.thread_id}")
    print(f"Thread directory: {paths.thread_dir}")
    print(f"Branch: {git_snapshot.get('branch', 'unknown')}")
    print(f"Commit: {git_snapshot.get('commit', 'unknown')}")
    print(f"Working tree entries: {git_snapshot.get('changed_count', 0)}")
    print(f"Open structured tasks: {len(active_tasks(tasks))}")
    print(f"Recorded decisions: {len(decisions)}")
    print(f"Open structured risks: {len(open_risks(risks))}")
    print(f"Latest event: {latest}")
    print(f"Handoff: {paths.handoff}")
    return 0


def iter_search_files(paths: Paths, search_all: bool) -> list[Path]:
    if not search_all:
        if not paths.thread_dir.exists():
            return []
        return [path for path in sorted(paths.thread_dir.iterdir()) if path.suffix in SEARCH_SUFFIXES and path.is_file()]
    if not paths.vault.exists():
        return []
    return [path for path in sorted(paths.vault.rglob("*")) if path.suffix in SEARCH_SUFFIXES and path.is_file()]


def vault_relative_path(paths: Paths, path: Path) -> str:
    try:
        return path.relative_to(paths.vault).as_posix()
    except ValueError:
        return str(path).replace("\\", "/")


def search_thread_id_for_relative_path(relative_path: str) -> str:
    parts = tuple(Path(relative_path).parts)
    if len(parts) >= 3 and parts[0] == THREADS_DIR_NAME:
        return parts[1]
    return ""


def open_search_db(paths: Paths) -> sqlite3.Connection:
    ensure_vault_root(paths)
    connection = sqlite3.connect(paths.search_db, timeout=30)
    connection.row_factory = sqlite3.Row
    initialize_search_db(connection)
    return connection


def initialize_search_db(connection: sqlite3.Connection) -> None:
    current_version_row = connection.execute("PRAGMA user_version").fetchone()
    current_version = int(current_version_row[0]) if current_version_row else 0
    if current_version != SEARCH_SCHEMA_VERSION:
        connection.executescript(
            """
            DROP TABLE IF EXISTS search_files;
            DROP TABLE IF EXISTS search_entries;
            """
        )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS search_files (
            relative_path TEXT PRIMARY KEY,
            thread_id TEXT NOT NULL,
            mtime_ns INTEGER NOT NULL,
            size INTEGER NOT NULL,
            indexed_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS search_entries USING fts5(
            thread_id UNINDEXED,
            relative_path UNINDEXED,
            line_number UNINDEXED,
            content,
            tokenize = 'unicode61 remove_diacritics 2'
        )
        """
    )
    if current_version != SEARCH_SCHEMA_VERSION:
        connection.execute(f"PRAGMA user_version = {SEARCH_SCHEMA_VERSION}")
        connection.commit()


def collect_search_targets(paths: Paths, search_all: bool) -> dict[str, dict[str, Any]]:
    targets: dict[str, dict[str, Any]] = {}
    for path in iter_search_files(paths, search_all):
        try:
            stat = path.stat()
        except OSError:
            continue
        relative_path = vault_relative_path(paths, path)
        targets[relative_path] = {
            "path": path,
            "relative_path": relative_path,
            "thread_id": search_thread_id_for_relative_path(relative_path) if search_all else paths.thread_id,
            "mtime_ns": getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000)),
            "size": stat.st_size,
        }
    return targets


def delete_search_file(connection: sqlite3.Connection, relative_path: str) -> None:
    connection.execute("DELETE FROM search_entries WHERE relative_path = ?", (relative_path,))
    connection.execute("DELETE FROM search_files WHERE relative_path = ?", (relative_path,))


def index_search_file(connection: sqlite3.Connection, target: dict[str, Any]) -> None:
    relative_path = str(target["relative_path"])
    delete_search_file(connection, relative_path)
    try:
        text = Path(target["path"]).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return

    rows = [
        (str(target["thread_id"]), relative_path, line_number, line)
        for line_number, line in enumerate(text.splitlines(), start=1)
        if line.strip()
    ]
    if rows:
        connection.executemany(
            "INSERT INTO search_entries(thread_id, relative_path, line_number, content) VALUES (?, ?, ?, ?)",
            rows,
        )
    connection.execute(
        """
        INSERT OR REPLACE INTO search_files(relative_path, thread_id, mtime_ns, size, indexed_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            relative_path,
            str(target["thread_id"]),
            int(target["mtime_ns"]),
            int(target["size"]),
            now_iso(),
        ),
    )


def sync_search_index(paths: Paths, connection: sqlite3.Connection, search_all: bool) -> None:
    targets = collect_search_targets(paths, search_all)
    if search_all:
        rows = connection.execute("SELECT relative_path, mtime_ns, size FROM search_files").fetchall()
    else:
        rows = connection.execute(
            "SELECT relative_path, mtime_ns, size FROM search_files WHERE thread_id = ?",
            (paths.thread_id,),
        ).fetchall()
    indexed = {
        str(row["relative_path"]): {
            "mtime_ns": int(row["mtime_ns"]),
            "size": int(row["size"]),
        }
        for row in rows
    }

    with connection:
        for relative_path in sorted(set(indexed) - set(targets)):
            delete_search_file(connection, relative_path)
        for relative_path, target in sorted(targets.items()):
            existing = indexed.get(relative_path)
            if existing and existing["mtime_ns"] == int(target["mtime_ns"]) and existing["size"] == int(target["size"]):
                continue
            index_search_file(connection, target)


def refresh_search_index(paths: Paths, search_all: bool = False) -> None:
    connection = open_search_db(paths)
    try:
        sync_search_index(paths, connection, search_all)
    finally:
        connection.close()


def build_match_query(query: str) -> str | None:
    tokens = [token for token in re.split(r"\s+", query.strip()) if token]
    if not tokens:
        return None
    return " AND ".join(f'"{token.replace(chr(34), chr(34) * 2)}"*' for token in tokens)


def like_pattern(query: str) -> str:
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def fetch_search_matches(
    connection: sqlite3.Connection,
    query: str,
    *,
    limit: int,
    thread_id: str | None,
) -> list[sqlite3.Row]:
    results: list[sqlite3.Row] = []
    seen: set[tuple[str, int]] = set()

    match_query = build_match_query(query)
    if match_query:
        sql = [
            "SELECT relative_path, line_number, content",
            "FROM search_entries",
            "WHERE search_entries MATCH ?",
        ]
        params: list[Any] = [match_query]
        if thread_id is not None:
            sql.append("AND thread_id = ?")
            params.append(thread_id)
        sql.append("ORDER BY bm25(search_entries), relative_path, CAST(line_number AS INTEGER)")
        sql.append("LIMIT ?")
        params.append(limit)
        for row in connection.execute("\n".join(sql), params):
            key = (str(row["relative_path"]), int(row["line_number"]))
            if key in seen:
                continue
            seen.add(key)
            results.append(row)

    if len(results) >= limit:
        return results[:limit]

    sql = [
        "SELECT relative_path, line_number, content",
        "FROM search_entries",
        "WHERE content LIKE ? ESCAPE '\\'",
    ]
    params = [like_pattern(query)]
    if thread_id is not None:
        sql.append("AND thread_id = ?")
        params.append(thread_id)
    sql.append("ORDER BY relative_path, CAST(line_number AS INTEGER)")
    sql.append("LIMIT ?")
    params.append(max(limit * 5, limit))
    for row in connection.execute("\n".join(sql), params):
        key = (str(row["relative_path"]), int(row["line_number"]))
        if key in seen:
            continue
        seen.add(key)
        results.append(row)
        if len(results) >= limit:
            break

    return results


def read_json_object_checked(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.exists():
        return None, "missing"
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"
    if not isinstance(data, dict):
        return None, "expected a JSON object"
    return data, None


def count_invalid_jsonl_lines(path: Path) -> int:
    if not path.exists():
        return 0
    invalid = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            invalid += 1
            continue
        if not isinstance(event, dict):
            invalid += 1
    return invalid


def file_mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def collect_thread_targets(paths: Paths, include_all: bool) -> list[Paths]:
    if not include_all:
        return [paths]
    if not paths.threads.exists():
        return []
    return [build_paths(paths.root, thread_dir.name) for thread_dir in sorted(paths.threads.iterdir()) if thread_dir.is_dir()]


def sqlite_table_exists(connection: sqlite3.Connection, name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def load_search_file_rows(connection: sqlite3.Connection, thread_id: str | None = None) -> dict[str, dict[str, Any]]:
    sql = "SELECT relative_path, thread_id, mtime_ns, size FROM search_files"
    params: list[Any] = []
    if thread_id is not None:
        sql += " WHERE thread_id = ?"
        params.append(thread_id)
    return {
        str(row["relative_path"]): {
            "thread_id": str(row["thread_id"]),
            "mtime_ns": int(row["mtime_ns"]),
            "size": int(row["size"]),
        }
        for row in connection.execute(sql, params)
    }


def collect_doctor_findings(paths: Paths, include_all: bool) -> list[DoctorFinding]:
    findings: list[DoctorFinding] = []
    if not paths.vault.exists():
        return [DoctorFinding("error", "vault", f"Context store not found at {paths.vault}")]

    index_data, index_error = read_json_object_checked(paths.index)
    index_threads: dict[str, Any] = {}
    if index_error:
        findings.append(DoctorFinding("error", "index", f"{paths.index.name}: {index_error}"))
    elif isinstance(index_data.get("threads"), dict):
        index_threads = index_data.get("threads", {})
    else:
        findings.append(DoctorFinding("error", "index", "index.json is missing a valid 'threads' object."))

    thread_targets = collect_thread_targets(paths, include_all)
    if include_all and not thread_targets:
        findings.append(DoctorFinding("warn", "vault", "No thread directories recorded under the vault."))

    for thread_paths in thread_targets:
        scope = f"thread {thread_paths.thread_id}"
        if not thread_paths.thread_dir.exists():
            findings.append(DoctorFinding("error", scope, f"Thread directory missing: {thread_paths.thread_dir}"))
            continue

        config, config_error = read_json_object_checked(thread_paths.config)
        if config_error:
            findings.append(DoctorFinding("error", scope, f"{thread_paths.config.name}: {config_error}"))
        else:
            if str(config.get("thread_id") or "") != thread_paths.thread_id:
                findings.append(DoctorFinding("error", scope, f"config.json thread_id does not match directory name '{thread_paths.thread_id}'"))
            if not str(config.get("project_root") or "").strip():
                findings.append(DoctorFinding("warn", scope, "config.json is missing project_root."))

        for label, path in (
            ("timeline", thread_paths.timeline),
            ("thread summary", thread_paths.thread),
            ("files index", thread_paths.files),
            ("todo notes", thread_paths.todo),
            ("decisions notes", thread_paths.decisions),
        ):
            if not path.exists():
                level = "error" if label == "timeline" else "warn"
                findings.append(DoctorFinding(level, scope, f"Missing {label} file: {path.name}"))

        invalid_jsonl_lines = count_invalid_jsonl_lines(thread_paths.timeline)
        if invalid_jsonl_lines:
            findings.append(DoctorFinding("error", scope, f"timeline.jsonl contains {invalid_jsonl_lines} invalid line(s)."))

        source_paths = [
            thread_paths.timeline,
            thread_paths.thread,
            thread_paths.files,
            thread_paths.todo,
            thread_paths.decisions,
            thread_paths.config,
        ]
        latest_source_mtime = max((file_mtime(path) for path in source_paths if path.exists()), default=0.0)
        for label, derived_path in (("snapshot", thread_paths.snapshot), ("handoff", thread_paths.handoff)):
            if not derived_path.exists():
                findings.append(DoctorFinding("warn", scope, f"Missing derived {label} file: {derived_path.name}"))
            elif latest_source_mtime and file_mtime(derived_path) + 1e-6 < latest_source_mtime:
                findings.append(DoctorFinding("warn", scope, f"{derived_path.name} looks stale; regenerate it with `ctx --thread {thread_paths.thread_id} {label}`" if label == "snapshot" else f"{derived_path.name} looks stale; regenerate it with `ctx --thread {thread_paths.thread_id} handoff`"))

        entry = index_threads.get(thread_paths.thread_id)
        if not entry:
            findings.append(DoctorFinding("warn", scope, "index.json is missing this thread entry."))
        elif not isinstance(entry, dict):
            findings.append(DoctorFinding("error", scope, "index.json has a non-object thread entry."))
        else:
            indexed_path = str(entry.get("path") or "")
            if indexed_path and indexed_path != str(thread_paths.thread_dir):
                findings.append(DoctorFinding("warn", scope, "index.json points to a different thread directory path."))

    if not paths.search_db.exists():
        findings.append(DoctorFinding("warn", "search", f"{paths.search_db.name} is missing; the next `search` run will rebuild it."))
        return findings

    try:
        connection = sqlite3.connect(paths.search_db, timeout=5)
        connection.row_factory = sqlite3.Row
    except sqlite3.Error as exc:
        findings.append(DoctorFinding("error", "search", f"Cannot open {paths.search_db.name}: {exc}"))
        return findings

    try:
        if not sqlite_table_exists(connection, "search_files") or not sqlite_table_exists(connection, "search_entries"):
            findings.append(DoctorFinding("warn", "search", f"{paths.search_db.name} is missing expected search tables; the next `search` run can rebuild them."))
            return findings
        targets = collect_search_targets(paths, include_all)
        indexed = load_search_file_rows(connection, None if include_all else paths.thread_id)
        missing = sorted(set(targets) - set(indexed))
        stale = sorted(
            relative_path
            for relative_path, target in targets.items()
            if relative_path in indexed
            and (
                indexed[relative_path]["mtime_ns"] != int(target["mtime_ns"])
                or indexed[relative_path]["size"] != int(target["size"])
            )
        )
        dangling = sorted(set(indexed) - set(targets))
        if missing:
            findings.append(DoctorFinding("warn", "search", f"Search index is missing {len(missing)} file(s) for the selected scope."))
        if stale:
            findings.append(DoctorFinding("warn", "search", f"Search index has {len(stale)} stale file record(s) for the selected scope."))
        if dangling:
            findings.append(DoctorFinding("warn", "search", f"Search index has {len(dangling)} orphaned file record(s) that can be pruned."))
    finally:
        connection.close()

    return findings


def collect_prune_actions(paths: Paths, include_all: bool) -> list[PruneAction]:
    actions: list[PruneAction] = []
    index_data, index_error = read_json_object_checked(paths.index)
    if not index_error and isinstance(index_data.get("threads"), dict):
        indexed_thread_ids = sorted(index_data.get("threads", {}).keys())
        if include_all:
            target_thread_ids = indexed_thread_ids
        else:
            target_thread_ids = [paths.thread_id] if paths.thread_id in index_data.get("threads", {}) else []
        for thread_id in target_thread_ids:
            if not (paths.threads / thread_id).exists():
                actions.append(
                    PruneAction(
                        "index-entry",
                        thread_id,
                        "Remove stale index.json entry for a missing thread directory.",
                    )
                )

    if not paths.search_db.exists():
        return actions

    try:
        connection = sqlite3.connect(paths.search_db, timeout=5)
        connection.row_factory = sqlite3.Row
    except sqlite3.Error:
        return actions

    try:
        if not sqlite_table_exists(connection, "search_files") or not sqlite_table_exists(connection, "search_entries"):
            return actions
        targets = collect_search_targets(paths, include_all)
        indexed = load_search_file_rows(connection, None if include_all else paths.thread_id)
        for relative_path in sorted(set(indexed) - set(targets)):
            actions.append(
                PruneAction(
                    "search-entry",
                    relative_path,
                    "Remove orphaned SQLite search index rows for a missing or out-of-scope file.",
                )
            )
    finally:
        connection.close()

    return actions


def apply_prune_actions(paths: Paths, actions: list[PruneAction]) -> None:
    if not actions:
        return
    index_targets = sorted({action.target for action in actions if action.kind == "index-entry"})
    if index_targets:
        index_data, index_error = read_json_object_checked(paths.index)
        if not index_error and isinstance(index_data.get("threads"), dict):
            threads = index_data.get("threads", {})
            for thread_id in index_targets:
                threads.pop(thread_id, None)
            save_json(paths.index, index_data)

    search_targets = sorted({action.target for action in actions if action.kind == "search-entry"})
    if search_targets:
        connection = open_search_db(paths)
        try:
            with connection:
                for relative_path in search_targets:
                    delete_search_file(connection, relative_path)
        finally:
            connection.close()


def cmd_search(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    if not paths.vault.exists():
        print(f"No context store found at {paths.vault}")
        return 1
    connection = open_search_db(paths)
    try:
        sync_search_index(paths, connection, args.all)
        matches = fetch_search_matches(
            connection,
            args.query,
            limit=max(args.limit, 1),
            thread_id=None if args.all else paths.thread_id,
        )
    finally:
        connection.close()
    if not matches:
        print("No matches.")
        return 0
    for row in matches:
        print(f"{row['relative_path']}:{row['line_number']}: {str(row['content']).strip()}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    findings = collect_doctor_findings(paths, args.all)
    if not findings:
        print("Doctor checks passed. No issues found.")
        return 0

    level_rank = {"error": 0, "warn": 1, "info": 2}
    ordered = sorted(findings, key=lambda finding: (level_rank.get(finding.level, 9), finding.scope, finding.message))
    for finding in ordered:
        print(f"[{finding.level.upper()}] {finding.scope}: {finding.message}")

    error_count = sum(1 for finding in ordered if finding.level == "error")
    warn_count = sum(1 for finding in ordered if finding.level == "warn")
    print(f"Doctor summary: {error_count} error(s), {warn_count} warning(s).")
    return 1 if error_count else 0


def cmd_prune(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    if not paths.vault.exists():
        print(f"No context store found at {paths.vault}")
        return 1
    actions = collect_prune_actions(paths, args.all)
    if not actions:
        print("Nothing to prune.")
        return 0
    for action in actions:
        print(f"{action.kind}\t{action.target}\t{action.detail}")
    if not args.apply:
        print(f"Preview only. Re-run with --apply to prune {len(actions)} item(s).")
        return 0
    apply_prune_actions(paths, actions)
    print(f"Pruned {len(actions)} item(s).")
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


def cmd_task_add(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    ensure_thread(paths)
    subject = " ".join(args.subject).strip()
    task_id = args.id or new_id("task")
    status = args.status
    event = build_event(
        paths,
        "task",
        f"Added task {task_id} [{status}]: {subject}",
        action="add",
        task_id=task_id,
        subject=subject,
        status=status,
        note=args.note or "",
    )
    persist_event(paths, event)
    print(f"Task added: {task_id}")
    print(f"Status: {status}")
    print(f"Subject: {subject}")
    return 0


def cmd_task_done(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    if not paths.thread_dir.exists():
        print(f"No thread context found at {paths.thread_dir}")
        return 1
    tasks = collect_task_state(read_jsonl_all(paths.timeline))
    task = tasks.get(args.task_id)
    if not task:
        print(f"Unknown task ID: {args.task_id}", file=sys.stderr)
        return 1
    if task.get("status") == "completed":
        print(f"Task already completed: {args.task_id}")
        return 0
    note = " ".join(args.note).strip()
    message = f"Marked task {args.task_id} as completed: {task.get('subject', args.task_id)}"
    if note:
        message += f" ({note})"
    event = build_event(
        paths,
        "task",
        message,
        action="update",
        task_id=args.task_id,
        subject=task.get("subject", args.task_id),
        status="completed",
        note=note,
    )
    persist_event(paths, event)
    print(f"Task completed: {args.task_id}")
    print(f"Subject: {task.get('subject', args.task_id)}")
    return 0


def cmd_task_list(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    if not paths.thread_dir.exists():
        print(f"No thread context found at {paths.thread_dir}")
        return 1
    tasks = collect_task_state(read_jsonl_all(paths.timeline))
    items = list(tasks.values()) if args.all else active_tasks(tasks)
    if not items:
        print("No tasks recorded." if args.all else "No active tasks.")
        return 0
    status_rank = {"in_progress": 0, "pending": 1, "blocked": 2, "completed": 3, "cancelled": 4}
    items.sort(key=lambda task: (status_rank.get(task.get("status", "pending"), 9), task.get("updated_at", ""), task["task_id"]))
    for task in items:
        line = f"{task['task_id']}\t{task.get('status', 'pending')}\t{task.get('subject', task['task_id'])}"
        note = task.get("note")
        if note:
            line += f"\t{note}"
        print(line)
    return 0


def cmd_decision_add(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    ensure_thread(paths)
    summary = " ".join(args.summary).strip()
    decision_id = args.id or new_id("decision")
    event = build_event(
        paths,
        "decision",
        f"Recorded decision {decision_id}: {summary}",
        action="add",
        decision_id=decision_id,
        summary=summary,
    )
    persist_event(paths, event)
    print(f"Decision recorded: {decision_id}")
    print(summary)
    return 0


def cmd_decision_list(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    if not paths.thread_dir.exists():
        print(f"No thread context found at {paths.thread_dir}")
        return 1
    decisions = collect_decisions(read_jsonl_all(paths.timeline))
    if not decisions:
        print("No structured decisions recorded.")
        return 0
    for decision in decisions:
        print(f"{decision['decision_id']}\t{decision['timestamp']}\t{decision['summary']}")
    return 0


def cmd_risk_add(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    ensure_thread(paths)
    summary = " ".join(args.summary).strip()
    risk_id = args.id or new_id("risk")
    event = build_event(
        paths,
        "risk",
        f"Opened risk {risk_id}: {summary}",
        action="add",
        risk_id=risk_id,
        summary=summary,
        status="open",
    )
    persist_event(paths, event)
    print(f"Risk recorded: {risk_id}")
    print(summary)
    return 0


def cmd_risk_close(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    if not paths.thread_dir.exists():
        print(f"No thread context found at {paths.thread_dir}")
        return 1
    risks = collect_risk_state(read_jsonl_all(paths.timeline))
    risk = risks.get(args.risk_id)
    if not risk:
        print(f"Unknown risk ID: {args.risk_id}", file=sys.stderr)
        return 1
    if risk.get("status") == "closed":
        print(f"Risk already closed: {args.risk_id}")
        return 0
    resolution = " ".join(args.resolution).strip() or "Resolved."
    event = build_event(
        paths,
        "risk",
        f"Closed risk {args.risk_id}: {resolution}",
        action="close",
        risk_id=args.risk_id,
        summary=risk.get("summary", args.risk_id),
        status="closed",
        resolution=resolution,
    )
    persist_event(paths, event)
    print(f"Risk closed: {args.risk_id}")
    print(resolution)
    return 0


def cmd_risk_list(args: argparse.Namespace) -> int:
    paths = get_paths(args)
    if not paths.thread_dir.exists():
        print(f"No thread context found at {paths.thread_dir}")
        return 1
    risks = collect_risk_state(read_jsonl_all(paths.timeline))
    items = list(risks.values()) if args.all else open_risks(risks)
    if not items:
        print("No risks recorded." if args.all else "No open risks.")
        return 0
    items.sort(key=lambda risk: (risk.get("status", "open") == "closed", risk.get("updated_at", ""), risk["risk_id"]))
    for risk in items:
        line = f"{risk['risk_id']}\t{risk.get('status', 'open')}\t{risk.get('summary', risk['risk_id'])}"
        resolution = risk.get("resolution")
        if resolution:
            line += f"\t{resolution}"
        print(line)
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

    restore_parser = subparsers.add_parser("restore", help="Print the snapshot for a thread ID from the central store.")
    restore_parser.add_argument("thread_id", help="Thread ID to restore.")
    restore_parser.add_argument("--handoff", action="store_true", help="Print handoff.md instead of snapshot.md.")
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

    snapshot_parser = subparsers.add_parser("snapshot", help="Regenerate selected thread snapshot.md.")
    snapshot_parser.add_argument("--print", action="store_true", help="Print the generated snapshot.")
    snapshot_parser.set_defaults(func=cmd_snapshot)

    handoff_parser = subparsers.add_parser("handoff", help="Regenerate selected thread handoff.md.")
    handoff_parser.add_argument("--print", action="store_true", help="Print the generated handoff.")
    handoff_parser.set_defaults(func=cmd_handoff)

    search_parser = subparsers.add_parser("search", help="Search the selected thread context via the SQLite FTS index.")
    search_parser.add_argument("query", help="Case-insensitive query with FTS token/prefix matching and substring fallback.")
    search_parser.add_argument("--all", action="store_true", help="Search across the entire vault instead of only the selected thread.")
    search_parser.add_argument("--limit", type=int, default=50, help="Maximum matches to print.")
    search_parser.set_defaults(func=cmd_search)

    threads_parser = subparsers.add_parser("threads", help="List recorded thread IDs.")
    threads_parser.set_defaults(func=cmd_threads)

    doctor_parser = subparsers.add_parser("doctor", help="Check the health of thread context files and search metadata.")
    doctor_parser.add_argument("--all", action="store_true", help="Inspect every thread in the vault instead of only the selected thread.")
    doctor_parser.set_defaults(func=cmd_doctor)

    prune_parser = subparsers.add_parser("prune", help="Preview or remove stale derived metadata such as orphaned search rows.")
    prune_parser.add_argument("--all", action="store_true", help="Prune across the entire vault instead of only the selected thread.")
    prune_parser.add_argument("--apply", action="store_true", help="Actually remove the listed stale metadata.")
    prune_parser.set_defaults(func=cmd_prune)

    task_parser = subparsers.add_parser("task", help="Manage structured tasks for the selected thread.")
    task_subparsers = task_parser.add_subparsers(dest="task_command", required=True)

    task_add_parser = task_subparsers.add_parser("add", help="Add a structured task.")
    task_add_parser.add_argument("subject", nargs="+", help="Task text.")
    task_add_parser.add_argument("--id", help="Explicit task ID.")
    task_add_parser.add_argument("--status", choices=["pending", "in_progress", "blocked"], default="pending")
    task_add_parser.add_argument("--note", help="Optional short note.")
    task_add_parser.set_defaults(func=cmd_task_add)

    task_done_parser = task_subparsers.add_parser("done", help="Mark a structured task as completed.")
    task_done_parser.add_argument("task_id", help="Task ID to complete.")
    task_done_parser.add_argument("note", nargs="*", help="Optional completion note.")
    task_done_parser.set_defaults(func=cmd_task_done)

    task_list_parser = task_subparsers.add_parser("list", help="List structured tasks.")
    task_list_parser.add_argument("--all", action="store_true", help="Include completed and cancelled tasks.")
    task_list_parser.set_defaults(func=cmd_task_list)

    decision_parser = subparsers.add_parser("decision", help="Manage structured decisions for the selected thread.")
    decision_subparsers = decision_parser.add_subparsers(dest="decision_command", required=True)

    decision_add_parser = decision_subparsers.add_parser("add", help="Record a structured decision.")
    decision_add_parser.add_argument("summary", nargs="+", help="Decision summary.")
    decision_add_parser.add_argument("--id", help="Explicit decision ID.")
    decision_add_parser.set_defaults(func=cmd_decision_add)

    decision_list_parser = decision_subparsers.add_parser("list", help="List structured decisions.")
    decision_list_parser.set_defaults(func=cmd_decision_list)

    risk_parser = subparsers.add_parser("risk", help="Manage structured risks for the selected thread.")
    risk_subparsers = risk_parser.add_subparsers(dest="risk_command", required=True)

    risk_add_parser = risk_subparsers.add_parser("add", help="Record an open risk.")
    risk_add_parser.add_argument("summary", nargs="+", help="Risk summary.")
    risk_add_parser.add_argument("--id", help="Explicit risk ID.")
    risk_add_parser.set_defaults(func=cmd_risk_add)

    risk_close_parser = risk_subparsers.add_parser("close", help="Close an existing risk.")
    risk_close_parser.add_argument("risk_id", help="Risk ID to close.")
    risk_close_parser.add_argument("resolution", nargs="*", help="Optional resolution note.")
    risk_close_parser.set_defaults(func=cmd_risk_close)

    risk_list_parser = risk_subparsers.add_parser("list", help="List structured risks.")
    risk_list_parser.add_argument("--all", action="store_true", help="Include closed risks.")
    risk_list_parser.set_defaults(func=cmd_risk_list)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
