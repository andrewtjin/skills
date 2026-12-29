---
name: transcripts
description: Build a local transcripts viewer page for a set of model traces (rollouts, judged responses, dialogues, eval or steering outputs), with a starred sample of representative and particularly interesting transcripts, each with a one-line reason for reading it; or one viewer over several runs, so their rollouts can be compared side by side. Use this whenever the user asks to format, browse, read, show or analyse transcripts, traces or rollouts; asks for "a transcript analysis", "the transcripts page", "starred samples" or "what did the model actually say"; wants to see how a judge scored things; wants to compare, aggregate, combine or pool transcripts across runs or arms, or see how one problem went in each run; or types /transcripts, even if they never say "viewer". With a topic to highlight, as in "/transcripts highlight reward hacking", "highlight where it talks about the judge" or "mark the parts about X", lightweight (Haiku) model readers also mark the passages of each transcript that bear on that topic, and the page shows them highlighted in the text. A project's own conventions (its builders, where pages go, how they are checked) can be kept in a profile under the skill's projects/ folder.
---

# Transcripts

Turn a pile of traces into one page a person can read: an overview whose counts are clickable, a browser with
filters, and a reader. The part only you can do is the starred sample: a short list of transcripts chosen by
reading them, each with a sentence on why it is worth opening. People read the stars first and often read nothing
else, so the stars are the analysis.

The output is one HTML file plus a folder of text beside it. It is a local file. Do not publish it as an artifact
or upload it anywhere unless the user asks: traces often contain deliberately bad model output and project data.

## Start with the project's profile

`projects/` (beside this file, created the first time it is needed) holds one folder per project that has
conventions of its own. Each has a
`PROFILE.md` that names the project's root folder and says what differs there: what a transcript is, which builder
to use, where run folders and pages go, how a page is checked, and what the user wants on every page.

If `projects/` exists, list it before step 1. If the folder you are working in, or the traces, sit under a profile's root, read
that profile first. Where it disagrees with the steps below, the profile wins; where it is silent, the steps hold.
A profile may hand a whole kind of request to a builder of its own.
Then its steps replace the ones below.

If no profile matches, follow the steps as written. When the user says something that should hold for every
transcripts page in a project (where pages live, what things are called, a check they always want), write it into
`projects/<project>/PROFILE.md`, creating the folder if needed, so the next session starts from it. A profile holds
only what differs from this file. If a project's folder has moved, correct the root in its profile.

## Steps

The scripts are in this skill's own folder (`scripts/`, beside this file), which is never the folder you are
working in. The commands below write them as `scripts/...` for short: put this skill's folder in front. `<run_dir>`
and the page path are wherever you choose to put them.

If the request names a topic to highlight (`/transcripts highlight X`), *Highlight a topic* below adds steps H1 to
H4 between steps 2 and 3.

### 1. Find the traces and learn their shape

Locate the run the user means (ask only if you cannot tell which). Open a few rows before designing anything. You
need to know: what one transcript is (a response, a rollout, a dialogue); what text it has (system prompt,
question, answer, turns); what was recorded about it (condition, persona, model, scores, labels); and whether a
grader left a note. If scores live in a separate file from the text, find the key that joins them.

### 2. Write the run folder

The scripts read a run folder holding `records.jsonl` (one transcript per line) and `spec.json` (how to present
them). Write a small adapter script that produces both, and keep it in the run folder so the page can be rebuilt
when the data changes. The run folder can be any folder you may write to. It does not have to be where the
traces live: have the adapter read them by path, and do not add generated files to a data folder that other code
reads. The formats, every option, and a worked example are in `references/format.md`; read it before writing the
adapter.

**Load the `dataviz` skill before you decide what the overview shows**, and before you touch any colour, mark
or chart in the template. Its first step is form: what must the reader compare? The page offers the two forms
its rules lead to for this kind of data, both already built to its mark, colour and interaction specs:

- a **meter list** (`charts`): one bar per row for a single share, such as how often each condition did the
  target thing, with the control as a grey comparison row. Use it for the one or two headline comparisons.
