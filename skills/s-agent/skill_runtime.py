"""Read skill metadata and identify report servers without user configuration."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys


def metadata_version(text):
    frontmatter = re.match(r'\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)', text, re.S)
    metadata = re.search(r'^metadata:\s*\n((?:[ \t]+[^\n]*(?:\n|$))*)', frontmatter[1], re.M) if frontmatter else None
    version = re.search(r'^  version: "(\d+\.\d+\.\d+)"\s*$', metadata[1], re.M) if metadata else None
    if not version:
        raise ValueError('no metadata.version in SKILL.md')
    return version[1]


def skill_version(folder):
    return metadata_version((Path(folder) / 'SKILL.md').read_text(encoding='utf-8'))


def server_identity(name, version, folder):
    folder = Path(folder).resolve()
    files = [path for path in folder.glob('*.py') if not path.name.startswith('test_')]
    for directory in ('assets', 'templates', 'data', 'locales'):
        files.extend(path for path in (folder / directory).rglob('*') if path.is_file())
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(str(path.relative_to(folder)).encode('utf-8') + b'\0')
        digest.update(path.read_bytes() + b'\0')
    return ('%s %s %s\n%s' % (name, version, folder, digest.hexdigest()[:16])).encode('utf-8')


def report_token(identity):
    return hashlib.sha256(identity).hexdigest() if identity else None


def spawn_report_server(script):
    args = [sys.executable, str(script), '--serve', '--no-open']
    quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL, close_fds=True)
    if os.name == 'nt':
        # Keep a hidden console for CLI subprocesses and outlive the caller's job.
        subprocess.Popen(args, creationflags=0x08000000 | 0x01000000, **quiet)
    else:
        subprocess.Popen(args, start_new_session=True, **quiet)


def _cache_version(folder):
    version = folder.parent.parent.name
    if re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        return tuple(map(int, version.split('.')))
    return ()


def _plugin_cache_root(folder):
    if (len(folder.parents) >= 5 and folder.parent.name == 'skills'
            and folder.parents[4].parts[-2:] == ('plugins', 'cache')):
        return folder.parents[2]
    return None


def _report_source_revision(folder):
    if not (folder / 'run.py').is_file():
        return None
    version = skill_version(folder)
    digest = server_identity(folder.name, version, folder).rpartition(b'\n')[2]
    return version, digest


def report_source_state(folder):
    """Content of the running copy and its newest cached copy, when applicable."""
    folder = Path(folder).resolve()
    active = _report_source_revision(folder)
    root = _plugin_cache_root(folder)
    if root is None:
        return active, active, folder
    candidates = (p for p in root.glob(f'*/skills/{folder.name}')
                  if _cache_version(p) and (p / 'run.py').is_file())
    newest = max(candidates, key=_cache_version, default=folder)
    installed = active if newest == folder else _report_source_revision(newest)
    return active, installed, newest


def _legacy_jeinn_report(folder):
    home = Path.home()
    cache = _plugin_cache_root(folder)
    for variable, default in (("CLAUDE_CONFIG_DIR", ".claude"), ("CODEX_HOME", ".codex")):
        config = Path(os.environ.get(variable) or home / default).resolve()
        if cache == config / "plugins/cache/jeinn/jeinn":
            return True
    return folder.parent.parent == (home / ".gemini/config/plugins/jeinn").resolve()


def server_owned_by(holder, folder):
    fields = (holder or b'').partition(b'\n')[0].split(b' ', 2)
    if len(fields) != 3 or not fields[2]:
        return False
    folder = Path(folder).resolve()
    service, _, path = fields
    previous = Path(os.fsdecode(path))
    if previous == folder:
        return True
    if (service == folder.name.encode("utf-8")
            and previous.parts[-2:] == ("skills", folder.name)
            and folder == (Path.home() / ".agents/jeinn/runtime/skills" / folder.name).resolve()
            and _legacy_jeinn_report(previous)):
        return True
    root = _plugin_cache_root(folder)
    if (root is None or service != folder.name.encode('utf-8')
            or previous.parts[-2:] != ('skills', folder.name)
            or previous.parent.parent.parent != root):
        return False
    # The plugin keeps its cache root across upgrades, even when it moves the skill.
    before, after = _cache_version(previous), _cache_version(folder)
    return not previous.exists() or bool(before and after and before < after)
