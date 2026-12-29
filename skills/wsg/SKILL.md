---
name: wsg
description: Give every standing decision in this conversation and the context related to it, in the plain voice of /jstack:bro. `/wsg project` covers the whole project.
argument-hint: "[project]"
disable-model-invocation: true
---

Give me all standing decisions and the context related to them. Standing means still waiting on my answer. Mention a settled decision only where an open one depends on it.

Cover this conversation only: don't list decisions from notes, memory or other sessions. Only when I explicitly ask for the project, as in `/wsg project`, look in the current project's notes and memory too, and nowhere else: no other sessions, no other projects.

Read `~/.jstack/plugins-fork/harness/pstack/claude-code/skills/bro/SKILL.md` first, and write the answer the way it says.
