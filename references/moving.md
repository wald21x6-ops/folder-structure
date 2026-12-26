# Moving files safely

## 1. Before planning
- **Restore point.** Git project: see what is uncommitted and whose it is. Ask before committing it. No git: a copy
  elsewhere, or agree to rely on the undo file.
- **Other work in progress.** Check worktrees, branches and changes this session did not make.
- **Ignored and untracked files** are not in history. Treat them as the only copy.

## 2. Things that depend on a path without saying so
Search finds text mentions. These need thought, or a question to the owner:

| Depends on the path | What breaks |
|---|---|
| Pages in a deployed site | Public links and search results. Needs a redirect, or stay put. |
| Hosting, CI, Docker and package config | The next deploy, not today's run |
| Code that builds paths from pieces, or loads by pattern | Fails only when that line runs |
| Scheduled jobs, shortcuts, startup items, other projects | Silent failure outside the folder |
| Git worktrees | They store the main folder's full path |
| Agent sessions and memory | Often filed under the project's full path. **Rename the top folder and past chats can look lost.** |
| `.git`, `node_modules`, virtual environments | Never move their contents. Reinstall instead. |

"Nothing mentions it" is a clue, not proof that a file is dead.

## 3. The plan
```json
{
  "root": "C:/path/to/project",
  "moves": [
    {"from": "notes-final.md", "to": "docs/current.md", "why": "the live status note"}
  ],
  "edits": [
    {"file": "AGENTS.md", "old": "notes-final.md", "new": "docs/current.md"}
  ]
}
```
`edits` are plain text replacements for references, applied after the moves, so `file` is the **new** path. Every
occurrence in that file changes; use enough text in `old` to hit only what you mean. Keep the plan file outside the project.

```
python SK/scripts/move.py check plan.json --mine
```
Fix every `BLOCKED` line. Each `MENTION` line (something names the old path) and each `INSIDE`
line (a moved file uses a relative link that may now miss) needs an edit or a reason to leave it. Then show the person a table of old
path, new path and why, with anything risky from section 2.

## 4. Apply
After a yes to that exact plan, use the code that `check` printed:
```
python SK/scripts/move.py apply plan.json --approve <code>
```
The code changes if the plan changes, so an edited plan has to be checked and approved again. If a step fails, everything
done so far is put back. Nothing is overwritten or deleted.

It prints the undo file's location. That file lives outside the project, in `~/.folder-structure/undo/`:
```
python SK/scripts/move.py undo "<undo file>"
```
Undo refuses to overwrite a file edited since, and says which one.

## 5. Prove it
Run the build and tests, or open the page and check the console. Click a link that crosses a moved folder. Then scan
again and walk one real task from the start file. Big reorganisations go in batches, each one proven before the next.
