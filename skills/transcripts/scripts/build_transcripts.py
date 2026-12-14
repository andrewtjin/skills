"""Builds a transcripts viewer page from a run folder.

    python build_transcripts.py <run_dir> [--out <path>.html]

Reads records.jsonl, spec.json and (if present) stars.json from <run_dir>; see references/format.md. Writes one
HTML page and, next to it, a folder of the same name holding the text. The page has an overview whose counts are clickable, then a browser with filter chips, a list and a reader. The text is
kept out of the page in small .js files loaded on demand through <script> tags, because a page opened from disk
(file://) is not allowed to fetch() its neighbours; this keeps a page of tens of thousands of transcripts light.
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # find tracelib however Python was started (also with -I)
from tracelib import (HIGHLIGHT, NONE, OTHER, STAR, SpecError, band_label, field_map, grids_of, locate,  # noqa: E402
                      read_highlights, read_run, run_cli, shown, tags_of, text_length)

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "transcripts_template.html"
CHUNK = 40          # transcripts per text file: small enough to load at once, large enough to keep the folder short
PREVIEW = 140       # characters of the preview turn shown in the list
FILTER_MAX = 80     # a field with more distinct values than this gets no drop-down (it would be unusable)
OWN_TEXT_FILE = re.compile(r"s\d+\.js")   # the names this script gives its text files; only these are ever deleted


def _ordered_values(field, seen):
    """Every value a field shows, in the order the page lists them: the spec's order, then the rest, then gaps."""
    banded = field.get("kind") == "number" and field.get("bands")
    first = [band_label(band) for band in field["bands"]] if banded else [str(v) for v in field.get("order") or []]
    first = list(dict.fromkeys(first))                       # a value listed twice appears once
    rest = seen - set(first) - {NONE, OTHER}
    # Numbers shown as themselves (a number field with no bands) read in numeric order, not "100" before "5".
    rest = sorted(rest, key=float) if field.get("kind") == "number" and not banded else sorted(rest)
    return first + rest + [v for v in (OTHER, NONE) if v in seen]


def _preview(record, role):
    """The start of the turn that identifies a transcript in the list (the first turn with that role, else the first)."""
    turns = record["turns"]
    turn = next((t for t in turns if t.get("role") == role), turns[0])
    return " ".join((turn.get("text") or "").split())[:PREVIEW]


