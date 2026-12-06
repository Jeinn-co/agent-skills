# Jeinn Agent Skills

Agent skills for Claude Code, Codex CLI, Grok Build, and anything else that reads the
`SKILL.md` convention. Supported hosts and prerequisites vary by skill.

[Install the Jeinn plugin](#install-the-jeinn-plugin) · [Browse individual skills on skills.sh](https://skills.sh/jeinn-co/agent-skills) · [Traditional Chinese](README.zh-TW.md)

> Read the skill's docs first for any prerequisites.

## Skills

| Skill | What it does | Docs |
|---|---|---|
| [`ai-usage`](skills/ai-usage/) | One report for how much of your Claude, ChatGPT, Grok, Muse and Gemini (Antigravity CLI) subscription is left — percent used, when each window resets, what top-up you have, which model and effort each CLI is on now, and the CursorBench score, cost and CP of the model each CLI runs. `setup` picks which providers to report. | [README](skills/ai-usage/README.md) · [Traditional Chinese](skills/ai-usage/README.zh-TW.md) |
| [`ai-cli-version`](skills/ai-cli-version/) | Whether your Claude Code, Codex, Grok Build, Muse Code and Antigravity (Gemini) CLIs are up to date — installed version and when you installed it, latest version and when it was released. When updates are available, choose `y` to update all or `Esc` to skip; `setup` picks which CLIs to check. Tested on Windows and macOS; Linux not yet tested. | [README](skills/ai-cli-version/README.md) · [Traditional Chinese](skills/ai-cli-version/README.zh-TW.md) |
| [`s-agent`](skills/s-agent/) | Sync isolated roles (`reviewer` / `security`) using the workflow settings shared with `ai-usage` across Codex, Claude Code and Antigravity (Gemini), keep routine work in the main loop with skills, and run unrelated/general external AI CLI queries cleanly from `/tmp` without loading heavy repo prefixes. | [README](skills/s-agent/README.md) · [Traditional Chinese](skills/s-agent/README.zh-TW.md) |
| [`cclean`](skills/cclean/) | Preview untracked tooling artifacts in a Git working tree and remove the individual files you approve. | [Skill](skills/cclean/SKILL.md) |
| [`verify-pdf`](skills/verify-pdf/) | Verify a web UI and export a PDF with measured results and annotated screenshots. Choose the paper size and use as many pages as the evidence needs. | [Skill](skills/verify-pdf/SKILL.md) |

`/ai-usage` — the HTML report that opens in your browser (demo data). It opens on a
local page with a Refresh button and an Auto / Light / Dark switch:

![ai-usage report](skills/ai-usage/images/demo.png)

`/ai-cli-version` with all five CLIs checked (demo data), on its local page. When one is
outdated, as here, press **Update** on that row (or **Update all**) on the page, or answer
`y` / `Esc` in chat:

![ai-cli-version report](skills/ai-cli-version/images/demo.png)

A real run, updating Claude Code after pressing **Update** on its row:

![ai-cli-version updating](skills/ai-cli-version/images/updating.png)

## Install the Jeinn plugin

The plugin includes `ai-usage`, `ai-cli-version`, `s-agent`, `cclean`, and `verify-pdf`. The commands below fetch the current release from GitHub. In Codex, use `$jeinn:cclean` or `$jeinn:verify-pdf`. In Claude Code and Antigravity CLI, use `/jeinn:cclean` or `/jeinn:verify-pdf`.

### Install in all available agent CLIs

Download [`install_jeinn.py`](https://raw.githubusercontent.com/Jeinn-co/agent-skills/main/scripts/install_jeinn.py) once. Run it with Python 3.9 or newer.

```text
Windows:      py -3 install_jeinn.py
macOS/Linux:  python3 install_jeinn.py
```

The installer installs or refreshes Jeinn through each agent's own plugin manager. It detects `codex`, `claude`, and `agy` on PATH and skips missing CLIs. A failure in one tool is reported while the others continue. You can rerun the installer to fetch the current version from GitHub.

To install in just one tool, use its instructions below. Installing through a marketplace applies to that tool.

### Codex

```bash
codex plugin marketplace add Jeinn-co/agent-skills
codex plugin add jeinn@jeinn
```

Select skills such as `$jeinn:ai-usage`. To fetch a newer release, run `codex plugin marketplace upgrade jeinn`, then `codex plugin add jeinn@jeinn` to refresh the installed plugin.

### Claude Code

```bash
claude plugin marketplace add Jeinn-co/agent-skills
claude plugin install jeinn@jeinn
```

Invoke skills such as `/jeinn:ai-usage`. To receive future versions automatically, open `/plugin` → **Marketplaces** → **jeinn** → **Enable auto-update**. For an immediate update, run `claude plugin marketplace update jeinn` followed by `claude plugin update jeinn@jeinn`.

### Antigravity CLI

```bash
agy plugin install https://github.com/Jeinn-co/agent-skills
```

Select skills from the `jeinn` plugin. Rerun the same command to fetch a newer release for a GitHub-installed copy.

## Install individual skills

The `npx` method requires Node.js and npm. Check them before installing:

```bash
node --version
npx --version
```

The current `skills` CLI declares Node.js 22.20 or newer. If that is not available,
use the manual-copy method below; the skill itself does not require Node.js at runtime.

```bash
npx skills add Jeinn-co/agent-skills -g --skill '*' -a codex claude-code antigravity-cli -y
```

This installs all public skills for Codex, Claude Code and Antigravity CLI.
Use only the agents you have. The two report skills also support `grok`; S-Agent
supports the three hosts shown above. To install just one skill, replace
`--skill '*'` with its name. Omit `-g` for a project-scoped install.

The installer stores real skill files in `~/.agents/skills/` and connects the
selected agents to those files. Codex reads that directory directly; Claude Code
uses `~/.claude/skills/`, and Antigravity uses `~/.gemini/config/skills/`.
Keep the default shared/symlink mode. `--copy` creates separate copies when links
are unavailable; each copy still contains everything needed to run and update.
No link to the publisher's development checkout is needed.

Without Node/npm, copy the entire `skills/<name>/` folder, including any supporting files,
into the host's skill folder. Invoke `/ai-usage`, `/ai-cli-version`, `/s-agent`,
`/cclean`, or `/verify-pdf`. In Codex, use `$` instead of `/`.

On a new machine, use that machine's Python, installed tools and signed-in
accounts. Reports mark missing providers unavailable; S-Agent fetches its selected
Notion configuration and creates missing role profiles after validating support.
Nothing requires the publisher's credentials, role files or local configuration.
If a skill does not appear after installation, start a new session/restart the host.

## Update

`ai-usage`, `ai-cli-version`, and `s-agent` check for updates when invoked as standalone
skills, including manually copied installs. Settings outside the skill folder are preserved,
and a failed update keeps or restores the old installation. Development checkouts are not
overwritten. Update standalone `cclean` or `verify-pdf` through the skills installer or
by refreshing your manual copy.

Installer-managed copies can also be refreshed explicitly:

```bash
npx skills update ai-usage -g -y          # global install
npx skills update ai-cli-version -g -y    # global install
npx skills update ai-usage -p -y          # project install (same for ai-cli-version)
```

Open a new conversation or restart the agent after updating so it reloads the skill.

## Test

Run the regression suite from the repository root with Python 3.11+ (required by S-Agent sync):

```bash
python3.11 -m unittest discover -v -s tests
```

## Conventions

- **English is canonical.** A `.zh-TW.md` beside a doc is a mirror; when one changes,
  the other changes in the same commit.
- **English output by default.** Scripts emit English data and status messages. An
  agent can localize its report using the computer's preferred language when the
  host provides it, or a language the user explicitly requests. Without that
  information, use English; do not infer a language from earlier conversation.
- **Docs live with the skill.** Anything a user needs after installing goes inside
  `skills/<name>/`, not here. This page is an index.
- **One version source per skill.** Bump only `metadata.version` in `SKILL.md`;
  runtime output, report headers and update checks read that value. The value is
  informational: `npx skills` tracks its own installs by source and content hash, while
  manually copied skills have no update record.
- **Plugin releases.** Bump the same plugin version in `plugin.json`, `.claude-plugin/plugin.json`, and `.antigravity-plugin/plugin.json` when releasing a change. Both marketplace entries fetch the release from `main`.
- **Shared resources have one source.** Edit `shared/`, then run
  `python3.11 scripts/sync_shared.py` and include the distributed skill files in
  the same change. Each skill remains independently installable. See
  [resource ownership](shared/README.md) for translation and model-data locations.

## License

MIT
