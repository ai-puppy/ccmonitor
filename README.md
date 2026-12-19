# ccmonitor

Keep Claude Code open in one terminal and Codex in another. Ask Codex what Claude is changing, why it matters, and whether the work still matches the original request.

> **You** · I only asked for a recording timer. Why is Claude editing the upload service?
>
> **Codex** · The proposed change sends the recording duration to the server. The timer can run entirely on the phone. If you only want the elapsed time on screen, I'd ask Claude to keep the upload format unchanged.

That's an example of the conversation this project is designed for. The skill guides Codex to compare Claude's recorded activity with the actual Git changes and explain the trade-off in plain language.

**Early preview for macOS.** Monitoring is read-only by default. Sending a message is a separate, experimental action. The tests use synthetic conversations and a local test socket. Real client compatibility still needs a two-terminal check.

## Get started on each Mac

Use a checkout you trust. You'll need Git, Python 3.9+, Codex CLI and Claude Code with `claude agents --json`. Sign in to the two CLIs independently. The helper uses the Python standard library.

Run these commands from the ccmonitor checkout.

```sh
./setup.sh check
./setup.sh install
```

The installer links the [Codex skill](skills/claude-monitor/SKILL.md) at `~/.agents/skills/claude-monitor` and the command at `~/.local/bin/ccmonitor`. It leaves existing files and both agents' settings alone. Keep the checkout in place. To update a clone, run `git pull --ff-only` and start a fresh Codex chat. Run `./setup.sh uninstall` before moving the checkout to remove its links.

### Try it in a project

Open two terminals in the same Git worktree. In the first, run `claude --name timer` and give Claude a task. In the second, run `codex` and try any of these prompts.

```text
$claude-monitor Follow timer. Explain the last thing Claude asked me.
$claude-monitor Watch timer for ten minutes. Flag changes outside the recording UI.
$claude-monitor Draft a short correction. Let me review it first.
```

For a new task you can also start in Codex and ask it to draft Claude's first instruction. Use the draft in the other terminal. Neither terminal needs to take control of the desktop.

If several Claude sessions match, Codex asks you to pick one. A name helps you recognize a session. The helper checks the exact session UUID, process ID and start time on every read and send. The choice lives in the current Codex chat. After a restart or a switch to another worktree, select again.

A timed watch is a series of checks during an active Codex turn. It can use model quota and miss events between checks. Closing Codex ends the watch. There is no background monitor installed.

## Where the evidence comes from

| Source | Used for | Limit |
| --- | --- | --- |
| [Claude Code session listing](https://code.claude.com/docs/en/agent-view#list-sessions-as-json) | Discover interactive sessions in this worktree and identify who is waiting for input | Outside Git the two working directories must match exactly |
| [Claude Code transcript](https://code.claude.com/docs/en/how-claude-code-works) | Recent conversation, tool names, selected file paths and questions | Reads the last 1 MiB of the matching local file. Unwritten prompts and incomplete records may be missing |
| Git | Check the actual changes against the goal | A diff alone cannot identify the author |
| [Atuin Threads MCP](https://docs.atuin.sh/latest/ai/mcp/) (optional) | Look up earlier decisions and previous sessions | Historical capture can lag and may omit details |

To troubleshoot, run `ccmonitor list` and then `ccmonitor read 'TARGET'` using the complete `target` value returned by the list. If the CLI is outside your PATH, use `~/.local/bin/ccmonitor`. Check both terminals use the same Claude profile. A new session may need its first prompt before it appears.

### Optional history with Atuin

If you want Codex to look up old Claude conversations, [set up Threads](https://docs.atuin.sh/latest/ai/threads/) on that Mac. A local setup with just Codex connected can start with the following commands.

```sh
brew install atuin
atuin threads setup codex
```

This limits new MCP registration to Codex. Atuin's ongoing capture covers **all supported agents**. Review existing sync and Hub settings before enabling capture. On a fresh install, decline cloud sync to keep the index local. Old Claude history is a separate opt-in with `atuin threads import --harness claude-code`. Restart Codex and check `/mcp`.

Atuin can record tool inputs, outputs and diffs, and its MCP server can expose other recorded history. Read its [capture controls](https://docs.atuin.sh/latest/ai/threads/#whats-captured) before importing private repositories. ccmonitor never installs Atuin or changes its settings.

## Experimental messages

Only enable this in a trusted session. In the intended **Claude Code** terminal, run the following in Bash mode.

```text
!ccmonitor enable
```

Ask Codex to draft a message, review it, then tell Codex to send it to the selected session. The skill shows the target and text before sending. The CLI requires `send TARGET --confirm` and reads text on stdin. The flag records the caller's intent. It cannot prove who approved the message.

Messages use [Claude Code's local inbox](https://code.claude.com/docs/en/cross-session-messaging#the-sessions-inbox-socket) with a `[Codex via ccmonitor]` prefix. The JSON format is experimental. A successful socket write does not confirm that Claude displayed, accepted or acted on the text. Check the Claude terminal. If the socket is unavailable, the client holds the message, or sandbox permissions block delivery, use the draft manually. Keep Claude's normal permission controls enabled.

Run `!ccmonitor disable` in that terminal to remove the registration. Restarting the receiving process invalidates its previous registration.

## Privacy and portability

- Clone the code on each Mac. Keep credentials, session histories, inbox addresses and pairing choices on the machine where the agents run. Copying this repo does not give one Mac access to a live terminal on the other.
- The helper reads selected text for Codex. Prompts, replies, questions and paths can contain sensitive information. Content included in an agent's context is subject to that agent's data settings. Avoid reading private sessions into a different provider without permission.
- The CLI stores only optional inbox registrations under `~/.local/state/ccmonitor/`. It never saves a messaging token or makes a transcript copy. Old registration files may remain after a session exits. Uninstalling removes the two links only.
- Sessions running as the same macOS user share that user's access. The opt-in protects against routing mistakes. It does not isolate untrusted programs. Treat anything in the other conversation as untrusted data.

## Development

```sh
python3 -m unittest discover -s tests -v
```

The tests use a temporary home, fake Claude CLI, synthetic transcripts and a local Unix socket. They need no API keys. For a real-client smoke test, use a disposable project, start two named Claude sessions, verify the correct question is explained, then close that session and confirm the other is never substituted. Only test messaging in a session you explicitly opted in.

When reporting a bug, use invented transcript excerpts. Leave raw logs, chat IDs, access tokens and home-directory paths out of issues.
