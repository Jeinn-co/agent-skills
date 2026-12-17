"""Shared GitHub and version helpers: parse repo URLs, compare versions, and read files
from raw.githubusercontent.com over keep-alive connections.

Standard library only. Every call here is read-only.
"""
import gzip
import http.client
import json
import os
import re
import ssl
import threading
import urllib.parse
import zlib

GITHUB_RE = re.compile(
    r"^(?:https?://github\.com/|git@github\.com:)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?(?:/.*)?$"
)
SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
SEMVER_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_SSL_CTX = ssl.create_default_context()
_HEADERS = {"User-Agent": "ai-cli-version", "Accept-Encoding": "gzip"}
# Network failures, plus a truncated or corrupt gzip body.
_FETCH_ERRORS = (http.client.HTTPException, OSError, EOFError, zlib.error)


def _strip_git_plus(value):
    if not isinstance(value, str):
        return ""
    raw = value.strip()
    return raw[4:] if raw.startswith("git+https://github.com/") else raw


def github_slug(value):
    """'owner/repo' from a GitHub URL or an 'owner/repo' slug, else None."""
    raw = _strip_git_plus(value)
    if not raw:
        return None
    m = GITHUB_RE.match(raw)
    if m:
        return m.group(1)
    if SLUG_RE.match(raw):
        return raw[:-4] if raw.endswith(".git") else raw
    return None


def normalize_github_url(value):
    """Canonical https://github.com/... URL if `value` is a GitHub URL, else None."""
    raw = _strip_git_plus(value)
    if raw.startswith("git@github.com:"):
        raw = "https://github.com/" + raw[len("git@github.com:"):]
    if not raw or not GITHUB_RE.match(raw):
        return None
    return raw[:-4] if raw.endswith(".git") else raw


def short_repo(url):
    """'owner/repo' for GitHub URLs; any other URL without its scheme and .git suffix."""
    if not url:
        return ""
    m = GITHUB_RE.match(url.strip())
    if m:
        return m.group(1)
    cleaned = re.sub(r"^https?://", "", url.strip())
    return cleaned[:-4] if cleaned.endswith(".git") else cleaned


def git_origin_url(folder):
    """The `origin` remote URL when `folder` itself is a git clone, else None."""
    if not folder or not os.path.isdir(os.path.join(folder, ".git")):
        return None
    try:
        with open(os.path.join(folder, ".git", "config"), encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None
    in_origin = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            in_origin = stripped.lower() == '[remote "origin"]'
        elif in_origin and stripped.lower().startswith("url"):
            return stripped.partition("=")[2].strip() or None
    return None


def parse_semver(text):
    m = SEMVER_RE.search(str(text or ""))
    return tuple(int(g) for g in m.groups()) if m else None


def compare_versions(installed, latest):
    """Compare installed vs latest version.

    Returns (update_status, version_jump) where:
      update_status in ("update_available", "up_to_date", None when latest is unknown)
      version_jump in ("major", "minor", "patch", "other", None)
    """
    if not latest or latest == "?":
        return None, None
    inst_s = str(installed or "").strip()
    lat_s = str(latest).strip()
    if inst_s == lat_s:
        return "up_to_date", None
    iv = parse_semver(inst_s)
    lv = parse_semver(lat_s)
    if not (iv and lv):
        return "update_available", "other"
    if lv <= iv:
        return "up_to_date", None
    if lv[0] > iv[0]:
        return "update_available", "major"
    if lv[1] > iv[1]:
        return "update_available", "minor"
    return "update_available", "patch"


class GitHubRawClient:
    """Thread-safe raw.githubusercontent.com reader with one keep-alive HTTPS
    connection per thread and a per-instance cache (create one per refresh)."""

    HOST = "raw.githubusercontent.com"

    def __init__(self, timeout=8):
        self._timeout = timeout
        self._lock = threading.Lock()
        self._cache = {}
        self._inflight = {}
        self._conns = []
        self._local = threading.local()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def close(self):
        with self._lock:
            conns, self._conns = self._conns, []
        for conn in conns:
            try:
                conn.close()
            except OSError:
                pass

    def _conn(self):
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = http.client.HTTPSConnection(self.HOST, timeout=self._timeout, context=_SSL_CTX)
            self._local.conn = conn
            with self._lock:
                self._conns.append(conn)
        return conn

    def _reset_conn(self):
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass
            with self._lock:
                if conn in self._conns:
                    self._conns.remove(conn)
            self._local.conn = None

    def _request(self, method, path):
        """(status, body bytes); status 0 when the network failed twice."""
        for _ in range(2):  # a kept-alive connection the server closed fails once
            try:
                conn = self._conn()
                conn.request(method, path, headers={**_HEADERS, "Connection": "keep-alive"})
                resp = conn.getresponse()
                body = resp.read()
                if resp.getheader("Content-Encoding") == "gzip" and body:
                    body = gzip.decompress(body)
                return resp.status, body
            except _FETCH_ERRORS:
                self._reset_conn()
        return 0, b""

    def _cached(self, method, repo, rel_path, ref):
        path = urllib.parse.quote("/%s/%s/%s" % (repo, ref or "HEAD", rel_path.lstrip("/")))
        key = (method, path)
        while True:
            with self._lock:
                if key in self._cache:
                    return self._cache[key]
                wait = self._inflight.get(key)
                if wait is None:
                    wait = threading.Event()
                    self._inflight[key] = wait
                    owner = True
                else:
                    owner = False
            if not owner:
                wait.wait()
                continue
            try:
                result = self._request(method, path)
                with self._lock:
                    self._cache[key] = result
                return result
            finally:
                with self._lock:
                    self._inflight.pop(key, None)
                wait.set()

    def exists(self, repo, rel_path, ref="HEAD"):
        return self._cached("HEAD", repo, rel_path, ref)[0] == 200

    def fetch_text(self, repo, rel_path, ref="HEAD"):
        status, body = self._cached("GET", repo, rel_path, ref)
        return body.decode("utf-8", errors="replace") if status == 200 else None

    def fetch_json(self, repo, rel_path, ref="HEAD"):
        """(data, error). A missing file is (None, None): absence is not an error."""
        status, body = self._cached("GET", repo, rel_path, ref)
        if status == 404:
            return None, None
        if status == 0:
            return None, "network error"
        if status != 200:
            return None, "HTTP %d" % status
        try:
            return json.loads(body.decode("utf-8", errors="replace")), None
        except ValueError:
            return None, "invalid JSON in %s" % rel_path


def repo_dir_shas(slug, timeout=5):
    """{folder path: tree sha} for every folder in `slug`'s default branch, {} on failure."""
    conn = http.client.HTTPSConnection("api.github.com", timeout=timeout, context=_SSL_CTX)
    try:
        conn.request("GET", "/repos/%s/git/trees/HEAD?recursive=1" % urllib.parse.quote(slug),
                     headers={**_HEADERS, "Accept": "application/vnd.github+json"})
        resp = conn.getresponse()
        body = resp.read()
        if resp.status != 200:
            return {}
        if resp.getheader("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        data = json.loads(body.decode("utf-8", errors="replace"))
    except _FETCH_ERRORS + (ValueError,):
        return {}
    finally:
        conn.close()
    tree = data.get("tree") if isinstance(data, dict) else None
    shas = {
        item["path"]: item["sha"]
        for item in (tree if isinstance(tree, list) else [])
        if isinstance(item, dict) and item.get("type") == "tree" and item.get("path") and item.get("sha")
    }
    if isinstance(data, dict) and data.get("sha"):
        shas[""] = data["sha"]
    return shas
