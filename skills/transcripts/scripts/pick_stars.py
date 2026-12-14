"""Proposes which transcripts to star, for a person (or Claude) to read and choose from.

    python pick_stars.py <run_dir> [--per-tag 3] [--rare 2] [--limit 80]

A star marks a transcript worth reading first. Two kinds are proposed, each with its reason:
  representative  one typical transcript from every non-empty cell of the first overview grid, so that the starred
                  set covers what the counts show;
  interesting     transcripts carrying a tag that spec.json marks "interesting" (spread over the grid's rows), and
                  every transcript in a rare cell.
"Typical" means the transcript of median length in its cell: a neutral, repeatable choice that avoids the shortest
and longest oddities. This script cannot tell whether a transcript is a clear example; whoever reads the candidates
decides, and writes stars.json. It writes star_candidates.md (to read) and star_candidates.json (ids and reasons).
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # find tracelib however Python was started (also with -I)
from tracelib import (field_map, grids_of, matches, read_highlights, read_run, run_cli, shown, tags_of,  # noqa: E402
                      text_length)

SHOW_CHARS = 6000   # per turn in star_candidates.md; a longer turn is cut, and the file says so in plain words


def typical(records):
    """The record of median text length; ties go to the smaller id so the choice never changes between runs."""
    ordered = sorted(records, key=lambda r: (text_length(r), r["id"]))
    return ordered[(len(ordered) - 1) // 2]


def propose(spec, records, per_tag=3, rare=2, limit=80, highlights=None):
    """Return (candidates, dropped): candidates is a list of {"id", "reasons"} in reading order."""
    fields = field_map(spec)
    reasons, order = defaultdict(list), []

    def add(record, reason):
        if record["id"] not in reasons:
            order.append(record["id"])
        if reason not in reasons[record["id"]]:
            reasons[record["id"]].append(reason)

    grids = grids_of(spec)
    grid = grids[spec.get("star_grid", 0)] if grids else None
    row_key = grid["rows"] if grid else None
    in_grid = [r for r in records if not grid or matches(r.get("fields") or {}, grid.get("where") or {})]

    def row_of(record):
        return shown(fields[row_key], (record.get("fields") or {}).get(row_key)) if row_key else ""

    # Interesting first, so that a tight --limit keeps them; a highlight topic counts as an interesting tag.
    quotas = [(per_tag if tag["interesting"] is True else int(tag["interesting"]), tag["name"],
               [r for r in records if tag["key"] in tags_of(r, spec, {})])
              for tag in spec.get("tags") or [] if tag.get("interesting")]
    if highlights:
        quotas.insert(0, (per_tag, f"marked for “{highlights['topic']}”",
                          [r for r in records if (highlights.get("by_id") or {}).get(r["id"])]))
    for quota, name, members in quotas:
        by_row = defaultdict(list)
        for record in members:
            by_row[row_of(record)].append(record)
        taken = 0
        # One per row in turn, so one row cannot fill the quota; rows holding most of the tag go first, so a small
        # quota lands where the tag actually lives.
        row_order = sorted(by_row, key=lambda row: (-len(by_row[row]), row))
        while taken < quota and any(by_row.values()):
            for row in row_order:
                if by_row[row] and taken < quota:
                    pick = typical(by_row[row])
                    by_row[row].remove(pick)
                    add(pick, f"interesting: {name}" + (f" ({row})" if row else ""))
                    taken += 1

    if grid:
        cells, row_total = defaultdict(list), defaultdict(int)
        col_field = fields[grid["cols"]]
        for record in in_grid:
            col = shown(col_field, (record.get("fields") or {}).get(grid["cols"]))
            cells[(row_of(record), col)].append(record)
            row_total[row_of(record)] += 1
        names = (fields[row_key].get("name", row_key), col_field.get("name", grid["cols"]))
        # Typical ones before the extra members of rare cells, so a tight --limit keeps the coverage of the grid.
        for (row, col), members in sorted(cells.items()):
            add(typical(members), f"typical of {names[0]} = {row}, {names[1]} = {col} ({len(members)} of {row_total[row]})")
        for (row, col), members in sorted(cells.items()):
            if len(members) <= rare and row_total[row] >= 10:
                for record in members:
                    add(record, f"rare: only {len(members)} of {row_total[row]} with {names[0]} = {row} have {names[1]} = {col}")

    dropped = max(0, len(order) - limit)
    return [{"id": rid, "reasons": reasons[rid]} for rid in order[:limit]], dropped


def render(spec, records, candidates, highlights=None):
    """The candidates as one readable document: reasons, fields, the grader's note, marked passages, and the text."""
    by_id = {r["id"]: r for r in records}
    marked = (highlights or {}).get("by_id") or {}
    out = [f"# Star candidates for {spec['title']}", "",
           "Read each one. Star it only if the text really shows what its reason says, and write one sentence on why "
           "it is worth reading. Swap in a clearer example from the page's list where a candidate is muddled.", ""]
    for cand in candidates:
        record = by_id[cand["id"]]
        out += [f"## {record['id']}", ""] + [f"- proposed as {reason}" for reason in cand["reasons"]]
        out.append("- fields: " + "; ".join(f"{k} = {v}" for k, v in (record.get("fields") or {}).items()))
        if record.get("note"):
            out.append(f"- note: {record['note']}")
        for p in marked.get(record["id"]) or []:
            out.append(f"- marked by the highlight reader: “{p['quote']}” ({p.get('why', '')})")
        for turn in record["turns"]:
            text = turn.get("text") or ""
            cut = (f"\n[CUT HERE: {len(text) - SHOW_CHARS:,} more characters are not shown. Read the rest of this turn in "
                   f"records.jsonl (id {record['id']}) before starring it.]") if len(text) > SHOW_CHARS else ""
            out += ["", f"**{turn.get('role', 'text')}**", "", text[:SHOW_CHARS] + cut]
        out.append("")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("run_dir")
    parser.add_argument("--per-tag", type=int, default=3, help="candidates for a tag marked \"interesting\": true")
    parser.add_argument("--rare", type=int, default=2, help="a cell with this many transcripts or fewer is rare")
    parser.add_argument("--limit", type=int, default=80, help="most candidates to write")
    args = parser.parse_args()
    spec, records, _stars = read_run(args.run_dir)
    highlights = read_highlights(args.run_dir, records)
    candidates, dropped = propose(spec, records, args.per_tag, args.rare, args.limit, highlights)
    run_dir = Path(args.run_dir)
    (run_dir / "star_candidates.json").write_text(json.dumps(candidates, indent=1), encoding="utf-8")
    (run_dir / "star_candidates.md").write_text(render(spec, records, candidates, highlights), encoding="utf-8")
    print(f"{len(candidates)} candidates from {len(records)} transcripts -> {run_dir / 'star_candidates.md'}")
    if dropped:
        print(f"{dropped} further candidates were left out by --limit {args.limit}; raise it to see them")


if __name__ == "__main__":
    run_cli(main)
