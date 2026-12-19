"""Black-box tests. Never enumerate local Claude sessions or send to a real agent."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "ccmonitor"
SETUP = ROOT / "setup.sh"


class MonitorTests(unittest.TestCase):
    def setUp(self):
        # Short path for the macOS Unix socket limit.
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.folder = self.home / "test project"
        (self.folder / ".git").mkdir(parents=True)
        self.harness = self.home / "bin"
        self.harness.mkdir()
        mock = self.harness / "claude"
        mock.write_text(
            '#!/bin/sh\n[ "$*" = "agents --json" ] || exit 20\ncat "$HOME/list.json"\n'
        )
        mock.chmod(0o700)
        self.sid = str(uuid4())
        self.address = str(self.home / "inbox.sock")
        self.env = {
            "PATH": f"{self.harness}:{Path(sys.executable).parent}:/usr/bin:/bin",
            "HOME": str(self.home),
            "CLAUDE_CODE_SESSION_ID": self.sid,
            "CLAUDE_CODE_MESSAGING_SOCKET": self.address,
        }
        self.row = {
            "sessionId": self.sid,
            "cwd": str(self.folder),
            "name": "test",
            "kind": "interactive",
            "pid": os.getpid(),
            "startedAt": 123,
            "status": "waiting",
            "waitingFor": "input needed",
        }
        self.set_rows(self.row)
        self.target = f"{self.sid}@{os.getpid()}@123"
        self.transcript = (
            self.home / ".claude/projects/-example" / (self.sid + ".jsonl")
        )
        self.transcript.parent.mkdir(parents=True)

    def set_rows(self, *rows):
        (self.home / "list.json").write_text(json.dumps(rows))

    def invoke(self, *args, text="", ok=True, program=CLI):
        # Use the interpreter running the suite even when PATH differs.
        cmd = [sys.executable, str(program)] if program == CLI else [str(program)]
        r = subprocess.run(
            [*cmd, *args],
            input=text,
            check=False,
            capture_output=True,
            text=True,
            cwd=self.folder,
            env=self.env,
            timeout=10,
        )
        self.assertEqual(r.returncode == 0, ok, (r.returncode, r.stdout, r.stderr))
        if not ok:
            self.assertNotIn("Traceback", r.stderr)
            return r.stderr
        return json.loads(r.stdout) if program == CLI else r.stdout

    def test_worktree_and_interactive_only(self):
        child = self.folder / "sub"
        child.mkdir()
        other = self.folder / "worktree"
        other.mkdir()
        (other / ".git").touch()
        self.set_rows(
            dict(self.row, cwd=str(child)),
            dict(self.row, kind="background"),
            dict(self.row, cwd=str(other)),
            dict(self.row, cwd=str(self.home)),
            dict(self.row, sessionId=None),
            dict(self.row, pid=None),
        )
        rows = self.invoke("list")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["target"], self.target)
        self.assertEqual(rows[0]["waitingFor"], "input needed")
        self.assertFalse(rows[0]["messaging"])

    def test_newer_session_does_not_replace_selected_one(self):
        other = dict(self.row, sessionId=str(uuid4()), startedAt=124)
        self.set_rows(other, self.row)
        self.assertEqual(len(self.invoke("list")), 2)
        self.assertEqual(self.invoke("read", self.target)["sessionId"], self.sid)
        self.invoke("read", "test", ok=False)
        self.invoke("read", self.sid[:8], ok=False)
        self.set_rows(other, dict(self.row, startedAt=125))
        self.invoke("read", self.target, ok=False)
        self.set_rows(self.row, self.row)
        self.invoke("read", self.target, ok=False)

    def test_duplicate_uuid_is_ambiguous_even_with_a_different_pid(self):
        self.set_rows(self.row, dict(self.row, pid=os.getpid() + 1))
        self.invoke("read", self.target, ok=False)
        self.invoke("send", self.target, "--confirm", text="reject", ok=False)

    def test_transcript_tail_and_custom_profile(self):
        profile = self.home / "other profile"
        self.env["CLAUDE_CONFIG_DIR"] = str(profile)
        custom = profile / "projects/one" / (self.sid + ".jsonl")
        custom.parent.mkdir(parents=True)
        tail = json.dumps(
            {"type": "user", "sessionId": self.sid, "message": {"content": "new"}}
        )
        custom.write_text("X" * 1100000 + "\n" + tail)
        result = self.invoke("read", self.target)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["events"][0]["text"], "new")
        other = profile / "projects/two" / custom.name
        other.parent.mkdir()
        other.touch()
        self.invoke("read", self.target, ok=False)

    def test_registrations_stay_private(self):
        self.listen()
        self.invoke("enable")
        state = self.home / ".local/state/ccmonitor"
        record = state / (self.sid + ".json")
        self.assertEqual(state.stat().st_mode & 0o777, 0o700)
        self.assertEqual(record.stat().st_mode & 0o777, 0o600)
        record.chmod(0o644)
        self.assertFalse(self.invoke("list")[0]["messaging"])
        self.invoke("send", self.target, "--confirm", text="reject", ok=False)

    def test_minimal_transcript_and_incomplete_write(self):
        def row(role, value, **extra):
            return json.dumps(
                dict(
                    {
                        "sessionId": self.sid,
                        "type": role,
                        "message": {"content": value},
                    },
                    **extra,
                )
            )

        lines = [
            row("user", "Add a stop button"),
            row("user", "hidden", sessionId=str(uuid4())),
            row("assistant", "hidden", isSidechain=True),
            row(
                "assistant",
                [
                    {"type": "thinking", "thinking": "hidden"},
                    {
                        "type": "tool_use",
                        "name": "Edit",
                        "input": {"file_path": "a", "new_string": "hidden"},
                    },
                    {
                        "type": "tool_use",
                        "name": "Bash",
                        "input": {"command": "hidden"},
                    },
                ],
            ),
            row(
                "user", [{"type": "tool_result", "content": "hidden", "is_error": True}]
            ),
            row(
                "assistant",
                [
                    {
                        "type": "tool_use",
                        "name": "AskUserQuestion",
                        "input": {
                            "questions": [
                                {
                                    "question": "Keep the file?",
                                    "options": [{"label": "Yes"}],
                                }
                            ]
                        },
                    }
                ],
            ),
            '{"partial":',
        ]
        self.transcript.write_text("\n".join(lines))
        result = self.invoke("read", self.target)
        self.assertNotIn("hidden", json.dumps(result))
        self.assertEqual(result["events"][0]["text"], "Add a stop button")
        self.assertEqual(result["events"][1]["path"], "a")
        self.assertEqual(result["events"][-2]["toolResult"], "error")
        self.assertEqual(result["incomplete_lines"], 1)
        last = self.invoke("read", self.target, "--limit", "1")
        self.assertEqual(len(last["events"]), 1)
        self.assertEqual(last["events"][0]["questions"][0]["options"], ["Yes"])
        self.assertTrue(last["truncated"])

    def test_missing_and_linked_transcripts(self):
        self.assertEqual(self.invoke("read", self.target)["events"], [])
        self.transcript.symlink_to(self.home / "list.json")
        self.assertIn("note", self.invoke("read", self.target))

    def test_no_accidental_send(self):
        self.invoke("send", self.target, text="message", ok=False)
        self.invoke("send", self.target, "--confirm", text="message", ok=False)
        self.invoke("enable", ok=False)
        self.env.pop("CLAUDE_CODE_SESSION_ID")
        self.invoke("enable", ok=False)

    def listen(self):
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(listener.close)
        listener.settimeout(2)
        listener.bind(self.address)
        listener.listen()
        return listener

    @unittest.skipUnless(sys.platform == "darwin", "requires macOS peer process check")
    def test_text_transport_opt_in_and_revoke(self):
        listener = self.listen()
        self.invoke("enable")
        self.assertTrue(self.invoke("list")[0]["messaging"])
        text = "Check the failing test.\nDon't change the API."
        self.invoke("send", self.target, ok=False, text=text)
        result = self.invoke("send", self.target, "--confirm", text=text)
        with listener.accept()[0] as conn:
            payload = json.loads(conn.recv(8192))
        self.assertEqual(payload["message"]["content"], "[Codex via ccmonitor] " + text)
        self.assertEqual(payload["msg_id"], result["messageId"])
        self.assertIn("unconfirmed", result["status"])
        self.invoke("disable")
        self.invoke("send", self.target, "--confirm", text=text, ok=False)

    @unittest.skipUnless(sys.platform == "darwin", "requires macOS peer process check")
    def test_different_process_cannot_receive(self):
        listener = self.listen()
        self.set_rows(dict(self.row, pid=1))
        target = self.invoke("enable")["enabled"]
        error = self.invoke("send", target, "--confirm", text="reject", ok=False)
        self.assertIn("different process", error)
        with listener.accept()[0] as conn:
            self.assertEqual(conn.recv(8192), b"")

    def test_opt_in_expires_on_restart_or_replacement(self):
        self.listen()
        self.invoke("enable")
        self.set_rows(dict(self.row, startedAt=126))
        self.assertFalse(self.invoke("list")[0]["messaging"])
        self.set_rows(self.row)
        os.unlink(self.address)
        self.listen()
        self.assertFalse(self.invoke("list")[0]["messaging"])

    def test_installation_is_reversible_and_respects_existing_files(self):
        skill = self.home / ".agents/skills/claude-monitor"
        cli = self.home / ".local/bin/ccmonitor"
        cli.parent.mkdir(parents=True)
        cli.write_text("prior CLI")
        self.invoke("install", program=SETUP, ok=False)
        self.assertFalse(skill.exists())
        self.invoke("uninstall", program=SETUP)
        self.assertEqual(cli.read_text(), "prior CLI")
        cli.unlink()
        for _ in range(2):
            self.invoke("install", program=SETUP)
        self.assertTrue((skill / "SKILL.md").exists())
        self.assertEqual(cli.resolve(), CLI.resolve())
        self.invoke("uninstall", program=SETUP)
        self.assertFalse(skill.is_symlink())
        self.assertFalse(cli.is_symlink())
