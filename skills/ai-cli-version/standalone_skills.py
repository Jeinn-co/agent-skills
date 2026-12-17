"""Discover standalone (non-plugin) skills, detect whether their upstream GitHub repo
ships a plugin bundle, compare SKILL.md versions when available, and run updates the
user confirmed.

Standard library only. `scan_standalone_skills` is strictly read-only; only
`run_skill_updates`, called after the user confirms, changes anything on disk.
"""
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

from _gh import GitHubRawClient, compare_versions, git_origin_url, github_slug, repo_dir_shas
from _proc import (AGENTS_DIR, CLAUDE_DIR, CODEX_DIR, GEMINI_CONFIG_DIR, HOME, cli_argv,
                   format_command, is_safe_arg, plan_fingerprint, run_cmd)

REMOTE_TIMEOUT = 5
UPDATE_TIMEOUT = 180
FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---", re.DOTALL)
VERSION_LINE_RE = re.compile(r'^\s*version\s*:\s*["\']?([^"\'\n#]+?)["\']?\s*$', re.MULTILINE)

SHARED_ROOT = os.path.join(AGENTS_DIR, "skills")
SHARED_DIRECT_AGENTS = ("agy", "codex")
AGENT_ROOTS = (
    ("claude", os.path.join(CLAUDE_DIR, "skills")),
    ("codex", os.path.join(CODEX_DIR, "skills")),
    ("agy", os.path.join(GEMINI_CONFIG_DIR, "skills")),
)
UPSTREAM_PLUGIN_FILES = (
    ("claude", (".claude-plugin/marketplace.json", ".claude-plugin/plugin.json")),
    ("codex", (".codex-plugin/plugin.json", ".agents/plugins/marketplace.json")),
    ("agy", (".antigravity-plugin/plugin.json", "plugin.json")),
)
MARKETPLACE_MANIFESTS = (
    ".claude-plugin/marketplace.json",
    ".agents/plugins/marketplace.json",
)
NESTED_PLUGIN_FILES = (
    ("claude", (".claude-plugin/plugin.json",)),
    ("codex", (".codex-plugin/plugin.json",)),
    ("agy", (".antigravity-plugin/plugin.json", "plugin.json")),
)
STATUS_RANK = {"update_available": 0, "up_to_date": 1, "tracked": 2}


# ---------------------------------------------------------------------------
# Local reads
# ---------------------------------------------------------------------------

def _parse_skill_version(text):
    fm = FRONTMATTER_RE.match(text or "")
    m = VERSION_LINE_RE.search(fm.group(1)) if fm else None
    return m.group(1).strip() if m else None


def _read_local_skill_version(folder):
    try:
        with open(os.path.join(folder, "SKILL.md"), encoding="utf-8", errors="replace") as fh:
            return _parse_skill_version(fh.read(4096))
    except OSError:
        return None


def _load_skill_lock():
    try:
        with open(os.path.join(AGENTS_DIR, ".skill-lock.json"), encoding="utf-8") as fh:
            skills = json.load(fh).get("skills")
    except (OSError, ValueError, AttributeError):
        return {}
    return skills if isinstance(skills, dict) else {}


def _is_under(path, root):
    return os.path.normcase(path).startswith(os.path.normcase(os.path.realpath(root)) + os.sep)


def _skill_dirs(root):
    """(name, path, real path, is_link) for each skill folder directly under `root`."""
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return
    real_root = os.path.realpath(root)
    for name in names:
        full = os.path.join(root, name)
        if name.startswith(".") or not os.path.isfile(os.path.join(full, "SKILL.md")):
            continue
        real = os.path.realpath(full)
        # A Windows junction is not a symlink to os.path.islink, but it resolves elsewhere.
        # Compare against the resolved root so a symlinked parent folder is not a link.
        is_link = os.path.islink(full) or (
            os.path.normcase(real) != os.path.normcase(os.path.join(real_root, name)))
        yield name, full, real, is_link


