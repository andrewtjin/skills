# skills

Useful skills for Claude Code.

| Skill | What it does |
|---|---|
| [`transcripts`](skills/transcripts/) | Turns a set of model traces into one local page: clickable counts, filters, a reader, and a starred sample chosen by reading. `/transcripts highlight X` also marks the passages about X. |

## Install

Copy a skill's folder into your skills directory:

```
git clone https://github.com/andrewtjin/skills.git
cp -r skills/skills/transcripts ~/.claude/skills/
```

## What `transcripts` needs

- Python 3.9 or newer, standard library only, to build a page.
- Node and `jsdom` for the headless page check.
- `pytest` to run its tests: `python -m pytest tests -q` from the skill's folder.

The page is a local file. Traces often hold bad model output and project data, so the skill does not publish it unless you ask.
