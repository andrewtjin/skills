---
name: stale-process-sweep
description: Find and kill dormant processes leaking CPU/RAM on a Windows dev box: orphaned zombies (find /, tail|grep log-watch pipelines), headless Chrome colonies, dead npm trees, stale Claude sessions, TEMP hogs, WSL wait loops that can never end; optionally compact WSL and Docker virtual disks when the system drive is nearly full. Kills only provable orphans, asks otherwise. Use when the box feels slow, the system drive is nearly full, or to free resources. Trigger: /stale-process-sweep
version: 2.2.0
---

# Stale Process Sweep

**Core rule:** auto-kill only what is provably unreachable: an orphan whose parent is dead, or a process class that can never end by itself. Anything attached to a live terminal belongs to an open tab, so report it and ask.

`reference/` is git-ignored and starts absent. Put facts about your machine that change a verdict (core count, owner apps, WSL distro, long-running jobs) in `reference/this-machine.md` and read it first if it exists. Keep your dated incident history in `reference/case-log.md` and read it only when a case is ambiguous.

## 1. Measure first

```powershell
1..3 | % { (Get-CimInstance Win32_PerfFormattedData_PerfOS_System).ProcessorQueueLength; sleep 1 }
```

These CIM classes have the same names in every Windows language; `Get-Counter` paths are translated. On a box full of agent sessions, slowness is usually CPU run-queue contention, not RAM or disk. A queue above about 2× the logical core count means CPU-bound. Then take a **5 s per-process CPU delta** (`TotalProcessorTime` before and after `Start-Sleep 5`) to name the consumers. A high queue is not always zombies:
- **Live work:** concurrent test suites, end-to-end test rigs, or deliberate CPU burners (`node -e "…while (Date.now() < e)…"`, `for(;;){} // cpu-burner`). Read the launching script and its log. Rigs belong to a live tab, so stopping them is the owner's call.
- **Owner apps:** 7-Zip, installers, file indexers, Task Manager. Report them; never kill.
- **Inside WSL:** the delta is blind to `vmmemWSL` (its `TotalProcessorTime` is unreadable). Sample `Get-CimInstance Win32_PerfFormattedData_PerfProc_Process -Filter "Name LIKE 'vmmem%'"` (`PercentProcessorTime`, 100 per core) on every sweep; if it is busy, `wsl -e top -b -n 2 -d 5 -o %CPU` names the consumer (`wsl -l --running` lists the distros; add `-d <name>` for one that is not the default). A rig process whose launching script has exited and whose exit condition can no longer fire is a leak: stop it the way the rig would have (its exit file), else `kill -TERM`. Also run `wsl -e bash scripts/wsl-stuck-waiters.sh` from this skill's folder on every sweep: stuck wait loops use almost no CPU, so the sort misses them.

## 2. Zombie classes (name-based queries; the CPU sort misses trickle consumers)

Build every lookup table with `[int]` keys **and cast at every lookup**. CIM `ProcessId` is `UInt32`, and `$procs[$_.ProcessId]` silently returns `$null`.

```powershell
$all=Get-CimInstance Win32_Process; $procs=@{}; $all|%{ $procs[[int]$_.ProcessId]=$_ }
# find / zombies: kill on sight (never terminate; -maxdepth does not help)
$all | ? { $_.CommandLine -match 'find\.exe" / |find\.exe / ' -and $_.ProcessId -ne $PID }
# dead-parent orphans (covers tail|grep watchers, poll loops, stuck hooks, dev servers)
$all | ? { $_.Name -in 'tail.exe','grep.exe','rg.exe','node.exe','bash.exe','sh.exe','git.exe','python.exe','python3.exe','cmd.exe','timeout.exe','sleep.exe','du.exe' -and -not $procs.ContainsKey([int]$_.ParentProcessId) } |
  sort CreationDate | select ProcessId,Name,CreationDate,@{n='CPU_s';e={[math]::Round(($_.KernelModeTime+$_.UserModeTime)/1e7)}},CommandLine
# agent-browser Chrome roots (the user's own Chrome has no agent-browser in its command line)
$all | ? { $_.Name -eq 'chrome.exe' -and $_.CommandLine -match 'agent-browser' -and $procs[[int]$_.ParentProcessId].Name -ne 'chrome.exe' }
```

