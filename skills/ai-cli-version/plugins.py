"""Discover, check latest versions of, and update installed agent plugins for
Claude Code, Codex, and Antigravity.

Standard library only. Discovery and latest-version checks are strictly read-only
(`plugin list --json`, local manifest reads, and GitHub raw manifest fetches).
Updates run only when explicitly invoked by the user and always use each agent's
native CLI commands.

Each plugin record carries `commands`: the exact native steps that update it, built
once here. The confirmation dialog shows them and `run_plugin_updates` runs them, so
what the user approves is what runs.
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor

from _gh import (GitHubRawClient, compare_versions, git_origin_url, github_slug,
                 normalize_github_url, parse_semver, short_repo)
from _proc import (CODEX_DIR, GEMINI_CONFIG_DIR, cli_argv, format_command, is_safe_arg,
                   plan_fingerprint, run_cmd, run_json, run_text, validate_arg)
from skill_runtime import skill_version

PLUGIN_AGENTS = ("claude", "codex", "agy")
AGENT_NAMES = {
    "claude": "Claude Code",
    "codex": "Codex",
    "agy": "Antigravity",
}

LIST_TIMEOUT = 45
REMOTE_TIMEOUT = 8
UPDATE_TIMEOUT = 300
# A marketplace entry may point at another repo's marketplace; stop following after this.
MAX_SOURCE_DEPTH = 3

MANIFEST_CANDIDATES = (
    ".claude-plugin/plugin.json",
    ".codex-plugin/plugin.json",
    ".antigravity-plugin/plugin.json",
    "plugin.json",
    "package.json",
)
MARKETPLACE_CANDIDATES = (".claude-plugin/marketplace.json", ".agents/plugins/marketplace.json")
CODEX_BUNDLED_MARKETPLACES = ("openai-bundled", "openai-primary-runtime")
CODEX_SKIPPED_MARKETPLACES = CODEX_BUNDLED_MARKETPLACES + ("openai-curated", "openai-curated-remote")
CLAUDE_SCOPES = ("user", "project", "local")


def _extra_env(agent):
    """Keep Antigravity from updating itself while we only list or update plugins."""
    return {"AGY_CLI_DISABLE_AUTO_UPDATE": "1"} if agent == "agy" else {}


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _github_url(slug):
    return f"https://github.com/{slug}" if slug else None


def _resolved_path(path):
    return os.path.realpath(path) if isinstance(path, str) and path else None


# ---------------------------------------------------------------------------
# Latest-version lookups (read-only)
# ---------------------------------------------------------------------------

def _marketplace_entry(marketplace, plugin_name):
    """The `plugins[]` entry named `plugin_name` in a marketplace.json document, or None."""
    if not isinstance(marketplace, dict) or not isinstance(marketplace.get("plugins"), list):
        return None
    for entry in marketplace["plugins"]:
        if isinstance(entry, dict) and entry.get("name") == plugin_name:
            return entry
    return None


def _manifest_version(data):
    if isinstance(data, dict) and data.get("version"):
        return str(data["version"]).strip()
    return None


def _version_from_local_dir(root_dir, plugin_name):
    """Read latest version for `plugin_name` from a local marketplace or plugin folder."""
    if not root_dir or not os.path.isdir(root_dir):
        return None, "local folder not found"

    def version_in(folder):
        for rel in MANIFEST_CANDIDATES:
            ver = _manifest_version(_read_json(os.path.join(folder, *rel.split("/"))))
            if ver:
                return ver
        return None

    for mp_rel in MARKETPLACE_CANDIDATES:
        entry = _marketplace_entry(_read_json(os.path.join(root_dir, *mp_rel.split("/"))), plugin_name)
        if not entry:
            continue
        if entry.get("version"):
            return str(entry["version"]).strip(), None
        if isinstance(entry.get("source"), str):
            ver = version_in(os.path.normpath(os.path.join(root_dir, entry["source"])))
            if ver:
                return ver, None
    ver = version_in(root_dir)
    return (ver, None) if ver else (None, "manifest version not found")


def _version_from_github(client, repo, ref, plugin_name, subpath="", _seen=None, _depth=0):
    """Read latest version for `plugin_name` from a GitHub repo via raw.githubusercontent.com.

    A marketplace entry can point at another repo; `_seen` and MAX_SOURCE_DEPTH stop
    marketplaces that point at each other from recursing forever.
    """
    seen = _seen if _seen is not None else set()
    where = (repo.lower(), ref or "HEAD", subpath)
    if where in seen or _depth > MAX_SOURCE_DEPTH:
        return None, "marketplace source loop or too deep"
    seen.add(where)
    last_err = None

    def version_in(prefix, target_ref=ref):
        nonlocal last_err
        prefix = prefix.strip("/")
        for rel in MANIFEST_CANDIDATES:
            data, err = client.fetch_json(repo, f"{prefix}/{rel}" if prefix else rel, target_ref)
            last_err = err or last_err
            ver = _manifest_version(data)
            if ver:
                return ver
        return None

    if not subpath:
        for mp_rel in MARKETPLACE_CANDIDATES:
            marketplace, err = client.fetch_json(repo, mp_rel, ref)
            last_err = err or last_err
            entry = _marketplace_entry(marketplace, plugin_name)
            if not entry:
                continue
            if entry.get("version"):
                return str(entry["version"]).strip(), None
            src = entry.get("source")
            if isinstance(src, str):
                rel = src.strip()
                ver = version_in(rel[2:] if rel.startswith("./") else rel)
                if ver:
                    return ver, None
            elif isinstance(src, dict):
                sub_repo = github_slug(src.get("url") or src.get("repo") or "")
                if sub_repo:
                    sub_ref = src.get("ref") or "HEAD"
                    sub_path = str(src.get("path") or "").strip("/")
                    if sub_repo.lower() == repo.lower():
                        ver = version_in(sub_path, sub_ref)
                        if ver:
                            return ver, None
                        continue
                    return _version_from_github(
                        client, sub_repo, sub_ref, plugin_name,
                        sub_path, seen, _depth + 1,
                    )

    ver = version_in(subpath)
    return (ver, None) if ver else (None, last_err or "remote manifest version not found")


# ---------------------------------------------------------------------------
# Bundled component scan (read-only)
# ---------------------------------------------------------------------------

def _visible_entries(folder):
    try:
        return [e for e in os.listdir(folder) if not e.startswith(".")]
    except OSError:
        return []


def _skill_names(folder):
    skills_dir = os.path.join(folder, "skills")
    return {e for e in _visible_entries(skills_dir)
            if os.path.isfile(os.path.join(skills_dir, e, "SKILL.md"))}


def jeinn_runtime_versions(plugin):
    """Read local versions behind an installed Jeinn launcher."""
    repo = github_slug(plugin.get("repo_url")) or ""
    entry_version = parse_semver(plugin.get("version"))
    if (plugin.get("short_name") != "jeinn" or repo.lower() != "jeinn-co/agent-skills"
            or not entry_version or entry_version < (0, 7, 0)):
        return None, {}
    runtime = os.path.expanduser("~/.agents/jeinn/runtime")
    manifest = _read_json(os.path.join(runtime, "plugin.json"))
    version = _manifest_version(manifest)
    if not version or manifest.get("name") != "jeinn":
        return None, {}
    versions = {}
    for name in _skill_names(runtime):
        try:
            versions[name] = skill_version(os.path.join(runtime, "skills", name))
        except (OSError, ValueError):
            continue
    return version, versions


def _md_or_dir_names(folder):
    """`name.md` files (without extension) and sub-folders of `folder`."""
    names = set()
    for entry in _visible_entries(folder):
        full = os.path.join(folder, entry)
        if os.path.isfile(full) and entry.lower().endswith(".md"):
            names.add(os.path.splitext(entry)[0])
        elif os.path.isdir(full):
            names.add(entry)
    return names


def _hook_names(folder):
    names = set()
    for rel in ("hooks.json", os.path.join("hooks", "hooks.json")):
        data = _read_json(os.path.join(folder, rel))
        if not isinstance(data, dict):
            continue
        hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else data
        if isinstance(hooks, dict):
            names.update(k for k in hooks if isinstance(k, str) and k not in ("description", "$schema"))
        elif isinstance(data.get("hooks"), list):
            names.update(str(h["name"]) for h in data["hooks"] if isinstance(h, dict) and h.get("name"))
    return names


def _mcp_server_names(folder):
    names = set()
    for rel in (".mcp.json", "mcp_config.json", "mcp.json"):
        data = _read_json(os.path.join(folder, rel))
        if not isinstance(data, dict):
            continue
        servers = data.get("mcpServers") if isinstance(data.get("mcpServers"), dict) else data
        names.update(k for k in servers if isinstance(k, str) and k != "$schema")
    return names


def _scan_plugin_folder_contents(folder, seed=None):
    """Read-only scan of a plugin directory to build a tree of bundled components."""
    buckets = {key: set((seed or {}).get(key) or [])
               for key in ("skills", "commands", "agents", "rules", "hooks", "mcpServers")}
    if folder and os.path.isdir(folder):
        buckets["skills"] |= _skill_names(folder)
        for key in ("commands", "agents", "rules"):
            buckets[key] |= _md_or_dir_names(os.path.join(folder, key))
        buckets["hooks"] |= _hook_names(folder)
        buckets["mcpServers"] |= _mcp_server_names(folder)
    return {k: sorted(v, key=lambda n: str(n).lower()) for k, v in buckets.items() if v}


# ---------------------------------------------------------------------------
# Plugin records
# ---------------------------------------------------------------------------

def _plugin_record(agent, plugin_id, name, version, *, key_id=None, short_name=None,
                   enabled=False, scope=None, source="", source_kind="unknown",
                   marketplace=None, commands=(), strategy=None, update_target=None,
                   needs_mp_refresh=False, reason_code="", reason_detail="",
                   repo_url=None, contents=None, check_spec=None, install_target=None):
    """One plugin row. A plugin is updatable exactly when it has update `commands`."""
    name = str(name or plugin_id)
    commands = [list(c) for c in commands]
    updatable = bool(commands)
    return {
        "key": f"{agent}:{key_id or plugin_id}:{scope or ''}",
        "agent": agent,
        "id": str(plugin_id),
        "name": name,
        "short_name": str(short_name or name),
        "version": str(version or "?"),
        "latest_version": None,
        "update_status": "unknown" if updatable else "not_updatable",
        "version_jump": None,
        "check_error": None,
        "repo_url": repo_url,
        "enabled": bool(enabled),
        "source": source,
        "source_kind": source_kind,
        "marketplace": marketplace or None,
        "scope": scope,
        "updatable": updatable,
        "reason_code": "" if updatable else reason_code,
        "reason_detail": "" if updatable else reason_detail,
        "update_strategy": strategy if updatable else None,
        "update_target": update_target if updatable else None,
        "needs_marketplace_refresh": updatable and needs_mp_refresh,
        "marketplace_affected": [],
        "commands": commands,
        "command_lines": [format_command(c) for c in commands],
        "command_preview": " && ".join(format_command(c) for c in commands),
        "contents": contents or {},
        "_check_spec": check_spec if updatable else None,
        "_install_target": install_target,
    }


def _safe_commands(build):
    """(commands, unsafe reason). A value that fails validate_arg makes the plugin not
    updatable instead of reaching a shell-parsed command line."""
    try:
        return build(), ""
    except ValueError as exc:
        return [], str(exc)


def _attach_marketplace_affected(plugins):
    by_mp = {}
    for p in plugins:
        if p.get("marketplace"):
            by_mp.setdefault(p["marketplace"], []).append(p["name"])
    for p in plugins:
        if p.get("needs_marketplace_refresh") and p.get("marketplace"):
            p["marketplace_affected"] = sorted(set(by_mp.get(p["marketplace"], [])))


def _group(agent, plugins=(), error=None):
    return {"agent": agent, "name": AGENT_NAMES[agent], "error": error, "plugins": list(plugins)}


# ---------------------------------------------------------------------------
# Claude Code
# ---------------------------------------------------------------------------

def _claude_marketplaces():
    cmd = cli_argv("claude", "plugin", "marketplace", "list", "--json")
    if not cmd:
        return {}
    try:
        items = run_json(cmd, LIST_TIMEOUT)
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(items, list):
        return {}
    return {m["name"]: m for m in items if isinstance(m, dict) and m.get("name")}


def _claude_commands(plugin_id, marketplace, scope, needs_mp_refresh):
    commands = []
    if needs_mp_refresh:
        commands.append(["claude", "plugin", "marketplace", "update",
                         validate_arg(marketplace, "marketplace name")])
    update = ["claude", "plugin", "update", validate_arg(plugin_id, "plugin id")]
    if scope in CLAUDE_SCOPES:
        update += ["--scope", scope]
    commands.append(update)
    return commands


def _claude_source(marketplace, mp, item, short_name):
    """(source label, source kind, needs marketplace refresh, repo url, check spec)."""
    mp_src = mp.get("source") or ""
    if mp_src == "github" and mp.get("repo"):
        slug = github_slug(mp["repo"])
        spec = {"kind": "github", "repo": slug, "ref": "HEAD", "plugin_name": short_name} if slug else None
        return f"{marketplace} (GitHub: {mp['repo']})", "github", True, _github_url(slug), spec
    if mp_src == "directory":
        folder = mp.get("path") or item.get("readFromFolder") or ""
        label = f"{marketplace} (local: {folder})" if folder else f"{marketplace} (local)"
        spec = {"kind": "local", "path": folder, "plugin_name": short_name} if folder else None
        return label, "local", False, None, spec
    if mp.get("url"):
        slug = github_slug(mp["url"])
        spec = {"kind": "github", "repo": slug, "ref": "HEAD", "plugin_name": short_name} if slug else None
        return f"{marketplace} ({short_repo(mp['url'])})", "git", True, _github_url(slug), spec
    return marketplace, "marketplace", False, None, None


def _claude_record(item, marketplaces):
    plugin_id = str(item.get("id") or "")
    if not plugin_id:
        return None
    short_name, _, marketplace = plugin_id.partition("@")
    if marketplace == "builtin" or (not item.get("installPath") and not marketplace):
        return None
    scope = item.get("scope") or None
    common = dict(
        short_name=short_name or None,
        enabled=item.get("enabled", False),
        scope=scope,
        marketplace=marketplace,
        contents=_scan_plugin_folder_contents(item.get("installPath") or item.get("readFromFolder") or ""),
    )
    display_name = item.get("displayName") or short_name or plugin_id
    version = item.get("version")

    if not marketplace or marketplace == "skills-dir":
        return _plugin_record("claude", plugin_id, display_name, version, source=marketplace or "local",
                              source_kind="local", reason_code="reason_claude_unmanaged", **common)
    if scope == "managed":
        return _plugin_record("claude", plugin_id, display_name, version, source=marketplace,
                              source_kind="marketplace", reason_code="reason_claude_managed", **common)

    mp = marketplaces.get(marketplace) or {}
    source, kind, needs_refresh, repo_url, spec = _claude_source(marketplace, mp, item, short_name)
    commands, unsafe = _safe_commands(lambda: _claude_commands(plugin_id, marketplace, scope, needs_refresh))
    return _plugin_record(
        "claude", plugin_id, display_name, version, source=source, source_kind=kind,
        commands=commands, strategy="claude_plugin", update_target=plugin_id,
        needs_mp_refresh=needs_refresh, repo_url=repo_url, check_spec=spec,
        install_target=(_resolved_path(item.get("installPath")), _resolved_path(item.get("readFromFolder")),
                        mp.get("repo"), mp.get("url"), _resolved_path(mp.get("path"))),
        reason_code="reason_unsafe_id", reason_detail=unsafe, **common,
    )


def list_claude_plugins():
    cmd = cli_argv("claude", "plugin", "list", "--json")
    if not cmd:
        return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        list_fut = pool.submit(run_json, cmd, LIST_TIMEOUT)
        mp_fut = pool.submit(_claude_marketplaces)
        try:
            raw = list_fut.result()
        except Exception as exc:  # noqa: BLE001
            return _group("claude", error=str(exc))
        marketplaces = mp_fut.result()
    plugins = [p for p in (_claude_record(item, marketplaces)
                           for item in (raw if isinstance(raw, list) else [])
                           if isinstance(item, dict)) if p]
    _attach_marketplace_affected(plugins)
    return _group("claude", plugins)


# ---------------------------------------------------------------------------
# Codex
# ---------------------------------------------------------------------------

def _is_codex_bundled(marketplace, mp_source_path):
    if marketplace in CODEX_BUNDLED_MARKETPLACES:
        return True
    norm = (mp_source_path or "").replace("\\", "/").lower()
    return "bundled-marketplaces/" in norm or "codex-runtimes/" in norm


def _codex_user_marketplaces():
    """Configured non-bundled Codex marketplace names via `codex plugin marketplace list`."""
    names = []
    out = run_text(cli_argv("codex", "plugin", "marketplace", "list"), LIST_TIMEOUT)
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2 or parts[0] == "MARKETPLACE":
            continue
        mp_name, mp_root = parts[0], parts[1].strip()
        if (not is_safe_arg(mp_name) or mp_name in CODEX_SKIPPED_MARKETPLACES
                or _is_codex_bundled(mp_name, mp_root)):
            continue
        names.append(mp_name)
    return names


def _codex_installed_items():
    # Query each configured non-bundled marketplace with `-m` so Codex does not
    # block on remote `openai-curated-remote` network calls (which can hang 45s+).
    marketplaces = _codex_user_marketplaces()
    if not marketplaces:
        return []

    def fetch_mp(mp):
        raw = run_json(cli_argv("codex", "plugin", "list", "-m", mp, "--json"), LIST_TIMEOUT)
        if isinstance(raw, dict):
            return raw.get("installed", [])
        return raw if isinstance(raw, list) else []

    with ThreadPoolExecutor(max_workers=min(6, len(marketplaces))) as pool:
        return [item for batch in pool.map(fetch_mp, marketplaces) for item in batch]


def _codex_record(item):
    if not item.get("installed", True):
        return None
    name = str(item.get("name") or "")
    marketplace = str(item.get("marketplaceName") or "")
    plugin_id = str(item.get("pluginId") or (f"{name}@{marketplace}" if marketplace else name))
    if not plugin_id:
        return None
    name = name or plugin_id.partition("@")[0]
    src = item.get("source") if isinstance(item.get("source"), dict) else {}
    mp_src = item.get("marketplaceSource") if isinstance(item.get("marketplaceSource"), dict) else {}
    mp_type = mp_src.get("sourceType") or ""
    mp_loc = mp_src.get("source") or ""
    if src.get("source") == "remote" or marketplace == "openai-curated-remote":
        return None  # Remote cloud connectors are managed automatically by Codex.

    folder = src.get("path") or ""
    common = dict(enabled=item.get("enabled", False), scope=item.get("scope") or None,
                  marketplace=marketplace, reason_code="reason_unsafe_id")

    if mp_type == "git" and marketplace:
        git_url = mp_loc or src.get("url") or ""
        slug = github_slug(git_url)
        if not folder:
            cand = os.path.join(CODEX_DIR, ".tmp", "marketplaces", marketplace)
            folder = cand if os.path.isdir(cand) else ""
        commands, unsafe = _safe_commands(lambda: [
            ["codex", "plugin", "marketplace", "upgrade", validate_arg(marketplace, "marketplace name")],
            ["codex", "plugin", "add", validate_arg(plugin_id, "plugin id")],
        ])
        spec = ({"kind": "github", "repo": slug, "ref": src.get("ref") or "HEAD", "plugin_name": name}
                if slug else None)
        return _plugin_record(
            "codex", plugin_id, name, item.get("version"),
            source=f"{marketplace} (git: {short_repo(git_url)})" if git_url else f"{marketplace} (git)",
            source_kind="git", commands=commands, strategy="codex_git_marketplace",
            update_target=plugin_id, needs_mp_refresh=True, repo_url=_github_url(slug),
            install_target=(_resolved_path(folder), git_url, src.get("ref")),
            check_spec=spec, reason_detail=unsafe,
            contents=_scan_plugin_folder_contents(folder), **common,
        )
    if mp_type == "local":
        local_path = mp_loc or src.get("path") or ""
        if _is_codex_bundled(marketplace, local_path):
            return None
        commands, unsafe = _safe_commands(lambda: [
            ["codex", "plugin", "add", validate_arg(plugin_id, "plugin id")],
        ])
        spec = {"kind": "local", "path": local_path, "plugin_name": name} if local_path else None
        return _plugin_record(
            "codex", plugin_id, name, item.get("version"),
            source=f"{marketplace} (local: {local_path})" if local_path else f"{marketplace} (local)",
            source_kind="local", commands=commands, strategy="codex_local_add",
            update_target=plugin_id, check_spec=spec, reason_detail=unsafe,
            install_target=(_resolved_path(folder), _resolved_path(local_path)),
            contents=_scan_plugin_folder_contents(folder), **common,
        )
    common["reason_code"] = "reason_codex_unknown"
    return _plugin_record(
        "codex", plugin_id, name, item.get("version"),
        source=marketplace or src.get("source") or "unknown", source_kind="unknown",
        contents=_scan_plugin_folder_contents(folder), **common,
    )


def list_codex_plugins():
    if not cli_argv("codex", "plugin", "list", "--json"):
        return None
    try:
        items = _codex_installed_items()
    except Exception as exc:  # noqa: BLE001
        return _group("codex", error=str(exc))
    plugins = [p for p in (_codex_record(item) for item in items if isinstance(item, dict)) if p]
    _attach_marketplace_affected(plugins)
    return _group("codex", plugins)


# ---------------------------------------------------------------------------
# Antigravity
# ---------------------------------------------------------------------------

def _load_agy_config_plugins():
    data = _read_json(os.path.join(GEMINI_CONFIG_DIR, "config.json"))
    plugins = data.get("plugins") if isinstance(data, dict) else None
    return plugins if isinstance(plugins, dict) else {}


def _confirmed_agy_github_source(item, cfg_entry):
    """Confirm original GitHub install source for an Antigravity plugin.

    Only trusts explicit install provenance (CLI `source`, `config.json` installedFrom /
    installProvenance URL fields, or a `.git` clone remote inside the plugin folder).
    Never infers an install target from `plugin.json` or `package.json` metadata alone.
    """
    direct = normalize_github_url(item.get("source"))
    if direct:
        return direct
    if isinstance(cfg_entry, dict):
        for section_key in ("installedFrom", "installProvenance"):
            section = cfg_entry.get(section_key)
            if not isinstance(section, dict):
                continue
            for field in ("url", "source", "sourceUrl", "repo", "repository", "github", "target"):
                url = normalize_github_url(section.get(field))
                if url:
                    return url
    return normalize_github_url(git_origin_url(item.get("path")))


def _agy_manifest_repo_hint(folder):
    """Read-only display hint for author/repo from plugin manifests (never used as update target)."""
    if not folder or not os.path.isdir(folder):
        return None
    for rel in (".antigravity-plugin/plugin.json", "plugin.json", ".claude-plugin/plugin.json", "package.json"):
        data = _read_json(os.path.join(folder, *rel.split("/")))
        if not isinstance(data, dict):
            continue
        for field in ("repository", "homepage"):
            val = data.get(field)
            slug = github_slug(val.get("url") if isinstance(val, dict) else val)
            if slug:
                return slug
    return None


def _has_direct_git():
    git_argv = cli_argv("git")
    return bool(git_argv and os.path.basename(git_argv[0]).lower() != "cmd")


def _agy_git_pull_target(path, github_url, *, has_git=None):
    """Return resolved plugin dir for Windows in-place `git pull`, or None.

    On Windows, `agy plugin install` renames the installed plugin directory aside,
    which fails with Access is denied while Antigravity IDE watches the folder.
    macOS/POSIX allows renaming watched directories, so it stays on `agy plugin install`.
    """
    if os.name != "nt" or not path:
        return None
    if has_git is None:
        has_git = _has_direct_git()
    if not has_git:
        return None
    resolved = _resolved_path(path)
    if not resolved or resolved.startswith("-") or not os.path.isdir(os.path.join(resolved, ".git")):
        return None
    if normalize_github_url(git_origin_url(resolved)) != github_url:
        return None
    return resolved


def _agy_record(item, cfg_plugins, *, has_git=None):
    name = str(item.get("name") or "")
    if not name:
        return None
    path = str(item.get("path") or "")
    raw_source = str(item.get("source") or "")
    if raw_source == "builtin" or "/builtin/plugins/" in path.replace("\\", "/").lower():
        return None
    dir_name = os.path.basename(path.rstrip("/\\")) if path else name
    cfg_entry = cfg_plugins.get(dir_name) or cfg_plugins.get(name) or {}
    installed_from = cfg_entry.get("installedFrom") if isinstance(cfg_entry, dict) else None
    seed = {key: item[key] for key in ("skills", "hooks", "mcpServers") if isinstance(item.get(key), list)}
    common = dict(key_id=dir_name, enabled=item.get("enabled", False), scope=item.get("scope") or None,
                  contents=_scan_plugin_folder_contents(path, seed=seed))

    github_url = _confirmed_agy_github_source(item, cfg_entry)
    if github_url:
        slug = github_slug(github_url)
        git_dir = _agy_git_pull_target(path, github_url, has_git=has_git)
        if git_dir:
            commands, unsafe = [["git", "-C", git_dir, "pull", "--ff-only", "--autostash"]], ""
            strategy = "agy_git_pull"
        else:
            commands, unsafe = _safe_commands(lambda: [
                ["agy", "plugin", "install", validate_arg(github_url, "plugin source URL")],
            ])
            strategy = "agy_github_install"
        spec = {"kind": "github", "repo": slug, "ref": "HEAD", "plugin_name": name} if slug else None
        return _plugin_record(
            "agy", dir_name, name, item.get("version"), source=f"GitHub: {short_repo(github_url)}",
            source_kind="github", commands=commands, strategy=strategy,
            update_target=github_url, repo_url=_github_url(slug), check_spec=spec,
            install_target=_resolved_path(path),
            reason_code="reason_unsafe_id", reason_detail=unsafe, **common,
        )
    mp_name = installed_from.get("marketplace") if isinstance(installed_from, dict) else None
    if mp_name or raw_source.startswith("antigravity-plugins-"):
        mp_name = mp_name or raw_source
        return _plugin_record(
            "agy", dir_name, name, item.get("version"), source=f"{mp_name} (marketplace)",
            source_kind="marketplace", reason_code="reason_agy_marketplace", reason_detail=mp_name, **common,
        )
    hint_slug = _agy_manifest_repo_hint(path)
    source = f"{raw_source or 'local'} (repo: {hint_slug})" if hint_slug else (raw_source or "local")
    return _plugin_record(
        "agy", dir_name, name, item.get("version"), source=source, source_kind="imported",
        repo_url=_github_url(hint_slug), reason_code="reason_agy_unconfirmed_github", **common,
    )


def list_agy_plugins():
    cmd = cli_argv("agy", "plugin", "list", "--json")
    if not cmd:
        return None
    try:
        raw = run_json(cmd, LIST_TIMEOUT, extra_env=_extra_env("agy"))
    except Exception as exc:  # noqa: BLE001
        return _group("agy", error=str(exc))
    cfg_plugins = _load_agy_config_plugins()
    has_git = _has_direct_git() if os.name == "nt" else False
    plugins = [p for p in (_agy_record(item, cfg_plugins, has_git=has_git)
                           for item in (raw if isinstance(raw, list) else [])
                           if isinstance(item, dict)) if p]
    return _group("agy", plugins)


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------

STATUS_RANK = {"update_available": 0, "check_failed": 1, "up_to_date": 2, "unknown": 3, "not_updatable": 4}
SOURCE_RANK = {"github": 0, "git": 1, "local": 2, "marketplace": 3, "remote": 4,
               "imported": 5, "builtin": 6, "unknown": 7}


def _check_latest(client, plugin):
    """Fill one plugin's latest-version fields. Never raises: a broken manifest marks
    only this plugin as check_failed."""
    spec = plugin["_check_spec"]
    try:
        if spec["kind"] == "github":
            latest, err = _version_from_github(client, spec["repo"], spec.get("ref") or "HEAD",
                                               spec["plugin_name"])
        elif spec["kind"] == "local":
            latest, err = _version_from_local_dir(spec["path"], spec["plugin_name"])
        else:
            latest, err = None, "unsupported source"
    except Exception as exc:  # noqa: BLE001
        latest, err = None, str(exc) or type(exc).__name__
    if latest:
        status, jump = compare_versions(plugin["version"], latest)
        plugin.update(latest_version=latest, update_status=status or "unknown",
                      version_jump=jump, check_error=None)
    else:
        plugin.update(latest_version=None, update_status="check_failed",
                      version_jump=None, check_error=err)


def _enrich_latest_versions(groups):
    """Populate `latest_version`, `update_status`, `version_jump` in parallel (read-only)."""
    targets = [p for g in groups for p in (g.get("plugins") or []) if p.get("_check_spec")]
    if targets:
        with GitHubRawClient(timeout=REMOTE_TIMEOUT) as client, \
                ThreadPoolExecutor(max_workers=min(8, len(targets))) as pool:
            list(pool.map(lambda p: _check_latest(client, p), targets))


def _finish_groups(groups):
    """Bind update plans and sort each group: updates first, then by source and name."""
    base_argv = {}
    cwd = os.getcwd()
    for g in groups:
        plugins = g.get("plugins") or []
        for p in plugins:
            spec = p.pop("_check_spec", None)
            install_target = p.pop("_install_target", None)
            if p["updatable"]:
                scope_cwd = cwd if p["scope"] in ("project", "local") else None
                argv_list = []
                for command in p["commands"]:
                    head = command[0]
                    if head not in base_argv:
                        base_argv[head] = cli_argv(head)
                    base = base_argv[head]
                    argv_list.append([*base, *command[1:]] if base else None)
                p["update_argv"] = argv_list
                p["plan_fingerprint"] = plan_fingerprint(
                    p["key"], p["version"], p["update_strategy"], p["update_target"],
                    p["source"], spec, install_target, scope_cwd, p["marketplace_affected"],
                    p["commands"], p["update_argv"],
                )
        plugins.sort(key=lambda p: (
            STATUS_RANK.get(p.get("update_status"), 9),
            SOURCE_RANK.get(p.get("source_kind"), 9),
            str(p["name"]).lower(),
            str(p["id"]).lower(),
        ))


LISTERS = {
    "claude": list_claude_plugins,
    "codex": list_codex_plugins,
    "agy": list_agy_plugins,
}


def list_all_plugins(agents=PLUGIN_AGENTS, check_remote=True):
    """Query installed plugin lists for available CLIs in parallel (read-only)."""
    groups = []
    skipped = []
    agents = [agent for agent in agents if agent in LISTERS]
    with ThreadPoolExecutor(max_workers=max(1, len(agents))) as pool:
        futures = [(agent, pool.submit(LISTERS[agent])) for agent in agents]
        for agent, fut in futures:
            try:
                group = fut.result()
            except Exception as exc:  # noqa: BLE001
                group = _group(agent, error=str(exc) or type(exc).__name__)
            if group is None:
                skipped.append(agent)
            else:
                groups.append(group)
    if check_remote:
        _enrich_latest_versions(groups)
    _finish_groups(groups)
    return {"groups": groups, "skipped": skipped}


# ---------------------------------------------------------------------------
# Updates (user-confirmed only)
# ---------------------------------------------------------------------------

def _index_plugins(snapshot):
    return {p["key"]: p for g in snapshot.get("groups", []) for p in g.get("plugins", [])}


def _run_plugin_command(command, args, target, on_line):
    """Run one step using the executable resolved in the approved plan."""
    agent = command[0]
    if not args:
        return {"ok": False, "error": f"{agent} CLI not installed"}
    on_line(f"{target} · {format_command(command)}")
    return run_cmd(args, UPDATE_TIMEOUT, extra_env=_extra_env(agent),
                   on_line=lambda line: on_line(f"{target} · {line}"))


def _outcome(plugin, result):
    version = plugin["version"]
    return {
        "key": plugin["key"],
        "agent": plugin["agent"],
        "name": plugin["name"],
        "ok": bool(result.get("ok")),
        "before_version": version,
        "after_version": version,
        "changed": False,
        "error": result.get("error", ""),
        "output": result.get("output", ""),
    }


def run_plugin_updates(keys, on_line=lambda line: None, *, fingerprints=None):
    """Run each selected plugin's `commands`, then re-read versions.

    An identical step shared by several plugins (a marketplace refresh) runs once per
    batch; later plugins reuse its result. Re-reads `plugin list --json` and latest
    versions afterwards so callers receive exact before/after versions.
    """
    unique_keys = list(dict.fromkeys(k for k in (keys or []) if isinstance(k, str) and k))
    if not unique_keys:
        return {"ok": False, "error": "no plugins selected", "results": [], "plugins": list_all_plugins()}

    on_line("reading installed plugins")
    target_agents = [a for a in PLUGIN_AGENTS if any(k.startswith(a + ":") for k in unique_keys)]
    before_map = _index_plugins(list_all_plugins(agents=target_agents, check_remote=False)) if target_agents else {}
    fingerprints = fingerprints if isinstance(fingerprints, dict) else {}
    for key in unique_keys:
        plugin = before_map.get(key) or {}
        fingerprint = plugin.get("plan_fingerprint")
        if not fingerprint or fingerprints.get(key) != fingerprint:
            return {"ok": False, "results": [],
                    "error": f"Update plan for {plugin.get('name') or key} changed. Review it and confirm again."}

    finished = {}  # tuple(command) -> result
    outcomes = []
    total = len(unique_keys)
    for index, key in enumerate(unique_keys, 1):
        plugin = before_map[key]
        agent = AGENT_NAMES[plugin["agent"]]
        target = f"{index}/{total} · {agent} · {plugin['name']}"
        on_line(target)
        result = {"ok": True, "output": ""}
        for command, args in zip(plugin["commands"], plugin["update_argv"]):
            step = tuple(command)
            if step not in finished:
                try:
                    finished[step] = _run_plugin_command(command, args, target, on_line)
                except Exception as exc:  # noqa: BLE001
                    finished[step] = {"ok": False, "error": str(exc) or type(exc).__name__}
            result = finished[step]
            if not result["ok"]:
                break  # a later step must not run after a failed one
        outcomes.append(_outcome(plugin, result))

    try:
        on_line("re-reading installed plugins")
        after_snapshot = list_all_plugins(check_remote=True)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "results": outcomes, "error": str(exc) or type(exc).__name__}
    after_map = _index_plugins(after_snapshot)
    for item in outcomes:
        fresh = after_map.get(item["key"])
        if fresh:
            item["after_version"] = fresh["version"]
            item["changed"] = item["before_version"] != item["after_version"]
    return {"ok": all(item["ok"] for item in outcomes), "results": outcomes, "plugins": after_snapshot}
