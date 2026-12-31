---
name: resource-sweep
description: Free CPU, RAM and disk on a Windows dev box. Finds and kills dormant processes (orphaned zombies like find / and tail|grep log watchers, headless Chrome colonies, dead npm trees, stale Claude sessions, WSL wait loops that can never end) and finds where a drive's space went and how to get it back (TEMP leftovers, WSL and Docker virtual disks and what they hold, dead swap files, model checkpoints, caches, agent transcripts, git worktrees, cluster slack on exFAT). Kills and deletes only what is provably dead, asks otherwise. Use when the box feels slow, when any drive is full or low, when asked why a drive is low or what is taking the space, or to free resources. Trigger: /resource-sweep
version: 3.0.1
---

# Resource Sweep

**Core rule:** auto-kill only what is provably unreachable: an orphan whose parent is dead, or a process class that can never end by itself. Anything attached to a live terminal belongs to an open tab, so report it and ask. Disk follows the same rule: delete only leftovers that are provably dead (no process names or holds them, and they are past their age gate). Whatever holds someone's work (weights, checkpoints, run outputs, caches, transcripts) is the owner's call, so report it with its size and what would free it.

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

## 5. Disk: find where the space went

Start from the drive, not from a suspect: the hog is rarely where the last sweep found it.

1. **Free space per drive:** `Get-CimInstance Win32_LogicalDisk`, at the start and again at the end.
2. **Size a folder's children,** then drill into the largest, one level and one pass at a time (about 100k files/s). Git-bash `du` crawls node_modules for 20+ minutes, and a `Start-Job` throttle loop hung.
   ```powershell
   Get-ChildItem -LiteralPath $dir -Force -Directory | ? { -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) } | % {
     $o = robocopy $_.FullName C:\__nonexistent_dest__ /L /S /XJ /NJH /NFL /NDL /BYTES /MT:32 /R:0 /W:0
     [pscustomobject]@{ GB = [math]::Round([double](($o -match '^\s*Bytes\s*:')[0] -replace '^\s*Bytes\s*:\s*(\d+).*','$1') / 1GB, 2); Path = $_.FullName }
   } | sort GB -Descending
   ```
   Add the folder's own files (`Get-ChildItem -File -Force`): the page file sits in the drive root.
3. **What grew:** `robocopy X:\ C:\__nonexistent_dest__ /L /S /XJ /MAXAGE:7 /MIN:262144000 /NJH /NJS /NDL /NC /BYTES /TS /FP /R:0 /W:0 /MT:32` lists every file over 250 MB written in the last 7 days as size, time (UTC) and path. Group it by day and by folder. It separates what is filling the drive now from what has sat there for months. Inside a distro: `find ~ -xdev -type f -newermt <date> -printf '%i %s %P\n'`, summed per folder with each inode counted once.
4. **The remainder:** used space minus the listed total is what the pass cannot read. That is folders that need admin (`System Volume Information`, `WindowsApps`) and, on exFAT, cluster slack.
5. **Look inside a virtual disk.** A `.vhdx` is one file to the pass. Size what it holds from inside: `wsl -d <distro> -e du -xh --max-depth=1 <dir>`. Take the numbers from one run: `du` counts a hardlinked file once per run, under the first folder that reaches it, so separate runs over a `uv` cache and the venvs linked into it don't add up.

| Where the space is | How to tell | What frees it | Whose call |
|---|---|---|---|
| TEMP leftovers | §5a | the §5a delete recipe | the sweep |
| A dead WSL VM's swap file, `%TEMP%\<GUID>\swap.vhdx` | WSL makes one per VM boot and normally removes it when the VM stops, so one left by a crash stays at full swap size. Dead when `[IO.File]::Open($f,'Open','Read','None')` succeeds (the running VM's is locked) and its folder is older than the VM's boot (`wsl -e uptime -s`) | delete the GUID folder | the sweep, on both proofs |
| A WSL or Docker `.vhdx` larger than what it holds | file size minus `df` used (§5b step 1) | §5b | the owner gates in §5b |
| A WSL `.vhdx` with no slack | compacting returns nothing; what it holds is the hog. Usually a `uv` cache (bytes no venv shares: `find ~/.cache/uv -type f -links 1`), model caches, run outputs and venvs | delete inside, then §5b from the trim on | owner |
| Full training checkpoints | each saved step repeats the whole model, so the folder is steps × model size. List the steps, the size of one, and which steps also exist as a smaller export | keep the steps a resume or an evaluation still needs | owner |
| Many small files on exFAT | a file takes whole clusters (`(Get-CimInstance Win32_Volume -Filter "DriveLetter='X:'").BlockSize`, 128 KB or more on a large card). Count the files at or under one cluster: the sizing pass plus `/MAX:<cluster bytes>`, second number of its `Files :` line. The loss is step 4's remainder | pack each small-file tree (transcripts, snapshots, logs) into one archive | owner |
| Agent transcripts and scratchpads | size `~/.claude/projects` per project, `~/.claude/jobs`, and each `%TEMP%\claude\s\*` with the time of its newest file | remove a finished project's or session's folder (its sessions can no longer be resumed) | owner |
| Model stores and idle VM images | `~/.ollama`, `~/.cache/huggingface`, a desktop app's VM bundle. A Docker disk whose last-write time is weeks old has not been started since | remove the models nobody loads any more | owner |
| Git worktrees | the scripts below | the scripts below | owner sees the list first |

