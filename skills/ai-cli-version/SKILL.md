---
name: ai-cli-version
description: Check whether the Claude Code, Codex, Grok Build, Muse Code and Antigravity CLIs, and the tool CLIs agents call (twg, gh, ntn, Playwright CLI, gk), are up to date, inspect installed agent plugins and standalone skills in the local AI Tool Updates HTML report, and run confirmed updates from the page (a y/Esc chat choice only for Markdown output or when the page cannot be served). `setup` chooses which CLIs to check. Standalone copies update from GitHub before continuing. Use when the user runs /ai-cli-version (with or without `setup`), or asks to check for updates, whether a CLI has a newer version, when a version was released or installed, "is my CLI up to date", or "when was this released", including equivalent requests in any language.
compatibility: Requires Python 3.9+, permission to launch subprocesses, and internet access to registry.npmjs.org, api.github.com, raw.githubusercontent.com, codeload.github.com, api.meta.ai and the Antigravity CLI auto-updater (run.app). Each tool shown needs its CLI installed; missing tools are reported as not installed (and skipped in the Agent Plugins tab). npm and Node.js are not required. Tested on Windows and macOS; Linux is not yet tested.
metadata:
  author: Jeinn
  version: "1.22.0"
---

# /ai-cli-version — AI Tool Updates (CLI versions, Agent plugins & Standalone skills)

When the host loads this file from its installed Jeinn plugin directory, look
two directories above the skill directory for `plugins/jeinn/skills/ai-cli-version/SKILL.md`.
If present, follow that entry with the original arguments. This applies to
full-package installs from GitHub.

Launcher, from this skill's directory: `./run.sh` on macOS or Linux (`sh run.sh` if it
is not executable); `py -3 run.py` on Windows (`python run.py` if `py` is missing).
The launcher is check-only. During the check, never run `claude update`, `codex update`
or `grok update` without `--check`, never set `MUSE_SYNC_UPDATE=1`, and never fill a
version or time from memory.

## Installation and first use

Resolve all bundled resources relative to this installed skill, and user files
relative to this user's home/config directories. Do not require the publisher's
checkout, credentials or aliases. Report missing Python/tools explicitly; version
checks do not require provider sign-in. Continue with available tools instead of
inventing version data.

## Step 0 — update check

Before every invocation, including setup, resolve `<skill-dir>` from the installed
`SKILL.md` you are reading. From the task workspace, run Python 3.9+ on the absolute
entry point: `python3 "<skill-dir>/run.py" --update-skill` (`py -3` on Windows).
Keep the working directory outside `<skill-dir>` while updating so the installed
folder can be replaced, including on Windows.
For standalone installs, the shared updater compares this installed `SKILL.md` with GitHub `main`.
When a newer version exists, download and replace only this installed skill without
asking for confirmation. This works for installer-managed and manually copied skill
folders; npm, an install record and a sibling repository are not required. Settings
outside the skill folder remain in place. Source checkouts are not overwritten.

- `plugin-managed`: continue with this skill. The Jeinn plugin entry checks for updates to the shared runtime before loading it. The [Jeinn installer](https://github.com/Jeinn-co/agent-skills#install-the-jeinn-plugin) also supports `--runtime-only`.
- `up to date`: continue with the original request.
- `updated`: report the new version in one line, re-read this installed `SKILL.md`
  and continue with the original request using the new code. Do not repeat Step 0.
- `check failed` or `update failed`: show the failure reason in one line. If the
  updater reports `fallback=local installed=<version> action=continue`, immediately
  continue the original request with that local version, without asking or waiting.
  If it reports `fallback=none action=stop`, report that no usable local installation
  exists and stop. Do not claim the local version is current or retry this invocation.

`--check-skill` remains read-only. Skill self-updates do not authorize
provider CLI updates, login flows, Notion configuration changes or task dispatch.

`setup` (`/ai-cli-version setup`): read `references/setup.md` and
follow it after Step 0; do not check or update provider CLIs during setup.

## Report

On Windows Antigravity, use `IsDaemon=true` whenever the command tool exposes it,
including on first use. On another Windows host, use its long-running command
mode if it reaps child processes when commands end or a previous run lost its
server. After Step 0, check `--show-tools`. If it prints `output=html`, start
`python "<skill-dir>/run.py" --serve --no-open` in that mode before running the
report. Wait for `serving` or `already serving` and use the same Python
installation for the report. If the mode is unavailable or startup fails,
continue with the report. The launcher can fall back to a static HTML file.

Run the launcher with no arguments. Each tool has a 20-second budget; never extend it.

- **HTML output** (default): the last line is `### HTML <target>`, an
  `http://127.0.0.1:…/` URL (the local page with a Refresh button) or a file path. Print
  only, with no preamble or recap:
  1. the `### SUMMARY` lines up to the first blank line, as they are (summary and any
     `Not checked (setup)` line);
  2. `**Report:** [Open the HTML report](<target>)`: the URL as printed, or
     `file:///<path with forward slashes>` for a path. Add a short note for each
     parenthesised note on that line (`Refresh unavailable: …`, `could not open a browser`);
  3. the remaining `### SUMMARY` lines, the y/Esc update prompt, when there are any. The
     launcher prints it only when the page could not be served; a served page decides
     updates with its own **Update** / **Update all** buttons, so never ask in chat then.
- **Markdown output** (no `### HTML` line, setup saved `md`): read
  `references/markdown-report.md` and render the report it describes.

A `check failed (... CERTIFICATE_VERIFY_FAILED ...)` on macOS means a python.org Python
whose `Install Certificates.command` was never run: say so, do not work around it. On
Linux (untested), report failures as-is and say the platform is untested.
`references/how-it-works.md` explains each source.

## Optional update

The prompt is the `### SUMMARY` lines after its blank line; it appears only when a row has
`status=update available` and there is no served page (Markdown output, or `Refresh
unavailable`). Show it (translated if needed, keys exactly `y` and `Esc`) and stop. With a
served page and no prompt, do not ask about updates and do not run any updater: the user
updates from the page.

- `/ai-cli-version` authorizes the check, not an update. Do not run any updater in the
  same turn as the initial report.
- A subsequent exact `y` or `Y` authorizes every `update_cmd` from the immediately
  preceding report whose status was `update available`. Run those commands separately,
  so one failure does not prevent the remaining updates.
- An `update_cmd` with `;` holds several commands (Codex: `codex update` and/or
  `codex app-server daemon update`, whose background daemon `codex update` leaves
  behind). Run them in order and stop at the first failure.
- On Windows, run each `update_cmd` with a PowerShell tool, not Git Bash or another MSYS
  shell. Those shells put Git's GNU `tar` ahead of `System32\tar.exe` on PATH, so the
  Codex installer extracts nothing and fails with `did not contain the expected package
  layout`. If only a Bash shell is available, put `/c/Windows/System32` first on PATH for
  that command.
- `Esc` or `Escape` skips all updates. Confirm that no updates were run.
- Any other reply is not authorization. Repeat the two valid choices without updating.
- After `y`, show success or failure for every selected tool, then run the check-only
  launcher again and show the refreshed report. Do not show another prompt for a tool
  whose updater failed during that same update attempt.
- If all tools are current, or the user explicitly asked for check-only behavior, do not
  show the prompt.
- No preamble, recap, or closing offer outside the report, prompt, and update results.

## Language

Use a language the user explicitly asked for, else the OS display language when the
host provides it, else English. Never infer it from the conversation, timezone or
encoding. Translate readable prose only; keep tool names, versions, dates, commands and
provider diagnostics unchanged. Use the same language for the report, the update prompt
and the update results.