def build(run_dir):
    """Return (page, shards): the data embedded in the page, and the text files as lists of [note, turns]."""
    spec, records, stars = read_run(run_dir)
    hl = read_highlights(run_dir, records)
    all_fields = field_map(spec)
    visible = [f for f in spec["fields"] if f.get("kind") != "hidden"]
    index = {f["key"]: i for i, f in enumerate(visible)}

    seen = {f["key"]: set() for f in visible}
    for record in records:
        for f in visible:
            seen[f["key"]].add(shown(f, (record.get("fields") or {}).get(f["key"])))
    values = {f["key"]: _ordered_values(f, seen[f["key"]]) for f in visible}
    position = {key: {v: i for i, v in enumerate(vals)} for key, vals in values.items()}

    tag_defs = ([{"k": STAR, "name": "Starred", "group": "Sample",
                  "def": (spec.get("stars_how") or "Chosen by reading: typical examples of what the counts show, "
                          "plus the cases most worth a look.") + " Each says why it was starred."}] if stars else [])
    if hl:
        tag_defs.append({"k": HIGHLIGHT, "name": "Has marked passages", "group": "Highlight",
                         "def": (f"At least one passage is marked as relevant to “{hl['topic']}”. The overview's opening says how the passages were found."
                                 if hl.get("how") else
                                 f"A {hl.get('model') or 'model'} reader that saw only the text, with no scores or labels, "
                                 f"marked at least one passage relevant to “{hl['topic']}”.")})
    tag_defs += [{"k": t["key"], "name": t["name"], "group": t.get("group", "Flags"), "def": t.get("def", "")}
                 for t in spec.get("tags") or []]
    tag_index = {t["k"]: i for i, t in enumerate(tag_defs)}

    sibling_keys = spec.get("siblings") or []
    passages = (hl or {}).get("by_id") or {}
    found = lost = ruled = 0
    rows, shards = [], []
    for n, record in enumerate(records):
        fields = record.get("fields") or {}
        tags = tags_of(record, spec, stars)
        # [the passage as it stands in the text, why, 1], or [the reader's quote, why, 0] when no turn holds it. A fourth
        # item, 1, is a passage a second reader ruled out (strength 0): listed, never marked, and it earns no tag.
        marks = []
        # A second reader's "strength" puts a transcript's strongest passage on top; without one the reader's order stands.
        for p in sorted(passages.get(record["id"]) or [], key=lambda p: -p.get("strength", 0)):
            text = locate(record["turns"], p["quote"])
            out = p.get("strength") == 0
            marks.append([text or p["quote"], p.get("why", ""), int(text is not None)] + [1] * out)
            found, lost, ruled = found + (text is not None and not out), lost + (text is None and not out), ruled + out
        if any(len(m) == 3 for m in marks):
            tags.insert(1 if tags[:1] == [STAR] else 0, HIGHLIGHT)
        cells = []
        for f in visible:
            place = position[f["key"]][shown(f, fields.get(f["key"]))]
            # A number keeps its raw value beside its band, so the reader and the list can show the exact score.
            cells.append([place, fields.get(f["key"])] if f.get("kind") == "number" else place)
        # Transcripts are related only when every sibling field is present and equal; a gap relates to nothing.
        parts = [fields.get(k) for k in sibling_keys]
        sibling = "\x1f".join(str(p) for p in parts) if parts and all(p not in (None, "") for p in parts) else ""
        rows.append([record["id"], cells, [tag_index[t] for t in tags],
                     _preview(record, spec.get("preview_role", "user")), text_length(record), sibling])
        if n % CHUNK == 0:
            shards.append([])
        shards[-1].append([record.get("note") or "", [[t.get("role", "text"), t.get("text") or ""] for t in record["turns"]]]
                          + ([marks] if marks else []))

    def pairs(where, label):
        """An overview filter as [field index, value index] pairs, the form the page compares rows against."""
        out = []
        for k, v in (where or {}).items():
            place = position[k].get(shown(all_fields[k], v))
            if place is None:   # nothing would match: the page would show an empty block with no explanation
                raise SpecError(f"{label}: no transcript has \"{k}\" = {v!r}; the values present are {values[k][:12]}")
            out.append([index[k], place])
        return out

    # A click on a count or a bar sets the page's drop-downs, so every field the overview uses must have one.
    charts_spec = spec.get("charts") or []
    grid_keys = {k for grid in grids_of(spec) for k in [grid["rows"], grid["cols"], *(grid.get("where") or {})]}
    grid_keys |= {k for chart in charts_spec for k in [chart["rows"], *(chart.get("where") or {}),
                                                        *((chart.get("baseline") or {}).get("where") or {})]}
    page_fields = []
    for f in visible:
        vals = values[f["key"]]
        groups = f.get("groups") or {}
        usable = 2 <= len(vals) <= FILTER_MAX and not (f.get("kind") == "number" and not f.get("bands"))
        page_fields.append({"key": f["key"], "name": f.get("name", f["key"]), "kind": f.get("kind", "category"),
                            "values": vals, "groups": [groups.get(v, "") for v in vals] if groups else None,
                            "filter": usable or f["key"] in grid_keys})
    grids = [{"title": grid.get("title", ""), "note": grid.get("note", ""), "rows": index[grid["rows"]],
              "cols": index[grid["cols"]], "where": pairs(grid.get("where"), f"overview grid {g}")}
             for g, grid in enumerate(grids_of(spec), 1)]
    charts = []
    for c, chart in enumerate(charts_spec, 1):   # a meter list: per row, the share of transcripts that carry one tag
        base = chart.get("baseline")
        charts.append({"title": chart.get("title", ""), "note": chart.get("note", ""), "rows": index[chart["rows"]],
                       "tag": tag_index[chart["tag"]], "where": pairs(chart.get("where"), f"chart {c}"),
                       "base": {"name": base.get("name", "Comparison"),
                                "where": pairs(base.get("where"), f"chart {c} baseline")} if base else None})
        if chart.get("order") == "rows":   # rows in the field's own order: a time axis reads top to bottom
            charts[-1]["order"] = "rows"
    # A document may be limited to the transcripts it applies to (for example each persona's own rubric).
    docs = [{"title": d["title"], "text": d["text"], "where": pairs(d.get("where"), f"document {n}")}
            for n, d in enumerate(spec.get("documents") or [], 1)]
    list_fields = [index[k] for k in (spec.get("list") or [f["key"] for f in visible][:3]) if k in index]
    by_id = {r["id"]: r for r in records}
    page = {
        "title": spec["title"], "lede": spec.get("lede", ""), "method": spec.get("method", ""),
        "unit": spec.get("unit", "transcript"), "noteLabel": spec.get("note_label", "Grader's note"),
        "previewName": spec.get("preview_name", "Text"),
        "fields": page_fields, "cats": tag_defs, "charts": charts, "grids": grids, "rows": rows,
        "stars": {rid: s["why"] if isinstance(s, dict) else s for rid, s in stars.items()}, "starOrder": list(stars),
        "starsHow": spec.get("stars_how", ""),
        "starLines": {rid: locate(by_id[rid]["turns"], s["line"]) for rid, s in stars.items() if isinstance(s, dict)},
        "list": list_fields, "sibLabel": [index[k] for k in (spec.get("sibling_label") or []) if k in index] or list_fields,
        "sibName": spec.get("siblings_name", "Related transcripts"),
        "docs": docs, "chunk": CHUNK,
    }
    if spec.get("side_by_side"):
        page["sbs"] = [spec["side_by_side"]["left"], spec["side_by_side"]["right"]]
    if hl:
        read = set(hl.get("read") or [])
        page["hl"] = {"topic": hl["topic"], "model": hl.get("model") or "", "how": hl.get("how") or "", "read": len(read), "found": found, "lost": lost,
                      "ruled": ruled, "marked": sum(any(p.get("strength") != 0 for p in passages.get(r["id"]) or []) for r in records),
                      "unread": [n for n, r in enumerate(records) if r["id"] not in read]}
    return page, shards


