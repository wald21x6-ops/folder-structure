"""Shared guards. A project being checked may be someone else's, so nothing in it is trusted."""
import os
import re
import subprocess

SECRET = re.compile(r"^(\.env.*|.*\.env|.*\.(pem|key|p12|pfx|ppk)|id_(rsa|dsa|ecdsa|ed25519).*|credentials(\.json)?|"
                    r"\.(npmrc|netrc|pgpass|git-credentials))$", re.I)
FORBIDDEN = {".git", "node_modules", ".venv", "venv"}
# Other spellings Windows accepts for the same file: "name.", "name ", "GIT~1", "name::$DATA".
ALIAS = re.compile(r"[. ]$|~\d+(\.|$)|:")
# Repository settings that cannot start a program or reach a network. Anything else means: do not run git there.
HARMLESS = re.compile(
    r"^(core\.(repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|symlinks|precomposeunicode|autocrlf|"
    r"eol|safecrlf|longpaths|quotepath|hookspath)|remote\..*\.(url|pushurl|fetch|gh-resolved|tagopt|prune)|"
    r"branch\..*|user\.(name|email|signingkey)|(commit|tag)\.gpgsign|init\.defaultbranch|(pull|push|gc)\.[a-z]+|"
    r"submodule\..*\.(url|active)|submodule\.active|extensions\.(worktreeconfig|objectformat|refstorage))$", re.I)


def is_link(path):
    """A symlink, or a Windows junction, which Python does not count as a link."""
    try:
        return os.path.islink(path) or getattr(os.lstat(path), "st_reparse_tag", 0) == 0xA0000003
    except (OSError, ValueError):
        return False


def is_network(path):
    """Touching a path like this can send the person's Windows login to another machine."""
    p = path.replace("/", "\\")
    return p.startswith("\\\\") and not re.match(r"\\\\\?\\[A-Za-z]:\\", p)


def resolve(root, path):
    """Where path leads if it and every link on the way stay inside root, else None.
    Each step is compared as text before the disk is touched, so nothing outside is ever contacted."""
    root = os.path.abspath(root)
    base = os.path.normcase(root).rstrip(os.sep) + os.sep
    path = os.path.normpath(os.path.join(root, path))
    for _ in range(20):
        if not (os.path.normcase(path) + os.sep).startswith(base):
            return None
        here, rest = root, [p for p in path[len(root):].split(os.sep) if p]
        for i, part in enumerate(rest):
            here = os.path.join(here, part)
            if is_link(here):
                try:
                    target = os.readlink(here)
                except OSError:
                    return None
                if is_network(target):
                    return None
                target = re.sub(r"^\\\\\?\\", "", target)
                path = os.path.normpath(os.path.join(os.path.dirname(here), target, *rest[i + 1:]))
                break
        else:
            return path
    return None


def contained(root, path):
    return resolve(root, path) is not None


def is_secret(path):
    """By name. Pass a resolved path too when the original may be a link."""
    return bool(SECRET.match(os.path.basename(path)))


def readable(root, path):
    """Safe to open: a normal file inside the project that is not a key file."""
    real = resolve(root, path)
    return bool(real) and not is_secret(path) and not is_secret(real) and os.path.isfile(real)


def bad_parts(root, rel):
    """Why a relative path is not allowed, or None. Checks what is written and what it resolves to."""
    parts = rel.replace("\\", "/").strip("/").split("/")
    if ".." in parts or os.path.isabs(rel) or is_network(rel):
        return "must stay inside the project"
    if any(ALIAS.search(p) for p in parts if p != "."):
        return "uses a name that Windows can read as a different file"
    real = resolve(root, rel)
    if real is None:
        return "leads outside the project"
    if {p.lower() for p in parts + os.path.relpath(real, os.path.abspath(root)).split(os.sep)} & FORBIDDEN:
        return "do not touch git or installed packages"
    return None


def walk(top, skip=()):
    """Like os.walk, but links are listed as files and never followed or looked behind."""
    dirs, names = [], []
    try:
        with os.scandir(top) as entries:
            for e in entries:
                is_dir = not is_link(e.path) and e.is_dir(follow_symlinks=False)
                (dirs if is_dir else names).append(e.name)
    except OSError:
        return
    dirs, names = sorted(dirs), sorted(names)
    yield top, dirs, names
    for d in dirs:
        if d not in skip:
            yield from walk(os.path.join(top, d), skip)


def find_git(root):
    """Full path of the installed git. Never one lying in the project or the current folder."""
    name = "git.exe" if os.name == "nt" else "git"
    untrusted = [os.path.normcase(os.path.abspath(p)).rstrip(os.sep) + os.sep for p in (root, os.getcwd())]
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        folder = folder.strip('"')
        if not os.path.isabs(folder) or is_network(folder):
            continue
        full = os.path.join(os.path.normpath(folder), name)
        if any(os.path.normcase(full).startswith(u) for u in untrusted):
            continue
        if os.path.isfile(full) and os.access(full, os.X_OK):
            return full
    return None


def _local_repo(root):
    """False if the repository's own files point git at a network path or a borrowed object store."""
    def first_line(path):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                return f.readline(4096).strip()
        except OSError:
            return ""

    folder = os.path.join(os.path.abspath(root), ".git")
    if is_link(folder):
        return False
    if not os.path.lexists(folder):
        return True  # inside a larger repository, which is the person's own
    if os.path.isfile(folder):  # a worktree: a one-line file naming the real folder
        target = first_line(folder)
        if not target.startswith("gitdir:") or is_network(target[7:].strip()):
            return False
        folder = os.path.normpath(os.path.join(os.path.abspath(root), target[7:].strip()))
    for name in ("config", "commondir", "objects", "refs", "HEAD", "index"):
        if is_link(os.path.join(folder, name)):
            return False
    common = first_line(os.path.join(folder, "commondir"))
    if common:
        if is_network(common):
            return False
        folder = os.path.normpath(os.path.join(folder, common))
    info = os.path.join(folder, "objects", "info")
    return not is_link(info) and not os.path.lexists(os.path.join(info, "alternates"))


def git(root, *args):
    """Run a read-only git command, or return None. A repository's settings can name programs for git to run,
    so they are listed first (which runs nothing), and git is not used if any is not known to be harmless."""
    exe = find_git(root)
    if not exe or is_network(os.path.abspath(root)) or not _local_repo(root):
        return None
    base = [exe]
    for setting in ("core.fsmonitor=false", f"core.hooksPath={os.devnull}", "log.showSignature=false",
                    "safe.bareRepository=explicit", "protocol.allow=never", "filter.lfs.process=",
                    "filter.lfs.clean=", "filter.lfs.smudge=", "filter.lfs.required=false"):
        base += ["-c", setting]
    base += ["-C", root]
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"}

    def run(cmd):
        try:
            r = subprocess.run(base + cmd, capture_output=True, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                               errors="replace", timeout=25, env=env)
            return r.stdout if r.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None

    # Without --includes an include line is only listed, not followed, and it is not on the harmless list.
    config = run(["config", "--list", "--no-includes", "--show-scope", "--name-only", "-z"])
    if config is None:
        return None
    fields = config.split("\0")
    for scope, name in zip(fields[::2], fields[1::2]):
        if scope in ("local", "worktree") and not HARMLESS.match(name):
            return None
    out = run(list(args))
    return None if out is None else out.strip()
