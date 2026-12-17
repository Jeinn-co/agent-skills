#!/usr/bin/env python3
"""Compare installed and latest versions of Claude Code, Codex, Grok Build, Muse Code,
and Antigravity CLI.

For each tool: the installed version and when it was installed on this machine, and the
latest version and when it was released. Check only -- this script never installs or
updates anything.

Standard library only. The Python code makes HTTP requests to the npm registry, the
GitHub API, Muse's public release channel and the Antigravity CLI's auto-updater;
everything else is read from the local CLIs and the filesystem.
"""

import datetime
import glob
import gzip
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _proc import CLAUDE_DIR, CODEX_DIR, HOME, TOOL_NAMES, agy_cli_path, run_cmd, stop_tree, which_argv
from skill_runtime import (report_source_state, report_token, server_identity, server_owned_by,
                           skill_version, spawn_report_server)
from skill_update import check_skill_update

VERSION = skill_version(Path(__file__).resolve().parent)

# Seconds per check. The chat report keeps 20; the browser page, which shows each tool
# as soon as it answers, passes a longer one to its probes in AI_CLI_VERSION_TIMEOUT.
TIMEOUT = float(os.environ.get("AI_CLI_VERSION_TIMEOUT") or 20)
# Per-check budget on the page: each row checks on its own, so a slow tool only keeps
# its own skeleton up and can be given longer than the chat report's 20 s.
PAGE_TIMEOUT = 90
# npm extracts package files with a fixed 1985 timestamp; anything this old is not an
# install time.
OLDEST_PLAUSIBLE_YEAR = 2015


def stdout_utf8():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass  # not a TextIOWrapper; nothing to fix


# Argument list that launches `name` on this OS, or None if it is not installed.
argv = which_argv


def run(cmd, env=None):
    """Run a command and return its stdout decoded as UTF-8, or raise."""
    proc = subprocess.run(cmd, capture_output=True, timeout=TIMEOUT,
                          env={**os.environ, **env} if env else None)
    out = proc.stdout.decode("utf-8", errors="replace")
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(err.splitlines()[-1] if err else f"exit {proc.returncode}")
    return out


def get_json(url, headers=None, *, timeout=None):
    # gzip: the full npm document for @openai/codex is ~18 MB raw, ~1.6 MB compressed.
    request = urllib.request.Request(url, headers={"User-Agent": "ai-cli-version",
                                                   "Accept-Encoding": "gzip", **(headers or {})})
    with urllib.request.urlopen(request, timeout=TIMEOUT if timeout is None else timeout) as response:
        body = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        return json.loads(body.decode("utf-8", errors="replace"))


