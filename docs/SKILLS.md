# Skills for Claude

A skill is a `SKILL.md` guide, sometimes with more files next to it: how to write a hook, natural French, motion
design. Claude Code uses them by itself. Motio calls Claude through the API (no `claude -p`, owner 2026-10-08 and
2026-12-25), so `motio/skills.py` gives the calls that write the same help, in a smaller, read-only form.

**Settings → Skills** manages them for the machine that runs the engine: the Mac, the Windows PC, or a server. Each
machine has its own skills and its own switches.

## Which skills Motio sees

| Group in the app | Folder on the engine's machine | From Motio you can |
|---|---|---|
| Added in Motio | `data/skills/sets/<set>/` (from GitHub, or from a `.zip`, `.skill` or `SKILL.md` file) | switch, update, remove |
| Folder | any folder you add; read where it is, not copied | switch, stop using |
| Your own skills | `~/.claude/skills`, and `~/.agents/skills` (`npx skills add …`) | switch |
| Synced from claude.ai | `~/.claude/skills/synced` | switch |
| Claude Code plugin | the plugins in `~/.claude/plugins`; one turned off in Claude Code starts off here too | switch |
| Comes with Motio | the 7 motion-skills guides of Studio | switch |

Motio never writes to Claude Code's files: its switches are in `data/skills/state.json`. A skill whose author wants it
called by hand (`disable-model-invocation`) starts off, unless you added its set or folder in Motio.

## How a call uses them

1. A call that writes names its task: script, AI video scenes, Studio page, clip moments, clip text, dub translation,
   subtitles. Small calls (scoring, choosing sources, repairing a page) do not use skills.
2. The fast model reads the names and descriptions of the skills that are on, with the start and the end of the
   request, and picks up to 3, often none. The same project asks once per task.
3. The picked guides go in front of the call's own instructions, which keep the last word on rules, language, length
   and format.
4. If a guide has more files, Claude may read a few with `read_skill_file`: text files inside that skill's folder only.
5. The project's log names the skills, and Settings → Skills shows how often each was used and in which project.

**Nothing in a skill is ever run**: Claude reads and writes text here, so a guide that drives a program or a website
does not help much. **A problem with skills never stops a video**: when Claude declines, runs out of tokens or answers
with something else than asked, the call goes out again without them.

Cost: about $0.05 to $0.20 more per video with Opus 5.5, a guess from the length of the guides, not measured yet. Stats
counts the real cost. The switch at the top (`SKILLS=false`) turns everything off.

## The reference sets

The repositories we studied. None of them ships with Motio: **Install** downloads the text files of its skill folders
from the author's GitHub. **Install all** takes every set except the two whose licence forbids commercial use. One click
per machine: 85 skills, about 50 MB on disk.

| Set | Skills | Licence |
|---|---|---|
| [Motion Skills](https://github.com/iart-ai/motion-skills) | 10 | MIT |
| [Explainer Video](https://github.com/doorlessai/explainer-video) | 1 | MIT |
| [Stickman Video Director](https://github.com/doorlessai/stickman-video-director) | 1 | MIT |
| [Lemo-Opuscar](https://github.com/lemomo-ai/lemo-opuscar) | 1 | code MIT, texts CC BY-NC 4.0 |
| [LumReels](https://github.com/lumtekvn/lumreels) | 1 | MIT |
| [Opus Video Skills](https://github.com/tuzhechen2005/opus-video-skills) | 2 | MIT |
| [Claude Animation Skills](https://github.com/artemnovitckii/claude-animation-skills) | 16 | MIT |
| [Motion Graphics Skills](https://github.com/charlie947/motion-graphics-skills) | 15 | MIT |
| [FavStash Editing Skills](https://github.com/alisadiq-ai/favstash-ai-video-editing-skills) | 16 | Apache-2.0 |
| [Papercut Explainer](https://github.com/0xS4N4TG/papercut-explainer) | 9 | MIT |
| [Claude Shorts Skills](https://github.com/fahniazz/claude-shorts-skills) | 4 | MIT |
| [Video Podcast Maker](https://github.com/Agents365-ai/video-podcast-maker) | 2 | MIT |
| [MotionMaxxing](https://github.com/Tejashmakwana/motionmaxxing) | 1 | Apache-2.0 |
| [Video Shotcraft](https://github.com/Vincentwei1021/video-shotcraft) | 1 | Apache-2.0 |
| [Xilo Opus Video](https://github.com/Kianzzz/xilo-opus-video) | 1 | MIT |
| [Bang Motion](https://github.com/bangtutorial/bang-motion) | 1 | MIT |
| [Adu Motion Video](https://github.com/adunext/adu-motion-video) | 1 | MIT |
| [MotionCool](https://github.com/Jackywxsz/motioncool) | 1 | MIT |
| [FFmpeg Skill](https://github.com/kajisho5/ffmpeg-skill) | 1 | MIT |
| [Video Talkcraft](https://github.com/Vincentwei1021/video-talkcraft) | 1 | PolyForm Noncommercial |
| [Anything2Explainer](https://github.com/Vincentwei1021/anything2explainer) | 1 | PolyForm Noncommercial |

Licences and counts were read at the source on 2026-12-25.

- **Lemo-Opuscar**: its licence lets you use the texts to make your own films, paid ones included, but not share or
  bundle them. Installing it on your machine is fine; copying its text into this repository or the installers is not.
- **PolyForm Noncommercial** (Talkcraft, Anything2Explainer): not for channels that earn money. The app says so and
  installs them only one by one.
- **FavStash**: its publishing skill is left out, because it teaches how to pass duplicate detection.
- **Not in the list**: `nateherkai/herk-edit-kit` (no licence) and two AGPL repositories. Any public GitHub repository
  with a `SKILL.md` can still be added by its link. Its licence is then yours to check: the app shows it when it knows it.

## Command line

```bash
uv run python -m motio skills                      # the groups on this machine
uv run python -m motio skills add all              # install the reference sets
uv run python -m motio skills add owner/name       # one repository, a GitHub link, or a folder
uv run python -m motio skills remove <set>         # the set's folder name in data/skills/sets
```

## Limits

- GitHub's API answers 60 calls an hour without an account. Past that Motio downloads whole archives, which takes minutes
  for the two repositories over 1 GB. Private repositories cannot be installed.
- A set keeps text files up to 200 KB each, 1,000 files and 12 MB in all; pictures, fonts and videos are left out.
- One call gets 16,000 characters per guide, 30,000 in all, and up to 5 file reads (60,000 characters).
- Updates are never automatic: **Check for updates**, or **Update** on one set.

## Where it lives

`motio/skills.py` (what is on this machine, switches, picking, the guides of a call), `motio/skill_sets.py` (the
reference sets, GitHub and file installs), `motio/llm.py` (`task=`, the read loop), routes under `/api/skills`,
`app/src/pages/skills.tsx`. Tests: `tests/test_skills.py`, `tests/test_skill_sets.py`, `tests/test_llm.py`.

To add a reference set: read its licence at the source, add it to `skill_sets.catalogue()` and to the table above.