def _link_mode(real, in_shared):
    """How a linked agent copy is installed: 'shared' (into ~/.agents/skills, or to the
    same folder the shared copy resolves to), 'link:<agent>' (into another agent's
    folder) or 'link:external' (anywhere else)."""
    if in_shared or _is_under(real, SHARED_ROOT):
        return "shared"
    for agent, root in AGENT_ROOTS:
        if _is_under(real, root):
            return "link:" + agent
    return "link:external"


def _collect_installs():
    """Group shared and per-agent entries by the directory they resolve to."""
    installs = {}
    for scope, root in (("shared", SHARED_ROOT),) + AGENT_ROOTS:
        for name, _full, real, is_link in _skill_dirs(root):
            path_key = os.path.normcase(real)
            if path_key not in installs:
                installs[path_key] = {
                    "key": plan_fingerprint(path_key), "name": name, "path": real,
                    "shared_names": [], "agent_modes": {}, "version": _read_local_skill_version(real),
                }
            rec = installs[path_key]
            if scope == "shared":
                rec["shared_names"].append(name)
            elif rec["agent_modes"].get(scope) != "separate":
                rec["agent_modes"][scope] = _link_mode(real, bool(rec["shared_names"])) if is_link else "separate"
    return installs.values()


def _install_layout(rec):
    """(install_mode, primary, linked agents, separate agents) for one skill."""
    linked, separate, link_target = [], [], None
    for agent, mode in sorted(rec["agent_modes"].items()):
        if mode == "separate":
            separate.append(agent)
            continue
        linked.append(agent)
        target = "shared" if mode == "shared" else mode.split(":", 1)[1]
        if target != "external":  # an outside folder has no name to show as primary
            link_target = link_target or target

    if not rec["agent_modes"]:
        return "shared_direct", "shared", linked, separate
    if linked and not separate:
        return ("shared_all" if len(linked) >= 3 else "shared", link_target, linked, separate)
    if separate and not linked:
        return ("separate", separate[0] if len(separate) == 1 else None, linked, separate)
    return "mixed", link_target or separate[0], linked, separate


def _upstream(rec, lock):
    """(GitHub repo slug, path of SKILL.md in it, folder hash) from the lock file or a git clone."""
    repo = skill_path = folder_hash = None
    if lock:
        repo = github_slug(lock.get("source") or lock.get("sourceUrl") or "")
        skill_path = lock.get("skillPath") or None
        folder_hash = lock.get("skillFolderHash") or None
    return repo or github_slug(git_origin_url(rec["path"])), skill_path, folder_hash


def _resolve_skill_updater(lock_name, path):
    """(strategy, argv) for updating one standalone skill."""
    run_py = os.path.join(path, "run.py")
    if os.path.isfile(run_py) and os.path.isfile(os.path.join(path, "skill_update.py")):
        return "self_update", [sys.executable, run_py, "--update-skill"]
    if is_safe_arg(lock_name):
        args = cli_argv("npx", "-y", "skills", "update", lock_name, "-g", "-y")
        if args:
            return "npx_skills", args
    return None, None


def _skill_record(rec, lock_map):
    """Apply a name-only lock entry to the matching shared installation and its links."""
    lock_name = next((name for name in rec["shared_names"]
                      if isinstance(lock_map.get(name), dict) and lock_map[name]), None)
    lock = lock_map.get(lock_name)
    repo, skill_path, folder_hash = _upstream(rec, lock)
    install_mode, primary, linked, separate = _install_layout(rec)
    direct = [a for a in SHARED_DIRECT_AGENTS if a not in rec["agent_modes"]] if rec["shared_names"] else []
    strategy, args = _resolve_skill_updater(lock_name, rec["path"]) if repo else (None, None)
    lock_source = (lock.get("source"), lock.get("sourceUrl"), lock.get("sourceType")) if lock else None
    fingerprint = plan_fingerprint(
        rec["key"], rec["version"], lock_name, lock_source, repo, skill_path, folder_hash,
        rec["agent_modes"], strategy, args, HOME,
    ) if args else None
    return {
        "key": rec["key"],
        "name": lock_name or rec["name"],
        "path": rec["path"],
        "agents": sorted(set(rec["agent_modes"]) | set(direct)),
        "agent_modes": rec["agent_modes"],
        "primary": primary,
        "linked_agents": linked,
        "direct_agents": direct,
        "separate_agents": separate,
        "install_mode": install_mode,
        "in_shared": bool(rec["shared_names"]),
        "version": rec["version"],
        "latest_version": None,
        "folder_hash": folder_hash,
        "remote_hash": None,
        "update_status": "unknown" if repo else "local",
        "origin": "github" if repo else "local",
        "repo": repo,
        "repo_url": f"https://github.com/{repo}" if repo else None,
        "skill_path": skill_path,
        "upstream_plugins": [],
        "has_upstream_plugin": False,
        "updatable": bool(args),
        "update_strategy": strategy,
        "update_argv": args,
        "command_preview": format_command(args) if args else "",
        "plan_fingerprint": fingerprint,
    }


