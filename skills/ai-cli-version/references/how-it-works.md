# How each version is checked

Only the **latest** version and the **currently installed** version — no history.

| Tool | Installed version | Installed at | Latest version | Released |
|---|---|---|---|---|
| Claude Code | `claude --version` | `~/.local/share/claude/versions/<installed>` | npm `@anthropic-ai/claude-code`, dist-tag = `autoUpdatesChannel` in `settings.json` under `$CLAUDE_CONFIG_DIR` or `~/.claude` (default `latest`) | npm publish time |
| Codex | `codex --version` | `$CODEX_HOME` (default `~/.codex`) `/packages/standalone/releases/<installed>-*` | npm `@openai/codex`, dist-tag `latest` | npm publish time |
| Grok Build | `grok update --check --json` | `~/.grok/downloads/grok-<installed>-*` | same call | **approximate** — see below |
| Antigravity CLI | `~/.gemini/bin/agy --version` | the `agy` binary itself | the CLI's auto-updater: `Stable Version` on `https://antigravity-cli-auto-updater-974169037036.us-central1.run.app` | official GitHub release for that version |
| Muse Code | `muse --version` with `MUSE_NO_AUTO_UPDATE=1` | `muse-bin-<installed>*` next to the `muse` launcher | `https://api.meta.ai/muse-code/channels/<channel>`, channel = `$MUSE_CHANNEL`, else `.muse-channel` next to the launcher (default `muse-stable`) | **not available** — see below |

- `claude update` and `codex update` install immediately and have no check-only flag, so
  their latest version comes from the npm registry (queried over HTTP; npm is not needed).
  Grok Build has `--check`.
- **Installed at** is the folder's creation time (Windows, macOS) or modified time (Linux).
  If that path is missing — an npm or Homebrew install, or the macOS/Linux Grok
  installer, which stores builds without a version in the name — the real executable
  behind the command is used instead, then its folder.
- **Tested on Windows and macOS.** On Linux, if the script fails or a value looks wrong,
  report it as-is and mention that this platform has not been tested yet.
- A `check failed (... CERTIFICATE_VERIFY_FAILED ...)` on macOS means a python.org Python
  whose `Install Certificates.command` was never run. Say so; do not work around it. Timestamps before 2015 are discarded (npm extracts files
  with a fixed 1985 date).
- **Grok release time is approximate.** The official changelog (`x.ai/build/changelog`)
  blocks scripted requests, so the time comes from the GitHub release of the third-party
  NixOS package `timoteuszelle/x.ai-grok`, which auto-detects new versions. The official
  release is no later than that time.
- **Muse Code has no release time.** Its channel manifest — the same unauthenticated
  file the launcher reads — carries a version and nothing else dated, so `released=?`
  always. Versions look like `1.3.0-R3401.1`; the `R` build orders releases that share a
  semver. Muse's launcher self-updates in the background whenever it runs; the check
  sets `MUSE_NO_AUTO_UPDATE=1` so it stays check-only. There is no `muse update`: the
  update command forces the launcher's own synchronous update (`MUSE_SYNC_UPDATE=1`)
  and prints the new version.

- **Antigravity CLI is `~/.gemini/bin/agy`, never the `agy` on PATH.** The Antigravity IDE
  installs an editor launcher with the same name; running it opens a window. The update
  command is the full path, `~/.gemini/bin/agy update`. The auto-updater provides the stable
  version and rollout progress. The timestamp is `published_at` from the matching
  [official GitHub release](https://github.com/google-antigravity/antigravity-cli/releases).
  If the timestamp is unavailable, `released=?`.
  The CLI also updates itself when it starts, so the check runs `agy --version` with
  `AGY_CLI_DISABLE_AUTO_UPDATE=1` to stay read-only.

## Tool CLIs

The **Tool CLIs** tab covers the CLIs agents call. Setup does not choose them: each one is
checked when it is installed and left out of the report when it is not.

| Tool | Installed version | Latest version | Update command |
|---|---|---|---|
| Teamwork Graph (`twg`) | `twg upgrade --check` with `TWG_AGENT_DEFAULTS=1` (`currentVersion`) | same call (`targetVersion`); no release time | `twg upgrade --yes` |
| GitHub CLI (`gh`) | `gh --version` | latest release of `cli/cli` on GitHub | `winget upgrade --id GitHub.cli …` or `brew upgrade gh`, by install path |
| Notion CLI (`ntn`) | `ntn --version` | npm `ntn`, dist-tag `latest` | `npm install -g ntn@latest` |
| Playwright CLI | `playwright-cli --version` | npm `@playwright/cli`, dist-tag `latest` | `npm install -g @playwright/cli@latest` |
| GitKraken CLI (`gk`) | `gk version --json` (`installer`) | latest release of `gitkraken/gk-cli` on GitHub | `winget upgrade --id GitKraken.cli …` or `brew upgrade --cask gitkraken-cli`, by install path |

- A tool CLI that no package manager installed (a manual download, or a `gk` bundled with
  GitKraken Desktop) has no update command and no Update button. The row says
  `installed via manual`.
- The npm CLIs count as npm installs only when their package folder sits under the npm
  prefix next to the command (Windows) or in `<prefix>/lib/node_modules` (macOS, Linux).
- `gk` GitHub releases carry the installer's version. The installed `gk` downloads its newer
  core itself, so the check compares the `installer` field.
- On Windows a tool CLI that is a PowerShell script on PATH (`gk.ps1`) is run through
  `powershell -NoProfile -File`, because PATHEXT does not list `.ps1`.
- winget can list a release a day or more after GitHub publishes it. Until then the `gh` row
  keeps `update available` after its Update.

Each tool line is tab-separated:
`name installed=… installed_at=… latest=… released=… released_note=… channel=… status=… update_cmd=…`,
or `name<TAB>not installed`, or `name<TAB>check failed (<reason>)`. Times are local
`MM/DD HH:MM`; `?` means unknown.