def get_text(url):
    request = urllib.request.Request(url, headers={"User-Agent": "ai-cli-version"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return response.read().decode("utf-8", errors="replace")


def parse_version(text):
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(part) for part in match.groups()) if match else None


def fmt(version):
    if version and len(version) == 5:  # Muse: 1.3.0-R3401.1, parsed by muse_version()
        build = "R%d" % version[3] + (".%d" % version[4] if version[4] else "")
        return "%d.%d.%d-%s" % (version[:3] + (build,))
    return ".".join(str(part) for part in version) if version else "?"


def muse_version(text):
    """'1.3.0-R3401.1' -> (1, 3, 0, 3401, 1). The R build number orders releases that
    share a semver."""
    match = re.search(r"(\d+)\.(\d+)\.(\d+)-R(\d+)(?:\.(\d+))?", text or "")
    return tuple(int(part or 0) for part in match.groups()) if match else None


def local_from_iso(value):
    """ISO-8601 timestamp -> local 'MM/DD HH:MM', or None."""
    if not value:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone().strftime("%m/%d %H:%M")


def install_time(path):
    """Best available 'installed at' for a path -> local 'MM/DD HH:MM', or None.

    Windows: st_ctime is creation time. macOS: st_birthtime. Linux has neither in os.stat,
    so st_mtime is used, which is the time the folder was last written.
    """
    if not path:
        return None
    try:
        stat = os.stat(path)
    except OSError:
        return None
    if os.name == "nt":
        stamp = stat.st_ctime
    else:
        stamp = getattr(stat, "st_birthtime", None) or stat.st_mtime
    moment = datetime.datetime.fromtimestamp(stamp)
    if moment.year < OLDEST_PLAUSIBLE_YEAR:
        return None
    return moment.strftime("%m/%d %H:%M")


def first_match(pattern):
    matches = sorted(glob.glob(pattern))
    return matches[0] if matches else None


def package_dir_time(name):
    """Fallback install time: the real executable behind `name`, else its folder.

    The file comes first because some installers reuse one folder across versions — the
    macOS/Linux Grok installer keeps every build in ~/.grok/downloads as
    grok-<platform>, so the folder's time is the first install, not the current one.
    """
    path = shutil.which(name)
    if not path:
        return None
    real = os.path.realpath(path)
    return install_time(real) or install_time(os.path.dirname(real))


def npm_package(package):
    """(dist-tags, publish times) straight from the npm registry; npm itself is not needed."""
    data = get_json("https://registry.npmjs.org/" + package.replace("/", "%2F"), {"Accept": "application/json"})
    return data.get("dist-tags", {}), data.get("time", {})


def claude_channel():
    try:
        with open(os.path.join(CLAUDE_DIR, "settings.json"), encoding="utf-8") as handle:
            return json.load(handle).get("autoUpdatesChannel") or "latest"
    except (OSError, ValueError):
        return "latest"


def emit(name, installed, installed_at, latest, released, released_note, channel, update_cmd,
         daemon=None, stale=False):
    if installed is None or latest is None:
        state = "unknown"
    elif installed < latest or stale:
        state = "update available"
    elif installed > latest:
        state = "ahead of channel"
    else:
        state = "up to date"
    print("\t".join([
        name,
        f"installed={fmt(installed)}",
        f"installed_at={installed_at or '?'}",
        f"latest={fmt(latest)}",
        f"released={released or '?'}",
        f"released_note={released_note}",
        f"channel={channel}",
        f"status={state}",
        f"update_cmd={update_cmd}",
    ] + ([f"daemon={fmt(daemon)}"] if daemon else [])))


def _both(first, second):
    """Run `first` and `second` concurrently (e.g. local CLI + remote HTTP) and return both results."""
    box = []

    def worker():
        try:
            box.append((True, second()))
        except BaseException as exc:  # noqa: BLE001
            box.append((False, exc))

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    try:
        a = first()
    finally:
        thread.join()
    ok, b = box[0]
    if not ok:
        raise b
    return a, b


def check_claude():
    cmd = argv("claude", "--version")
    if cmd is None:
        print("claude\tnot installed")
        return
    try:
        channel = claude_channel()
        out, (tags, times) = _both(lambda: run(cmd), lambda: npm_package("@anthropic-ai/claude-code"))
        installed = parse_version(out)
        if channel not in tags:
            raise RuntimeError(f"npm dist-tag '{channel}' not found")
        latest = parse_version(tags[channel])
        installed_at = install_time(
            os.path.join(HOME, ".local", "share", "claude", "versions", fmt(installed))
        ) or package_dir_time("claude")
        released = local_from_iso(times.get(fmt(latest)))
        emit("claude", installed, installed_at, latest, released, "npm publish", channel, "claude update")
    except Exception as exc:  # noqa: BLE001
        print(f"claude\tcheck failed ({exc})")


CODEX_DAEMON_UPDATE = "codex app-server daemon update"


def codex_daemon():
    """Version of Codex's background app-server package, None when it is not installed.
    `codex update` never updates it, and an old daemon is refused newer models."""
    current = os.path.join(CODEX_DIR, "packages", "app-server-daemon", "current")
    return parse_version(os.path.basename(os.path.realpath(current))) if os.path.exists(current) else None


def check_codex():
    cmd = argv("codex", "--version")
    if cmd is None:
        print("codex\tnot installed")
        return
    try:
        out, (tags, times) = _both(lambda: run(cmd), lambda: npm_package("@openai/codex"))
        installed = parse_version(out)
        latest = parse_version(tags.get("latest"))
        installed_at = install_time(
            first_match(os.path.join(CODEX_DIR, "packages", "standalone", "releases", f"{fmt(installed)}-*"))
        ) or package_dir_time("codex")
        released = local_from_iso(times.get(fmt(latest)))
        # The daemon has its own updater: it is stale when older than the CLI after updating.
        daemon = codex_daemon()
        target = max([v for v in (installed, latest) if v], default=None)
        stale = bool(daemon and target and daemon < target)
        steps = (["codex update"] if installed and latest and installed < latest else []) + (
            [CODEX_DAEMON_UPDATE] if stale else [])
        emit("codex", installed, installed_at, latest, released, "npm publish", "latest",
             "; ".join(steps) or "codex update", daemon=daemon, stale=stale)
    except Exception as exc:  # noqa: BLE001
        print(f"codex\tcheck failed ({exc})")


def check_grok():
    cmd = argv("grok", "update", "--check", "--json")
    if cmd is None:
        print("grok\tnot installed")
        return
    try:
        data = json.loads(run(cmd).strip().splitlines()[-1])
        if data.get("error"):
            raise RuntimeError(data["error"])
        installed = parse_version(data.get("currentVersion"))
        latest = parse_version(data.get("latestVersion"))
        installed_at = install_time(
            first_match(os.path.join(HOME, ".grok", "downloads", f"grok-{fmt(installed)}-*"))
        ) or package_dir_time("grok")
        try:
            release = get_json(
                f"https://api.github.com/repos/timoteuszelle/x.ai-grok/releases/tags/v{fmt(latest)}",
                {"Accept": "application/vnd.github+json"},
            )
            released = local_from_iso(release.get("published_at"))
        except Exception:  # noqa: BLE001
            released = None
        emit(
            "grok",
            installed,
            installed_at,
            latest,
            released,
            "approx: third-party mirror detected it; official release is no later than this",
            data.get("channel") or "?",
            "grok update",
        )
    except Exception as exc:  # noqa: BLE001
        print(f"grok\tcheck failed ({exc})")


def check_muse():
    # The launcher kicks off a background self-update when it runs; this is a check.
    cmd = argv("muse", "--version")
    if cmd is None:
        print("muse\tnot installed")
        return
    try:
        home = os.path.dirname(os.path.realpath(shutil.which("muse")))
        channel = os.environ.get("MUSE_CHANNEL")
        if not channel:
            try:
                with open(os.path.join(home, ".muse-channel"), encoding="utf-8") as handle:
                    channel = handle.read().strip()
            except OSError:
                pass
        channel = channel or "muse-stable"
        # The same unauthenticated manifest the launcher reads. It names no date.
        out, manifest = _both(
            lambda: run(cmd, {"MUSE_NO_AUTO_UPDATE": "1"}),
            lambda: get_json("https://api.meta.ai/muse-code/channels/" + channel,
                             {"Accept": "application/json"}),
        )
        installed = muse_version(out)
        if installed is None:
            raise RuntimeError("unrecognised `muse --version` output")
        latest = muse_version(manifest.get("version"))
        if latest is None:
            raise RuntimeError("channel manifest has no version")
        installed_at = install_time(
            first_match(os.path.join(home, f"muse-bin-{fmt(installed)}*"))
        ) or package_dir_time("muse")
        # Single quotes: bash and PowerShell both leave `$env` alone inside them.
        update = ("powershell -NoProfile -Command '$env:MUSE_SYNC_UPDATE=1; muse --version'"
                  if os.name == "nt" else "MUSE_SYNC_UPDATE=1 muse --version")
        emit("muse", installed, installed_at, latest, None,
             "not published: the release channel carries no date", channel, update)
    except Exception as exc:  # noqa: BLE001
        print(f"muse\tcheck failed ({exc})")


# The Antigravity CLI's own auto-updater. Its root answers in plain text, e.g.
# "Antigravity CLI auto updater is running! Stable Version: 1.2.14. Rolled out to 100%".
# The updater lists versions without dates. GitHub publishes each tagged release.
AGY_UPDATER = "https://antigravity-cli-auto-updater-974169037036.us-central1.run.app"
AGY_RELEASES = "https://api.github.com/repos/google-antigravity/antigravity-cli/releases/tags/"


def check_agy():
    started = time.monotonic()
    # ~/.gemini/bin/agy, never `agy` on PATH: the Antigravity IDE installs an editor
    # launcher with the same name, and running that opens a window.
    cli = agy_cli_path(HOME)
    if not cli:
        print("agy\tnot installed")
        return
    try:
        # The CLI updates itself on start; this keeps the check read-only.
        out, page = _both(
            lambda: run([cli, "--version"], {"AGY_CLI_DISABLE_AUTO_UPDATE": "1"}),
            lambda: get_text(AGY_UPDATER),
        )
        installed = parse_version(out)
        if installed is None:
            raise RuntimeError("unrecognised `agy --version` output")
        match = re.search(r"Stable Version:\s*(\d+\.\d+\.\d+)", page)
        if not match:
            raise RuntimeError("updater page names no stable version")
        latest = parse_version(match.group(1))
        rollout = re.search(r"Rolled out to\s*(\d+%)", page)
        released = None
        # Leave time to emit the version result if GitHub is slow or unavailable.
        lookup_timeout = min(3, TIMEOUT - (time.monotonic() - started) - 1)
        if lookup_timeout > 0:
            try:
                release = get_json(AGY_RELEASES + fmt(latest), timeout=lookup_timeout)
                released = local_from_iso(release.get("published_at"))
            except Exception:  # noqa: BLE001
                pass
        note = "official GitHub release" if released else "GitHub release time unavailable"
        if rollout:
            note += "; rolled out to " + rollout.group(1)
        update = '"%s" update' % cli if " " in cli else "%s update" % cli
        emit("agy", installed, install_time(cli), latest, released, note, "stable", update)
    except Exception as exc:  # noqa: BLE001
        print(f"agy\tcheck failed ({exc})")


def tool_argv(name, *args):
    """Like argv, but on Windows also a PowerShell script `<name>.ps1` on PATH, which
    shutil.which skips because PATHEXT does not list .ps1."""
    cmd = argv(name, *args)
    if cmd is None and os.name == "nt":
        for folder in os.environ.get("PATH", "").split(os.pathsep):
            script = os.path.join(folder, name + ".ps1")
            if folder and os.path.isfile(script):
                return ["powershell", "-NoProfile", "-File", script, *args]
    return cmd


def tool_path(name):
    cmd = tool_argv(name)
    return cmd[-1] if cmd else None


# winget id and Homebrew package of the tool CLIs those package managers carry.
PACKAGES = {"gh": ("GitHub.cli", "gh"), "gk": ("GitKraken.cli", "--cask gitkraken-cli")}


def package_updater(name, path=None):
    """(where the CLI came from, its update command); no command for a manual install."""
    real = os.path.realpath(path or tool_path(name) or "")
    winget_id, brew = PACKAGES[name]
    if os.name == "nt" and "\\winget\\" in real.lower():
        return "winget", ("winget upgrade --id %s --exact --silent "
                          "--accept-package-agreements --accept-source-agreements" % winget_id)
    if "/Cellar/" in real or "/Caskroom/" in real or "/homebrew/" in real.lower():
        return "brew", "brew upgrade " + brew
    return "manual", ""


def github_release(repo):
    """(version, local release time) of `repo`'s latest GitHub release."""
    release = get_json("https://api.github.com/repos/%s/releases/latest" % repo,
                       {"Accept": "application/vnd.github+json"})
    return parse_version(release.get("tag_name")), local_from_iso(release.get("published_at"))


def _twg_fields(text):
    """Parse (installed, latest, install_method) from twg YAML or JSON output."""
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, dict):
        get = lambda key: str(data.get(key) or "")
    else:
        get = lambda key: (re.search(r'\b%s:\s*"?([^"\s]+)' % key, text) or [None, ""])[1]
    installed = parse_version(get("currentVersion"))
    latest = parse_version(get("targetVersion"))
    if latest is None and re.search(r"up.?to.?date|current|latest", get("status")):
        latest = installed
    return installed, latest, get("installMethod")


