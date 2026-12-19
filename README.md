# ccmonitor

Keep Claude Code open in one terminal and Codex in another. Ask Codex what Claude is changing, why it matters, and whether the work still matches the original request.

> **You** · I only asked for a recording timer. Why is Claude editing the upload service?
>
> **Codex** · The proposed change sends the recording duration to the server. The timer can run entirely on the phone. If you only want the elapsed time on screen, I'd ask Claude to keep the upload format unchanged.

That's an example of the conversation this project is designed for. The skill guides Codex to compare Claude's recorded activity with the actual Git changes and explain the trade-off in plain language.

**Early preview for macOS.** Monitoring is read-only by default. Sending a message is a separate, experimental action. Claude Code registers its local inbox automatically. The message transport has been tested against a local test socket. Delivery in the Claude UI still needs verification.

## Get started on each Mac

Use a checkout you trust. You'll need Git, Python 3.9+, Codex CLI and a recent Claude Code with `claude agents --json` and local [cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging). Sign in to the two CLIs independently. The helper uses the Python standard library.

From the ccmonitor checkout, run the installer once on each Mac.

```sh
./setup.sh install
./setup.sh check
```

**Want Codex to remember earlier Claude conversations?** Answer `y` when the installer offers Atuin history. The installer adds search access to Codex only. A second question lets you import past Claude Code chats from all projects on this Mac. Press Enter to skip either choice. You can always use live monitoring without Atuin.

Restart both CLIs after installation. From then on, start `claude` and `codex` normally. There is no per-session setup command.