**Git worktrees.** If the repo has many, they outweigh TEMP. Run these by their path in this skill's folder, from any checkout of the repo:
- `scripts/wt-classify.sh out.tsv`: per worktree, whether HEAD is in `origin/main`, dirty files and unpushed commits.
- `scripts/wt-prs.sh prs.tsv`: the PR state of each branch (needs `gh`).
- `scripts/retire-worktrees.sh list.txt salvage-dir log`: removes the listed worktrees that pass its checks. List only ones with `in_main=yes`, `ahead=0` and no tracked changes, and show the owner the list first. It keeps any worktree that is locked, has submodules, marks files skip-worktree or assume-unchanged, or sends files through a git filter other than LFS (e.g. `nbstripout`). Before removing one it unlinks junctions and symlinks up to 6 levels deep, and afterwards it deletes the local branch. Not salvaged: ignored files, `*.log` files, `__pycache__` and `.mypy_cache` folders, and commits reachable only from the worktree's reflog or `refs/worktree/*`.

## 5a. TEMP leftovers

Size TEMP's children with the §5 pass (never `du` TEMP). Leave `claude\`, `jest`, `pytest-of-*` and `node-compile-cache` alone, but size `claude\s\*`: a dead session's scratchpad can hold tens of GB of model weights. Report it with its owning session; deleting it is the owner's call.
- `DiagOutputDir`: WSLg's `msrdc.exe` writes one `.etl` per WSL VM boot, under `RdClientAutoTrace\` (size it with `-Recurse`; the top level is empty). Delete files older than 3 h by `LastWriteTime`. The lasting fix is `guiApplications=false` in `.wslconfig`.
- VS Installer extractions (`????????.???` lowercase alnum dirs): they regrow daily. Some hold only one or two `.json` manifests, or nothing; the rule is the same. Delete them when older than 3 h by *both* creation and write time and no installer (`setup`, `vs_installer`, `msiexec`, `BackgroundDownload`) is running. If one is running, wait for it to exit (the background download takes minutes) and compute the set again. A large random-named dir of `.vsix` and .NET SDK payloads is that updater's download cache and refills within minutes, so skip it. The lasting fix for both is disabling the scheduled task `\Microsoft\VisualStudio\Updates\BackgroundDownload` (owner's call). It runs on an idle trigger, so it fires several times an hour. `Disable-ScheduledTask` is refused without admin, so run `schtasks /Change /TN "\Microsoft\VisualStudio\Updates\BackgroundDownload" /DISABLE` through `Start-Process -Verb RunAs` (the owner clicks UAC) and read the task's state back.
- Dead `agent-browser-chrome-*` and `puppeteer_dev_chrome_profile-*` profiles: a profile is dead when no `chrome.exe` command line names its **full path**. One that's only minutes old is mid-launch.

**Delete recipe (the classifier blocks regex-looking deletes):** PowerShell computes and prints the safe set using `-like` + `[char]::IsLetterOrDigit` + `-ceq ToLower()`, excluding any name found in another process's command line (exclude `$PID`). Then a single Git-bash `rm -rf` loop over the **literal** names, re-checking `find "$d" -mmin -180 -print -quit` per dir right before each remove. Compute the live set and the delete set in the same pass. A wrong-profile delete once destroyed a live capture. Feed the loop `tr -d '\r' < list` (PowerShell writes CRLF, and `rm -rf` on a path with a trailing `\r` exits 0 as a silent no-op), test `[ -e "$d" ]` after each `rm`, and confirm with fresh system-drive free space and a directory count, never the loop's own counter. Two traps in that loop: Git Bash mounts the user's TEMP at `/tmp`, so `cygpath -u` turns a TEMP path into `/tmp/…` and a guard that compares it with `/c/Users/…` skips every file (compare `cygpath -m` forms); and the `find` re-check is not a formality, because a directory listing shows an old write time for a file a process still holds open, while `find` reads the real one.

