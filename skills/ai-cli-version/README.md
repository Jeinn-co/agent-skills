# ai-cli-version

To install all three skills together and manage their updates through the host, see [Install the Jeinn plugin](../../README.md#install-the-jeinn-plugin). This page describes standalone installation.

One report for whether Claude Code, Codex, Grok Build, Muse Code and Antigravity CLI are up to date — the
version you have and when you installed it, the latest version and when it was released.

The HTML report supports English and Traditional Chinese. Use the globe button beside
the theme picker; it starts with your browser language and remembers your choice.

The version check is always read-only. When an update is available, you update from the
HTML report's **Update** / **Update all** buttons; the agent does not ask in chat. Only
when there is no served page (Markdown output, or the local server cannot start) does it
offer `y` (update every outdated CLI) or `Esc` (skip all).

Works in Claude Code, Codex CLI, Grok Build, and anything else that reads the `SKILL.md`
convention. Nothing here depends on a particular host.

> **Tested on Windows and macOS. Linux has not been tested yet.** The code has a Linux
> path and the install locations were checked against the vendors' install scripts, but
> it has never been run there. If it fails, please open an issue with the output of
> `./run.sh`.

[Traditional Chinese documentation](README.zh-TW.md)

## Before you install

### 1. Python 3.9 or newer

Standard library only, no `pip install`, no virtualenv.

```bash
python --version     # or: python3 --version   /   py --version  (Windows)
```

On Windows, avoid the `python3` alias: it is often a Microsoft Store stub that opens the
store instead of running anything.

On macOS, `/usr/bin/python3` (3.9) comes with the Xcode Command Line Tools; if they are
missing, the first run pops up an installer instead. Homebrew's `python3` also works. If
you installed Python from python.org, run its `Install Certificates.command` once —
without it every HTTPS request fails with `CERTIFICATE_VERIFY_FAILED` and each tool shows
`check failed`.

### 2. The CLIs you want checked

| Tool | CLI |
|---|---|
| Claude Code | `claude` |
| Codex | `codex` |
| Grok Build | `grok` |
| Muse Code | `muse` |
| Antigravity CLI | `~/.gemini/bin/agy` |

**You do not need all five.** A tool that is not installed prints `not installed`; the
others still run. Signing in is not required to read versions.

### 3. Network and subprocess access

The skill launches the CLIs above and makes HTTPS requests to `registry.npmjs.org`,
`api.github.com`, `api.meta.ai` and the Antigravity CLI auto-updater on `run.app`, plus
one request to `raw.githubusercontent.com` for the skill's own update check.
**npm and Node.js are not required** — the registry is queried directly.

## Install

Requires Node.js 22.20+ and npm for the installer; running the skill and its
self-updater needs only Python. Install for all three hosts in one command:

```bash
npx skills add Jeinn-co/agent-skills -g --skill ai-cli-version -a codex claude-code antigravity-cli -y
```

Select only your hosts with `-a`; add `grok` if needed. Omit `-g` for a project
installation. The default shared mode keeps one installed copy in
`~/.agents/skills/` and connects the selected hosts. Codex reads it directly;
Claude Code uses `~/.claude/skills/` (or `$CLAUDE_CONFIG_DIR/skills/`), and
Antigravity CLI uses `~/.gemini/config/skills/`. No publisher-local links are needed.
Use `--copy` when shared links are unavailable; each copy is self-contained.

Without Node/npm, copy this entire skill folder into your host's skill directory,
including all scripts, assets, locales, data and references. Never commit machine
symlinks to this repository. On macOS/Linux, `sh run.sh` can launch report skills
when executable permissions were lost. Use your own installed tools/accounts;
missing prerequisites are reported instead of borrowing the publisher's settings.
Start a new session/restart the host if the installed skill does not appear.

## Update

```bash
npx skills update ai-cli-version -g -y    # global install
npx skills update ai-cli-version -p -y    # project install
```

The invocation-time Python updater also supports manually copied skills; installer records are not required.

## Usage

Type the skill name as a slash command:

    /ai-cli-version

Or just ask — "is my CLI up to date?", "check for updates", "when was this Codex released?". It reads
live every time; there is no cache or flag. If one or more versions are outdated, update
them from the report page's buttons. Without a served page the agent instead waits for an
explicit `y` before running their update commands; `Esc` leaves every CLI unchanged.

To run it outside an agent, change into the installed `ai-cli-version` directory — for
example `~/.claude/skills/ai-cli-version` — then use the launcher for your platform:

```bash
./run.sh          # macOS or Linux (or `sh run.sh` if it lost its executable bit)
py -3 run.py      # Windows; use `python run.py` if `py` is unavailable
```

Add `--version` to print the skill version and exit. Outside an agent you get the raw
tab-separated lines, not the formatted report.

All selected tools (every tool unless `setup` narrowed them) are checked **in parallel**, with a **20-second total budget per
tool** covering CLI startup and all network requests. A timed-out check and its
CLI children are stopped without retrying; other checks continue independently.
Rows stay in tool order. The check never runs an updater.

**Language.** Documentation and the scripts' data and status messages are in English.
Inside an agent, an explicit request for a report language takes priority. Otherwise,
the agent may use the computer's preferred language if its host provides that
information; when it is unavailable, the report and update prompt are in English.
A bare `/ai-cli-version` does not inherit the language of earlier conversation.
The script does not detect the OS display language or translate its raw output.
Tool names, versions, dates, commands and error codes stay unchanged, as do the
update choices `y` and `Esc`.

### Refresh in the browser

When the report is HTML, `/ai-cli-version` also starts a small local server in the
background (`run.py --serve`, Python standard library only) and opens
`http://127.0.0.1:47822/` instead of the file:

- **Refresh** shows a skeleton for every row, then checks each tool with its own
  request: a row fills in as soon as its tool answers, never waiting for the others. The
  page gives each check up to **90 seconds** instead of 20. A row that fails says so in
  place; old versions are never shown as current. Reloading applies the current template to saved data and preserves its capture time; timed-out rows retain the automatic retry described below.
- A row whose check timed out in the chat report (20 s) is checked again with the page's
  90-second budget as soon as the page opens, behind a skeleton.
- **Update** appears on each row with an update, and **Update all (N)** at the top when
  there are two or more:
  - **Update** on a row runs just that tool. **Update all** queues every tool with an
    update and runs them one at a time; a failure does not stop the rest.
  - While an updater runs, its row shows the elapsed seconds and the updater's own
    latest output line (no updater reports a percentage).
  - While updates run, only cancelling works. A queued row's button reads
    `Queued · Cancel` and takes just that tool off the queue; the top button reads
    `Cancel queued (N)` and drops every tool that has not started. The running row, the
    other rows and Refresh stay disabled until the queue ends.
  - The tool already running always finishes, since stopping an installer halfway could
    leave a broken install. The queue lives in that browser tab: reloading the page drops
    the tools that have not started.
  - When a tool finishes, the server re-checks just that tool and the page swaps in just
    its row (`Updated just now`, or the error and a **Retry** button); the rest of the
    report stays as it is.
  - The page sends only the tool name. The server re-checks that tool first, does
    nothing if it is already current, and runs the same updater as its `update_cmd`
    without a shell (on Windows with `System32` first on PATH, so the Codex installer
    finds Windows' own `tar`). With the page served, the agent never asks `y` / `Esc`.
  - Codex's row also counts its background app-server daemon, which `codex update`
    leaves behind (an old daemon is refused newer models). When it lags, the row shows
    `daemon <version>` and its update runs `codex app-server daemon update` too.
- `Updated MM-DD HH:MM:SS` is when the report on screen was written.
- The theme switch toggles between **Light** and **Dark**. Light is the default, and
  the choice is kept in that browser.
- The server listens on 127.0.0.1 only, refuses other host names and framing by other
  sites, and starts a check or an update only for a request that carries its own header.

The server keeps running after the report, and later reports reuse it. To stop it, end
its Python process, the one running `run.py --serve --no-open`. Running `run.py --serve`
in a terminal starts it in the foreground (Ctrl+C stops it) only when none is running;
with one already running it says so and exits. A server left by an older version of the
same copy (after a skill update) is stopped and replaced. If port 47822 is taken, or held
by a server from another copy of this skill, the report opens the file as before and says
why Refresh is unavailable. Tested on Windows 11; on Windows the server has no window. macOS
is not yet tested.

## What it prints

`/ai-cli-version` with demo data — all five CLIs checked, two updates available. By
default the report opens as an HTML page in your browser (Tailwind Slate palette, light
and dark mode), drawn by Python at no model-token cost. Shown here on the local page,
with its Update buttons, Update all, Refresh and theme switch:

![ai-cli-version report](images/demo.png)

A real run, updating Claude Code after pressing **Update** on its row:

![ai-cli-version updating](images/updating.png)

Each row shows the version you have and when you installed it, the latest version and
when it was released, a status badge (`up to date`, or `update` with its command) and
the update channel. Grok Build's release time carries `≤` and the `*` footnote because it
comes from a third-party mirror. Antigravity displays the official GitHub release time
when available. Muse Code's release time is always `?`. The page ends with a link to
[AI Model Compare](https://jeinn-co.github.io/ai-model-compare/).

In chat the agent shows only the summary and a link to the page; updates are chosen on
the page:

> **→ 2 updates available:** Claude Code, Muse Code.
>
> **Report:** Open the HTML report

When every checked CLI is current, the summary reads **All up to date**. The chat prompt
`**Update the 2 outdated CLIs now?** [y] Update all · [Esc] Skip` appears only when the
page cannot be served. `setup` can switch the output to Markdown: the agent then renders the same table
in chat and opens no page.

The launcher prints these lines itself (`### SUMMARY`), so the agent only copies them
and loads a short `SKILL.md`.

### Skill updates

Before each invocation the agent runs `run.py --update-skill`. A newer version on
GitHub `main` is downloaded and installed automatically, then the agent re-reads
`SKILL.md` and continues the original request. No y/n prompt is shown for the skill.
The shared Python updater replaces only this installed folder, including manual
copies; Node/npm and installer records are not needed. It validates the downloaded
bundle before replacement and restores the old copy if replacement fails. User
settings outside the skill folder are preserved. Development checkouts are not
replaced. An update failure reports its reason and local version; a usable local copy immediately
continues the original request without a prompt. Only a missing/unusable local copy stops it.
Use `run.py --check-skill` for a read-only check. Provider CLI updates and login
flows retain their existing confirmation requirements.

### Choose which CLIs to check

    /ai-cli-version setup

Setup first shows the current choice and asks **Keep** or **Change…**, so a saved
selection stays one click away. After **Change…**, a host with multi-select shows
checkboxes for installed CLIs, using multiple pages if needed. Other hosts show a
numbered list in the normal chat, one CLI and its current state per line, then ask
for numbers in a short input question (e.g. `1,2`). The list stays outside the question
widget so its layout remains readable. CLI names, `keep` and `all` also work;
cancellation keeps the saved selection unchanged. The output format — HTML or Markdown — is asked the same
way. Choices are saved in `~/.config/ai-cli-version/config.json`, so updating the skill
keeps them. Later checks skip the other tools and list them as
`Not checked (setup): …`. Choose every tool to go back to the default. Outside an agent:
`run.py --show-tools`, `run.py --set-tools claude,codex,grok`, `run.py --set-tools all`,
`run.py --set-output html|md`.

The prompt appears only inside an agent. The standalone `run.py` / `run.sh` launcher is
always check-only and continues to print raw report data without accepting input.

## Where each value comes from

| Tool | Installed version | Installed at | Latest version | Released |
|---|---|---|---|---|
| Claude Code | `claude --version` | `~/.local/share/claude/versions/<installed>` | npm registry, dist-tag = `autoUpdatesChannel` in `settings.json` (default `latest`) | npm publish time |
| Codex | `codex --version` | `$CODEX_HOME/packages/standalone/releases/<installed>-*` | npm registry, `@openai/codex` `latest` | npm publish time |
| Grok Build | `grok update --check --json` | `~/.grok/downloads/grok-<installed>-*` | same call | GitHub release of `timoteuszelle/x.ai-grok` (approximate) |
| Muse Code | `muse --version` | `muse-bin-<installed>*` next to the `muse` launcher | `https://api.meta.ai/muse-code/channels/<channel>` (public, the file the launcher reads) | not available (`?`) |
| Antigravity CLI | `~/.gemini/bin/agy --version` | the `agy` binary | `Stable Version` on the CLI's own auto-updater (`antigravity-cli-auto-updater-….run.app`) | official GitHub release for that version, or `?` |

`settings.json` is read from `$CLAUDE_CONFIG_DIR`, else `~/.claude`. `$CODEX_HOME`
defaults to `~/.codex`. If the installed-at path does not exist — npm or Homebrew
installs, or the macOS/Linux Grok installer, which saves builds as
`~/.grok/downloads/grok-<platform>` without a version — the real executable behind the
command is used instead.

Why not the CLIs' own updaters: `claude update` and `codex update` install immediately
and have no check-only option. `grok update --check` does, so Grok uses it. Muse has no
update subcommand at all: its launcher updates itself in the background whenever it
runs. The check sets `MUSE_NO_AUTO_UPDATE=1` so it stays read-only, and the offered
update command sets `MUSE_SYNC_UPDATE=1` to make the launcher update right away.

## Limitations and known issues

**Grok release time is approximate.** The official changelog, `x.ai/build/changelog`,
returns 403 to scripted requests, and `grok update --check --json` carries no date. The
time shown comes from a third-party NixOS package that publishes a GitHub release when it
detects a new Grok Build version, so the official release happened *no later than* that.
If the mirror stops publishing, the Grok release time shows `?`.

**Muse release time is not available.** The channel manifest carries a version and no
date, so the Muse release time always shows `?`. The channel is `$MUSE_CHANNEL`, else
the `.muse-channel` file next to the launcher, else `muse-stable`.

**Antigravity runs `~/.gemini/bin/agy`, never the `agy` on PATH.** The Antigravity IDE
installs an editor launcher with the same name, and running that opens a window. The
update command is therefore the full path, `~/.gemini/bin/agy update`. The auto-updater
provides the stable version and rollout progress. The report uses `published_at` from the
matching [official GitHub release](https://github.com/google-antigravity/antigravity-cli/releases)
and shows `?` if that timestamp is unavailable. The CLI also updates itself when it starts, so the
check runs `agy --version` with `AGY_CLI_DISABLE_AUTO_UPDATE=1` to stay read-only.

**Native builds are assumed to track npm.** The native installers of Claude Code and Codex
are not published through npm. This skill assumes they ship the same version numbers as
the npm packages. The version numbers matched when this was verified, but no vendor
document states it.

**Install time depends on the filesystem.** Windows and macOS record folder creation
time. Linux does not expose it through Python, so the folder's modified time is used,
which can be later than the install. Timestamps before 2015 are discarded.

**Installed-at paths are the vendors' current native layouts.** If a vendor moves them, the
skill falls back to the real executable, which can be less precise.

**Update commands were checked with native installs only.** The command shown is the
CLI's own updater. If you installed a CLI with Homebrew or npm, updating through that
package manager (`brew upgrade`, `npm install -g`) is the safe choice.

**Payload size.** The npm registry document for `@openai/codex` is about 14 MB, because it
lists every version; expect a second or two per run.

**Platform coverage.** The check-only flow and native CLI updates have been exercised on Windows and macOS. Muse coverage is Windows; Antigravity coverage is macOS. Linux is not covered.


## Report resources

UI text lives in `locales/en.json` and `locales/zh-TW.json`, with shared controls
under `locales/common/`. Both the HTML renderer and dynamic browser controls use
these catalogs. i18next 27.1.1 and its MIT license are bundled under `assets/`;
exported HTML embeds everything it needs for offline language switching.
Report helpers, toolbar markup and product marks are distributed from the
repository's `shared/` directory. Installing this skill needs no sibling skill,
npm install or CDN access.
The page template is `templates/report.html`; browser refresh, theme and update-queue
behavior live in `assets/report.js`, with toolbar styles in `assets/toolbar.css`.
Python files retain version checks and server/update orchestration.

## License

MIT
