"""Resolve the single Jeinn runtime used by every installed plugin entry."""

import argparse
from contextlib import closing
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import urllib.request
import zipfile


REPOSITORY = "Jeinn-co/agent-skills"
MANIFEST = f"https://raw.githubusercontent.com/{REPOSITORY}/main/plugin.json"
ARCHIVE = f"https://codeload.github.com/{REPOSITORY}/zip/refs/heads/main"
SKILLS = ("ai-usage", "ai-cli-version", "s-agent", "cclean")
REQUIRED = (
    "skills/ai-usage/run.py",
    "skills/ai-cli-version/run.py",
    "skills/ai-cli-version/skill_runtime.py",
    "skills/s-agent/scripts/sync_roles.py",
    *(f"skills/{name}/SKILL.md" for name in SKILLS),
    "plugins/jeinn/plugin.json",
    "plugins/jeinn/.claude-plugin/plugin.json",
    "plugins/jeinn/.antigravity-plugin/plugin.json",
    "plugins/jeinn/prepare.py",
    *(f"plugins/jeinn/skills/{name}/SKILL.md" for name in SKILLS),
)
MAX_BYTES = 64 * 1024 * 1024
CHECK_INTERVAL = 300


def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": "jeinn-runtime"})
    with urllib.request.urlopen(request, timeout=12) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Jeinn download exceeds 64 MiB")
    return data


def version(data):
    if (not isinstance(data, dict) or data.get("name") != "jeinn"
            or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", str(data.get("version", "")))):
        raise ValueError("invalid Jeinn release manifest")
    return tuple(map(int, data["version"].split(".")))


def installed_version(folder):
    return version(json.loads((folder / "plugin.json").read_text(encoding="utf-8")))


def stage_runtime(stage):
    with zipfile.ZipFile(io.BytesIO(download(ARCHIVE))) as archive:
        expanded = 0
        for member in archive.infolist():
            prefix = "agent-skills-main/"
            if not member.filename.startswith(prefix):
                continue
            path = PurePosixPath(member.filename[len(prefix):])
            parts = path.parts
            if (path != PurePosixPath("plugin.json")
                    and not (len(parts) >= 2 and parts[0] == "skills" and parts[1] in SKILLS)
                    and parts[:2] != ("plugins", "jeinn")):
                continue
            mode = member.external_attr >> 16
            if (".." in parts or path.is_absolute() or "\\" in str(path) or ":" in str(path)
                    or stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)):
                raise ValueError("unsafe Jeinn archive entry")
            if member.is_dir():
                continue
            expanded += member.file_size
            if expanded > MAX_BYTES:
                raise ValueError("expanded Jeinn runtime exceeds 64 MiB")
            target = stage.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(member))
            if mode & 0o777:
                target.chmod(mode & 0o777)
    candidate = installed_version(stage)
    package = stage / "plugins" / "jeinn"
    if not all((stage / path).is_file() for path in REQUIRED):
        raise ValueError("Jeinn release is incomplete")
    entry_version = installed_version(package)
    if any(installed_version(package / host) != entry_version for host in (
        ".claude-plugin", ".antigravity-plugin"
    )):
        raise ValueError("Jeinn plugin entry versions do not agree")
    return candidate


def replace_runtime(runtime, wanted):
    with tempfile.TemporaryDirectory(prefix="jeinn-stage-", dir=runtime.parent) as work:
        stage = Path(work) / "runtime"
        stage.mkdir()
        if stage_runtime(stage) < wanted:
            raise ValueError("downloaded Jeinn release is older than its manifest")
        previous = runtime.with_name("runtime-previous")
        if runtime.exists():
            os.replace(runtime, previous)
        try:
            os.replace(stage, runtime)
        except OSError:
            if previous.exists():
                os.replace(previous, runtime)
            raise
        if previous.exists():
            shutil.rmtree(previous, ignore_errors=True)


def reconnect_reports(runtime):
    checker = runtime / "skills" / "ai-cli-version"
    api = runpy.run_path(str(checker / "skill_runtime.py"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for name, port in (("ai-usage", 47821), ("ai-cli-version", 47822)):
        try:
            with opener.open(f"http://127.0.0.1:{port}/ping", timeout=0.5) as response:
                holding = response.read(4096)
            folder = runtime / "skills" / name
            identity = api["server_identity"](name, api["skill_version"](folder), folder)
            if holding != identity and api["server_owned_by"](holding, folder):
                api["spawn_report_server"](folder / "run.py")
        except (OSError, ValueError):
            continue


def prepare(*, force=False):
    root = Path.home() / ".agents" / "jeinn"
    root.mkdir(parents=True, exist_ok=True)
    runtime = root / "runtime"
    updated = False
    with closing(sqlite3.connect(root / "updates.sqlite", timeout=45)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS check_time (checked REAL)")
        previous = runtime.with_name("runtime-previous")
        if previous.exists():
            if not runtime.exists():
                os.replace(previous, runtime)
            else:
                shutil.rmtree(previous, ignore_errors=True)
        current = None
        if all((runtime / path).is_file() for path in REQUIRED):
            try:
                current = installed_version(runtime)
            except (OSError, ValueError):
                pass
        last_check = db.execute("SELECT checked FROM check_time").fetchone()
        if current and not force and last_check and time.time() - last_check[0] < CHECK_INTERVAL:
            return runtime
        try:
            latest = version(json.loads(download(MANIFEST)))
            if current is None or latest > current:
                replace_runtime(runtime, latest)
                updated = True
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            if current is None or force:
                raise
            print(f"Could not check Jeinn updates; using the shared local runtime: {exc}", file=sys.stderr)
        db.execute("DELETE FROM check_time")
        db.execute("INSERT INTO check_time VALUES (?)", (time.time(),))
    if updated:
        reconnect_reports(runtime)
    return runtime


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill", choices=SKILLS)
    args = parser.parse_args()
    try:
        print(prepare() / "skills" / args.skill)
    except (OSError, ValueError, sqlite3.Error, zipfile.BadZipFile) as exc:
        parser.exit(1, f"Could not prepare the shared Jeinn runtime: {exc}\n")


if __name__ == "__main__":
    main()
