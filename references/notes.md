# Notes that survive between sessions

| File | Answers | How it is written |
|---|---|---|
| `current.md` | What is true right now? What is next? | Rewritten. Under 60 lines. Delete what stopped being true. |
| `log.md` | What happened, and why? | Added to, newest first, dated. Old entries are not edited. |
| `lessons.md` | What should we do differently next time? | Added when a lesson is proven, removed when it stops holding. |
| `decisions.md` | What was settled, and by whom? | One row each. Separate "the client said" from "the agent suggested". |

**Which file?** False in a month: current. A thing that happened: log. Changes how the next job is done: lessons.
Small projects need only `current.md`.

**If the project already has these under other names** (`HANDOFF.md`, `STATUS.md`, `CURRENT.md`, `hot.md`, a `context/` or
`.builder/` folder), use those. Two "current" files is how an agent ends up following the old one.

## At the end of a piece of work
1. Rewrite `current.md`: what works, what is half done, the next step, links that matter.
2. Add one short log entry. If the cause of a problem is not proven, write "cause unknown".
3. If files moved or a new kind of work started, fix the start file in the same change.
4. Client unclear? Write it in `inbox.md` and ask.

Do this when the project's start file asks for it or the person has asked for notes to be kept. Put that instruction in
the start file at set-up, so it does not depend on anyone remembering.

## Rescuing old projects
For work with history but no notes, build them from evidence: recent commits, existing docs, what the site or app
actually does. Mark anything inferred as `(inferred)`. Do not merge old documents into the start file; link to the ones
still true and move the rest to `_archive/` through an approved plan.

A long handoff file (hundreds of lines) usually contains all four kinds. Pull out what is current and leave the original
as history.

## Private notes
Notes may hold phone numbers, budgets and client details. In a public repository, or a site deployed from its root, keep
them out: list them in `.gitignore` and the host's ignore file, and confirm that they are not already tracked.

## When reminders are not enough
If a rule in the start file keeps being skipped, a hook (a script the agent app runs automatically) can print the
current notes at session start. Suggest it only after the rule has failed in practice, and set it up only with a yes.
Keep what it prints short, since it is paid for in every session.