| Class | Kill when | How |
|---|---|---|
| `tail -f/-F … \| grep --line-buffered` watchers (the most common class, mostly from Workflow subagents) | dead parent **and** watched log silent ≥12 h or missing, even if the launching session is live | `taskkill` the **tail** only; the grep exits on EOF. Resolve relative paths by `Grep` over `~/.claude/projects/**/*.jsonl` for the filename and read the `cd` in the matching command. A Monitor's `timeout_ms` does not reap the pipeline. |
| `find /` | always | `taskkill /F` |
| agent-browser Chrome trees | pid file in `~/.agent-browser/<name>.pid` + session name not in any transcript written in the last ~day, or no pid file and Listen-only debug port | `agent-browser --session <name> close`; else `taskkill /PID <root> /T /F`; then delete the dead `%TEMP%\agent-browser-chrome-*` profile |
| poll loops (`bash …/poll*.sh`) | dead parent | `taskkill /T /F` |
| scratch servers / dev trees (`npm run dev`, `node server.js`, uvicorn) | dead parent + no Established/TimeWait on the port + no transcript mention of the port in >24 h + no live session started that minute | `taskkill /T /F` |
| stuck per-call hooks (`node ~/.claude/hooks/*.mjs`) and one-shot scheduled watchdog scripts | dead parent, older than a few minutes | `taskkill /F` |
| duplicate single-instance daemons (e.g. `cc-discord-presence`) | not the PID in its pid file or startup message | `taskkill /F` |
| WSL `bash -c` loops on `pgrep -f X` whose own command line matches `X`, so they never end and can keep the VM up (write `pgrep -f '[x]…'` to avoid them) | listed by `scripts/wsl-stuck-waiters.sh`: idling, and nothing else matches `X`. Under a live session, report and ask | `wsl -e bash scripts/wsl-stuck-waiters.sh PID…`; it checks each again before `TERM` |

## 3. Never kill these (they look like orphans but are designed to outlive their launcher)

- A dead-parent `bash.exe` whose subtree contains `Docker Desktop.exe`, `com.docker.*` or `wsl.exe`. `/T` on it kills Docker and every container. **Always BFS a subtree and read its names before `/T`.**
- `claude.exe --bg-pty-host … --session-id <sid>` (a background session; judge it by the `<sid>` transcript's write time) and `claude.exe daemon run`.
- `claude.exe --chrome-native-host`, the Framer relay (`@framer/agent … start-relay-server.js`), the agent-browser daemon while its session is live, and a Session-0 `conhost.exe`.
- Launchers of the owner's apps and vendor helpers (`cmd /c …` with a dead parent).
- Anything under a few minutes old. That's the WMI snapshot race or a live command's pipe stage (`cmd | tail -30`).
- Rig-detached `sh` chains whose log was written in the last few minutes.

## 4. Claude sessions: protect yourself, then report

1. Walk your own chain from `$PID` with a `$seen` guard (PID reuse makes chains cycle). Before any `taskkill`, BFS the target subtree (dequeue with `@($q | Select-Object -Skip 1)`) and assert your own root is not in it. PIDs can differ by one digit.
2. Profile the roots: a `claude.exe` whose parent isn't `claude.exe`. Report ancestry, process count, MB and 5 s CPU delta.
3. **Under a live terminal, editor or explorer: leave it.** DEAD-PARENT and not a bg/daemon host means a leaked session: kill it (`claude --resume` recovers it). Name the fattest idle tree in the report. Stale watchers under a *live* session: report them and recommend closing that tab.
4. Attribute rigs and orphans to a session from the process table first (command lines carry `<uuid>\scratchpad|tasks`). Transcripts are slow on a loaded box. Grep the `subagents/` tree when the top-level transcript has no mention. Transcript timestamps are UTC; convert before comparing with local times.

## 5. TEMP hogs

Size TEMP's children with the §5b robocopy pass (never `du` TEMP). Leave `claude\`, `jest`, `pytest-of-*` and `node-compile-cache` alone, but size `claude\s\*`: a dead session's scratchpad can hold tens of GB of model weights. Report it with its owning session; deleting it is the owner's call.
- `DiagOutputDir`: WSLg's `msrdc.exe` writes one `.etl` per WSL VM boot, under `RdClientAutoTrace\` (size it with `-Recurse`; the top level is empty). Delete files older than 3 h by `LastWriteTime`. The lasting fix is `guiApplications=false` in `.wslconfig`.
- VS Installer extractions (`????????.???` lowercase alnum dirs): they regrow daily. Delete them when older than 3 h by *both* creation and write time and no installer (`setup`, `vs_installer`, `msiexec`, `BackgroundDownload`) is running. A large random-named dir of `.vsix` and .NET SDK payloads is that updater's download cache and refills within minutes, so skip it. The lasting fix for both is disabling the scheduled task `\Microsoft\VisualStudio\Updates\BackgroundDownload` (owner's call).
- Dead `agent-browser-chrome-*` and `puppeteer_dev_chrome_profile-*` profiles: a profile is dead when no `chrome.exe` command line names its **full path**. One that's only minutes old is mid-launch.

**Delete recipe (the classifier blocks regex-looking deletes):** PowerShell computes and prints the safe set using `-like` + `[char]::IsLetterOrDigit` + `-ceq ToLower()`, excluding any name found in another process's command line (exclude `$PID`). Then a single Git-bash `rm -rf` loop over the **literal** names, re-checking `find "$d" -mmin -180 -print -quit` per dir right before each remove. Compute the live set and the delete set in the same pass. A wrong-profile delete once destroyed a live capture. Feed the loop `tr -d '\r' < list` (PowerShell writes CRLF, and `rm -rf` on a path with a trailing `\r` exits 0 as a silent no-op), test `[ -e "$d" ]` after each `rm`, and confirm with fresh system-drive free space and a directory count, never the loop's own counter.