def check_twg():
    base = tool_argv("twg")
    if base is None:
        print("twg\tnot installed")
        return
    try:
        # Agent mode prints YAML with inline fields or a `stdout:` path to the full JSON file.
        out = run([*base, "upgrade", "--check"], {"TWG_AGENT_DEFAULTS": "1"})
        installed, latest, method = _twg_fields(out)
        if installed is None or latest is None:
            match = re.search(r'(?m)^\s*stdout:\s*(.+?)\s*$', out)
            stdout_file = match.group(1).strip().strip('"').strip("'") if match else ""
            if stdout_file and os.path.isfile(stdout_file):
                with open(stdout_file, encoding="utf-8", errors="replace") as fh:
                    installed, latest, file_method = _twg_fields(fh.read())
                method = method or file_method
        if installed is None or latest is None:
            raise RuntimeError("unrecognised `twg upgrade --check` output")
        emit("twg", installed, install_time(base[-1]), latest, None,
             "not published: twg names no release date", method or "?",
             "twg upgrade --yes")
    except Exception as exc:  # noqa: BLE001
        print(f"twg\tcheck failed ({exc})")


def check_gh():
    base = tool_argv("gh")
    if base is None:
        print("gh\tnot installed")
        return
    try:
        out, (latest, released) = _both(lambda: run([*base, "--version"]), lambda: github_release("cli/cli"))
        installed = parse_version(out)
        source, update = package_updater("gh", base[-1])
        emit("gh", installed, package_dir_time("gh"), latest, released, "official GitHub release",
             source, update)
    except Exception as exc:  # noqa: BLE001
        print(f"gh\tcheck failed ({exc})")


def check_gk():
    base = tool_argv("gk")
    if base is None:
        print("gk\tnot installed")
        return
    try:
        out, (latest, released) = _both(lambda: run([*base, "version", "--json"]),
                                        lambda: github_release("gitkraken/gk-cli"))
        data = json.loads(out.strip().splitlines()[-1])
        # GitHub releases carry the installer's version; gk downloads its newer core itself.
        installed = parse_version(data.get("installer"))
        source, update = package_updater("gk", base[-1])
        emit("gk", installed, install_time(base[-1]), latest, released,
             "official GitHub release", source, update)
    except Exception as exc:  # noqa: BLE001
        print(f"gk\tcheck failed ({exc})")


# npm package behind each tool CLI that npm installs.
NPM_TOOLS = {"ntn": "ntn", "playwright-cli": "@playwright/cli"}


def npm_package_dir(name, package):
    """The package folder when `npm install -g` put `name` on PATH, else None. The shim sits
    in the npm prefix on Windows and in <prefix>/bin elsewhere."""
    path = shutil.which(name)
    if not path:
        return None
    shims = os.path.dirname(path)
    for root in (shims, os.path.join(os.path.dirname(shims), "lib")):
        folder = os.path.join(root, "node_modules", *package.split("/"))
        if os.path.isdir(folder):
            return folder
    return None


