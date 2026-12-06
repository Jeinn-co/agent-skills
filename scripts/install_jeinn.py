#!/usr/bin/env python3
"""Install or refresh Jeinn in the agent CLIs available on this computer."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


REPOSITORY = "Jeinn-co/agent-skills"
URL = f"https://github.com/{REPOSITORY}"
MARKETPLACE = "jeinn"
PLUGIN = "jeinn@jeinn"


def run(executable, cwd, *args, capture=False):
    command = [executable, *args]
    if os.name == "nt" and Path(executable).suffix.lower() in (".cmd", ".bat"):
        command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", *command]
    result = subprocess.run(
        command, cwd=cwd, check=True, capture_output=capture, encoding="utf-8",
        errors="replace",
    )
    return json.loads(result.stdout) if capture else None


def prepare_marketplace(executable, cwd, host):
    listed = run(executable, cwd, "plugin", "marketplace", "list", "--json", capture=True)
    entries = listed["marketplaces"] if host == "codex" else listed
    existing = next((entry for entry in entries if entry.get("name") == MARKETPLACE), None)
    if existing is None:
        run(executable, cwd, "plugin", "marketplace", "add", REPOSITORY)
        return

    if host == "codex":
        source = existing.get("marketplaceSource", {}).get("source", "")
        action = "upgrade"
    else:
        source = existing.get("repo") or existing.get("url") or ""
        action = "update"
    slug = REPOSITORY.lower()
    allowed = {slug, URL.lower(), f"git@github.com:{slug}", f"ssh://git@github.com/{slug}"}
    if source.lower().rstrip("/").removesuffix(".git") not in allowed:
        raise RuntimeError("The existing jeinn marketplace points to a different source.")
    run(executable, cwd, "plugin", "marketplace", action, MARKETPLACE)


def install(executable, cwd, host):
    if host == "agy":
        run(executable, cwd, "plugin", "install", URL)
        return

    prepare_marketplace(executable, cwd, host)
    if host == "codex":
        run(executable, cwd, "plugin", "add", PLUGIN)
    else:
        plugins = run(executable, cwd, "plugin", "list", "--json", capture=True)
        installed = any(p.get("id") == PLUGIN and p.get("scope") == "user" for p in plugins)
        action = "update" if installed else "install"
        run(executable, cwd, "plugin", action, PLUGIN, "--scope", "user")


def main():
    failed = False
    with tempfile.TemporaryDirectory(prefix="jeinn-install-") as cwd:
        for executable_name, label in (
            ("codex", "Codex"), ("claude", "Claude Code"), ("agy", "Antigravity")
        ):
            executable = shutil.which(executable_name)
            if executable is None:
                print(f"Skipped {label}: {executable_name} was not found on PATH.", flush=True)
                continue
            print(f"Installing or updating Jeinn for {label}...", flush=True)
            try:
                install(executable, cwd, executable_name)
            except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError) as exc:
                failed = True
                detail = (getattr(exc, "stderr", None) or str(exc)).strip()
                print(f"Could not install Jeinn for {label}: {detail}", flush=True)
            else:
                print(f"Jeinn is ready for {label}.", flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