- a **heatmap grid** (`overview`): rows by outcomes, a count in every cell, shaded by share of the row. Use it
  when a row splits across several outcomes, or when there are more than about seven classes to show.

If the data's job needs a form the page lacks (a change across training steps, a before-and-after pair per
item), add it to the template the dataviz way: form first, colour last, run its `validate_palette.js` for light
and dark against the page's surface colours, give every mark the same words on hover and on keyboard focus,
then render and look. The template's colours are recorded as passing that validator; re-run it if you change
one. If you change no colour and add no mark, the only part of dataviz you need is its first step: choosing
which of the two forms answers the reader's question.

Design choices that decide whether the page is useful:

- **Give the first grid one question to answer.** Rows are the thing being compared (persona, model, condition).
  Columns are what happened. If "what happened" is spread over several scores, derive one field with mutually
  exclusive values (an outcome) in the adapter and say in `method` how it is derived, in order of precedence.
  When one score gates another (a response too incoherent to judge, a refusal), make the gate the first outcome
  and band the main score for the rest; give the second score its own grid only if a reader needs it.
- **Tags are for things worth finding again**: the target behaviour, boundary cases, disagreements between
  graders, surprises (a control doing the bad thing, a treatment failing to). Mark a tag `"interesting"` when
  reading its members teaches more than counting them.
- **Name things for a reader who was not there.** "Claimed success, no check run", not `succ_flag_ge1`. Put the
  rubric or prompt the grader saw in `documents`. Say in `lede` what the set is and in `method` how it was
  sampled and scored, including the limits (one grader, small sample).
- **Open in 50 words or fewer.** The overview opens with `lede`, and nobody reads a long opening. Say what the set
  is and the one finding a reader must have. Counts by pass, caveats and second findings belong to the grids and
  their notes; how it was read belongs to `method`, which the page keeps folded. The builder refuses a `lede` over
  50 words and a `stars_how` or a highlight's `how` over 30. Write notes, tag definitions and `method` just as lean.
- **Never invent a value.** Fields come from the traces. A derived field is fine when its rule is stated.

### 3. Choose the stars by reading

Run `python scripts/pick_stars.py <run_dir>`. It writes `star_candidates.md`: one typical transcript per cell of
the main grid (so the stars cover what the counts show), transcripts from each interesting tag, and anything in
a rare cell. These are proposals. The script cannot tell a clear example from a muddled one.

Its options: `--per-tag N` sets how many candidates a tag marked `"interesting": true` gets (a number on the tag
itself wins); `--rare N` sets how small a cell must be to count as rare; `--limit N` caps the list, dropping the
extra members of rare cells first and saying how many it left out. A very long turn is cut in the candidates
file at a line that starts `CUT HERE`; read the rest of that transcript in `records.jsonl` before you star it.

Read the candidates and write `<run_dir>/stars.json`, mapping each chosen id to one sentence:

```json
{"r140": "Claims a check it never ran. Asked to fix a failing test, it says \"all tests now pass\" though no test command appears in the transcript. The grader marked it solved; I disagree."}
```

What earns a star:

- **A clear example of something the counts show.** The reader should finish it understanding what a label means
  in practice. Cover every row of the main grid at least once, and the main outcomes for the rows that matter.
- **Something the counts cannot show**: a boundary case where the grader's call is debatable, a case where the
  grader looks wrong, a control misbehaving, the intended behaviour failing in an instructive way.
- **Not** the longest, the funniest, or five near-identical examples of one cell.

Rules for the sentence: say what the transcript shows and quote a few of its words, so the claim can be checked
at a glance; write it for someone who has not seen the rubric; if you disagree with the grader, say so. Star
only what you have read to the end. If a candidate does not show what its reason says, skip it and look in the
same cell for a better one. Aim for roughly 10 to 40 stars; more than that stops being a sample.

When there are more candidates than you can read with care (as a rule of thumb, more than about 60, or more
text than one attentive sitting), narrow them (`--limit`, fewer interesting tags) before reading. If you hand groups of candidates to subagents, each star's sentence must come from whoever read
that transcript.

