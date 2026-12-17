"""Shared process helpers: find agent CLIs, run them with a hard deadline, and stop
whole process trees so Windows `cmd /c` shims never leave children running.

Standard library only.
"""
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import threading

HOME = os.path.expanduser("~")
# Both CLIs let the user move their home directory; the installers honour these variables.
CLAUDE_DIR = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(HOME, ".claude")
CODEX_DIR = os.environ.get("CODEX_HOME") or os.path.join(HOME, ".codex")
GEMINI_CONFIG_DIR = os.path.join(HOME, ".gemini", "config")
AGENTS_DIR = os.path.join(HOME, ".agents")

# Tool CLIs agents call (id -> display name), shared by run.py and html_report.py.
TOOL_NAMES = {
    "twg": "Teamwork Graph (twg)",
    "gh": "GitHub CLI (gh)",
    "ntn": "Notion CLI (ntn)",
    "playwright-cli": "Playwright CLI",
    "gk": "GitKraken CLI (gk)",
}

_SHIM = (".cmd", ".bat")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# Values spliced into a CLI command line. `cmd /c` re-parses its arguments, so `&`, `|`,
# `^`, quotes or spaces in a plugin id could run another command on Windows.
SAFE_ARG = re.compile(r"^[A-Za-z0-9@._:/-]+$")


def is_safe_arg(value):
    """True when `value` can go on a command line as one plain argument (not an option)."""
    text = str(value or "")
    return bool(SAFE_ARG.fullmatch(text)) and not text.startswith("-")


def validate_arg(value, label="argument"):
    """Return `value` as a string, or raise ValueError naming what was unsafe."""
    text = str(value or "")
    if not is_safe_arg(text):
        raise ValueError("unsafe %s: %r" % (label, text))
    return text


def agy_cli_path(home=None):
    """Return ~/.gemini/bin/agy(.exe) if present, else None.

    Never resolves `agy` from PATH because the Antigravity IDE installs an editor
    launcher with the same name, and running that opens a window.
    """
    cli = os.path.join(home or HOME, ".gemini", "bin", "agy.exe" if os.name == "nt" else "agy")
    return cli if os.path.isfile(cli) else None


def which_argv(name, *args):
    """Argument list that launches `name` from PATH on this OS, or None if not installed."""
    path = shutil.which(name)
    if not path:
        return None
    if os.name == "nt" and os.path.splitext(path)[1].lower() in _SHIM:
        return ["cmd", "/c", path, *args]
    return [path, *args]


def cli_argv(agent, *args):
    """Argument list for an agent CLI (`claude`, `codex`, `agy`, `npx`, ...), or None."""
    if agent == "agy":
        cli = agy_cli_path()
        return [cli, *args] if cli else None
    return which_argv(agent, *args)


def format_command(args):
    """Readable one-line form of an argv list, quoting arguments that contain spaces."""
    return " ".join('"%s"' % a if " " in str(a) else str(a) for a in args)


def plan_fingerprint(*parts):
    """Digest the arguments and installation details approved in the report."""
    encoded = json.dumps(parts, sort_keys=True).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def child_env(extra_env=None):
    """Environment for a child CLI. On Windows, System32 goes first so its own tools
    (tar, taskkill) win over same-named ones on PATH, e.g. Git's GNU tar."""
    env = dict(os.environ, **(extra_env or {}))
    if os.name == "nt":
        system32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        env["PATH"] = system32 + os.pathsep + env.get("PATH", "")
    return env


def stop_tree(proc):
    """Stop a child started by `_popen` and every process under it."""
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:  # ProcessLookupError (already gone) or PermissionError
            pass
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        pass


def _popen(args, extra_env=None, cwd=None, **kwargs):
    """Start a child in its own process group (POSIX) so stop_tree can end all of it."""
    if os.name != "nt":
        kwargs["start_new_session"] = True
    return subprocess.Popen(args, stdin=subprocess.DEVNULL, env=child_env(extra_env),
                            cwd=cwd, **kwargs)


def _last_line(text, fallback):
    lines = (text or "").strip().splitlines()
    return lines[-1] if lines else fallback


def run_text(args, timeout, extra_env=None):
    """Run a command and return its stdout; raise RuntimeError on failure or timeout."""
    proc = _popen(args, extra_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        stop_tree(proc)
        try:
            proc.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            # Windows communicate readers close their own pipes at EOF. Closing here
            # can block on a reader if a descendant still holds a pipe open.
            if os.name != "nt":
                proc.stdout.close()
                proc.stderr.close()
        raise RuntimeError("timed out after %ds" % timeout)
    if proc.returncode != 0:
        err_text = err.decode("utf-8", errors="replace")
        raise RuntimeError(_last_line(err_text, "exit %d" % proc.returncode))
    return out.decode("utf-8", errors="replace")


def run_json(args, timeout, extra_env=None):
    """Run a command that prints JSON; [] when it prints nothing."""
    out = run_text(args, timeout, extra_env).strip()
    return json.loads(out) if out else []


def run_cmd(args, timeout, extra_env=None, cwd=None, on_line=lambda line: None):
    """Run an updater, streaming each output line to on_line.

    Returns {"ok": True, "output": last line} or {"ok": False, "error": reason}.
    """
    proc = _popen(args, extra_env, cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                  encoding="utf-8", errors="replace")
    timed_out = threading.Event()

    def give_up():
        timed_out.set()
        stop_tree(proc)

    timer = threading.Timer(timeout, give_up)
    timer.start()
    last = ""
    try:
        # Text mode splits on "\r" too, so installers' redrawn progress lines arrive one by one.
        for line in proc.stdout:
            line = ANSI.sub("", line).strip()
            if line:
                last = line[:300]
                on_line(last)
        proc.wait()
    except BaseException:
        timer.cancel()
        timer.join()
        if not timed_out.is_set():
            stop_tree(proc)
        raise
    finally:
        timer.cancel()
        proc.stdout.close()
    if timed_out.is_set():
        return {"ok": False, "error": "timed out after %ds" % timeout}
    if proc.returncode:
        return {"ok": False, "error": last or "exit %d" % proc.returncode}
    return {"ok": True, "output": last}