def check_npm_tool(name):
    package = NPM_TOOLS[name]
    cmd = tool_argv(name, "--version")
    if cmd is None:
        print(f"{name}\tnot installed")
        return
    try:
        out, (tags, times) = _both(lambda: run(cmd), lambda: npm_package(package))
        installed = parse_version(out)
        latest = parse_version(tags.get("latest"))
        folder = npm_package_dir(name, package)
        emit(name, installed, install_time(folder) or package_dir_time(name), latest,
             local_from_iso(times.get(fmt(latest))), "npm publish", "npm" if folder else "manual",
             "npm install -g %s@latest" % package if folder else "")
    except Exception as exc:  # noqa: BLE001
        print(f"{name}\tcheck failed ({exc})")


def check_skill():
    print(check_skill_update('ai-cli-version', Path(__file__).resolve().parent, timeout=TIMEOUT))


# The agent CLIs, which setup chooses from, then the tool CLIs those agents call. The tool
# CLIs have their own tab and are checked whenever they are installed.
AGENT_CLIS = ("claude", "codex", "grok", "muse", "agy")
TOOL_CLIS = tuple(TOOL_NAMES)
CHECKS = {"claude": check_claude, "codex": check_codex, "grok": check_grok,
          "muse": check_muse, "agy": check_agy,
          "twg": check_twg, "gh": check_gh, "gk": check_gk,
          "ntn": lambda: check_npm_tool("ntn"),
          "playwright-cli": lambda: check_npm_tool("playwright-cli")}


CONFIG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config"),
                      "ai-cli-version", "config.json")


OUTPUTS = ("html", "md")


