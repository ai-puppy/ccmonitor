"""Optional Atuin Threads setup. Only Codex gets a new MCP registration."""

import json
import shutil
import subprocess
import sys
from pathlib import Path


def codex_registered():
    # Inspect configuration only. MCP settings may contain secrets.
    try:
        result = subprocess.run(
            ["codex", "mcp", "get", "atuin", "--json"],
            check=True,
            capture_output=True,
            timeout=10,
        )
        server = json.loads(result.stdout)
        transport = server["transport"]
        return (
            server["enabled"] is True
            and transport["type"] == "stdio"
            and Path(transport["command"]).name == "atuin"
            and transport["args"][:1] == ["mcp"]
        )
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return False


def confirm(question):
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def main(mode):
    installed = shutil.which("atuin")
    if mode == "check":
        if not installed:
            print("Atuin unavailable. Live reading still works.")
        elif codex_registered():
            print("Atuin MCP registered in Codex. Check /mcp in Codex for live status.")
        else:
            print(
                "Could not verify Atuin in Codex. Try ./setup.sh install --with-atuin."
            )
        return

    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    if mode == "ask":
        if not interactive:
            return
        if installed and codex_registered():
            print("Keeping existing Atuin registration in Codex.")
            return

    print("Atuin records new conversations across all supported agents on this Mac.")
    print(
        "Only Codex gets a new connection to search chats, shell history and saved output."
    )
    print("Existing connections, sync and Hub upload settings still apply.")
    if not installed:
        print("This will install Atuin with Homebrew.")
    if mode == "ask" and not confirm("Set up Atuin history for Codex?"):
        return

    if not shutil.which("codex"):
        sys.exit("Install Codex CLI before setting up Atuin history.")
    if not installed:
        if not shutil.which("brew"):
            sys.exit(
                "Install Homebrew or Atuin, then retry ./setup.sh install --with-atuin."
            )
        subprocess.run(["brew", "install", "atuin"], check=True)

    # A redirected stdin skips Atuin's Codex import and sync prompts. Never
    # fall back to unscoped setup, which connects every detected agent.
    subprocess.run(
        ["atuin", "threads", "setup", "codex"], stdin=subprocess.DEVNULL, check=True
    )
    if not codex_registered():
        sys.exit("Could not verify the Atuin MCP registration. Check /mcp in Codex.")
    print("Restart Codex and check /mcp for Atuin.")
    if interactive and confirm(
        "Import old Claude Code chats from all projects on this Mac?"
    ):
        subprocess.run(
            ["atuin", "threads", "import", "--harness", "claude-code"], check=True
        )


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"Atuin setup failed. Live monitoring is still installed. {error}")
