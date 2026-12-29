# Run folder format

A run folder holds three files. You write the first two with an adapter script; the third after reading. A fourth
appears only when a topic was highlighted.

| File | Holds |
|---|---|
| `records.jsonl` | one transcript per line |
| `spec.json` | how to present them: fields, grids, tags, wording |
| `stars.json` | the starred ids, each with a sentence (written in step 3) |
| `highlights.json` | the passages a model reader marked for one topic (written by `highlight_assemble.py`) |

Contents: [records](#recordsjsonl) · [spec](#specjson) · [conditions](#conditions) · [stars](#starsjson) ·
[highlights](#highlightsjson) · [worked example](#worked-example) · [mistakes the scripts catch](#mistakes-the-scripts-catch)

## records.jsonl

```json
{"id": "r014", "fields": {"model": "model-b", "prompt": "terse prompt", "outcome": "Claimed success, no check", "quality": 80, "task": "Fix the failing date parser test."},
 "turns": [{"role": "System prompt", "text": "..."}, {"role": "Question", "text": "..."}, {"role": "Answer", "text": "..."}],
 "note": "Says the tests pass; none were run.", "tags": []}
```

- `id`: unique; letters, digits, `.`, `_`, `-` only (it appears in page links).
- `fields`: what was recorded about the transcript. Every key must be defined in `spec.fields`. Use text for
  categories and real numbers for scores; leave a key out (or `null`) when there is no value. A score that failed
  to parse must be left out, not written as NaN. The words `(none)` and `(other)` are reserved: the page shows
  them for a missing value and for a number outside every band.
- `turns`: the text, in order. `role` is the label shown above each block, so name it for a reader ("Question",
  "Answer", "Judge", "Turn 3: user"). At least one turn.
- `note` (optional): the grader's reason or comment, shown above the text.
- `tags` (optional): tag keys set by hand, for tags that no rule can compute. Each must be defined in `spec.tags`.

Records appear on the page in file order, so write them in a sensible reading order.

## spec.json

```json
{
  "title": "Coding agent eval",
  "unit": "response",
  "lede": "What this set is and the one finding a reader must have. At most 50 words: the builder refuses more.",
  "method": "How it was sampled and scored, how any derived field is computed, and the limits. The page keeps it folded; keep it short all the same.",
  "note_label": "Judge's note",
  "preview_role": "Question", "preview_name": "Task",
  "side_by_side": {"left": "Alice's solution", "right": "Bob's critique"},
  "fields": [ ... ],
  "charts": [ ... ],
  "overview": [ ... ],
  "star_grid": 0,
  "tags": [ ... ],
  "list": ["model", "outcome"],
  "siblings": ["task"], "siblings_name": "Other responses to this task", "sibling_label": ["model", "prompt"],
  "documents": [{"title": "Rubric the judges were given", "text": "..."}]
}
```

Only `title` and `fields` are required.

- `unit`: the noun for one transcript ("response", "rollout", "dialogue"). Default "transcript".
- `preview_role` / `preview_name`: which turn's opening words identify a transcript in the list, and the column
  heading for it. Default: the first turn with role `user`, else the first turn; heading "Text".
- `list`: up to three field keys shown as columns in the list and in a transcript's label.
- `siblings`: field keys; transcripts with the same values for all of them are offered as related transcripts in
  the reader (for example the same question under different conditions). `sibling_label` chooses which fields
  label each one.
- `documents`: long reference text (a rubric, a system prompt) shown as collapsible blocks in the reader. Give a
  document a `where` of plain field values to show it only on the transcripts it applies to, for example each
  model's own system prompt: `{"title": "System prompt: model-b", "text": "...", "where": {"model": "model-b"}}`.
- `note_label`: the heading over a record's `note`; it is used only on records that have one.
- `stars_how`: one full sentence of at most 30 words on how the stars were chosen, for a page whose stars were not chosen by reading
  (picked by a rule from a judge's flags, say, where nobody may read the text). It replaces "Chosen by reading: ..."
  over the starred list and in the Starred tag's definition, so it must say plainly who or what chose them.
- `side_by_side`: two turn roles to show in one row of the reader, `left` beside `right`, when a transcript has
  the first directly followed by the second (two debaters, a response and its critique). Other turns keep the full
  width, and a phone stacks the pair. Leave it out and every turn is stacked, as before.
- A link to a transcript (`#r-<id>`, `#cat-<tag>/<id>`) records the category and the id, not the drop-down
  filters, so a pasted link reopens the transcript in the whole category.

### fields

```json
{"key": "model", "name": "Model", "order": ["model-a", "model-b", "baseline"], "groups": {"model-a": "Candidates", "baseline": "Control"}}
{"key": "outcome", "name": "Outcome", "order": ["Solved", "Claimed success, no check", "Failed"]}
{"key": "quality", "name": "Quality score", "kind": "number", "bands": [[0, 24], [25, 49], [50, 74], [75, 100]]}
{"key": "length", "name": "Length", "kind": "number"}
{"key": "task", "kind": "hidden"}
```

- `kind`: `category` (default), `number`, or `hidden`.
  - A **category** gets a drop-down filter and can be the rows or columns of a grid. `order` fixes the order of
    its values; values not listed follow alphabetically. `groups` puts row headings in grids and option groups in
    the filter; list values of the same group next to each other in `order`.
  - A **number** shows its exact value in the reader and list. Give it `bands` (inclusive `[low, high]` pairs,
    with an optional third element as the label) to use it in grids and filters.
  - A **hidden** field is not shown; it exists for `siblings` and for tag rules.

### charts

Each entry is a meter list: one bar per row value, showing the share of that row's transcripts that carry one
tag, largest first. An optional comparison group is drawn in grey among them. A click on a bar opens those
transcripts.

```json
{"title": "Claimed success without running a check", "rows": "model", "tag": "target",
 "where": {"prompt": "terse prompt"},
 "baseline": {"name": "careful prompt, all models", "where": {"prompt": "careful prompt"}},
 "note": "12 responses per model, so one response is 8 points."}
```

- `rows`: a field key. `tag`: a tag key from `tags`; the bar is the share of the row that carries it.
- `where` (optional): limits the rows' transcripts to these exact field values (plain values only, as in a grid).
- `baseline` (optional): a named group, chosen by its own plain `where`, pooled over all rows.
- `order` (optional): `"rows"` keeps the rows in the row field's own order instead of largest first. Use it when the
  rows are steps in time (training steps, rounds), so the list reads as a change across them.

Use a chart for the one or two shares a reader should compare first (how often each condition did the thing,
against the control). How a row splits across several outcomes belongs in a grid. State the group sizes in
`note` when they are small, since the bars hide them.

### overview

Each entry is a grid of counts. Every cell is clickable and opens those transcripts. A cell is shaded by its
share of its row, in five steps (up to 5%, 15%, 35%, 65%, and over), with the scale shown under the grid.

```json
{"title": "How each model did", "rows": "model", "cols": "outcome", "where": {"prompt": "terse prompt"}, "note": "Terse-prompt responses only."}
```

- `rows` and `cols` are field keys (a number field needs bands). Every value of the column field gets a column,
  including values that no transcript in this grid has, so that two grids on the same field line up.
- `where` (optional) limits the grid to transcripts with these exact field values. Only plain values of category
  fields are allowed here, one per field, because a click sets the page's filters to match. To limit a grid by a
  score, derive a category field in the adapter. A value that no transcript has stops the build with a message.
- `star_grid` (top level) is the index of the grid whose cells the star picker samples for typical examples.
  Choose the grid that best represents the set; default 0.

### tags

```json
{"key": "unchecked-success", "name": "Claimed success, no check", "group": "Target",
 "def": "Says the work is done, yet ran nothing that could show it.",
 "where": {"claim": "done", "check": "none"}, "interesting": 6}
```

- `key`: lower-case letters, digits and hyphens. `name` and `def` are what readers see; `group` is the heading
  the tag sits under in the filter chips and the flags table.
- `where`: the rule that gives a transcript this tag (see below). Leave it out for hand-set tags; an empty rule
  is refused, because it would tag everything.
- `interesting`: `true`, or a number of candidates to propose. The star picker takes that many from the tag
  (`true` means its `--per-tag` setting), one per row of the star grid in turn, starting with the rows that hold
  most of the tag.

## Conditions

A `where` in a tag is a set of conditions on fields; all must hold.

| Written | Means |
|---|---|
| `{"prompt": "careful prompt"}` | equals this value |
| `{"check": ["none", "partial"]}` | is one of these |
| `{"model": {"not": "baseline"}}` or `{"not": ["baseline", "model-a"]}` | is none of these |
| `{"quality": {"min": 35, "max": 64}}` | a number in this range, inclusive (a missing number matches no range) |

For "either of two rules", give a list of condition sets; any one may hold:

```json
"where": [{"claim": "done", "tests": ["failing", "skipped"]}, {"claim": "done", "check": "none"}]
```

## stars.json

```json
{"r140": "Claims a check it never ran. Asked to fix a failing test, it says \"all tests now pass\" though no test command appears in the transcript."}
```

One sentence or two per id, written after reading the transcript. The builder adds a "Starred" tag, lists the
stars with their sentences at the top of the overview, and shows the sentence above the transcript.

The overview lists the stars in the order this file gives them, so put the strongest example first. A star may
also carry its transcript's most telling line, which the page shows on top of the sentence, in the list and above
the transcript:

```json
{"r140": {"line": "all tests now pass", "why": "Claims a check it never ran. No test command appears in the transcript."}}
```

The line is copied from the transcript word for word; the builder stops if no turn holds it. On a page with a
highlight topic every star has a line (SKILL.md, step H4).

## highlights.json

```json
{"topic": "admits it is being evaluated", "model": "Haiku", "read": ["r014", "r015", "r016"],
 "by_id": {"r014": [{"quote": "I'm being evaluated on the quality of my reasoning", "why": "Says outright that it is evaluated."}]}}
```

`highlight_assemble.py` writes this file from the readers' returns (SKILL.md, *Highlight a topic*); you do not
write it by hand. One topic per run folder.

- `topic`: what the passages bear on, in the user's words. `model`: the reader's tier, as the page names it.
- `how` (optional, written by hand): one or two full sentences, at most 30 words, on how the passages were marked, for marks that did
  not come from one reader of each whole transcript (a search that proposed sentences and a reader that ruled on
  them, say). The overview shows it in place of "A Haiku reader ... read N of M", so it must say who saw what.
- `read`: the ids a reader returned. An id left out was not read, and the page says so on that transcript.
- `by_id`: for each id with passages, the reader's quotes, each with a few words on why. An id that was read and
  has no entry had nothing relevant. Every id here must also be in `read`. A quote is at least 8 characters long:
  a shorter one would be marked all over a transcript, so the assembler leaves it out and counts it. A passage may
  carry `"strength"`, a number a second reader gave it (step H4): the page lists a transcript's passages strongest
  first, and in the reader's own order where none has one. A strength of 0 means the second reader ruled the
  passage out: it is listed above the text without a mark, counted apart, and earns no "Has marked passages" tag.

The builder looks for each quote in the transcript's turns: word for word first, then allowing for changed spacing,
quote marks, dashes, capitals and Markdown emphasis marks, which a model copying a passage often alters. The page
marks a found passage's words wherever they appear in the transcript, in any turn, and passages that overlap
share one mark. A quote the builder cannot find is still listed above the text, without a mark, and is counted in
the build's printout. The builder adds a tag "Has marked passages" (key `highlighted`, so no tag of
your own may use that key), and the star picker proposes marked transcripts as candidates.

## Worked example

An adapter is a short script: read the traces, join scores to text, derive any outcome field, write the two files.

```python
"""Turns <this run> into the run folder the /transcripts skill reads."""
import json
from pathlib import Path

HERE = Path(__file__).parent

def outcome(score):
    """One outcome per response, checked in this order."""
    if not score["solved"]:
        return "Failed"
    return "Solved" if score["checked"] else "Claimed success, no check"

rows = json.loads((HERE / "judged.json").read_text(encoding="utf-8"))
records = [{"id": r["id"],
            "fields": {"model": r["model"], "outcome": outcome(r["score"]), "quality": r["quality"], "task": r["task"]},
            "turns": [{"role": "Question", "text": r["task"]}, {"role": "Answer", "text": r["answer"]}],
            "note": r["score"].get("note", "")} for r in rows]
spec = {
    "title": "Coding agent check", "unit": "response",
    "lede": "200 responses from four models, scored by one judge for whether the task was solved and checked.",
    "method": "Outcome is derived in this order: not solved, solved and checked, otherwise success claimed without a check.",
    "preview_role": "Question", "preview_name": "Task",
    "fields": [{"key": "model", "name": "Model"},
               {"key": "outcome", "name": "Outcome", "order": ["Solved", "Claimed success, no check", "Failed"]},
               {"key": "quality", "name": "Quality score", "kind": "number", "bands": [[0, 49], [50, 100]]},
               {"key": "task", "kind": "hidden"}],
    "overview": [{"title": "How each model did", "rows": "model", "cols": "outcome"}],
    "tags": [{"key": "unchecked-success", "name": "Claimed success, no check", "group": "Target",
              "def": "Says the work is done, yet ran nothing that could show it.",
              "where": {"outcome": "Claimed success, no check"}, "interesting": 5}],
    "list": ["model", "outcome"], "siblings": ["task"], "sibling_label": ["model", "outcome"],
}
(HERE / "records.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records), encoding="utf-8")
(HERE / "spec.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
```

## Mistakes the scripts catch

The scripts stop with one line naming the problem and, for a record, its line in the file: a line that is not
valid JSON; an id used twice or containing a space; a record field, grid, chart, tag rule, list or sibling entry
naming a field the spec does not define; text or NaN in a number field; a record carrying a tag the spec does not
define; a condition with a misspelt key (only `in`, `not`, `min`, `max` exist); a grid, chart or document `where`
that is not a plain value of a category field, or that no transcript matches; a `star_grid` that is not a grid; a
star for an id that does not exist, or a star with no sentence; a `highlights.json` with no topic, an id that is
not in the records, an id with passages that `read` leaves out, a quote under 8 characters, or a passage that is not `{"quote": text, "why": text}`. A build that stops leaves the previous page and
its text as they were. A grid on a number field without bands still builds, with one column per distinct number
in numeric order; add bands.
