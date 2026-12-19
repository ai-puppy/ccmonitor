#!/usr/bin/env python3
"""Observe a selected Claude Code terminal from the same Git worktree."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import UUID

# Support the ccmonitor symlink and an isolated Python interpreter (-I).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import inbox


def worktree(directory):
    directory = Path(directory).resolve(strict=True)
    for parent in (directory, *directory.parents):
        if (parent / ".git").exists():
            return parent
    return directory


def valid_id(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def sessions():
    root = worktree(Path.cwd())
    result = subprocess.run(
        ["claude", "agents", "--json"], capture_output=True, timeout=12, check=False
    )
    rows = [] if result.returncode else json.loads(result.stdout)
    if not isinstance(rows, list):
        raise TypeError("Unexpected Claude session listing.")
    interactive = [
        row
        for row in rows
        if isinstance(row, dict) and row.get("kind") == "interactive"
    ]
    # Background jobs can remain visible when the sandbox blocks Claude's
    # live session service. Check before filtering interactive rows by worktree.
    if not interactive and os.environ.get("CODEX_SANDBOX") == "seatbelt":
        background = any(
            isinstance(row, dict) and row.get("kind") == "background" for row in rows
        )
        detail = "Claude still reports background jobs. " if background else ""
        raise ValueError(
            "Could not verify interactive sessions in the Codex macOS sandbox. "
            f"{detail}The sandbox may block Claude's local service. If Claude is open here, "
            "request one-time approval for ~/.local/bin/ccmonitor list outside "
            "the sandbox. No message was sent."
        )
    if result.returncode:
        raise ValueError(
            "Cannot list sessions. Check 'claude agents --json' in this terminal."
        )
    for row in interactive:
        sid, pid, start = row.get("sessionId"), row.get("pid"), row.get("startedAt")
        if not valid_id(sid) or not all(type(n) is int and n > 0 for n in (pid, start)):
            continue
        cwd = row.get("cwd")
        if not isinstance(cwd, str) or not Path(cwd).is_absolute():
            continue
        try:
            if worktree(cwd) != root:
                continue
        except OSError:
            continue
        yield {
            "target": f"{sid}@{pid}@{start}",
            "sessionId": sid,
            "cwd": cwd,
            "name": row.get("name"),
            "status": row.get("status"),
            "waitingFor": row.get("waitingFor"),
        }


def select(rows, target):
    matches = [s for s in rows if s["target"] == target]
    if len(matches) != 1:
        raise ValueError(
            "No unique live match in this worktree. List sessions and select again."
        )
    sid = matches[0]["sessionId"]
    if sum(row["sessionId"] == sid for row in rows) != 1:
        raise ValueError(
            "Two live processes share that transcript. Close the extra one first."
        )
    return matches[0]


def recent(sid, limit):
    """Read a bounded tail. Omit arbitrary tool arguments, outputs and thinking."""
    base = (
        Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home() / ".claude"))
        / "projects"
    )
    paths = [
        p
        for p in base.glob(f"*/{sid}.jsonl")
        if not p.parent.is_symlink() and not p.is_symlink() and p.is_file()
    ]
    if not paths:
        return {"events": []}
    if len(paths) != 1:
        raise ValueError(
            "Multiple transcript files match this session. Refusing to guess."
        )
    with paths[0].open("rb") as stream:
        size = stream.seek(0, os.SEEK_END)
        start = max(0, size - 1024 * 1024)
        stream.seek(start)
        data = stream.read(1024 * 1024)
    lines = data.split(b"\n")
    events = []
    skipped = 0
    if start:
        lines.pop(0)  # The first record may start before our window.
    for line in lines:
        if not line:
            continue
        try:
            row = json.loads(line)
        except (ValueError, UnicodeError):
            skipped += 1
            continue
        if (
            not isinstance(row, dict)
            or row.get("sessionId") != sid
            or row.get("isSidechain")
        ):
            continue
        role = row.get("type")
        msg = row.get("message")
        if (
            role not in ("user", "assistant")
            or not isinstance(msg, dict)
            or row.get("isMeta")
        ):
            continue
        blocks = msg.get("content")
        if isinstance(blocks, str):
            blocks = [{"type": "text", "text": blocks}]
        for block in blocks if isinstance(blocks, list) else []:
            if not isinstance(block, dict):
                continue
            detail = describe(block)
            if detail:
                events.append({"time": row.get("timestamp"), "role": role, **detail})
    return {
        "events": events[-limit:],
        "truncated": start > 0 or len(events) > limit,
        "incomplete_lines": skipped,
    }


def describe(block):
    kind = block.get("type")
    if kind == "text" and isinstance(block.get("text"), str):
        return {"text": block["text"][:1600]}
    if kind == "tool_result":
        return {"toolResult": "error" if block.get("is_error") else "returned"}
    if kind != "tool_use":
        return None
    name = block.get("name")
    detail = {"tool": str(name)[:120]}
    args = block.get("input")
    if not isinstance(args, dict):
        return detail
    if name in ("Write", "Read", "Edit", "MultiEdit") and isinstance(
        args.get("file_path"), str
    ):
        detail["path"] = args["file_path"][:500]
    if name == "AskUserQuestion":
        questions = args.get("questions")
        if isinstance(questions, list):
            detail["questions"] = [
                {
                    "question": str(q.get("question", ""))[:600],
                    "options": [
                        str(o.get("label", ""))[:200]
                        for o in q["options"][:8]
                        if isinstance(o, dict)
                    ]
                    if isinstance(q.get("options"), list)
                    else [],
                }
                for q in questions[:4]
                if isinstance(q, dict)
            ]
    return detail


def run(args):
    if args.command == "disable":
        return inbox.disable()
    if args.command == "send":
        if sys.stdin.isatty():
            raise ValueError("Pipe the approved message on stdin.")
        # Finish reading before checking that the recipient is still active.
        text = sys.stdin.read(4001)
        return inbox.send(select(list(sessions()), args.target), text)
    rows = list(sessions())
    if args.command == "list":
        return [dict(s, messaging=inbox.enabled(s)) for s in rows]
    if args.command == "enable":
        return inbox.enable(rows)
    session = select(rows, args.target)
    if args.command == "read":
        result = recent(session["sessionId"], args.limit)
        messaging = inbox.enabled(session)
        if not result["events"]:
            result["note"] = (
                "No recent turns available. This session has a registered inbox. "
                "An approved first prompt can use ccmonitor send on this target."
                if messaging
                else "No recent turns available. This session has no verified inbox."
            )
        return {**session, "messaging": messaging, **result}
    raise ValueError("Unknown command")


def main():
    parser = argparse.ArgumentParser(prog="ccmonitor", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("hook", help="Handle a Claude Code session lifecycle event on stdin")
    sub.add_parser("list", help="List interactive sessions for this worktree")
    read = sub.add_parser("read", help="Read recent events for an exact target")
    read.add_argument("target")
    read.add_argument(
        "--limit", type=int, choices=range(1, 51), default=12, metavar="1..50"
    )
    sub.add_parser("enable", help="Register this Claude terminal manually")
    sub.add_parser("disable", help="Remove this Claude terminal's registration")
    send = sub.add_parser(
        "send", help="Send approved text from stdin to a registered target"
    )
    send.add_argument("target")
    send.add_argument(
        "--confirm",
        required=True,
        action="store_true",
        help="Confirm the user authorized this message and destination",
    )
    args = parser.parse_args()
    if args.command == "hook":
        # No output enters Claude's prompt. Missing inbox support, a malformed
        # event or an unwritable registry must not block normal Claude startup.
        try:
            inbox.lifecycle(json.load(sys.stdin))
        except (OSError, TypeError, ValueError):
            pass
        return 0
    try:
        print(json.dumps(run(args), indent=2))
    except (OSError, TypeError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"ccmonitor: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
