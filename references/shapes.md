# Shapes

Pick the one that matches how the work happens. Rename folders to the person's own words. Create only what is used now.
A project can hold two shapes (an agency folder whose clients each have a website), one inside the other.

## Contents
Small job · Website or app · Client work · Content and media · Repeating pipeline · Reusable tool · Folder of projects

## Small job
A script, a one-page site, a one-off design. Up to about ten files.
```
project/
├─ AGENTS.md
└─ the files
```
No subfolders until something needs one. Most over-built projects should have been this.

## Website or app
```
project/
├─ AGENTS.md  CLAUDE.md  README.md
├─ src/ (or the framework's own folder)
│  └─ features/<feature>/     its screens, logic and tests together
├─ public/                    served as-is
├─ docs/                      current.md, decisions.md, design.md
├─ scripts/                   things people run
└─ config files the tools expect in the root
```
- The framework decides first. Follow its documented layout over this one.
- Group by feature once there are about five. Before that, a few plain folders are easier to follow.
- Shared code sits at the closest folder that covers everyone using it. Move it up when a second user appears, not before.
- A plain HTML site with no build step may keep pages in the root: **those paths are the public web addresses.** Moving
  `about.html` breaks links and search results. Group the scripts, styles and images instead.
- Using a generator (create-next-app, Astro)? Run it first, because it may refuse or overwrite a folder with files in it.
  Then write the start file, keeping any agent notes the generator made.
- If the host serves the project folder itself, the start file and notes go public with it. List `AGENTS.md`, `CLAUDE.md`,
  notes folders and `.env*` in the host's ignore file. On Vercel that is `.vercelignore`; once it exists, `.gitignore` may
  no longer apply to the upload, so repeat the key files there.
- Start file must have: how to run it, how to check it, how it goes live, what must not be edited.

## Client work
```
agency/
├─ AGENTS.md  CLAUDE.md       which client, which task, which file
├─ clients/
│  ├─ _template/              copy this for a new client
│  └─ <client>/
│     ├─ AGENTS.md            what to read for this client, plus special rules
│     ├─ profile.md           who they are, what they buy, brand voice
│     ├─ current.md           now
│     ├─ log.md               history
│     ├─ lessons.md           what changes next time
│     └─ work/                one folder per job
├─ services/                  how we do each kind of work, true for every client
├─ business/                  our own offers, sales, finances
├─ inbox.md                   notes whose client is unclear
└─ tools/
```
- Know-how that holds for every client goes in `services/`. Facts about one client never leave their folder.
- A pattern seen across several clients can be written in `services/` with the names removed.
- When three clients grow the same extra folder, add it to `_template/`. One client's oddity stays theirs.
- Each client's website or app can be its own repository. Say so in the client's start file.

## Content and media
```
project/
├─ AGENTS.md  brand.md  ideas.md
├─ sources/       raw footage and recordings: never edited
├─ work/<YYYY-MM-DD-topic>/   script, project files, drafts
├─ finished/      only what was approved
└─ reference/     examples to learn from: read only
```
Raw media is large and usually cannot live in git. Say in the start file where its second copy is, or that it has none.

## Repeating pipeline
Only when the same steps run again and again, with a human check between them.
```
project/
├─ AGENTS.md
├─ shared/                    settings and references every step uses
├─ 01-research/  CONTEXT.md  output/
├─ 02-draft/     CONTEXT.md  output/
└─ 03-publish/   CONTEXT.md  output/
```
Each `CONTEXT.md` names its exact inputs, three to seven steps, its exact outputs and what to check. A step reads only
the outputs before it, never ahead. Three solid steps beat seven thin ones.

## Reusable tool
A library, a skill, a starter kit. Follow its ecosystem (`src/`, `tests/`, package file). `README.md` is for people and
says how to install and use it. Published files must hold no client names, private paths or keys.

## Folder of projects
```
projects/
├─ <project>/     one per thing, named for what it is
└─ _archive/      finished or abandoned, still intact
```
- Each project stands alone with its own start file and its own version history.
- Do not keep a hand-written list of all projects. `scan.py --all --mine` produces a true one on demand.
- Watch for twins: a copy with an odd name (`site%20copy`), an old name kept next to a new one, an extra git worktree
  already merged. Report them; the person decides.
