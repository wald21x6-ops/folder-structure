#!/usr/bin/env python3
"""Move files from an approved plan, with undo. Never deletes, never overwrites.

  move.py check plan.json [--mine]           read-only: problems, leftover mentions, approval code
  move.py apply plan.json --approve CODE     do it (CODE comes from check)
  move.py undo  undo.json                    put everything back

Plan: {"root": "...", "moves": [{"from","to","why"}], "edits": [{"file","old","new"}]}
Standard library only. No network. Undo files go to ~/.folder-structure/undo/.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time

from safety import bad_parts, contained, git, is_link, is_secret, resolve, walk

SKIP = {".git", "node_modules", ".next", "dist", "build", "__pycache__", ".venv", "venv", ".npm-cache"}
STORE = os.path.join(os.path.expanduser("~"), ".folder-structure", "undo")


def die(msg):
    sys.exit(f"STOPPED: {msg}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    with open(path, "rb") as f:
        return f.read()


def write(path, data):
    with open(path, "wb") as f:
        f.write(data)


def key(path):
    return os.path.normcase(os.path.normpath(path)).lower()


def inside(root, rel):
    """Full path for a relative path, or None if it leaves the root, even through a link."""
    if not isinstance(rel, str) or not rel.strip() or os.path.isabs(rel) or os.path.splitdrive(rel)[0]:
        return None
    if ".." in rel.replace("\\", "/").split("/"):
        return None
    full = os.path.normpath(os.path.join(root, rel))
    parent = os.path.dirname(full)
    # Folders reached through a link are refused, so the path checked is always the path used.
    return full if full != root and key(resolve(root, parent) or "") == key(parent) else None


def load(path):
    with open(path, encoding="utf-8-sig") as f:
        plan = json.load(f)
    if not plan.get("root") or not os.path.isabs(plan["root"]):
        die("root must be a full path")
    root = os.path.normpath(plan["root"])
    if not os.path.isdir(root):
        die(f"root is not a folder: {root}")
    if key(root) == key(os.path.expanduser("~")) or os.path.dirname(root) == root:
        die("root is a whole drive or home folder; choose one project")
    return root, plan.get("moves", []), plan.get("edits", [])


def edit_hashes(root, moves, edits):
    """What each file to be edited contains now, by its path after the moves."""
    out = {}
    for e in edits:
        full = inside(root, e["file"])
        out[key(full)] = sha(read(after_moves(root, moves, full)))
    return out


def code(root, moves, edits):
    """Approval code: the plan, everything it moves (every file in a folder) and the content it edits."""
    state = [edit_hashes(root, moves, edits)]
    for m in moves:
        src = inside(root, m.get("from"))
        if src and os.path.lexists(src):
            st = os.lstat(src)
            state.append([m["from"], st.st_size, st.st_mtime_ns])
            for h, _, ns in walk(src) if not is_link(src) else ():
                for n in ns:
                    st = os.lstat(os.path.join(h, n))
                    state.append([os.path.relpath(os.path.join(h, n), root), st.st_size, st.st_mtime_ns])
    return sha(json.dumps([root, moves, edits, state], sort_keys=True).encode())[:12]


def after_moves(root, moves, full):
    """Where the content that will sit at `full` after the moves is right now."""
    for m in moves:
        src, dst = inside(root, m["from"]), inside(root, m["to"])
        if key(full) == key(dst):
            return src
        if key(full).startswith(key(dst) + os.sep):
            return os.path.join(src, os.path.relpath(full, dst))
    return full


def problems(root, moves, edits):
    out, srcs, dsts = [], [], []
    if not moves and not edits:
        out.append("the plan is empty")
    for m in moves:
        src, dst = inside(root, m.get("from")), inside(root, m.get("to"))
        label = f"{m.get('from')} -> {m.get('to')}"
        if not src or not dst:
            out.append(f"{label}: must stay inside the project")
            continue
        why = bad_parts(root, m["from"]) or bad_parts(root, m["to"])
        if why:
            out.append(f"{label}: {why}")
            continue
        if not os.path.lexists(src):
            out.append(f"{label}: source does not exist")
        elif is_link(src):
            out.append(f"{label}: source is a link; handle it by hand")
        if os.path.lexists(dst):
            out.append(f"{label}: something is already there")
        if key(dst).startswith(key(src) + os.sep):
            out.append(f"{label}: cannot move a folder into itself")
        parent = os.path.dirname(dst)
        while key(parent) != key(root):
            if os.path.lexists(parent) and not os.path.isdir(parent):
                out.append(f"{label}: {parent} is a file")
            parent = os.path.dirname(parent)
        srcs.append(key(src))
        dsts.append(key(dst))
    for what, items in (("moved twice", srcs), ("used as a target twice", dsts)):
        out += [f"{i}: {what}" for i in sorted({i for i in items if items.count(i) > 1})]
    for i in srcs:
        if any(o != i and o.startswith(i + os.sep) for o in srcs):
            out.append(f"{i}: both the folder and something inside it are moved; split into two plans")
        if any(d.startswith(i + os.sep) for d in dsts):
            out.append(f"{i}: something is moved into a folder that is itself moving; split into two plans")
    if out:
        return out
    for e in edits:
        full = inside(root, e.get("file"))
        if not full or not e.get("old") or not isinstance(e.get("new"), str):
            out.append(f"edit {e}: needs file, old and new inside the project")
            continue
        now = after_moves(root, moves, full)
        why = bad_parts(root, e["file"]) or bad_parts(root, os.path.relpath(now, root))
        if why or is_secret(full) or is_secret(now) or not contained(root, now):
            out.append(f"edit {e['file']}: {why or 'key files and links out of the project are never edited'}")
            continue
        if not os.path.isfile(now) or is_link(now):
            out.append(f"edit {e['file']}: no such file (use its new path)")
        elif e["old"].encode() not in read(now):
            out.append(f"edit {e['file']}: text not found: {e['old'][:60]}")
    return out


def mentions(root, moves):
    """Text files that still name an old path. Key files are never opened."""
    needles = []
    for m in moves:
        old = m["from"].replace("\\", "/").strip("/")
        needles.append((old, {old.encode(), old.replace("/", "\\").encode(), old.replace(" ", "%20").encode(),
                              os.path.basename(old).encode()}))
    hits = []
    for here, dirs, names in walk(root, SKIP):
        for n in names:
            path = os.path.join(here, n)
            if is_link(path) or is_secret(path):
                continue
            try:
                if os.path.getsize(path) > 2_000_000:
                    continue
                data = read(path)
            except OSError:
                continue
            if b"\0" in data[:4000]:
                continue
            for i, line in enumerate(data.split(b"\n"), 1):
                for old, forms in needles:
                    if any(f in line for f in forms):
                        rel = path[len(root):].strip("\\/").replace("\\", "/")
                        hits.append((rel, i, old, line.strip()[:110].decode("utf-8", "replace")))
    return hits


def relative_links(root, moves):
    """Lines inside moved files that use ./ or ../ and so may point somewhere else after the move."""
    hits = []
    for m in moves:
        src, dst = inside(root, m["from"]), inside(root, m["to"])
        if os.path.isfile(src) and key(os.path.dirname(src)) != key(os.path.dirname(dst)):
            found = [(src, rb"[\"'(`]\.\.?/")]
        elif os.path.isdir(src):  # links between files inside the folder survive; ones leaving it may not
            found = [(os.path.join(h, n), rb"[\"'(`]\.\./") for h, _, ns in walk(src, SKIP) for n in ns]
        else:
            continue
        for path, pattern in found:
            if is_link(path) or is_secret(path):
                continue
            try:
                if os.path.getsize(path) > 2_000_000:
                    continue
                data = read(path)
            except OSError:
                continue
            if b"\0" in data[:4000]:
                continue
            for i, line in enumerate(data.split(b"\n"), 1):
                if re.search(pattern, line):
                    rel = path[len(root):].strip("\\/").replace("\\", "/")
                    hits.append((rel, i, line.strip()[:110].decode("utf-8", "replace")))
    return hits


def check(root, moves, edits, mine=False):
    bad = problems(root, moves, edits)
    for b in bad:
        print(f"BLOCKED  {b}")
    if bad:
        sys.exit(1)
    for m in moves:
        print(f"MOVE     {m['from']}  ->  {m['to']}   {m.get('why', '')}")
    for e in edits:
        n = read(after_moves(root, moves, inside(root, e["file"]))).count(e["old"].encode())
        print(f"EDIT     {e['file']} ({n} places): {e['old']!r} -> {e['new']!r}")
    hits = mentions(root, moves)
    for rel, i, old, line in hits[:200]:
        print(f"MENTION  {rel}:{i}  ({old})  {line}")
    if len(hits) > 200:
        print(f"MENTION  ...and {len(hits) - 200} more")
    links = relative_links(root, moves)
    for rel, i, line in links[:200]:
        print(f"INSIDE   {rel}:{i}  {line}")
    if len(links) > 200:
        print(f"INSIDE   ...and {len(links) - 200} more")
    dirty = git(root, "status", "--porcelain", "--ignore-submodules=all") if mine else None
    if not mine:
        print("NOTE     unsaved git changes not checked; add --mine if this project is the person's own")
    elif dirty is None:
        print("NOTE     no readable git history here; the undo file is the only way back")
    elif dirty:
        print(f"NOTE     {len(dirty.splitlines())} uncommitted changes; find out whose before applying")
    print(f"\nNothing changed. {len(moves)} moves, {len(edits)} edits, {len(hits)} mentions of old names, "
          f"{len(links)} relative links inside moved files.")
    print(f"Approval code, to use only after the person says yes: {code(root, moves, edits)}")


def save(path, record):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=1)
    os.replace(tmp, path)


def reverse(root, record):
    """Undo in reverse order. Returns what could not be put back."""
    stuck = []
    for e in reversed(record["edits"]):
        try:
            if sha(read(e["path"])) == e["after"]:
                write(e["path"], read(e["backup"]))
            elif sha(read(e["path"])) != e["before"]:
                stuck.append(f"{e['path']}: changed since; original text is in {e['backup']}")
        except OSError as x:
            stuck.append(f"{e['path']}: {x}")
    for m in reversed(record["moves"]):
        src, dst = m["from"], m["to"]
        if not os.path.lexists(dst) and os.path.lexists(src):
            continue
        if os.path.lexists(src) or not os.path.lexists(dst):
            stuck.append(f"{dst}: cannot go back to {src}")
            continue
        try:
            os.makedirs(os.path.dirname(src), exist_ok=True)
            os.rename(dst, src)
        except OSError as x:
            stuck.append(f"{dst}: {x}")
    for d in reversed(record["made"]):
        try:
            os.rmdir(d)  # only succeeds on an empty folder this script created
        except OSError:
            pass
    return stuck


def apply(root, moves, edits, given):
    bad = problems(root, moves, edits)
    if bad:
        die("run check again: " + "; ".join(bad))
    if given != code(root, moves, edits):
        die("the plan or its files changed since it was checked. Run check and get approval again.")
    expected = edit_hashes(root, moves, edits)
    stamp = f"{time.strftime('%Y%m%d-%H%M%S')}-{given}"
    store = os.path.join(STORE, stamp)
    os.makedirs(store)
    log = os.path.join(store, "undo.json")
    record = {"root": root, "moves": [], "edits": [], "made": []}
    save(log, record)
    try:
        for m in moves:
            src, dst = inside(root, m["from"]), inside(root, m["to"])
            missing, parent = [], os.path.dirname(dst)
            while not os.path.isdir(parent):
                missing.append(parent)
                parent = os.path.dirname(parent)
            for d in reversed(missing):
                os.mkdir(d)
                record["made"].append(d)
            if os.path.lexists(dst):
                raise OSError(f"{dst} appeared after the check")
            record["moves"].append({"from": src, "to": dst})
            save(log, record)  # written first, so an interruption can still be undone
            os.rename(src, dst)
        for n, e in enumerate(edits):
            path = inside(root, e["file"])
            before = read(path)
            if sha(before) != expected.pop(key(path), sha(before)):  # first edit of each file
                raise OSError(f"{path} changed after the check")
            after = before.replace(e["old"].encode(), e["new"].encode())
            backup = os.path.join(store, f"{n}.bak")
            write(backup, before)
            record["edits"].append({"path": path, "backup": backup, "before": sha(before), "after": sha(after)})
            save(log, record)
            write(path, after)
    except (OSError, KeyboardInterrupt) as x:
        stuck = reverse(root, record)
        die(f"{x}. " + ("Everything was put back." if not stuck else "Could not put back: " + "; ".join(stuck)))
    print(f"Done: {len(moves)} moves, {len(edits)} edits.\nUndo: move.py undo \"{log}\"")


def undo(path):
    path = resolve(STORE, os.path.abspath(path))
    if not path:
        die(f"undo files are only accepted from {STORE}")
    with open(path, encoding="utf-8") as f:
        record = json.load(f)
    stuck = reverse(record["root"], record)
    for s in stuck:
        print(f"LEFT     {s}")
    print("Undone." if not stuck else "Partly undone; see above.")
    sys.exit(1 if stuck else 0)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Approved moves with undo.")
    ap.add_argument("action", choices=["check", "apply", "undo"])
    ap.add_argument("file")
    ap.add_argument("--approve", default="")
    ap.add_argument("--mine", action="store_true", help="the person's own project, so git may be used")
    a = ap.parse_args()
    if a.action == "undo":
        return undo(a.file)
    root, moves, edits = load(a.file)
    if a.action == "check":
        check(root, moves, edits, a.mine)
    else:
        apply(root, moves, edits, a.approve)


if __name__ == "__main__":
    main()
