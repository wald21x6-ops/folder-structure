"""Shared guards. A project being checked may be someone else's, so nothing in it is trusted."""
import functools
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
    """Where path really leads, or None if any step leaves root. Open what this returns, not the original.
    Links are taken one step at a time and compared as text, so nothing outside is ever contacted."""
    root = os.path.abspath(root)
    base = os.path.normcase(root).rstrip(os.sep) + os.sep

    def steps(p):
        return re.split(r"[\\/]" if os.name == "nt" else "/", p)

    def below(p):
        p = p.replace("/", os.sep) if os.name == "nt" else p
        return steps(p[len(base):]) if (os.path.normcase(p) + os.sep).startswith(base) else None

    todo, done, links = below(os.path.join(root, path)), [], 0
    while todo:
        part = todo.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            if not done:
                return None
            done.pop()
            continue
        if os.name == "nt" and ":" in part:  # a drive or a hidden stream, not a name
            return None
        here = os.path.join(root, *done, part)
        if not is_link(here):
            done.append(part)
            continue
        links += 1
        try:
            target = os.readlink(here)
        except OSError:
            return None
        if links > 20 or is_network(target):
            return None
        target = re.sub(r"^\\\\\?\\", "", target)
        if os.path.isabs(target):
            more = below(target)
            if more is None:
                return None
            done, todo = [], more + todo
        elif os.path.splitdrive(target)[0] or target[:1] in ("/", os.sep):
            return None
        else:
            todo = steps(target) + todo
    return None if todo is None else os.path.join(root, *done)


def contained(root, path):
    return resolve(root, path) is not None


def is_secret(path):
    """By name. Pass a resolved path too when the original may be a link."""
    return bool(SECRET.match(os.path.basename(path)))


def readable(root, path):
    """The real path of a normal file inside the project that is not a key file, else None. Open that path."""
    real = resolve(root, path)
    return real if real and not is_secret(path) and not is_secret(real) and os.path.isfile(real) else None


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


def _pointer(path, prefix=""):
    """The one path a git pointer file holds, or None if it is anything but one ordinary line."""
    with open(path, "rb") as f:
        data = f.read(4097)
    text = data.decode("utf-8", "replace").rstrip("\r\n")
    if len(data) > 4096 or re.search(r"[\0\r\n\ufffd]", text) or not text.startswith(prefix):
        return None
    target = text[len(prefix):]
    return target if target and target == target.strip() else None  # git keeps extra spaces as part of the name


def _plain(path):
    """A local path with no link anywhere along it. Checked from the top down, so no link is ever passed through."""
    if is_network(path):
        return False
    here, rest = os.path.splitdrive(path if os.path.isabs(path) else os.path.join(os.getcwd(), path))
    here += os.sep
    for part in re.split(r"[\\/]" if os.name == "nt" else "/", rest):
        if part == "..":
            here = os.path.dirname(here)
        elif part not in ("", "."):
            here = os.path.join(here, part)
            if is_link(here):
                return False
    return True


def _entries(top):
    """(folder, name, is a folder, is a link) for everything under top. Links are not followed.
    Raises OSError if any folder cannot be listed, because what is in it is then unknown."""
    todo = [top]
    while todo:
        here = todo.pop()
        with os.scandir(here) as found:
            for e in found:
                link = e.is_symlink() or (os.name == "nt" and
                                          e.stat(follow_symlinks=False).st_reparse_tag == 0xA0000003)
                folder = not link and e.is_dir(follow_symlinks=False)
                if folder:
                    todo.append(e.path)
                yield here, e.name, folder, link


def _plain_repo(folder, seen):
    """False if a git folder has links in it, or files that send git to a network path or a borrowed store."""
    if not _plain(folder):
        return False
    folder = os.path.abspath(folder)
    if os.path.normcase(folder) in seen:
        return True
    seen.add(os.path.normcase(folder))
    for here, name, is_folder, link in _entries(folder):
        low = name.lower()
        if link or (low in ("alternates", "http-alternates") and os.path.basename(here).lower() == "info"):
            return False
        if low in ("commondir", "gitdir") and not is_folder:
            target = _pointer(os.path.join(here, name))
            if not target or is_network(target) or not _plain(os.path.join(here, target)):
                return False
            if low == "commondir" and not _plain_repo(os.path.join(here, target), seen):
                return False
    return True


@functools.lru_cache(maxsize=None)
def _local_repo(root):
    """Git also looks into repositories nested in the project, so every .git in it is checked, not only the first.
    Anything unreadable or unusual counts as unsafe."""
    seen = set()
    try:
        for here, name, folder, link in _entries(os.path.abspath(root)):
            if name.lower() != ".git":
                continue
            path = os.path.join(here, name)
            if link:
                return False
            if not folder:  # a one-line file naming the real folder
                target = _pointer(path, "gitdir: ")
                if not target or is_network(target):
                    return False
                path = os.path.join(here, target)
            if not _plain_repo(path, seen):
                return False
    except OSError:
        return False
    return True


def git(root, *args):
    """Run a read-only git command, or return None. Callers only use this when the person said the project is their
    own (--mine); the checks here are a second layer. A repository's settings can name programs for git to run,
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
