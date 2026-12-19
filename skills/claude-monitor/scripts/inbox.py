"""Opt-in, same-user text delivery to an interactive Claude Code inbox on macOS."""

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
    path = Path(os.environ.get("CLAUDE_CODE_MESSAGING_SOCKET", "").removeprefix("uds:"))
    record = {
        "target": matches[0]["target"],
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
    return {"enabled": record["target"]}


def disable():
    sid = local_id()
    record_path(sid).unlink(missing_ok=True)
    return {"disabled": sid}


def registered(session):
    dest = record_path(session["sessionId"])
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
    if not isinstance(record, dict) or record.get("target") != session["target"]:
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
            "Messaging is off or stale. Run !ccmonitor enable in the target terminal."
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
        peer.connect(path)
        # macOS sys/un.h: SOL_LOCAL, LOCAL_PEERPID. Reject a replaced listener.
        if peer.getsockopt(0, 2) != int(session["target"].split("@")[1]):
            raise ValueError(
                "The inbox belongs to a different process. No message sent."
            )
        peer.sendall((json.dumps(frame) + "\n").encode())
    return {
        "target": session["target"],
        "messageId": message_id,
        "status": "written to socket, receipt unconfirmed",
    }
