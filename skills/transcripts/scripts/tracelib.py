"""Shared pieces of the /transcripts skill: reading a run folder, checking it, and deciding which tags a record has.

A run folder holds records.jsonl (one transcript per line), spec.json (how to present them) and, once the stars are
chosen, stars.json. The builder and the star picker both read the folder through this module, so they always agree
on values, bands, tags and error messages. The formats are described in references/format.md.

Standard library only, so the skill runs on any Python 3.9+ without installing anything.
"""
import json
import math
import re
import sys
from pathlib import Path

ID_RE = re.compile(r"[A-Za-z0-9._-]+")         # ids appear in page links, so they must be link-safe (used with fullmatch)
TAG_RE = re.compile(r"[a-z0-9-]+")             # tag keys appear in page links too
STAR = "starred"                               # the tag the builder adds to every record named in stars.json
HIGHLIGHT = "highlighted"                      # the tag the builder adds to every record with a passage in highlights.json
# A model copying a quote often changes the kind of quote mark or dash; each of these matches any of its kind.
_LOOSE = {c: "[\"“”„]" for c in "\"“”„"}
_LOOSE.update({c: "['‘’‚]" for c in "'‘’‚"})
_LOOSE.update({c: "[-‐‑‒–—−]" for c in "-‐‑‒–—−"})
MIN_QUOTE = 8                                  # a shorter quote would be marked all over a transcript; it is not placed
NONE = "(none)"                                # shown where a record has no value for a field
OTHER = "(other)"                              # shown where a number falls outside every band
KINDS = {"category", "number", "hidden"}
CONDITION_KEYS = {"in", "not", "min", "max"}
MAX_WORDS = {"lede": 50, "stars_how": 30, "how": 30}  # the overview opens with these, and nobody reads a long opening


def too_long(where, key, text):
    """Refuse text the overview opens with when it runs past its word limit."""
    n = sum(bool(re.search(r"\w", w)) for w in text.split())
    if n > MAX_WORDS[key]:
        raise SpecError(f"{where}: \"{key}\" has {n} words and the overview shows at most {MAX_WORDS[key]}. Say what the set is and the one "
                        "finding a reader must have; the grids, the notes and \"method\", which the page keeps folded, carry the rest.")


class SpecError(ValueError):
    """A problem in the run folder that whoever prepared it has to fix. The message says what and where."""