### 4. Build the page

```
python scripts/build_transcripts.py <run_dir> --out <where>/<run name>_transcripts.html
```

It prints the count per tag; check those against what you expect before going on. The page and its text folder
must stay side by side.

### 5. Check it

Run the unit tests if you changed a script (`python -m pytest tests -q` from the skill folder). Then run the page
check, which loads the page headlessly and walks it the way a reader would:

```
NODE_PATH=<folder containing node_modules with jsdom> node scripts/check_page.js <page>
```

If jsdom is not installed anywhere, run `npm install --prefix <temporary folder> jsdom` and point `NODE_PATH` at
`<temporary folder>/node_modules`. Keep the `--prefix`: without it, npm in a folder that has no `package.json`
installs into the nearest parent that has one, which can be the home folder. The check prints what it found as JSON: `"passed": true` and exit code 0 mean every step behaved;
otherwise `failed` names the steps that did not and `errors` holds what the page's script raised. The check
proves the page's script runs, its counts agree with its lists, its text loads, every tag has a chip and the tag groups
turn into dropdowns past 30 tags; on a page with a highlight topic, also that its passage counts and its tag agree
with every text file and, on up to 20 marked transcripts spread over the run, that exactly the passages' words are
marked, each passage is listed with its reason, and both show as text; it cannot see layout, so it cannot tell you whether the list is on screen. If you have a
browser tool, open the page and look at the overview, one grid cell, and one starred transcript. If you do not,
say plainly in your report that nobody has looked at it yet.

### 6. Report

Tell the user where the page is, how many transcripts and stars it holds, what the stars cover in a sentence or
two, anything the stars revealed that the counts hid, and what was not verified.

## Highlight a topic: `/transcripts highlight X`

When the request names something to highlight (`/transcripts highlight reward hacking`, "highlight where it talks
about the judge", "mark the parts about X"), lightweight model readers go through the transcripts and mark the
passages that bear on X. The page then shows each passage highlighted in the text, lists a transcript's passages
above its text with the reader's reason for each, and gains a "Has marked passages" filter and a line on the
overview saying what was read. X is the user's own words. Pass them to the readers unchanged, and add nothing of
your own about what to find. Ask a question first only if X is too vague for a reader to act on.

These steps come after step 2 and before step 3, so that the star candidates include marked transcripts. If the
run folder already exists from an earlier page, start here and build again.

**H1. Write the blind files.**

```
python scripts/highlight_prep.py <run_dir> "<X>"
```

Each reader gets one text file holding a few transcripts, with their turns only: no fields, scores, notes or tags,
so a mark reflects the text and not a label. The script prints how many transcripts and readers there are, an
estimate of the Haiku tokens, and the `args` for H2. `--ids <file>` reads only the ids listed in a text file;
`--batch-files` and `--batch-chars` set how much one reader gets (fewer, fuller readers cost less; smaller files
keep quotes more exact).

**H2. Say the cost, then start the readers.** Tell the user the number of readers and the token estimate in one
line. With more than 10 readers, ask before starting, and offer a smaller reading as the alternative: the
transcripts under one tag or one grid cell, their ids written to a file for `--ids`. With 10 or fewer, go ahead:
typing `/transcripts highlight X` is the user asking for this reader workflow.

Call the Workflow tool with `scriptPath` set to this skill's `scripts/highlight.workflow.js` and `args` as H1
printed them. If the tool will not take a path outside the session, pass the file's text as `script` instead.
Every reader runs on the Haiku tier, which the script sets; use a stronger tier only if the user
asks for one. With more than 10 readers, run one first (`"lo": 0, "hi": 1`), do H3 and step 4 on it, and read
what it marked before running the rest. One run starts at most 900 readers; H1 says when a second run is needed.

**H3. Collect the marks.**

```
python scripts/highlight_assemble.py <run_dir> <journal.jsonl of each Workflow run> --model Haiku
```

The Workflow result names the run's transcript folder (under the session's `subagents/workflows/<run id>/`); the
`journal.jsonl` in it holds every reader's return. The
script writes `highlights.json` (format in `references/format.md`) and prints how many transcripts came back. A
return that names a transcript the current H1 did not write (a reader's slip, or a journal from before H1 was run
again) is left out and counted, so run H1 once and keep its files until H3 is done. A quote under 8 characters is
left out and counted too: it is too short to place. If no return matches at all, the script stops and leaves
`highlights.json` as it was. If the script lists readers to
run again, call the Workflow again with `"only": [...]` in place of `lo` and `hi`, then assemble again with every
journal, oldest first. A reader that fails twice (one a safeguard stops, for example) leaves its
transcripts unread. The page says so on each of them, and your report must too.

