#!/usr/bin/env python3
"""Install or refresh Jeinn in the agent CLIs available on this computer."""

import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import urllib.request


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


def install(executable, cwd, host, package):
    if host == "agy":
        run(executable, cwd, "plugin", "install", str(package))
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
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--agent", choices=("codex", "claude", "agy"),
                        help="install the plugin entry in just this agent")
    target.add_argument("--runtime-only", action="store_true",
                        help="refresh the shared skills without reinstalling plugin entries")
    args = parser.parse_args()
    failed = False
    with tempfile.TemporaryDirectory(prefix="jeinn-install-") as cwd:
        try:
            bootstrap = Path(__file__).resolve().parent.parent / "plugins" / "jeinn" / "prepare.py"
            if Path(__file__).resolve().parent.name != "scripts" or not bootstrap.is_file():
                bootstrap = Path(cwd) / "prepare.py"
                url = f"https://raw.githubusercontent.com/{REPOSITORY}/main/plugins/jeinn/prepare.py"
                with urllib.request.urlopen(url, timeout=12) as response:
                    data = response.read(131073)
                if len(data) > 131072:
                    raise ValueError("Jeinn bootstrap exceeds 128 KiB")
                bootstrap.write_bytes(data)
            bootstrap_api = runpy.run_path(str(bootstrap))
            runtime = bootstrap_api["prepare"](force=True)
        except Exception as exc:
            parser.exit(1, f"Could not prepare the shared Jeinn runtime: {exc}\n")
        print(f"Shared Jeinn runtime: {runtime}", flush=True)
        if args.runtime_only:
            return 0
        package = runtime / "plugins" / "jeinn"
        for executable_name, label in (
            ("codex", "Codex"), ("claude", "Claude Code"), ("agy", "Antigravity")
        ):
            if args.agent and args.agent != executable_name:
                continue
            executable = shutil.which(executable_name)
            if executable is None:
                print(f"Skipped {label}: {executable_name} was not found on PATH.", flush=True)
                continue
            print(f"Installing or updating Jeinn for {label}...", flush=True)
            try:
                install(executable, cwd, executable_name, package)
            except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError) as exc:
                failed = True
                detail = (getattr(exc, "stderr", None) or str(exc)).strip()
                print(f"Could not install Jeinn for {label}: {detail}", flush=True)
            else:
                print(f"Jeinn is ready for {label}.", flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
