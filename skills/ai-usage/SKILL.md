---
name: ai-usage
description: Check AI subscription usage limits across Claude Code, Codex, Grok Build, Muse Code and Antigravity in one unified report — percent used, how much is left, when each window resets, banked reset counts and expiry dates for Claude and ChatGPT, the model / effort of each CLI's newest session, and that model's Artificial Analysis score, cost and CP. `setup` chooses which providers to report. Standalone copies update from GitHub before continuing. Use when the user runs /ai-usage (with or without `setup`), or asks about usage, limits, remaining quota, reset times, rate limits, "am I out of Claude", "how much ChatGPT left", Muse usage, Gemini usage or Antigravity quota, including equivalent requests in any language.
metadata:
  author: Jeinn
  version: "1.39.1"
---


# /ai-usage — unified AI usage report

When the host loads this file from its installed Jeinn plugin directory, look
two directories above the skill directory for `plugins/jeinn/skills/ai-usage/SKILL.md`.
If present, follow that entry with the original arguments. This applies to
full-package installs from GitHub.

Requirements: Requires Python 3.9+ and permission to launch subprocesses. Each provider shown needs its authenticated CLI and internet access; Claude can instead use a signed-in connected browser. Providers with neither are reported as unavailable. Skill updates read api.github.com, raw.githubusercontent.com and codeload.github.com.

Launcher, from this skill's directory: `./run.sh` on macOS or Linux; `py -3 run.py` on
Windows (`python run.py` if `py` is missing). Apart from the skill self-update below,
never install provider CLIs or start a login flow automatically. When browser tools are available, read Claude's already signed-in
browser as described below; do not extract cookies or make HTTP calls of your own. Report only what the
launcher prints; never fill a number from memory or an earlier run.

## Installation and first use

Resolve all bundled resources relative to this installed skill, and user files
relative to this user's home/config directories. Do not require the publisher's
checkout, credentials or aliases. Report missing Python/tools/auth explicitly;
continue with available providers instead of inventing usage or version data.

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

`setup` (`/ai-usage setup`): read `references/setup.md` and follow it; do
not run the report.

## Report

Read the selection with `--show-providers`. When Claude is selected, follow
[references/claude-browser.md](references/claude-browser.md) to try OAuth and
Claude Code's `/usage` first. Open the Usage page only if the direct probe returns
`claude=browser-fallback` and a connected browser is available. Respect the user's
browser choice. If the Usage page asks for sign-in, ask the user to sign in to
[Claude](https://claude.ai/new#settings/usage) themselves and rerun `/ai-usage`.
Continue reporting the other providers.

On Windows Antigravity, start `python "<skill-dir>/run.py" --serve --no-open`
with `IsDaemon=true` whenever the command tool exposes it. Do this after Step 0
and before running the report, including on first use. On another Windows host,
use its long-running command mode if it reaps child processes when commands end
or a previous run lost its server. Wait for `serving` or `already serving` and
use the same Python installation for the report. If the mode is unavailable or
startup fails, continue with the report. The launcher can fall back to a static
HTML file.

Run the launcher with `--claude-result <result-file>` if the Claude probe ran.
Otherwise run with no arguments. `fresh` only means do not reuse an earlier answer.
Each provider has a 20-second budget; never extend it. Claude quota and reset
lookups share one deadline; reset details only use the remaining time. If optional
details time out, retain complete validated quota windows and report resets unavailable.

When Claude Code or Codex auth has expired, the served HTML report offers
**Sign in to Claude Code** or **Sign in to Codex**. Only the user's click starts the
provider's official browser flow (`claude auth login --claudeai` or `codex login`);
never click it or start that flow automatically. After the CLI confirms sign-in, the
page refreshes usage. Static HTML files use the terminal-command fallback instead.

- **Output**: the last line is `### HTML <target>`, an
  `http://127.0.0.1:…/` URL (the local page with a Refresh button) or a file path. Print
  only, with no preamble or recap:
  1. the `### ADVICE` lines as they are (a `> **Warning:**` line when a week window is
     over 80%, then the `> **→ Use … right now:**` line); nothing when the block is empty;
  2. `_Not checked (setup): <names>_` when a `### skipped <ids>` line exists
     (ids: claude Claude Code, codex Codex, grok Grok Build, muse Muse Code, agy Antigravity);
  3. `**Report:** [Open the HTML report](<target>)`: the URL as printed, or
     `file:///<path with forward slashes>` for a path. Add a short note for each
     parenthesised note on that line (`Refresh unavailable: …`, `could not open a browser`).
  4. If the Claude Usage page was signed out, tell the user to sign in to Claude
     themselves and rerun `/ai-usage`.

Do not suggest installing a missing CLI unless asked. `references/providers.md`
explains where each number comes from. Banked resets are read-only: never redeem a
reset. Claude uses existing CLI credentials for the read-only OAuth usage request.
It tries CLI `/usage` if OAuth fails and uses a fresh browser observation only if
neither direct path yields valid usage. ChatGPT uses `account/rateLimits/read`,
including reset details.
Original expiry epochs are carried in internal `reset-expiry` JSON records for HTML;
these records are hidden from normal terminal output. Legacy text-only
reports display static expiry text without guessing an instant from a local date.

The Claude probe reads the CLI's existing OAuth login (environment, Keychain or
credentials file) and sends its access token only to Anthropic's usage endpoint; it
falls back to `claude -p /usage` when that request fails.
Let the probe handle credentials and report its errors without printing tokens.

## Language

Use a language the user explicitly asked for, else the OS display language when the
host provides it, else English. Never infer it from the conversation, timezone or
encoding. Translate readable prose only; keep model IDs, numbers, times, commands and
provider diagnostics unchanged.