A nearly full disk comes from git worktrees, WSL/Docker disk slack (§5b) or VS Installer dirs piling up in TEMP. If the repo has many git worktrees, they outweigh TEMP. Run these by their path in this skill's folder, from any checkout of the repo:
- `scripts/wt-classify.sh out.tsv`: per worktree, whether HEAD is in `origin/main`, dirty files and unpushed commits.
- `scripts/wt-prs.sh prs.tsv`: the PR state of each branch (needs `gh`).
- `scripts/retire-worktrees.sh list.txt salvage-dir log`: removes the listed worktrees that pass its checks. List only ones with `in_main=yes`, `ahead=0` and no tracked changes, and show the owner the list first. It keeps any worktree that is locked, has submodules, marks files skip-worktree or assume-unchanged, or sends files through a git filter other than LFS (e.g. `nbstripout`). Before removing one it unlinks junctions and symlinks up to 6 levels deep, and afterwards it deletes the local branch. Not salvaged: ignored files, `*.log` files, `__pycache__` and `.mypy_cache` folders, and commits reachable only from the worktree's reflog or `refs/worktree/*`.

`~/.cache/huggingface` is the owner's call.

## 5b. Option when the system drive is tight: compact the WSL and Docker disks

A `.vhdx` grows and never shrinks, so a disk can be tens of GB larger than what it holds.
1. **Size the drive** per folder, sequentially: `robocopy <dir> C:\__nonexistent_dest__ /L /S /XJ /NJH /NFL /NDL /BYTES /MT:32` (about 100k files/s). Git-bash `du` crawls node_modules for 20+ minutes, and a `Start-Job` throttle loop hung.
2. **Find the disks and their slack.** Distros: `BasePath` under `HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss\*`, plus `ext4.vhdx`. Docker's data is not there: `AppData\Local\Docker\wsl\disk\docker_data.vhdx`. Slack is the file size minus the used space inside: `wsl -d <distro> -e df -h /`, `wsl -d docker-desktop -e df -h /mnt/docker-desktop-disk`, `docker system df`.
3. **Owner gates.** `wsl --shutdown` kills other sessions' detached jobs, which outlive their launcher. `ps` the distro, attribute each job by the scratchpad id in its command line, and ask. Quitting Docker Desktop and clicking UAC are the owner's.
4. **Deletions, optional and before the trim** (they reach the drive only through the compact). `uv cache prune` frees little. `uv cache clean` frees only cache-only bytes (`find ~/.cache/uv -type f -links 1`); the rest is hardlinked into venvs. `docker system prune -f` is safe; compose recreates its containers. `docker volume prune` removes only anonymous volumes. `-a` also deletes unused named DB volumes, and after a container prune it deletes the ones those containers held: owner's call. `image prune -a` drops locally built images.
5. **Trim**, after the deletions: a second trim on the same mount reports 0 bytes and leaves the newly freed space unreclaimed. A distro: `wsl -d <distro> -u root fstrim -v /`. Docker's disk is mounted without `discard` and its distro has no `fstrim`, so use `wsl -d docker-desktop -e busybox fstrim -v /mnt/docker-desktop-disk`.
6. **Release the disk.** A distro: `wsl --shutdown`. Docker: `docker desktop stop` alone, no WSL shutdown. Confirm with `[IO.File]::Open($vhdx,'Open','Read','None')`.
7. **Compact.** Windows Home has no `Optimize-VHD`, so script diskpart: `select vdisk file="<vhdx>"`, `attach vdisk readonly`, `compact vdisk`, `detach vdisk`. Run it with `Start-Process -Verb RunAs -Wait cmd.exe "/c diskpart /s <script> > <log> 2>&1"`, then read the log: the calling shell can report exit 255 even when diskpart succeeded.
8. **Verify:** vhdx size and system-drive free space before and after. The distro boots with the same `df` used and a venv runs. After `docker desktop start`, the image and volume counts match and a DB volume mounts with its files.

## 6. Guards

- `taskkill` SUCCESS followed by a stale CIM row is normal; re-check after a beat.
- A process-count burst (2,000+) is usually a test suite, not a fork bomb. WMI may fail at the peak, so fall back to `Get-Process`.
- If the queue or system-drive free space moves mid-sweep, name the cause before claiming it. Use the 5 s delta, and `IOWriteBytesPersec` (same process class) for disk writers (an installer's own log names what it's installing).
- PowerShell: write `${var}:` inside double quotes. Write scripts to the scratchpad instead of using heredocs.
- Parallel scouts are fine for read-only work only. The driver re-derives every count and does every kill itself.
- Never relaunch another session's job. Its owner session does that, and two copies race (two model servers on one GPU).
- Never search the filesystem recursively and unscoped (`find /`, `Get-ChildItem -Recurse` over a whole code folder). It hangs in node_modules.

## 7. Report

1. A table of what was killed: class, count, evidence.
2. Queue length before and after, and system-drive free space before and after when disk was in scope. Don't report a RAM delta you didn't isolate.
3. **Left alone deliberately**: each live session or owner app, and why.
4. Prevention rules seen failing this time.

Add a new incident to `reference/case-log.md` (dated, one paragraph) only if it teaches a new rule. Change SKILL.md only when a rule changes, and keep it short.
