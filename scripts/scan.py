#!/usr/bin/env python3
"""Read-only check of how easy a project is for an AI agent to find its way around.

  scan.py <project>          one project
  scan.py <folder> --all     every project directly inside a folder
  --json                     machine-readable output

Standard library only. No network. Writes nothing. Never opens .env or key files.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter

START = ["AGENTS.md", "CLAUDE.md", "GEMINI.md", ".claude/CLAUDE.md", "SKILL.md"]
STATUS = {"current.md", "status.md", "hot.md", "handoff.md", "state.md", "start_here.md"}
SKIP = {".git", "node_modules", ".next", ".vercel", ".firebase", ".wrangler", "dist", "build", "out", "target",
        "__pycache__", ".venv", "venv", ".npm-cache", ".cache", "coverage", "graphify-out", "vendor"}
# Folders whose meaning is standard, so a start file need not explain them.
KNOWN = SKIP | {"src", "app", "public", "assets", "images", "img", "fonts", "test", "tests", "docs", "scripts",
                "lib", "references", "_archive", "archive", "tmp"}
CONFIG = re.compile(r"(^\.|\.(json|jsonc|toml|ya?ml|lock|ini|cfg|config\.[a-z]+|xml|ico|webmanifest)$|"
                    r"^(license|dockerfile|makefile|procfile|robots\.txt|requirements.*\.txt)$)", re.I)
SPRAWL = re.compile(r"(?:[-_ .](?:final|copy|old|backup|bak|new)[-_ ]?(?:v?\d+)?|\(\d+\))$|%20", re.I)
SECRET = re.compile(r"(^|/)(\.env(\.[\w-]+)*|[^/]+\.pem|id_rsa|id_ed25519|credentials\.json)$", re.I)
SAFE_ENV = re.compile(r"\.(example|sample|template)$", re.I)
CODEISH = re.compile(r"`([^`\n]+)`|\]\(([^)\s]+)\)")
MAX_FILES = 60000


def git(root, *args):
    try:
        r = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=25, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(400_000)
    except OSError:
        return ""


def load_start(root):
    """First start file, with @imports that stay inside the project followed one level."""
    for name in START:
        path = os.path.join(root, name)
        if not os.path.isfile(path):
            continue
        text = read(path)
        used = [name]
        for ref in re.findall(r"^@(\S+)\s*$", text, re.M):
            target = os.path.normpath(os.path.join(os.path.dirname(path), ref))
            if target.startswith(os.path.normpath(root) + os.sep) and os.path.isfile(target):
                text += "\n" + read(target)
                used.append(ref)
        return name, text, used
    return None, "", []


def path_mentions(root, text, files):
    """Split things written like project paths into those that exist and those that do not."""
    good, bad = set(), set()
    everything = "\n" + "\n".join(files) + "\n"
    text = re.sub(r"^```.*?^```", "", text, flags=re.S | re.M)
    for a, b in CODEISH.findall(text):
        raw = (a or b).strip().replace("\\", "/").replace("%20", " ")
        raw = re.sub(r"(#.*|:\d+(-\d+)?)$", "", raw)
        if raw.startswith("./"):
            raw = raw[2:]
        if (not raw or raw.startswith(("http", "mailto:", "/", "~", "@", "-", "$", "#", "../"))
                or re.match(r"^[A-Za-z]:", raw) or re.search(r"[<>{}*|=;,()\"']|\.\.\.|YYYY", raw)):
            continue
        if os.path.exists(os.path.join(root, raw)):
            good.add(raw.rstrip("/"))
        elif f"/{raw.rstrip('/')}" + ("/" if raw.endswith("/") else "\n") in everything:
            continue  # real, but written relative to a subfolder
        elif SECRET.search(raw) or raw.endswith(".env"):
            continue  # key files are often absent on purpose
        elif "/" in raw and " " not in raw and re.search(r"(/|\.[a-z0-9]{1,5})$", raw, re.I):
            bad.add(raw)
    # Paths also get written without backticks: "read docs/current.md first".
    for raw in re.findall(r"(?<![\w/.`(-])((?:[\w-]+/)*[\w-]+\.[a-z]{1,5})\b", text):
        if os.path.isfile(os.path.join(root, raw)):
            good.add(raw)
    return good, bad


def walk(root):
    files, nested, newest, odd = [], [], 0, []
    for here, dirs, names in os.walk(root):
        rel = here[len(root):].strip("\\/").replace("\\", "/")
        if rel and (".git" in dirs or ".git" in names):
            nested.append(rel)
        dirs[:] = [d for d in dirs if d not in SKIP and not os.path.islink(os.path.join(here, d))]
        for n in names:
            p = f"{rel}/{n}" if rel else n
            files.append(p)
            if n.lower().split(".")[0] in {"nul", "con", "aux", "prn"}:
                odd.append(p)
                continue
            try:
                newest = max(newest, os.stat(os.path.join(here, n)).st_mtime)
            except OSError:
                pass
        if len(files) > MAX_FILES:
            return files, nested, newest, odd, True
    return files, nested, newest, odd, False


def scan(root):
    root = os.path.abspath(root)
    files, nested, newest, odd, cut = walk(root)
    top = sorted(os.listdir(root))
    folders = [d for d in top if os.path.isdir(os.path.join(root, d)) and not d.startswith(".") and d not in SKIP]
    loose = [f for f in top if os.path.isfile(os.path.join(root, f)) and not CONFIG.search(f)
             and f not in START and f.lower() != "readme.md"]
    name, text, used = load_start(root)
    readme = next((f for f in top if f.lower() == "readme.md"), None)
    body = text or (read(os.path.join(root, readme)) if readme else "")
    good, bad = path_mentions(root, body, files)
    lines = sum(1 for l in text.splitlines() if l.strip())
    unexplained = [d for d in folders if d.lower() not in KNOWN and d.lower() not in body.lower()]
    status = [f for f in files if f.count("/") <= 2 and os.path.basename(f).lower() in STATUS]
    status_age = None
    if status and newest:
        latest = max(os.stat(os.path.join(root, f)).st_mtime for f in status)
        status_age = int((newest - latest) / 86400)
    sprawl = [f for f in files if SPRAWL.search(os.path.splitext(os.path.basename(f))[0])]
    clash = [k for k, n in Counter(f.lower() for f in files).items() if n > 1]

    # Version history. A folder merely inside someone else's repository does not count as its own.
    g = {"own": os.path.exists(os.path.join(root, ".git"))}
    if g["own"]:
        remotes = git(root, "remote", "-v")
        dirty = git(root, "status", "--porcelain")
        g["remote"] = None if remotes is None else bool(remotes)
        g["uncommitted"] = None if dirty is None else len(dirty.splitlines())
        g["last_commit"] = git(root, "log", "-1", "--format=%cs")
        ahead = git(root, "log", "--branches", "--not", "--remotes", "--oneline") if remotes else None
        g["unpushed"] = len(ahead.splitlines()) if ahead is not None else None
        trees = git(root, "worktree", "list", "--porcelain") or ""
        g["worktrees"] = max(0, trees.count("worktree ") - 1)
    tracked = (git(root, "ls-files") or "").splitlines() if g["own"] else []
    secrets = [f for f in tracked if SECRET.search(f) and not SAFE_ENV.search(f)]

    # One-off jobs with a handful of files do not need a status note.
    small = len(files) <= 12
    checks = [
        ("Has a start file agents read by themselves", 2, 2 if name else (1 if readme else 0),
         " + ".join(used) if name else ("README.md only; agents may not open it" if readme else "none")),
        ("Start file is short", 1, int(bool(name) and lines <= 60), f"{lines} lines" if name else "no start file"),
        ("Points to real files for tasks", 2, 2 if len(good) >= 3 else (1 if good else 0), f"{len(good)} working paths"),
        ("No dead paths in it", 1, int(bool(body) and not bad), ", ".join(sorted(bad)[:5]) or ("none" if body else "nothing to read")),
        ("Every unusual folder is explained", 1, int(bool(body) and not unexplained),
         ", ".join(unexplained[:8]) or ("yes" if body else "nothing to read")),
        ("Has a note on where things stand", 1, int(small or (bool(status) and (status_age or 0) <= 45)),
         "small project, not needed" if small and not status else
         (f"{status[0]}, {max(0, status_age or 0)} days behind the newest file" if status else "none")),
        ("Top folder is not a pile", 1, int(len(loose) <= 15), f"{len(loose)} loose files"),
        ("No key files in version history", 1, int(not secrets), ", ".join(secrets[:4]) or "none by name"),
    ]
    extra = []
    if nested:
        extra.append(f"Separate repositories inside: {', '.join(nested[:6])}")
    if g.get("worktrees"):
        extra.append(f"{g['worktrees']} extra working copies (git worktrees) point here")
    if sprawl:
        extra.append(f"{len(sprawl)} version-style names, e.g. {', '.join(sprawl[:3])}")
    if clash:
        extra.append(f"Names differing only by capitals: {', '.join(clash[:3])}")
    if odd:
        extra.append(f"Reserved Windows names: {', '.join(odd[:3])}")
    if cut:
        extra.append(f"Stopped counting at {MAX_FILES} files; file-based results are partial")
    return {"name": os.path.basename(root), "path": root, "files": len(files), "score": sum(c[2] for c in checks),
            "checks": [{"check": c[0], "max": c[1], "got": c[2], "detail": c[3]} for c in checks],
            "git": g, "also": extra,
            "last_change": time.strftime("%Y-%m-%d", time.localtime(newest)) if newest else None}


def copy_line(g):
    if not g["own"]:
        return "NO version history"
    if g["remote"] is None or g["uncommitted"] is None:
        return "could not read git"
    parts = ["has a remote" if g["remote"] else "NO remote copy"]
    if g["uncommitted"]:
        parts.append(f"{g['uncommitted']} uncommitted")
    if g.get("unpushed"):
        parts.append(f"{g['unpushed']} commits not pushed")
    return ", ".join(parts)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Read-only folder check for AI agents.")
    ap.add_argument("path")
    ap.add_argument("--all", action="store_true", help="scan every project directly inside PATH")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if not os.path.isdir(a.path):
        sys.exit(f"Not a folder: {a.path}")
    roots = [a.path]
    if a.all:
        roots = [e.path for e in sorted(os.scandir(a.path), key=lambda e: e.name.lower())
                 if e.is_dir(follow_symlinks=False) and not e.name.startswith((".", "_"))]
    results = [scan(r) for r in roots]
    if a.json:
        print(json.dumps(results, indent=1, ensure_ascii=False))
        return
    if a.all:
        print(f"{'Project':<28}{'Score':>6}  {'Files':>6}  {'Changed':<11} Safe copy")
        for r in results:
            print(f"{r['name'][:27]:<28}{r['score']:>3}/10  {r['files']:>6}  {r['last_change'] or '-':<11} {copy_line(r['git'])}")
        print()
    for r in results:
        print(f"## {r['name']}  {r['score']}/10")
        if not a.all:
            print(f"Safe copy: {copy_line(r['git'])}")
        for c in r["checks"]:
            if not a.all or c["got"] < c["max"]:
                print(f"  [{c['got']}/{c['max']}] {c['check']}: {c['detail']}")
        for e in r["also"]:
            print(f"  also: {e}")
        print()
    print("Text matching only. Read the start file before reporting any of this as fact.")


if __name__ == "__main__":
    main()