# ---------------------------------------------------------------------------
# Remote checks (read-only)
# ---------------------------------------------------------------------------

def _parallel(func, items, max_workers=8):
    if not items:
        return []
    with ThreadPoolExecutor(max_workers=min(max_workers, len(items))) as pool:
        return list(pool.map(func, items))


def _marketplace_plugin_roots(client, repo):
    """Unique relative plugin directories declared in root marketplace manifests."""
    roots = []
    seen = set()
    for manifest in MARKETPLACE_MANIFESTS:
        if not client.exists(repo, manifest):
            continue
        data, _ = client.fetch_json(repo, manifest)
        for entry in (data.get("plugins") if isinstance(data, dict) else None) or ():
            if not isinstance(entry, dict):
                continue
            src = entry.get("source")
            raw = src if isinstance(src, str) else (src.get("path") if isinstance(src, dict) else None)
            if not isinstance(raw, str) or "://" in raw:
                continue
            rel = raw.strip()
            while rel.startswith("./"):
                rel = rel[2:]
            rel = rel.strip("/")
            if not rel or rel == "." or ".." in rel.split("/") or rel in seen:
                continue
            seen.add(rel)
            roots.append(rel)
    return roots


def _detect_upstream_plugins(client, repo):
    """Platforms ('claude', 'codex', 'agy') for which `repo` ships a plugin."""
    found = {
        platform for platform, paths in UPSTREAM_PLUGIN_FILES
        if any(client.exists(repo, rel) for rel in paths)
    }
    missing = [pair for pair in NESTED_PLUGIN_FILES if pair[0] not in found]
    if missing:
        roots = _marketplace_plugin_roots(client, repo)
        for platform, paths in missing:
            if any(client.exists(repo, "%s/%s" % (root, rel)) for root in roots for rel in paths):
                found.add(platform)
    return [platform for platform, _ in UPSTREAM_PLUGIN_FILES if platform in found]


def _attach_upstream_plugins(client, skills):
    repos = sorted({s["repo"] for s in skills})
    found = dict(zip(repos, _parallel(lambda slug: _detect_upstream_plugins(client, slug), repos)))
    for s in skills:
        s["upstream_plugins"] = found.get(s["repo"]) or []
        s["has_upstream_plugin"] = bool(s["upstream_plugins"])


def _check_skill_versions(client, skills):
    """Compare the local SKILL.md `version:` against the upstream one."""
    def check(skill):
        latest = _parse_skill_version(client.fetch_text(skill["repo"], skill["skill_path"]))
        if latest:
            skill["latest_version"] = latest
            skill["update_status"] = compare_versions(skill["version"], latest)[0] or "tracked"

    _parallel(check, [s for s in skills if s.get("skill_path") and s.get("version")])


def _apply_folder_hashes(targets, trees):
    """Compare recorded folder hashes even if the upstream version has stayed the same."""
    for s in targets:
        folder_rel = os.path.dirname(s["skill_path"].strip("/")).strip("/")
        remote_sha = trees.get(s["repo"], {}).get(folder_rel)
        if remote_sha:
            s["remote_hash"] = remote_sha
            if remote_sha != s["folder_hash"]:
                s["update_status"] = "update_available"
            elif s["update_status"] == "unknown":
                s["update_status"] = "up_to_date"