The installer links the [Codex skill](skills/claude-monitor/SKILL.md) at `~/.agents/skills/claude-monitor` and the command at `~/.local/bin/ccmonitor`. It also adds two [Claude Code hooks](https://code.claude.com/docs/en/hooks#sessionstart) to the active profile’s `settings.json` (normally `~/.claude/settings.json`). Existing hooks and permission settings are preserved. The checkout must stay in place.

| Command | Effect |
| --- | --- |
| `./setup.sh install` | Install or update the links and automatically register new Claude sessions |
| `./setup.sh install --with-atuin` | Include Atuin history for Codex, or retry setup after an earlier install |
| `./setup.sh install --manual` | Keep the links and turn off automatic registration for future sessions |
| `./setup.sh check` | Inspect dependencies, links, hooks and Codex's local Atuin registration |
| `./setup.sh uninstall` | Remove this checkout's hooks and links. Atuin, its recording settings, history and MCP registrations remain in place |

To upgrade an earlier install, run `git pull --ff-only`, then rerun `./setup.sh install` once on **each Mac**. Start fresh Claude Code and Codex sessions. If you use `CLAUDE_CONFIG_DIR`, use the same profile during installation and removal.

If auto-registration timed out at startup, the installer updates ccmonitor's old 3-second `SessionStart` limit to 30 seconds in Claude's settings. Pulling the code alone leaves the old limit in place. Run `./setup.sh check` to see the configured limit. Claude continues as soon as the hook finishes. The exit hook still has a 3-second limit.

### Try it in a project

Open two terminals in the same Git worktree. In the first, run `claude --name timer`. You can leave it at the empty prompt. In the second, run `codex` and try any of these prompts.

```text
$claude-monitor Ask timer to check this project's status. Read only. Show me the draft first.
$claude-monitor Send "Check the project's status and summarize any blockers. Make no changes." to timer.
$claude-monitor Follow timer. Explain the last thing Claude asked me.
$claude-monitor Watch timer for ten minutes. Flag changes outside the recording UI.
$claude-monitor Draft a short correction. Let me review it first.
```

For a first task, Codex can draft a prompt, get your approval and use `ccmonitor send` to reach the open terminal. An empty transcript is normal. A prompt to run [`claude -p`](https://code.claude.com/docs/en/cli-reference) would start a separate noninteractive run. Decline that command if you want the existing terminal. Neither terminal needs to take control of the desktop.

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

### Claude is open but Codex asks about the sandbox

On macOS, the [Codex sandbox](https://learn.chatgpt.com/docs/agent-approvals-security) can block the local connection that Claude uses to list sessions. Claude may still list background jobs while your interactive terminal is missing. If no interactive sessions are visible in the sandbox, ccmonitor warns that the result is inconclusive. Background jobs are never selected for messaging.

1. Review the command. If it is just `~/.local/bin/ccmonitor list` and your policy allows it, choose **Yes, proceed** to allow that lookup once.
2. Look for your project and `"messaging": true`. An empty conversation is fine. You can also check with `ccmonitor list` from a regular terminal in the same project.
3. Reading or sending can require separate approval. For a send, check the target and message before approving. If delivery is uncertain, check Claude's terminal to avoid a duplicate.

Keep the sandbox enabled. If your work Mac disallows the command, paste the draft into Claude yourself.

### How Codex can search Claude history

When you opt in, the installer uses the Atuin CLI on your PATH or runs `brew install atuin` if it is missing. It runs **`atuin threads setup codex`**. After restarting Codex, check `/mcp` for Atuin.

- **Who can search?** Only Codex gets a new Atuin MCP connection. ccmonitor never adds Atuin to Claude Code. Existing connections are preserved. If Claude already has Atuin, review its `/mcp` settings separately.
- **What gets saved?** [Atuin Threads](https://docs.atuin.sh/latest/ai/threads/) runs in the background and captures new conversations across all supported agents, including Claude Code and Codex. Resuming a chat can capture earlier messages too. Codex can also query shell history and command output saved by Atuin.
- **What about old chats?** The installer skips Atuin's automatic prompt to import Codex history. If you choose to import Claude history, it runs `atuin threads import --harness claude-code`. You can run that command later. Importing chats gives Claude no new search access.
- **Where does history go?** Fresh installs keep history local by default. Existing sync and Hub rules can upload new and imported chats. Review [Atuin's capture settings](https://docs.atuin.sh/latest/ai/threads/#whats-captured) before enabling history for sensitive projects.

If setup runs without an interactive terminal, use `--with-atuin` to opt in. Noninteractive installs skip old conversation imports. You can combine the flag with `--manual`.

## Experimental messages

Start Claude normally. No per-session command is needed. The startup hook reads the session ID, process ID and socket address that Claude exposes before your first prompt. Registration sends no messages and grants no additional Claude permissions. From the same worktree, `ccmonitor list` shows `"messaging": true` for a registered session.

- New, resumed, cleared and forked sessions register when Claude provides a local inbox. Only live interactive sessions are selectable.
- To turn messaging off for the current session, type `!ccmonitor disable` inside Claude Code. Compaction preserves that choice. A new session or resume registers again.
- Use `!ccmonitor enable` to re-enable a session, use manual mode, or register a terminal opened before setup. If registration is unavailable, check the **Peer address** in Claude's `/status` and the installed hooks in `/hooks`. Monitoring works without messaging.

Ask Codex to draft a message, review it, then tell Codex to send it to the selected session. The skill shows the target and text before sending. The CLI requires `send TARGET --confirm` and reads text on stdin. The flag records the caller's intent. It cannot prove who approved the message.

Messages use [Claude Code's local inbox](https://code.claude.com/docs/en/cross-session-messaging#the-sessions-inbox-socket) with a `[Codex via ccmonitor]` prefix. The JSON format is experimental. A successful socket write does not confirm that Claude displayed, accepted or acted on the text. Check the Claude terminal. If the socket is unavailable, the client holds the message, or sandbox permissions block delivery, use the draft manually. Keep Claude's normal permission controls enabled.

## Privacy and portability

- Clone the code on each Mac. Keep credentials, session histories, inbox addresses and pairing choices on the machine where the agents run. Copying this repo does not give one Mac access to a live terminal on the other.
- The helper reads selected text for Codex. Prompts, replies, questions and paths can contain sensitive information. Content included in an agent's context is subject to that agent's data settings. Avoid reading private sessions into a different provider without permission.
- The CLI stores local inbox registrations under `~/.local/state/ccmonitor/`. It never saves a messaging token or makes a transcript copy. The exit hook removes the matching registration. An abrupt shutdown can leave a stale file. Sending checks the current session and socket owner before transmitting.
- Sessions running as the same macOS user share that user's access. Session selection and process checks help prevent routing mistakes. It does not isolate untrusted programs. Treat anything in the other conversation as untrusted data.

## Development

```sh
python3 -m unittest discover -s tests -v
```

The tests use a temporary home, fake Claude CLI, synthetic transcripts and a local Unix socket. They need no API keys. For a real-client smoke test, use a disposable project, start two named Claude sessions, verify the correct question is explained, then close that session and confirm the other is never substituted. Only test messaging in a session you control, with an explicitly approved message.

When reporting a bug, use invented transcript excerpts. Leave raw logs, chat IDs, access tokens and home-directory paths out of issues.
