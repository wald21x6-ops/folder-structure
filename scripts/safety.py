"""Shared guards. A project being checked may be someone else's, so nothing in it is trusted."""
import os
import re
import subprocess

SECRET = re.compile(r"^(\.env.*|.*\.env|.*\.(pem|key|p12|pfx|ppk)|id_(rsa|dsa|ecdsa|ed25519).*|credentials(\.json)?|"
                    r"\.(npmrc|netrc|pgpass|git-credentials))$", re.I)
FORBIDDEN = {".git", "node_modules", ".venv", "venv"}
# Other spellings Windows accepts for the same file: "name.", "name ", "GIT~1", "name::$DATA".
ALIAS = re.compile(r"[. ]$|~\d+(\.|$)|:")


def is_link(path):
    """A symlink, or a Windows junction, which Python does not count as a link."""
    try:
        return os.path.islink(path) or getattr(os.lstat(path), "st_reparse_tag", 0) == 0xA0000003
    except OSError:
        return False


def is_secret(path):
    """Judged by name only, including where a link really leads."""
    return any(SECRET.match(os.path.basename(p)) for p in (path, os.path.realpath(path)))


def contained(root, path):
    """True if path, with links resolved, is inside root."""
    base = os.path.normcase(os.path.realpath(root)).rstrip(os.sep) + os.sep
    return os.path.normcase(os.path.realpath(path)).startswith(base)


def readable(root, path):
    """Safe to open: a normal file inside the project that is not a key file."""
    return os.path.isfile(path) and contained(root, path) and not is_secret(path)


def bad_parts(root, rel):
    """Why a relative path is not allowed, or None. Checks what is written and what it resolves to."""
    parts = rel.replace("\\", "/").strip("/").split("/")
    if ".." in parts:
        return "must stay inside the project"
    if any(ALIAS.search(p) for p in parts if p != "."):
        return "uses a name that Windows can read as a different file"
    real = os.path.relpath(os.path.realpath(os.path.join(root, rel)), os.path.realpath(root))
    if {p.lower() for p in parts + real.replace("\\", "/").split("/")} & FORBIDDEN:
        return "do not touch git or installed packages"
    return None


def git(root, *args):
    """Run a read-only git command, or return None. A repository's own settings can name programs for git to
    run, so those settings are read first (which runs nothing) and git is not used if any are present."""
    base = ["git", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}", "-c", "log.showSignature=false",
            "-c", "safe.bareRepository=explicit", "-C", root]
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"}

    def run(cmd):
        try:
            r = subprocess.run(base + cmd, capture_output=True, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                               errors="replace", timeout=25, env=env)
            return r.stdout if r.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None

    config = run(["config", "--list", "--includes", "--show-scope", "--name-only", "-z"])
    if config is None:
        return None
    fields = config.split("\0")
    for scope, name in zip(fields[::2], fields[1::2]):
        if scope in ("local", "worktree") and re.match(r"(core\.fsmonitor$|filter\.)", name, re.I):
            return None
    out = run(list(args))
    return None if out is None else out.strip()