def run_cli(main):
    """Run a script's main(): UTF-8 output on any console, and a run-folder problem as one plain line, not a traceback."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles default to cp1252
    try:
        main()
    except SpecError as problem:
        sys.exit(f"Cannot use this run folder: {problem}")


def load_json(path):
    """A JSON file, or a SpecError naming the file and line when it does not parse."""
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise SpecError(f"{path} is not valid JSON: {e.msg} at line {e.lineno}, character {e.colno}") from None


def read_run(run_dir):
    """Load (spec, records, stars) from a run folder and check them. stars is {} until stars.json exists."""
    run_dir = Path(run_dir)
    for name in ("spec.json", "records.jsonl"):
        if not (run_dir / name).exists():
            raise SpecError(f"{run_dir / name} is missing; see references/format.md for what it holds")
    spec = load_json(run_dir / "spec.json")
    records, lines = [], []
    for n, line in enumerate((run_dir / "records.jsonl").read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as e:
            raise SpecError(f"{run_dir / 'records.jsonl'} line {n} is not valid JSON: {e.msg} at character {e.colno}") from None
        if not isinstance(record, dict):
            raise SpecError(f"{run_dir / 'records.jsonl'} line {n} must be one JSON object")
        records.append(record)
        lines.append(n)                           # the line in the file, so messages point at the right place
    stars_path = run_dir / "stars.json"
    stars = load_json(stars_path) if stars_path.exists() else {}
    check(spec, records, stars, lines)
    return spec, records, stars


def read_highlights(run_dir, records):
    """highlights.json from a run folder, checked against the records, or None when the run has none.

    It holds {"topic": what the passages bear on, "model": the reader's tier, "read": [ids the reader returned],
    "by_id": {id: [{"quote": verbatim text, "why": a few words}, ...]}}; see references/format.md.
    """
    path = Path(run_dir) / "highlights.json"
    if not path.exists():
        return None
    hl = load_json(path)
    if not isinstance(hl, dict) or not isinstance(hl.get("topic"), str) or not hl["topic"].strip():
        raise SpecError(f"{path} needs a \"topic\": the words the passages were chosen for")
    by_id, read = hl.get("by_id") or {}, hl.get("read") or []
    if not isinstance(by_id, dict) or not isinstance(read, list) or not all(isinstance(rid, str) for rid in read):
        raise SpecError(f"{path}: \"by_id\" must map ids to lists of passages and \"read\" must list ids")
    if not isinstance(hl.get("how", ""), str):
        raise SpecError(f"{path}: \"how\" must be a sentence on how the passages were marked")
    too_long(path, "how", hl.get("how", ""))
    unknown = sorted((set(by_id) | set(read)) - {r["id"] for r in records})
    if unknown:
        raise SpecError(f"{path} names ids that are not in records.jsonl: {unknown[:10]}")
    for rid, passages in by_id.items():
        if not isinstance(passages, list) or not all(isinstance(p, dict) and isinstance(p.get("quote"), str)
                                                     and p["quote"].strip() and isinstance(p.get("why", ""), str)
                                                     and type(p.get("strength", 0)) in (int, float)
                                                     for p in passages):
            raise SpecError(f"{path}: {rid} needs a list of {{\"quote\": text, \"why\": text}}, each with an optional \"strength\" number")
        if any(len(p["quote"].strip()) < MIN_QUOTE for p in passages):
            raise SpecError(f"{path}: {rid} has a quote shorter than {MIN_QUOTE} characters, too short to place in the text")
        if rid not in read:
            raise SpecError(f"{path}: {rid} has passages but is not listed in \"read\"")
    return hl


def locate(turns, quote):
    """A model's quote as it stands in the transcript's text, or None when no turn holds it.

    Word for word first; then ignoring differences in spacing, quote marks, dashes, case and where Markdown's * and _
    emphasis marks sit, since a model copying a long passage often changes those. The page marks every occurrence of
    the returned text, so no offset crosses languages.
    """
    texts = [t.get("text") or "" for t in turns]
    if any(quote in text for text in texts):
        return quote
    words = [w for w in (word.strip("*_") for word in quote.split()) if w]
    if not words:
        return None
    # A match may not start inside a run of emphasis marks: without that, a long run is searched from every position.
    loose = re.compile(r"(?<![*_])" + r"\s+".join("[*_]*" + "".join(_LOOSE.get(c, re.escape(c)) for c in w) + "[*_]*"
                                                 for w in words), re.I)
    for text in texts:
        m = loose.search(text)
        if m:
            return m.group(0)
    return None


def field_map(spec):
    """Fields by key."""
    return {f["key"]: f for f in spec["fields"]}


def band_label(band):
    """The label of one number band: its own third element, or 'lo–hi'."""
    return band[2] if len(band) > 2 else f"{band[0]:g}–{band[1]:g}"


def shown(field, value):
    """The value a record shows for a field in grids and filters: a category as text, a number as its band."""
    if value is None or value == "":
        return NONE
    if field.get("kind") == "number":
        for band in field.get("bands") or []:
            if band[0] <= value <= band[1]:
                return band_label(band)
        if field.get("bands"):
            return OTHER
        short = f"{value:g}"                      # 70.0 reads as 70; fall back to the full number if :g would lose digits
        return short if float(short) == value else repr(value)
    return str(value)


def _same(a, b):
    """Equality that lets a spec write 1 or "1" for the same value. A missing value equals nothing but a missing value."""
    if a is None or b is None:
        return a is b
    return a == b or str(a) == str(b)


def _holds(value, cond):
    """One condition on one field value. cond: a value, a list of allowed values, or {min, max, not, in}."""
    if isinstance(cond, dict):
        if "in" in cond and not any(_same(value, c) for c in cond["in"]):
            return False
        if "not" in cond and any(_same(value, c) for c in (cond["not"] if isinstance(cond["not"], list) else [cond["not"]])):
            return False
        if ("min" in cond or "max" in cond) and (isinstance(value, bool) or not isinstance(value, (int, float))):
            return False
        return not ("min" in cond and value < cond["min"]) and not ("max" in cond and value > cond["max"])
    if isinstance(cond, list):
        return any(_same(value, c) for c in cond)
    return _same(value, cond)


def matches(fields, where):
    """Whether a record's fields meet `where`: a dict (every condition holds) or a list of dicts (any one holds)."""
    if isinstance(where, list):
        return any(matches(fields, option) for option in where)
    return all(_holds(fields.get(key), cond) for key, cond in where.items())