def load_config():
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_config(data):
    """Write the config; an empty one removes the file so defaults apply."""
    data = {key: value for key, value in data.items() if value is not None}
    if not data:
        if os.path.exists(CONFIG):
            os.remove(CONFIG)
        return
    os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
    with open(CONFIG, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


def output_format():
    """`html` unless setup saved `md`."""
    value = load_config().get("output")
    return value if value in OUTPUTS else "html"


def selected_agents():
    """Agent CLIs chosen with --set-tools; every one when there is no valid config."""
    tools = load_config().get("tools")
    picked = [name for name in AGENT_CLIS if isinstance(tools, list) and name in tools]
    return picked or list(AGENT_CLIS)


def selected_tools():
    """What the report checks: setup's agent CLIs, then every installed tool CLI."""
    return selected_agents() + [name for name in TOOL_CLIS if tool_argv(name)]


def installed_tools():
    """Agent CLIs whose CLI is present, using the same lookups as the checks."""
    found = {name: shutil.which(name) is not None for name in ("claude", "codex", "grok", "muse")}
    found["agy"] = agy_cli_path(HOME) is not None
    return [name for name in AGENT_CLIS if found[name]]


def set_tools(arg):
    """Save the agent CLIs to check; `all` removes the config so every one is checked."""
    config = load_config()
    if arg.strip().lower() == "all":
        config.pop("tools", None)
        save_config(config)
        return list(AGENT_CLIS)
    names = [n.strip().lower() for n in arg.split(",") if n.strip()]
    unknown = [n for n in names if n not in AGENT_CLIS]
    if unknown or not names:
        raise SystemExit("unknown tool(s): %s; choose from %s or all"
                         % (", ".join(unknown) or "none given", ",".join(AGENT_CLIS)))
    picked = [name for name in AGENT_CLIS if name in names]
    config["tools"] = picked
    save_config(config)
    return picked


def check_tool(name, timeout=TIMEOUT):
    """Isolate each check so its total deadline can stop CLI descendants too."""
    kwargs = {"start_new_session": True} if os.name != "nt" else {}
    proc = subprocess.Popen([sys.executable, __file__, "--probe", name],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            encoding="utf-8", errors="replace",
                            env=dict(os.environ, AI_CLI_VERSION_TIMEOUT="%g" % timeout),
                            **kwargs)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        stop_tree(proc)
        proc.stdout.close()
        proc.stderr.close()
        return "%s\tcheck failed (lookup timed out after %gs; skipped)\n" % (name, timeout)
    if proc.returncode:
        reason = err.strip().splitlines()
        return "%s\tcheck failed (%s)\n" % (name, reason[-1] if reason else "no result")
    return out


# Local report page with a Refresh button that checks every tool again, one request per
# tool (reload only re-reads the last report). Fixed port so a run can reuse a running
# server; one above ai-usage's 47821.
SERVE_PORT = 47822
SERVE_URL = "http://127.0.0.1:%d/" % SERVE_PORT
USAGE_URL = "http://127.0.0.1:47821/"
HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(tempfile.gettempdir(), "ai-cli-version", "report.html")
# /ping answer: version and location, so a server left from an older or moved copy of
# this skill is not mistaken for this one (its Refresh would run that other run.py).
# Skip hashing every skill file and reading report assets in short-lived `--probe` children.
_IS_PROBE = len(sys.argv) == 3 and sys.argv[1] == "--probe"
PING = b"" if _IS_PROBE else server_identity("ai-cli-version", VERSION, HERE)
# `/` is the last report itself, with Theme, Update all and Refresh added to its own header
# next to the language switch (no iframe). Refresh shows skeleton rows under the header and
# checks each tool with its own request, so every row fills in as soon as its tool answers.
SERVE_CSS = "" if _IS_PROBE else "\n".join(
    (Path(HERE) / "assets" / asset).read_text(encoding="utf-8")
    for asset in ("report-toolbar.css", "toolbar.css")
)
SHELL = "" if _IS_PROBE else "\n".join(
    (Path(HERE) / "assets" / asset).read_text(encoding="utf-8")
    for asset in ("report-reload.js", "report.js")
)


def serve_page(page, empty=False):
    """The report page with the served tools in its header and the refresh script."""
    import html_report
    if 'data-report-i18n' not in page:
        page = page.replace('<head>', '<head><script data-report-i18n>' + html_report.I18N.head() + '</script>', 1)
    page = page.replace("<head>", '<head><script>let savedTheme; try { savedTheme = localStorage.getItem("ai-cli-version-theme"); } catch (e) {} '
                        'document.documentElement.dataset.theme = savedTheme === "dark" ? "dark" : "light";</script>', 1)
    page = html_report.I18N.with_toolbar(page, '<button type="button" class="lang" id="all" hidden></button>')
    page = page.replace("</head>", "<style>%s</style></head>" % SERVE_CSS, 1)
    script = SHELL.replace("__GLOBE__", json.dumps(html_report.I18N.globe)).replace("__SKELETON__", json.dumps(html_report.SKELETON)).replace("__VERSION__", VERSION)
    script = script.replace("__REPORT_TOKEN__", json.dumps(report_token(PING)))
    page = page.replace("</body>", "<script>%s</script></body>" % script, 1)
    return page.replace("<html", '<html data-empty="1"', 1) if empty else page


UPDATE_TIMEOUT = 300


def update_plan(name, update_cmd=""):
    """[(argv, extra env)] for `name`'s updaters, in order: what its update_cmd runs,
    without a shell, so no quoting rules or shell PATH apply. None as argv when it is
    not installed."""
    if name == "muse":
        return [(argv("muse", "--version"), {"MUSE_SYNC_UPDATE": "1"})]
    if name == "agy":
        cli = agy_cli_path(HOME)
        return [([cli, "update"] if cli else None, {})]
    if name == "codex":  # `codex update` and/or the daemon's updater, as the check chose
        steps = [cmd.split() for cmd in update_cmd.split(";") if cmd.strip()]
        allowed = (["codex", "update"], CODEX_DAEMON_UPDATE.split())
        return [(argv(*step), {}) for step in steps if step in allowed] or [(argv("codex", "update"), {})]
    if name in TOOL_CLIS:  # the command this run's own check chose; none for a manual install
        step = update_cmd.split()
        return [(tool_argv(*step), {})] if step else []
    return [(argv(name, "update"), {})]


def update_cmd_of(row):
    return next((part[len("update_cmd="):] for part in row.strip().split("\t")
                 if part.startswith("update_cmd=")), "")


def run_update(name, on_line=lambda line: None):
    """Run `name`'s updater when a fresh check still offers an update. Each output line
    goes to on_line as it arrives, so the page can show which step the updater is on."""
    on_line("checking for the update")
    row = check_tool(name, PAGE_TIMEOUT)
    if "status=up to date" in row:
        return {"ok": True, "output": "already up to date"}
    if "status=update available" not in row:
        return {"ok": False, "error": row.strip().split("\t")[-1][:300]}
    plan = update_plan(name, update_cmd_of(row))
    if not plan:
        return {"ok": False, "error": "installed by hand: no updater to run"}
    result = {"ok": False, "error": "not installed"}
    for args, extra in plan:
        if not args:
            return {"ok": False, "error": "not installed"}
        result = run_step(args, extra, on_line)
        if not result["ok"]:  # a later step must not run after a failed one
            return result
    return result


def run_step(args, extra, on_line):
    """Run one updater command, streaming its lines to on_line. On Windows, System32
    goes first on PATH: Git's GNU tar on PATH makes the Codex installer fail.
    When a Windows host job forbids breakaway, surface a clear prompt to run the
    daemon updater in the user's own PowerShell instead of showing bare os error 5."""
    if os.name == "nt" and args[-3:] == ["app-server", "daemon", "update"]:
        blocked = False

        def watch(line):
            nonlocal blocked
            if "must allow breakaway" in line:
                blocked = True
            on_line(line)

        result = run_cmd(args, UPDATE_TIMEOUT, extra_env=extra, on_line=watch)
        if not result["ok"] and blocked:
            return {
                "ok": False,
                "error": "Windows host job blocked the daemon updater; run 'codex app-server daemon update' in your own PowerShell, then Refresh",
                "manual_command": CODEX_DAEMON_UPDATE,
            }
        return result
    return run_cmd(args, UPDATE_TIMEOUT, extra_env=extra, on_line=on_line)


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ping(base_url=SERVE_URL):
    """What answers /ping on SERVE_PORT: PING for this copy, other bytes, or None."""
    try:  # no proxy: a corporate HTTP_PROXY must not intercept 127.0.0.1
        with _NO_PROXY_OPENER.open(base_url + "ping", timeout=0.5) as reply:
            return reply.read()
    except OSError:
        return None


def report_page_sources():
    """Snapshot the source files used by the two local report servers."""
    sources = {}
    for name, holder in (("ai-usage", ping(USAGE_URL)),
                         ("ai-cli-version", PING)):
        fields = (holder or b"").partition(b"\n")[0].split(b" ", 2)
        if len(fields) != 3 or fields[0] != name.encode("utf-8"):
            continue
        folder = Path(os.fsdecode(fields[2]))
        if folder.is_absolute() and folder.name == name:
            try:
                sources[name] = (holder, folder, report_source_state(folder))
            except (OSError, ValueError):
                continue
    return sources


def report_update_effects(before):
    invalidated = []
    replacements = {}
    for name, (holder, folder, source) in before.items():
        try:
            running_before, installed_before, _ = source
            running_after, installed_after, replacement = report_source_state(folder)
        except (OSError, ValueError):
            continue
        if (running_before != running_after
                or installed_after not in (None, installed_before, running_after)):
            invalidated.append(name)
            if installed_after is None or not server_owned_by(holder, replacement):
                continue
            try:
                script = (replacement / "run.py").resolve()
                if (not script.is_relative_to(replacement.resolve())
                        or not script.is_relative_to(Path.home().resolve())):
                    continue
                identity = server_identity(name, installed_after[0], replacement)
            except (OSError, ValueError):
                continue
            if identity != holder:
                replacements[name] = (script, report_token(identity))
    return invalidated, replacements


def port_pid():
    """PID listening on SERVE_PORT, or None when it cannot be found."""
    try:
        if os.name == "nt":  # match the foreign address, not the state: netstat localises it
            out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True,
                                 text=True, timeout=5).stdout
            for row in out.splitlines():
                cols = row.split()
                if len(cols) == 5 and cols[1] == "127.0.0.1:%d" % SERVE_PORT \
                        and cols[2] == "0.0.0.0:0":
                    return int(cols[4])
        else:
            out = subprocess.run(["lsof", "-t", "-sTCP:LISTEN", "-iTCP:%d" % SERVE_PORT],
                                 capture_output=True, text=True, timeout=5).stdout.split()
            return int(out[0]) if out else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return None


def take_over(holder):
    """Stop a server left running by an older version of this same copy, so updating the
    skill does not leave Refresh broken. Returns what holds the port afterwards."""
    if holder in (None, PING) or not server_owned_by(holder, HERE):
        return holder  # free, ours, or another copy's server: leave it alone
    pid = port_pid()
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)  # TerminateProcess on Windows
        except OSError:
            return holder
        for _ in range(30):
            if ping() is None:
                return None
            time.sleep(0.1)
    return ping()


def start_server():
    """Start `--serve` detached so it outlives this run; True once it answers."""
    try:
        spawn_report_server(__file__)
    except OSError:
        return False
    for _ in range(30):
        if ping() == PING:
            return True
        time.sleep(0.1)
    return False