## 5b. Option when the system drive is tight: compact the WSL and Docker disks

A `.vhdx` grows and never shrinks, so a disk can be tens of GB larger than what it holds.
1. **Find the disks and their slack.** Distros: `BasePath` under `HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss\*`, plus `ext4.vhdx`. Docker's data is not there: `AppData\Local\Docker\wsl\disk\docker_data.vhdx`. Slack is the file size minus the used space inside: `wsl -d <distro> -e df -h /`, `wsl -d docker-desktop -e df -h /mnt/docker-desktop-disk`, `docker system df`. No slack means nothing to compact: go to what the disk holds (§5).
2. **Owner gates.** `wsl --shutdown` kills other sessions' detached jobs, which outlive their launcher. `ps` the distro, attribute each job by the scratchpad id in its command line, and ask. Quitting Docker Desktop and clicking UAC are the owner's.
3. **Deletions, optional and before the trim** (they reach the drive only through the compact). `uv cache prune` frees little. `uv cache clean` frees only cache-only bytes (`find ~/.cache/uv -type f -links 1`); the rest is hardlinked into venvs. `docker system prune -f` is safe; compose recreates its containers. `docker volume prune` removes only anonymous volumes. `-a` also deletes unused named DB volumes, and after a container prune it deletes the ones those containers held: owner's call. `image prune -a` drops locally built images.
4. **Trim**, after the deletions: a second trim on the same mount reports 0 bytes and leaves the newly freed space unreclaimed. A distro: `wsl -d <distro> -u root fstrim -v /`. Docker's disk is mounted without `discard` and its distro has no `fstrim`, so use `wsl -d docker-desktop -e busybox fstrim -v /mnt/docker-desktop-disk`.
5. **Release the disk.** A distro: `wsl --shutdown`. Docker: `docker desktop stop` alone, no WSL shutdown. Confirm with `[IO.File]::Open($vhdx,'Open','Read','None')`.
6. **Compact.** Windows Home has no `Optimize-VHD`, so script diskpart: `select vdisk file="<vhdx>"`, `attach vdisk readonly`, `compact vdisk`, `detach vdisk`. Run it with `Start-Process -Verb RunAs -Wait cmd.exe "/c diskpart /s <script> > <log> 2>&1"`, then read the log: the calling shell can report exit 255 even when diskpart succeeded.
7. **Verify:** vhdx size and system-drive free space before and after. The distro boots with the same `df` used and a venv runs. After `docker desktop start`, the image and volume counts match and a DB volume mounts with its files.

## 6. Guards

- `taskkill` SUCCESS followed by a stale CIM row is normal; re-check after a beat.
- A process-count burst (2,000+) is usually a test suite, not a fork bomb. WMI may fail at the peak, so fall back to `Get-Process`.
- If the queue or a drive's free space moves mid-sweep, name the cause before claiming it, or report the move as not isolated. Use the 5 s delta, `IOWriteBytesPersec` (same process class) for disk writers (an installer's own log names what it's installing), and §5 step 3 with `/MAXAGE:1` for the files written in the window.
- PowerShell: write `${var}:` inside double quotes. Write scripts to the scratchpad instead of using heredocs.
- Parallel scouts are fine for read-only work only. The driver re-derives every count and does every kill itself.
- Never relaunch another session's job. Its owner session does that, and two copies race (two model servers on one GPU).
- Never search the filesystem recursively and unscoped (`find /`, `Get-ChildItem -Recurse` over a whole code folder). It hangs in node_modules.

## 7. Report

1. A table of what was killed: class, count, evidence.
2. Queue length before and after, and each swept drive's free space before and after. Don't report a RAM delta you didn't isolate.
3. When disk was in scope: where the space is (folder, GB), what grew, and each owner's-call item with its size and what would free it.
4. **Left alone deliberately**: each live session or owner app, and why.
5. Prevention rules seen failing this time.

Add a new incident to `reference/case-log.md` (dated, one paragraph) only if it teaches a new rule. Change SKILL.md only when a rule changes, and keep it short.