def tags_of(record, spec, stars):
    """The tag keys a record carries, in spec order: starred first, then rule tags and tags listed on the record."""
    own = set(record.get("tags") or [])
    tags = [STAR] if record["id"] in stars else []
    for tag in spec.get("tags") or []:
        if tag["key"] in own or ("where" in tag and matches(record.get("fields") or {}, tag["where"])):
            tags.append(tag["key"])
    return tags


def grids_of(spec):
    """The overview grids, each with its row field, column field and optional equality filter."""
    return spec.get("overview") or []


def text_length(record):
    """Characters of text in a record, over all its turns."""
    return sum(len(turn.get("text") or "") for turn in record.get("turns") or [])


def check(spec, records, stars, lines=None):
    """Stop with a clear message if the run folder cannot be turned into a page.

    `lines` gives each record's line in records.jsonl; without it (records built in memory) records are counted.
    """
    if not isinstance(spec, dict):
        raise SpecError("spec.json must hold one JSON object")
    for key in ("title", "fields"):
        if key not in spec:
            raise SpecError(f"spec.json needs \"{key}\"")
    for f in spec["fields"]:
        if not isinstance(f, dict) or "key" not in f:
            raise SpecError("every entry of spec.json \"fields\" needs a \"key\"")
        if f.get("kind", "category") not in KINDS:
            raise SpecError(f"field \"{f['key']}\" has kind {f.get('kind')!r}; use one of {sorted(KINDS)}")
    fields = field_map(spec)
    if len(fields) != len(spec["fields"]):
        raise SpecError("spec.json lists a field key twice")
    if not isinstance(stars, dict):
        raise SpecError("stars.json must be one JSON object mapping an id to a sentence")
    for key in ("lede", "stars_how"):
        too_long("spec.json", key, spec.get(key) or "")

    def known(key, where):
        if key not in fields:
            raise SpecError(f"{where} names the field \"{key}\", which spec.json does not define")

    seen = set()
    for n, record in enumerate(records):
        at = f"records.jsonl line {lines[n] if lines else n + 1}"
        rid = record.get("id")
        if not isinstance(rid, str) or not ID_RE.fullmatch(rid):
            raise SpecError(f"{at}: id {rid!r} must be text made only of letters, digits, '.', '_' or '-'")
        if rid in seen:
            raise SpecError(f"{at}: the id {rid} is used twice")
        seen.add(rid)
        if not record.get("turns"):
            raise SpecError(f"{at} ({rid}): a record needs at least one turn of text")
        for key, value in (record.get("fields") or {}).items():
            known(key, f"{at} ({rid})")
            if fields[key].get("kind") == "number":
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
                    raise SpecError(f"{at} ({rid}): \"{key}\" is a number field but holds {value!r}")
                if value is not None and not math.isfinite(value):
                    raise SpecError(f"{at} ({rid}): \"{key}\" holds {value!r}; leave the field out when there is no score")
            elif value in (NONE, OTHER):
                raise SpecError(f"{at} ({rid}): \"{key}\" holds the text {value!r}, which the page reserves for missing "
                                f"values; leave the field out or use another word")

    tag_keys = set()
    for tag in spec.get("tags") or []:
        key = tag.get("key", "")
        if not isinstance(key, str) or not TAG_RE.fullmatch(key) or key in (STAR, HIGHLIGHT):
            raise SpecError(f"tag key {tag.get('key')!r} must be lower-case letters, digits and hyphens, and not "
                            f"\"{STAR}\" or \"{HIGHLIGHT}\"")
        if not tag.get("name"):
            raise SpecError(f"tag \"{key}\" needs a \"name\" for readers")
        tag_keys.add(key)
        if "where" not in tag:
            continue
        options = tag["where"] if isinstance(tag["where"], list) else [tag["where"]]
        if not options or not all(isinstance(o, dict) and o for o in options):
            raise SpecError(f"tag \"{key}\": \"where\" is empty, which would tag every transcript; give it conditions, "
                            f"or leave \"where\" out for a tag set by hand")
        for option in options:
            for field_key, cond in option.items():
                known(field_key, f"tag \"{key}\"")
                if isinstance(cond, dict) and (not cond or set(cond) - CONDITION_KEYS):
                    raise SpecError(f"tag \"{key}\": the condition on \"{field_key}\" uses {sorted(cond)}; "
                                    f"a condition may use only {sorted(CONDITION_KEYS)}")
    for record in records:
        unknown = set(record.get("tags") or []) - tag_keys
        if unknown:
            raise SpecError(f"record {record['id']} carries tags that spec.json does not define: {sorted(unknown)}")

    def shown_field(key, where):
        """A field the overview draws or filters on: it must exist and must not be hidden."""
        known(key, where)
        if fields[key].get("kind") == "hidden":
            raise SpecError(f"{where} uses \"{key}\", a hidden field; the overview can only show visible fields")

    def plain_where(where, label):
        """An overview filter: one plain value per category field, so a click can set the page's drop-downs to match."""
        for key, cond in (where or {}).items():
            shown_field(key, f"{label} (where)")
            if isinstance(cond, (dict, list)):
                raise SpecError(f"{label}: \"where\" takes one plain value per field, so that a click on a "
                                f"count can set the page's filters; \"{key}\" has {cond!r}")
            if fields[key].get("kind") == "number":
                raise SpecError(f"{label}: \"where\" on the number field \"{key}\" is not supported; derive a category "
                                f"field in the adapter and filter on that")

    grids = grids_of(spec)
    for g, grid in enumerate(grids, 1):
        for part in ("rows", "cols"):
            shown_field(grid.get(part), f"overview grid {g} ({part})")
        plain_where(grid.get("where"), f"overview grid {g}")
    star_grid = spec.get("star_grid", 0)
    if grids and (not isinstance(star_grid, int) or isinstance(star_grid, bool) or not 0 <= star_grid < len(grids)):
        raise SpecError(f"\"star_grid\" is {star_grid!r}; it must be the position of an overview grid, 0 to {len(grids) - 1}")
    for c, chart in enumerate(spec.get("charts") or [], 1):
        shown_field(chart.get("rows"), f"chart {c} (rows)")
        if chart.get("tag") not in tag_keys:
            raise SpecError(f"chart {c} counts the tag {chart.get('tag')!r}, which spec.json does not define")
        plain_where(chart.get("where"), f"chart {c}")
        plain_where((chart.get("baseline") or {}).get("where"), f"chart {c} baseline")
        if chart.get("order") not in (None, "rows"):
            raise SpecError(f"chart {c}: \"order\" may only be \"rows\" (keep the row field's own order); leave it out for largest first")
    for d, document in enumerate(spec.get("documents") or [], 1):
        if not isinstance(document, dict) or "title" not in document or "text" not in document:
            raise SpecError(f"document {d} needs a \"title\" and a \"text\"")
        plain_where(document.get("where"), f"document {d}")
    pair = spec.get("side_by_side")
    if pair is not None and not (isinstance(pair, dict) and set(pair) == {"left", "right"} and pair["left"] != pair["right"]
                                 and all(isinstance(role, str) and role for role in pair.values())):
        raise SpecError('"side_by_side" must name two different turn roles: {"left": role, "right": role}')
    for part in ("list", "siblings", "sibling_label"):
        for key in spec.get(part) or []:
            known(key, f"spec.json \"{part}\"")
    missing = sorted(set(stars) - seen)
    if missing:
        raise SpecError(f"stars.json names ids that are not in records.jsonl: {missing[:10]}")
    by_id = {r["id"]: r for r in records}
    for rid, why in stars.items():
        if isinstance(why, dict):   # {"line": the transcript's most telling line, "why": the sentence}
            line, why = why.get("line"), why.get("why")
            if not isinstance(line, str) or locate(by_id[rid]["turns"], line) is None:
                raise SpecError(f"stars.json: the \"line\" of {rid} is not in its text; copy the line word for word")
        if not isinstance(why, str) or not why.strip():
            raise SpecError(f"stars.json: {rid} needs a sentence saying why it is worth reading")