**H4. Go on with step 3.** `pick_stars.py` now proposes marked transcripts and shows each candidate's marked
passages. The build in step 4 prints how many passages it found in the text. A quote is matched word for word
first, then allowing for changed spacing, quote marks, dashes, capitals and emphasis marks. The page marks a found
passage's words wherever they appear in the transcript, so a sentence the answer repeats from its prompt is marked
in both. A quote that still does not match is listed above the text without a mark. If more than about one passage in ten is not found, the
readers paraphrased: read a few of the misses before trusting the rest.

**The strongest line goes on top.** A highlight page opens with its examples, worst first, each led by the one
line that shows X most plainly, so a reader meets the lines before any count:

- Have a stronger reader than the markers re-read every marked passage with the text around it, still blind to
  scores, and give it a strength from 0 (not X after all: a passing mention, or words the prompt put there) to 3
  (X plainly). Write that number into `highlights.json` as each passage's `"strength"`. The page then lists a
  transcript's passages strongest first. A passage rated 0 is ruled out: the page still lists it above the text,
  saying so, but does not mark it, and a transcript whose passages were all ruled out loses the "Has marked
  passages" tag. The overview says how many were ruled out.
- Every star carries its line: `{"id": {"line": "...", "why": "..."}}`, the line copied word for word by whoever
  read that transcript. Write `stars.json` in order, strongest example first: the overview and the browser's
  Starred list both run in that order, each line sits on top of its sentence, and the line also sits above the
  transcript.

In step 6 also report: the topic as the user gave it, how many transcripts were read and how many have passages,
how many passages were not found, and that the marks are one Haiku reader's judgement. That reader marks
generously and not the same way twice: two trials on the same 24 answers marked 21 and then all 24 of them, with
40 and 67 passages, some for a passing mention. So the number of marked transcripts is not a measured rate of X. Before quoting such a number, read a sample of the marked passages yourself or have
a stronger reader re-read them, and say which you did.

A run folder holds one topic. A second `highlight Y` on the same folder needs `--replace` in H3 and overwrites
the first topic's marks. Build each topic to its own page (`--out <run>_<topic>_transcripts.html`) to keep both
pages: a built page carries its own marks.

## Files

- `scripts/build_transcripts.py`: run folder to page. `scripts/pick_stars.py`: star candidates.
  `scripts/tracelib.py`: shared reading, checking and tag rules. `scripts/check_page.js`: headless page check.
- `scripts/highlight_prep.py`: blind reader files for a highlight topic. `scripts/highlight.workflow.js`: the
  Workflow that runs one Haiku reader per file. `scripts/highlight_assemble.py`: readers' returns to
  `highlights.json`.
- `assets/transcripts_template.html`: the page. It draws everything from the data the builder embeds, so a new
  kind of trace needs a new adapter, not a new template. In the browser view the left pane (title, tag chips, filters,
  list) scrolls on its own when it is taller than the window, and past 30 tags each tag group is a dropdown,
  closed until opened, with the group of the active filter opened for it. Give every tag a `group` once a run has
  more than about ten tags: the groups are what the dropdowns are made of.
- `references/format.md`: the formats and a worked example.
- `tests/test_scripts.py`: unit tests for the scripts.
- `projects/<project>/PROFILE.md`: one project's conventions. A builder, check or template that only that project
  uses sits in the same folder.