def _check_remote(skills):
    hash_targets = [s for s in skills if s.get("skill_path") and s.get("folder_hash")]
    hash_repos = sorted({s["repo"] for s in hash_targets})
    with GitHubRawClient(timeout=REMOTE_TIMEOUT) as client, ThreadPoolExecutor(max_workers=3) as pool:
        upstream_fut = pool.submit(_attach_upstream_plugins, client, skills)
        versions_fut = pool.submit(_check_skill_versions, client, skills)
        trees_fut = (
            pool.submit(
                lambda: dict(zip(hash_repos, _parallel(lambda slug: repo_dir_shas(slug, REMOTE_TIMEOUT), hash_repos, 6)))
            )
            if hash_repos
            else None
        )
        upstream_fut.result()
        versions_fut.result()
        if trees_fut is not None:
            _apply_folder_hashes(hash_targets, trees_fut.result())
    for s in skills:
        if s["update_status"] == "unknown":
            s["update_status"] = "tracked"


def scan_standalone_skills(check_remote=True):
    """Scan standalone skills across shared and agent skill folders (strictly read-only)."""
    lock_map = _load_skill_lock()
    records = [_skill_record(rec, lock_map) for rec in _collect_installs()]
    tracked = [s for s in records if s["repo"]]
    if check_remote:
        _check_remote(tracked)
    # Show independent copies of tracked skills without borrowing their source or version.
    tracked_names = {s["name"] for s in tracked}
    skills = [s for s in records if s["name"] in tracked_names]
    skills.sort(key=lambda s: (
        STATUS_RANK.get(s["update_status"], 9),
        0 if s["has_upstream_plugin"] else 1,
        str(s["name"]).lower(),
        s["key"],
    ))
    return {"skills": skills}


# ---------------------------------------------------------------------------
# Updates (user-confirmed only)
# ---------------------------------------------------------------------------

def _update_one(skill, on_line):
    on_line(f"updating {skill['name']}")
    return run_cmd(skill["update_argv"], UPDATE_TIMEOUT, cwd=HOME, on_line=on_line)


def run_skill_updates(keys, on_line=lambda line: None, *, fingerprints=None):
    """Run native updates for selected standalone skills and re-scan actual versions."""
    unique = list(dict.fromkeys(k for k in (keys or []) if isinstance(k, str) and k))
    if not unique:
        return {"ok": False, "error": "no skills selected", "results": [],
                "skills": scan_standalone_skills(check_remote=True)}

    on_line("reading standalone skills")
    before = {s["key"]: s for s in scan_standalone_skills(check_remote=False)["skills"]}
    fingerprints = fingerprints if isinstance(fingerprints, dict) else {}
    for key in unique:
        skill = before.get(key) or {}
        fingerprint = skill.get("plan_fingerprint")
        if not fingerprint or fingerprints.get(key) != fingerprint:
            return {"ok": False, "results": [],
                    "error": f"Update plan for {skill.get('name') or 'the selected skill'} changed. Review it and confirm again."}

    outcomes = []
    for key in unique:
        skill = before[key]
        try:
            result = _update_one(skill, on_line)
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "error": str(exc) or type(exc).__name__}
        version = skill.get("version") or "?"
        outcomes.append({
            "key": key,
            "name": skill["name"],
            "ok": bool(result.get("ok")),
            "before_version": version,
            "after_version": version,
            "changed": False,
            "error": result.get("error", ""),
            "output": result.get("output", ""),
        })

    try:
        on_line("re-scanning standalone skills")
        after_snap = scan_standalone_skills(check_remote=True)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "results": outcomes, "error": str(exc) or type(exc).__name__}
    after_map = {s["key"]: s for s in after_snap["skills"]}
    for item in outcomes:
        fresh = after_map.get(item["key"])
        if fresh:
            item["after_version"] = fresh.get("version") or "?"
            item["changed"] = item["before_version"] != item["after_version"]
    return {"ok": all(item["ok"] for item in outcomes), "results": outcomes, "skills": after_snap}
