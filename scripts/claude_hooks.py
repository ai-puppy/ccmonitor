"""Manage just ccmonitor's lifecycle hooks in the current Claude profile."""

import json
import os
import stat
import sys
import tempfile
from pathlib import Path

COMMAND = 'exec python3 -I "$HOME/.local/bin/ccmonitor" hook'
TIMEOUTS = {"SessionStart": 30, "SessionEnd": 3}
OLD_START_TIMEOUT = 3


def unique_keys(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON keys. Resolve them before installing hooks.")
    return result


def update(path, action):
    if path.is_symlink():
        raise ValueError("Refusing to rewrite symlinked Claude settings.")
    original = path.read_bytes() if path.exists() else None
    config = (
        json.loads(original, object_pairs_hook=unique_keys)
        if original is not None
        else {}
    )
    if not isinstance(config, dict) or not isinstance(config.get("hooks", {}), dict):
        raise TypeError("Expected a settings object with a hooks object.")
    if action == "install" and config.get("disableAllHooks"):
        raise ValueError("Claude hooks are disabled. Use ./setup.sh install --manual.")
    hooks = config.get("hooks", {})
    installed = {}
    changed = False
    for event, timeout in TIMEOUTS.items():
        groups = hooks.get(event, [])
        if not isinstance(groups, list):
            raise TypeError(f"Unexpected {event} format. Expected an array.")
        for group in groups[:]:
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                raise TypeError(f"Unexpected group in {event}.")
            commands = group["hooks"]
            ours = [
                h
                for h in commands
                if isinstance(h, dict)
                and h.get("type") == "command"
                and h.get("command") == COMMAND
            ]
            if not ours:
                continue
            installed[event] = ours[0].get("timeout")
            if action == "install" and event == "SessionStart":
                # Upgrade the original default in place. Keep user overrides.
                for hook in ours:
                    if hook.get("timeout") == OLD_START_TIMEOUT:
                        hook["timeout"] = timeout
                        changed = True
            elif action == "uninstall":
                changed = True
                group["hooks"] = [h for h in commands if h not in ours]
                if not group["hooks"]:
                    groups.remove(group)
                if not groups:
                    del hooks[event]
        if action == "install" and event not in installed:
            group = {
                "hooks": [{"type": "command", "command": COMMAND, "timeout": timeout}]
            }
            if event == "SessionStart":
                group["matcher"] = "^(startup|resume|clear|fork)$"
            hooks.setdefault(event, []).append(group)
            changed = True

    if action == "check":
        if config.get("disableAllHooks"):
            return "Auto-registration unavailable (Claude hooks disabled)."
        if all(event in installed for event in TIMEOUTS):
            timeout = installed["SessionStart"]
            if timeout == OLD_START_TIMEOUT:
                return "Old 3-second SessionStart timeout. Run ./setup.sh install to upgrade."
            if isinstance(timeout, (int, float)):
                return f"Auto-registration hooks installed. SessionStart timeout is {timeout} seconds."
            return "Auto-registration hooks installed."
        if installed:
            return "Hook setup incomplete. Run ./setup.sh install to repair."
        return "Automatic registration off."
    if changed:
        if hooks:
            config["hooks"] = hooks
        else:
            config.pop("hooks", None)
        write_settings(
            path, original, json.dumps(config, indent=2, ensure_ascii=False) + "\n"
        )
    return (
        "Auto-registration hooks installed."
        if action == "install"
        else "Auto-registration hooks removed."
    )


def write_settings(path, original, text):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp_path = Path(temp.name)
    try:
        temp_path.write_text(text, encoding="utf-8")
        if (
            path.is_symlink()
            or (path.read_bytes() if path.exists() else None) != original
        ):
            raise ValueError("Claude settings changed during setup. Please retry.")
        if original is not None:
            temp_path.chmod(stat.S_IMODE(path.stat().st_mode))
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    profile = Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home() / ".claude"))
    try:
        print(update(profile / "settings.json", sys.argv[1]))
    except (OSError, TypeError, ValueError) as error:
        sys.exit(f"Could not configure Claude hooks: {error}")
