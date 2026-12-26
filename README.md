# Folder Structure

One skill that organises your projects so AI agents find the right file, stop guessing and never mix up clients.
Written for [Claude Code](https://code.claude.com/docs). Codex reads the same skill format, but it has not been tested there.

An agent starts every session with no memory. Your folders are what it gets instead. This skill makes them answer four
questions fast: what is this, where do I go for this task, what is true right now, what must I not touch.

## Install

Paste this to your agent:

> Install the folder-structure skill from https://github.com/wald21x6-ops/folder-structure into
> ~/.claude/skills/folder-structure. Read its SKILL.md and scripts first, then check my projects folder with it.

Or by hand:

```
git clone https://github.com/wald21x6-ops/folder-structure ~/.claude/skills/folder-structure
```

The scripts need Python 3.9 or newer and nothing else.

## What you can say

| Say | What happens |
|---|---|
| "Check all my projects" | A score out of 10 for each, what is wrong, and which have no safe copy. Changes nothing. |
| "Set up a folder for a new client" | The right layout for that kind of work, with short starter notes. |
| "This project is a mess, fix it" | A plan showing every move. Nothing moves until you say yes. |
| "Where should this file go?" | One answer and one reason. |

## What it will not do

- Delete anything. Dead files can go to an archive folder, if you approve it.
- Move anything without your yes to that exact plan. If the plan changes, the approval stops working.
- Overwrite files. Every move can be undone with one command, unless you edited the file since.
- Use the network, or open your `.env` and key files.
- Trust the project it checks. Links that lead outside are not followed, and git is not used at all unless you say the
  project is yours (`--mine`), because a project's git settings can start programs.

The score is a script matching text, so it can be wrong. The skill tells your agent to read the files before repeating it.

## Try the scripts directly

```
python scripts/scan.py "path/to/projects" --all --mine
python scripts/move.py check plan.json --mine
python tests/test_move.py
```

MIT licence. Built on ideas from other public skills, listed in [CREDITS.md](CREDITS.md).