def _embed(value):
    """JSON that is safe inside a <script> block: no "<" survives, so no text can open a tag or an HTML comment."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")


def write(run_dir, out_html=None):
    """Build the page and its text folder; return a short report of what was written."""
    run_dir = Path(run_dir)
    out_html = Path(out_html) if out_html else run_dir / "transcripts.html"
    if out_html.suffix.lower() != ".html":      # the text folder is the page's name without .html, so it needs one
        out_html = out_html.with_name(out_html.name + ".html")
    text_dir = out_html.with_suffix("")
    page, shards = build(run_dir)
    page["dir"] = text_dir.name
    # Everything is serialised before any file is touched, so a failure here leaves the old page and text intact.
    data = _embed(page)
    texts = [f"window.txShard({k}, {json.dumps(shard, ensure_ascii=False)});\n" for k, shard in enumerate(shards)]
    template = TEMPLATE.read_text(encoding="utf-8")
    assert template.count("/*DATA*/null") == 1, "the template must hold exactly one data slot"
    text_dir.mkdir(parents=True, exist_ok=True)
    for stale in text_dir.iterdir():            # only files this script wrote; anything else in the folder stays
        if OWN_TEXT_FILE.fullmatch(stale.name):
            stale.unlink()
    for k, text in enumerate(texts):
        (text_dir / f"s{k}.js").write_text(text, encoding="utf-8")
    out_html.write_text(template.replace("__TITLE__", html.escape(page["title"])).replace("/*DATA*/null", data), encoding="utf-8")
    lines = [f"{len(page['rows']):,} {page['unit']}s, {len(page['stars'])} starred -> {out_html}",
             f"{len(shards)} text files -> {text_dir}"]
    hl = page.get("hl")
    if hl:
        lines.append(f"highlights for “{hl['topic']}”: {hl['read']:,} of {len(page['rows']):,} read, "
                     f"{hl['marked']:,} with passages; {hl['found']:,} passages found in the text, "
                     f"{hl['lost']:,} quoted but not found word for word"
                     + f", {hl['ruled']:,} more ruled out by a second reader (listed, not marked)" * bool(hl["ruled"]))
    for i, tag in enumerate(page["cats"]):
        lines.append(f"  {tag['k']}: {sum(i in row[2] for row in page['rows'])}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("run_dir")
    parser.add_argument("--out", help="the page to write; default <run_dir>/transcripts.html")
    args = parser.parse_args()
    print(write(args.run_dir, args.out))


if __name__ == "__main__":
    run_cli(main)
