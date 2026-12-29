# skills

Useful skills for Claude Code.

| Skill | What it does |
|---|---|
| [`wsg`](skills/wsg/) | Lists the decisions in this conversation that still wait on your answer, with the context for each, in plain words. `/wsg project` also reads the project's notes and memory. |
| [`transcripts`](skills/transcripts/) | Turns a set of model traces into one local page: clickable counts, filters, a reader, and a starred sample chosen by reading. `/transcripts highlight X` also marks the passages about X. |
| [`stale-process-sweep`](skills/stale-process-sweep/) | Finds leftover processes and large TEMP folders on a Windows dev box that runs agent sessions. Kills only provable orphans and asks about the rest. Can also compact WSL and Docker disks when the drive is nearly full. |

## Install

Copy a skill's folder into your skills directory:

```
git clone https://github.com/andrewtjin/skills.git
cp -r skills/skills/<name> ~/.claude/skills/
```

## What `wsg` needs

- [jstack](https://github.com/andrewtjin/jstack) installed at `~/.jstack`. The skill reads the file of its `/jstack:bro` skill for the voice.

## What `transcripts` needs

- Python 3.9 or newer, standard library only, to build a page.
- Node and `jsdom` for the headless page check.
- `pytest` to run its tests: `python -m pytest tests -q` from the skill's folder.

The page is a local file. Traces often hold bad model output and project data, so the skill does not publish it unless you ask.

## What `stale-process-sweep` needs

- Windows with PowerShell and Git Bash.
- For the worktree scripts: a repo with an `origin/main` branch, plus `gh` for the PR lookup.
- `bash tests/test_retire_worktrees.sh` from the skill's folder runs its test in Git Bash.
- For the wait-loop check: WSL. `wsl -- bash tests/test_wsl_stuck_waiters.sh` from the skill's folder runs its test.
- For the disk compaction: WSL or Docker Desktop, and an administrator prompt for `diskpart`.

It kills processes and deletes files. Read its `SKILL.md` before you run it.
