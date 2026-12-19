"""Same-user registration and text delivery to an interactive Claude Code inbox on macOS."""

import json
import os
import socket
import stat
import sys
import tempfile
from pathlib import Path
from uuid import UUID, uuid4


def local_id():
    value = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not value or str(UUID(value)) != value:
        raise ValueError(
            "Run this command in the intended Claude Code terminal using !"
        )
    return value


def record_path(sid):
    return Path.home() / ".local" / "state" / "ccmonitor" / (sid + ".json")


def private(info):
    return info.st_uid == os.getuid() and not info.st_mode & 0o077


def socket_info(path):
    if not path.is_absolute():
        raise ValueError(
            "No local inbox. Check Peer address under /status in Claude Code."
        )
    info = path.lstat()
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError("Expected a local Claude Code inbox owned by this user.")
    return [info.st_dev, info.st_ino]


def enable(rows):
    sid = local_id()
    matches = [s for s in rows if s["sessionId"] == sid]
    if len(matches) != 1:
        raise ValueError("Could not identify this Claude session uniquely.")
    target = matches[0]["target"]
    register(sid, {"target": target})
    return {"enabled": target}


def register(sid, binding):
    path = Path(os.environ.get("CLAUDE_CODE_MESSAGING_SOCKET", "").removeprefix("uds:"))
    record = {
        **binding,
        "path": str(path),
        "identity": socket_info(path),
    }
    dest = record_path(sid)
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if dest.parent.is_symlink() or not private(dest.parent.stat()):
        raise ValueError("Expected a private ccmonitor directory (mode 0700).")
    with tempfile.NamedTemporaryFile(dir=dest.parent, mode="w", delete=False) as file:
        json.dump(record, file)
    os.replace(file.name, dest)


def disable():
    sid = local_id()
    record_path(sid).unlink(missing_ok=True)
    return {"disabled": sid}


def load_record(sid):
    dest = record_path(sid)
    if not dest.exists():
        return None
    info = dest.lstat()
    if (
        dest.parent.is_symlink()
        or not private(dest.parent.stat())
        or not stat.S_ISREG(info.st_mode)
        or not private(info)
        or info.st_size > 4096
    ):
        return None
    record = json.loads(dest.read_text())
    return record if isinstance(record, dict) else None


def lifecycle(event):
    """Handle Claude's local hooks without launching another Claude process."""
    if not isinstance(event, dict) or event.get("agent_id"):
        return
    sid = local_id()
    pid = int(os.environ.get("CLAUDE_PID", "0"))
    if event.get("session_id") != sid or pid <= 0:
        return
    owner = f"{sid}@{pid}"
    if event.get("hook_event_name") == "SessionStart":
        if event.get("source") in ("startup", "resume", "clear", "fork"):
            # The session may not be listed yet. Bind the live process here.
            # 'list' supplies the complete target including startedAt before use.
            register(sid, {"owner": owner})
    elif event.get("hook_event_name") == "SessionEnd":
        # The inbox socket can already be gone. A late exit from an older PID
        # must leave a resumed session alone.
        record = load_record(sid)
        if record and record_owner(record) == owner:
            record_path(sid).unlink(missing_ok=True)


def record_owner(record):
    if "target" in record:
        return str(record["target"]).rsplit("@", 1)[0]
    return record.get("owner")


def registered(session):
    record = load_record(session["sessionId"])
    target = session["target"]
    if not record or record_owner(record) != target.rsplit("@", 1)[0]:
        return None
    if "target" in record and record["target"] != target:
        return None
    path = record.get("path")
    if not isinstance(path, str) or record.get("identity") != socket_info(Path(path)):
        return None
    return path


def enabled(session):
    try:
        return registered(session) is not None
    except (ValueError, OSError):
        return False


def send(session, text):
    if sys.platform != "darwin":
        raise ValueError("Messaging currently requires macOS.")
    if not text.strip() or len(text) > 4000 or "\0" in text:
        raise ValueError("Expected 1–4000 characters of plain text on stdin.")
    path = registered(session)
    if not path:
        raise ValueError(
            "Messaging is off or stale. Check the target terminal and its /status."
        )
    message_id = str(uuid4())
    frame = {
        "type": "user",
        "msg_id": message_id,
        "priority": "next",
        "message": {"role": "user", "content": "[Codex via ccmonitor] " + text.strip()},
    }
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(3)
        try:
            peer.connect(path)
        except PermissionError as error:
            raise ValueError(
                "Access to Claude's inbox was denied before connecting. "
                "Listing permission may not cover sending. No message was sent."
            ) from error
        # macOS sys/un.h: SOL_LOCAL, LOCAL_PEERPID. Reject a replaced listener.
        if peer.getsockopt(0, 2) != int(session["target"].split("@")[1]):
            raise ValueError(
                "The inbox belongs to a different process. No message sent."
            )
        try:
            peer.sendall((json.dumps(frame) + "\n").encode())
        except OSError as error:
            raise ValueError(
                "Could not confirm delivery after the write began. "
                "Check Claude's terminal before sending anything else."
            ) from error
    return {
        "target": session["target"],
        "messageId": message_id,
        "status": "written to socket, receipt unconfirmed",
    }
