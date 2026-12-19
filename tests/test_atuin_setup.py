"""Run the installer with isolated command stubs, including its terminal prompts."""

import os
import pty
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SETUP = Path(__file__).resolve().parents[1] / "setup.sh"


class AtuinSetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.env = {"HOME": tmp.name, "PATH": f"{self.bin}:/usr/bin:/bin"}
        (self.bin / "python3").symlink_to(sys.executable)
        self.log = self.home / "calls"
        self.log.touch()
        self.stub("claude", "exit 1")
        self.stub(
            "codex",
            """[ "$*" = "mcp get atuin --json" ] || exit 1
[ -f "$HOME/registered" ] || exit 1
echo '{"enabled":true,"transport":{"type":"stdio","command":"/bin/atuin","args":["mcp"]}}'
""",
        )
        self.stub(
            "atuin",
            """echo "atuin $*" >> "$HOME/calls"
case "$*" in
    "threads setup codex")
        [ ! -t 0 ] || exit 21
        touch "$HOME/registered" ;;
    "threads import --harness claude-code") ;;
    *) exit 22 ;;
esac
""",
        )

    def stub(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
        path.chmod(0o700)

    def invoke(self, *args, answers=None, success=True):
        stdin = subprocess.DEVNULL
        stdout = subprocess.PIPE
        if answers is not None:
            master, slave = pty.openpty()
            self.addCleanup(os.close, master)
            self.addCleanup(os.close, slave)
            os.write(master, answers.encode())
            stdin = stdout = slave
        result = subprocess.run(
            [str(SETUP), *args],
            check=False,
            cwd=self.home,
            env=self.env,
            stdin=stdin,
            stdout=stdout,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result.stdout if success else result.stderr

    def test_plain_install_without_consent_leaves_atuin_alone(self):
        self.invoke("install")
        self.invoke("install", answers="\n")
        self.assertEqual(self.log.read_text(), "")
        self.assertFalse((self.home / "registered").exists())
        self.assertTrue((self.home / ".local/bin/ccmonitor").exists())

    def test_interactive_setup_and_repeat_do_not_import_or_reconfigure(self):
        self.invoke("install", answers="y\nn\n")
        self.invoke("install", answers="")
        self.assertIn("registered in Codex", self.invoke("check"))
        self.invoke("uninstall")
        self.assertTrue((self.home / "registered").exists())
        self.assertEqual(self.log.read_text(), "atuin threads setup codex\n")

    def test_import_is_separate_and_limited_to_claude_history(self):
        self.invoke("install", answers="yes\nyes\n")
        self.assertEqual(
            self.log.read_text().splitlines(),
            ["atuin threads setup codex", "atuin threads import --harness claude-code"],
        )

    def test_explicit_install_bootstraps_atuin_and_respects_manual_mode(self):
        (self.bin / "atuin").rename(self.home / "package")
        self.stub(
            "brew",
            'echo "brew $*" >> "$HOME/calls"\nmv "$HOME/package" "$HOME/bin/atuin"',
        )
        self.invoke("install", "--with-atuin", "--manual")
        self.assertEqual(
            self.log.read_text().splitlines(),
            ["brew install atuin", "atuin threads setup codex"],
        )
        self.assertFalse((self.home / ".claude/settings.json").exists())

    def test_failure_never_falls_back_to_connecting_all_agents(self):
        self.stub("atuin", 'echo "atuin $*" >> "$HOME/calls"\nexit 1')
        self.invoke("install", "--with-atuin", success=False)
        self.assertEqual(self.log.read_text(), "atuin threads setup codex\n")
        self.assertTrue((self.home / ".local/bin/ccmonitor").exists())

    def test_disabled_registration_is_not_reported_as_ready(self):
        self.stub(
            "codex", """echo '{"enabled":false,"env":{"secret":"not-for-output"}}'"""
        )
        self.assertIn("Could not verify", self.invoke("check"))
        error = self.invoke("install", "--with-atuin", success=False)
        self.assertIn("Could not verify", error)
        self.assertNotIn("not-for-output", error)