# The check's raw lines behind the report, so the server can redraw one tool's row.
LINES = PAGE + ".lines"
PLUGINS_FILE = PAGE + ".plugins.json"
SKILLS_FILE = PAGE + ".skills.json"


def write_atomic(path, text):
    """Swap in a complete file so a reader never sees half of it."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
        for attempt in range(10):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:  # Windows: the server is reading the file right now
                if attempt == 9:
                    raise
                time.sleep(0.1)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def write_page(html, lines, plugins_data=None, skills_data=None):
    write_atomic(LINES, json.dumps(lines))
    if plugins_data is not None:
        write_atomic(PLUGINS_FILE, json.dumps(plugins_data, ensure_ascii=False))
    if skills_data is not None:
        write_atomic(SKILLS_FILE, json.dumps(skills_data, ensure_ascii=False))
    write_atomic(PAGE, html)


def _saved_dict(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def saved_plugins():
    """The last captured plugin inventory, or None when none is saved yet."""
    return _saved_dict(PLUGINS_FILE)


def saved_skills():
    """The last captured standalone skills inventory, or None when none is saved yet."""
    return _saved_dict(SKILLS_FILE)


def persist_report(plugins_data=None, skills_data=None):
    """Save new plugin and/or skills inventory. When the check lines behind the report
    exist, the report page is re-rendered with it too; otherwise only the data is saved."""
    import html_report
    lines = saved_lines()
    # A self-update can remove this installation before the update response is sent.
    if lines and (Path(HERE) / "run.py").is_file():
        page = html_report.render(
            lines,
            plugins_data=saved_plugins() if plugins_data is None else plugins_data,
            skills_data=saved_skills() if skills_data is None else skills_data,
        )
        write_page(page, lines, plugins_data=plugins_data, skills_data=skills_data)
        return
    if plugins_data is not None:
        write_atomic(PLUGINS_FILE, json.dumps(plugins_data, ensure_ascii=False))
    if skills_data is not None:
        write_atomic(SKILLS_FILE, json.dumps(skills_data, ensure_ascii=False))


def skeleton():
    """The report with a loading row for every selected tool."""
    import html_report
    tools = selected_tools()
    return html_report.render(
        head_lines(tools) + ["%s\tchecking" % name for name in tools],
        loading=True,
        plugins_data=saved_plugins(),
        skills_data=saved_skills(),
    )


def written_ms():
    """When the report on disk was written (ms since epoch), "0" if there is none."""
    try:
        return str(int(os.path.getmtime(LINES if os.path.exists(LINES) else PAGE) * 1000))
    except OSError:
        return "0"


def head_lines(tools):
    """A report's first lines: version, and the tools setup leaves out."""
    lines = [f"### ai-cli-version {VERSION}"]
    skipped = [name for name in AGENT_CLIS if name not in tools]
    if skipped:
        lines.append("### skipped " + ",".join(skipped))
    return lines


def saved_lines():
    """The check lines behind the saved report, or [] when there are none."""
    try:
        with open(LINES, encoding="utf-8") as fh:
            lines = json.load(fh)
    except (OSError, ValueError):
        return []
    return lines if isinstance(lines, list) else []


def saved_page():
    """Apply the current renderer to captured checks without checking tools again."""
    import html_report
    lines = saved_lines()
    if not lines:
        with open(PAGE, encoding="utf-8") as stream:
            return stream.read()
    lines = ['### ai-cli-version ' + VERSION if line.startswith('### ai-cli-version ') else line
             for line in lines]
    captured_at = datetime.datetime.fromtimestamp(os.path.getmtime(LINES))
    return html_report.render(lines, now=captured_at, plugins_data=saved_plugins(), skills_data=saved_skills())


def serve():
    import webbrowser
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    # Updates run one at a time, including requests from other tabs; saves of the
    # report never interleave with them.
    refresh_lock = threading.Lock()
    progress = {"active": ("", "")}
    checker_restart_until = 0
    restarting_error = {"ok": False, "error": "The version report is reconnecting. Retry after it reloads."}

    sys.path.insert(0, HERE)
    import html_report
    import plugins as plugin_mod
    import standalone_skills as skills_mod

    def plugin_count(data):
        if not isinstance(data, dict):
            return 0
        return sum(len(g.get("plugins") or []) for g in (data.get("groups") or []))

    def tool_of(line):
        return line.split("\t", 1)[0] if isinstance(line, str) and "\t" in line else None

    def redraw_row(name):
        """Re-check one tool, put its new row into the saved report and return the page;
        None when the saved lines are missing or do not include that tool."""
        fresh = [line for line in check_tool(name, PAGE_TIMEOUT).splitlines() if line.strip()]
        lines = saved_lines()
        kept = [line for line in lines if tool_of(line) != name]
        if len(kept) == len(lines):
            return None
        at = next(i for i, line in enumerate(lines) if tool_of(line) == name)
        lines = kept[:at] + fresh + kept[at:]
        page = html_report.render(lines, plugins_data=saved_plugins(), skills_data=saved_skills())
        write_page(page, lines)
        return page

    def merged(fresh):
        """The saved report's lines with every tool in `fresh` replaced by its new lines,
        in setup's tool order."""
        tools = selected_tools()
        by_tool = {}
        for line in saved_lines():
            by_tool.setdefault(tool_of(line), []).append(line)
        new = {}
        for line in fresh:
            if tool_of(line) in tools:
                new.setdefault(tool_of(line), []).append(line)
        by_tool.update(new)
        return head_lines(tools) + [line for name in tools for line in by_tool.get(name, [])]

    # Plugin and skills inventories share one flow: read (refresh) or update, then save
    # and answer with the re-rendered panel.
    INVENTORIES = {
        "plugins": {
            "load": plugin_mod.list_all_plugins,
            "saved": saved_plugins,
            "empty": lambda: {"groups": [], "skipped": []},
            "update": plugin_mod.run_plugin_updates,
            "scopes": plugin_mod.PLUGIN_AGENTS,
            "progress_tag": "__plugins__",
            "first_line": "reading installed plugins",
            "render": html_report.render_plugins_panel,
            "count": plugin_count,
        },
        "skills": {
            "load": skills_mod.scan_standalone_skills,
            "saved": saved_skills,
            "empty": lambda: {"skills": []},
            "update": skills_mod.run_skill_updates,
            "scopes": ("skills",),
            "progress_tag": "__skills__",
            "first_line": "reading standalone skills",
            "render": html_report.render_skills_panel,
            "count": lambda data: len(data.get("skills") or []),
        },
    }
    # Start generations are per scope so agents can refresh in parallel. Revisions
    # order the published inventory snapshots, independently of when reads started.
    generations = {kind: {} for kind in INVENTORIES}
    revisions = dict.fromkeys(INVENTORIES, 0)

    def begin(kind, scopes):
        latest = generations[kind]
        generation = max(latest.values(), default=0) + 1
        latest.update(dict.fromkeys(scopes, generation))
        return generation

    def current(kind):
        inv = INVENTORIES[kind]
        return inv["saved"]() or inv["empty"]()

    def save(kind, data):
        persist_report(**{kind + "_data": data})
        revisions[kind] += 1

    def answer(kind, data, **extra):
        """Response for the page; call under refresh_lock so html and revision agree."""
        inv = INVENTORIES[kind]
        return {kind: data, "html": inv["render"](data), "count": inv["count"](data),
                "written": written_ms(), "revision": revisions[kind], **extra}

    def refresh_inventory(kind, agent=None):
        """Publish results only for scopes that still own this refresh's generation."""
        inv = INVENTORIES[kind]
        scopes = (agent,) if agent else inv["scopes"]
        with refresh_lock:
            generation = begin(kind, scopes)
        error = ""
        try:
            fresh = inv["load"](agents=scopes) if agent else inv["load"]()
        except Exception as exc:  # noqa: BLE001
            error = str(exc) or type(exc).__name__
        with refresh_lock:
            active = [scope for scope in scopes if generations[kind][scope] == generation]
            data = current(kind)
            if active and not error:
                if agent or len(active) < len(scopes):
                    groups = {g["agent"]: g for g in fresh["groups"]}
                    for scope in active:
                        data = with_plugin_group(data, scope, groups.get(scope))
                else:
                    data = fresh
                save(kind, data)
            extra = {"stale": not active, "error": error if active else ""}
            if agent:
                group = next((g for g in data["groups"] if g["agent"] == agent), None)
                extra.update(agent=agent, group=group,
                             group_html=html_report.render_plugin_group_html(group) if group else "")
            return answer(kind, data, **extra)

    def with_plugin_group(data, agent, group):
        """`data` with `agent`'s group replaced, or the agent marked skipped when None."""
        by_agent = {g["agent"]: g for g in (data.get("groups") or [])}
        skipped = set(data.get("skipped") or [])
        if group is None:
            by_agent.pop(agent, None)
            skipped.add(agent)
        else:
            by_agent[agent] = group
            skipped.discard(agent)
        agents = plugin_mod.PLUGIN_AGENTS
        return {"groups": [by_agent[a] for a in agents if a in by_agent],
                "skipped": [a for a in agents if a in skipped]}

    def update_inventory(kind, items, fingerprints, send_json):
        """Run user-confirmed updates one batch at a time and save the re-read inventory.
        Any failure, even an unexpected exception, still answers with results."""
        nonlocal checker_restart_until
        inv = INVENTORIES[kind]
        tag = inv["progress_tag"]
        with refresh_lock:
            if time.monotonic() < checker_restart_until:
                send_json(restarting_error)
                return
            begin(kind, inv["scopes"])
            progress["active"] = (tag, inv["first_line"])

            def on_line(line):
                progress["active"] = (tag, line)
            try:
                reports_before = report_page_sources()
                try:
                    result = inv["update"](items, on_line, fingerprints=fingerprints)
                except Exception as exc:  # noqa: BLE001
                    result = {"ok": False, "error": str(exc) or type(exc).__name__, "results": []}
                data = result.get(kind)
                report_error = ""
                try:
                    if not data:
                        data = inv["load"]()
                    save(kind, data)
                except Exception as exc:  # noqa: BLE001
                    data = data or current(kind)
                    report_error = str(exc) or type(exc).__name__
                invalidated, replacements = report_update_effects(reports_before)
                response = answer(
                    kind, data, ok=bool(result.get("ok")), error=result.get("error", ""),
                    results=result.get("results", []), selected_count=len(items),
                    report_error=report_error,
                    invalidated_reports=invalidated,
                    restarting_reports={name: token for name, (_, token) in replacements.items()},
                )
                try:
                    send_json(response)
                finally:
                    # Start Usage first. The checker successor stops this process to take its port.
                    for name in ("ai-usage", "ai-cli-version"):
                        if name in replacements:
                            try:
                                spawn_report_server(replacements[name][0])
                            except OSError:
                                pass  # The page keeps the rerun message if the successor never answers.
                            else:
                                if name == "ai-cli-version":
                                    checker_restart_until = time.monotonic() + 10
            finally:
                progress["active"] = ("", "")

    class Handler(BaseHTTPRequestHandler):
        def local(self):
            # DNS-rebinding guard: only answer pages that address us as localhost.
            if self.headers.get("Host") in ("127.0.0.1:%d" % SERVE_PORT,
                                            "localhost:%d" % SERVE_PORT):
                return True
            self.send_error(403)
            return False

        def do_GET(self):
            path = self.path.partition("?")[0]
            if not self.local():
                return
            if path == "/ping":
                self.reply(PING, "text/plain; charset=utf-8")
            elif path == "/report-token":
                self.reply(report_token(PING).encode("ascii"), "text/plain; charset=utf-8")
            elif path == "/report-servers":
                self.send_json({"ai-usage": report_token(ping(USAGE_URL)),
                                "ai-cli-version": report_token(PING)})
            elif path == "/":
                try:
                    page, empty = saved_page(), False
                except OSError:
                    page, empty = skeleton(), True
                page = serve_page(page, empty).replace("__UPDATED__", written_ms())
                self.reply(page.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/skeleton":
                self.reply(skeleton().encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/progress":
                tool, line = progress["active"]
                self.reply(json.dumps({"tool": tool, "line": line}).encode("utf-8"),
                           "application/json")
            else:
                self.send_error(404)

        def do_POST(self):
            # The custom header makes a cross-site request need a CORS preflight, which
            # this server never grants, so other pages cannot start runs or updates.
            if not self.local():
                return
            path, _, query = self.path.partition("?")
            if (path not in ("/row", "/finish", "/update", "/plugins/refresh", "/plugins/update", "/skills/refresh", "/skills/update")
                    or self.headers.get("X-AI-CLI-Version") != "1"):
                self.send_error(404)
                return
            if path == "/update":
                # Only a known tool name is accepted; the updater comes from update_plan.
                name = urllib.parse.parse_qs(query).get("tool", [""])[0]
                if name not in CHECKS:
                    self.send_error(404)
                    return
                with refresh_lock:
                    if time.monotonic() < checker_restart_until:
                        self.send_json(restarting_error)
                        return
                    progress["active"] = (name, "checking for the update")

                    def on_line(line):
                        progress["active"] = (name, line)
                    try:
                        try:
                            result = run_update(name, on_line)
                        except OSError as exc:
                            result = {"ok": False, "error": str(exc)}
                        on_line("checking the installed version")
                        result["page"] = redraw_row(name)
                        result["written"] = written_ms()
                    finally:
                        progress["active"] = ("", "")
                self.reply(json.dumps(result).encode("utf-8"), "application/json")
                return
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0))
                                  or b"{}")
            except ValueError:
                body = None
            if not isinstance(body, dict):
                self.send_error(400)
                return
            if path == "/row":  # one tool, under the page's longer budget
                name = body.get("tool")
                if not (name in selected_agents() or (name in TOOL_CLIS and tool_argv(name))):
                    self.send_error(404)
                    return
                lines = [line for line in check_tool(name, PAGE_TIMEOUT).splitlines()
                         if line.strip()] or ["%s\tcheck failed (no result)" % name]
                self.send_json({"lines": lines, "html": html_report.row_html(lines)})
                return
            if path == "/plugins/refresh":
                agent = body.get("agent")
                self.send_json(refresh_inventory("plugins", agent if agent in plugin_mod.PLUGIN_AGENTS else None))
                return
            if path == "/skills/refresh":
                self.send_json(refresh_inventory("skills"))
                return
            if path in ("/plugins/update", "/skills/update"):
                kind = path.split("/")[1]
                items = body.get("keys")
                if not isinstance(items, list) or not items:
                    self.send_error(400)
                    return
                update_inventory(kind, items, body.get("fingerprints"), self.send_json)
                return
            fresh = body.get("lines")  # /finish: save what the page checked
            with refresh_lock:
                lines = merged(fresh if isinstance(fresh, list) else [])
                page = html_report.render(lines, plugins_data=saved_plugins(), skills_data=saved_skills())
                write_page(page, lines)
            self.send_json({"page": page, "written": written_ms()})

        def send_json(self, data):
            self.reply(json.dumps(data).encode("utf-8"), "application/json")

        def end_headers(self):
            # No framing by other sites, so none can trick a click on Refresh.
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            super().end_headers()

        def reply(self, body, ctype):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = None
    holder = take_over(ping())
    if holder == PING:
        print("already serving %s" % SERVE_URL)
    elif holder:
        raise SystemExit("port %d is held by another ai-cli-version server (%s); stop that "
                         "process first" % (SERVE_PORT, holder.decode("utf-8", "replace")))
    else:
        try:
            server = ThreadingHTTPServer(("127.0.0.1", SERVE_PORT), Handler)
        except OSError as exc:
            raise SystemExit("port %d is busy (%s)" % (SERVE_PORT, exc))
        print("serving %s  (Refresh re-runs the check, Ctrl+C stops)" % SERVE_URL, flush=True)
    if "--no-open" not in sys.argv:
        webbrowser.open(SERVE_URL)
    if server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    stdout_utf8()
    if "--version" in sys.argv:
        print(VERSION)
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--probe":
        CHECKS[sys.argv[2]]()
        return
    if "--check-skill" in sys.argv:
        check_skill()
        return
    if "--update-skill" in sys.argv:
        print(check_skill_update('ai-cli-version', Path(__file__).resolve().parent,
                                 apply=True, timeout=TIMEOUT))
        return
    if "--show-tools" in sys.argv:
        print("tools=" + ",".join(selected_tools()))
        print("installed=" + ",".join(installed_tools()))
        print("output=" + output_format())
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--set-output":
        if sys.argv[2] not in OUTPUTS:
            raise SystemExit("unknown output: %s; choose html or md" % sys.argv[2])
        config = load_config()
        config["output"] = None if sys.argv[2] == "html" else sys.argv[2]
        save_config(config)
        print("output=" + output_format())
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--set-tools":
        print("tools=" + ",".join(set_tools(sys.argv[2])))
        return
    if "--serve" in sys.argv:
        serve()
        return
    tools = selected_tools()
    lines = head_lines(tools)
    print(chr(10).join(lines), flush=True)
    want_html = output_format() == "html"
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import html_report
    plugins_data = None
    skills_data = None
    with ThreadPoolExecutor(max_workers=len(tools) + (2 if want_html else 0)) as pool:
        # Submit every selected check before collecting; keep the report's tool order.
        results = [pool.submit(check_tool, name) for name in tools]
        plugin_future = None
        skills_future = None
        if want_html:
            import plugins as plugin_mod
            import standalone_skills as skills_mod
            plugin_future = pool.submit(plugin_mod.list_all_plugins)
            skills_future = pool.submit(skills_mod.scan_standalone_skills)
        for result in results:
            text = result.result()
            lines.extend(text.splitlines())
            print(text, end="", flush=True)
        if plugin_future is not None:
            plugins_data = plugin_future.result()
        if skills_future is not None:
            skills_data = skills_future.result()
    if not want_html:
        print("### SUMMARY")
        print(chr(10).join(html_report.summary(lines)), flush=True)
        return
    import webbrowser
    write_page(
        html_report.render(lines, plugins_data=plugins_data, skills_data=skills_data),
        lines,
        plugins_data=plugins_data,
        skills_data=skills_data,
    )
    # Prefer the local server, whose page has Update and Refresh buttons; fall back to the file.
    note = ""
    holder = take_over(ping())
    served = holder == PING or (holder is None and start_server())
    if served:
        shown, opened = SERVE_URL, webbrowser.open(SERVE_URL)
    else:
        shown = PAGE
        opened = webbrowser.open("file:///" + PAGE.replace(os.sep, "/").lstrip("/"))
        note = ("  (Refresh unavailable: port %d is held by %s; stop it)"
                % (SERVE_PORT, holder.decode("utf-8", "replace")) if holder else
                "  (Refresh unavailable: could not start a server on port %d)" % SERVE_PORT)
    # The served page decides updates with its own buttons, so the chat asks only without it.
    print("### SUMMARY")
    print(chr(10).join(html_report.summary(lines, prompt=not served)), flush=True)
    print("### HTML %s%s%s" % (shown, note, "" if opened else "  (could not open a browser)"))


if __name__ == "__main__":
    main()
