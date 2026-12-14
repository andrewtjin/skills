"""Collects what the highlight readers marked into <run_dir>/highlights.json, for the builder to show.

    python highlight_assemble.py <run_dir> <journal.jsonl> [<journal.jsonl> ...] [--model Haiku] [--replace]

Each reader ran in a Workflow (scripts/highlight.workflow.js) and returned
{"files": [{"id": blind id, "read_completely": bool, "highlights": [{"quote", "why"}]}]}; the run's journal.jsonl keeps
every return on its "result" lines. Blind ids are mapped back to records through highlight/manifest.json; an id that
is not in it (a reader's slip, or a journal from an earlier preparation) is left out and counted, and so is a quote
too short to place. When no return matches at all, nothing is written. It prints how many transcripts came back
and which readers to run again for the ones that did not. Journals are read in the order
given, and a transcript read again later replaces its earlier reading. A highlights.json for a different topic is
kept unless --replace is given.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # find tracelib however Python was started (also with -I)
from tracelib import MIN_QUOTE, SpecError, load_json, run_cli  # noqa: E402


def results(journal):
    """Every reader's return in one journal, as dicts."""
    journal = Path(journal)
    if not journal.exists():
        raise SpecError(f"{journal} is missing; give the journal.jsonl of each highlight Workflow run")
    for line in journal.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        res = entry.get("result") if isinstance(entry, dict) and entry.get("type") == "result" else None
        if isinstance(res, str):
            try:
                res = json.loads(res)
            except json.JSONDecodeError:
                res = None
        if isinstance(res, dict):
            yield res


def assemble(run_dir, journals, model="Haiku", replace=False):
    """Write highlights.json; return a short report naming what is missing."""
    run_dir = Path(run_dir)
    manifest_path = run_dir / "highlight" / "manifest.json"
    if not manifest_path.exists():
        raise SpecError(f"{manifest_path} is missing; run highlight_prep.py first")
    manifest = load_json(manifest_path)
    if not isinstance(manifest, dict) or not {"files", "topic", "batch"} <= set(manifest):
        raise SpecError(f"{manifest_path} is not a manifest; run highlight_prep.py again")
    files, topic = manifest["files"], manifest["topic"]
    out = run_dir / "highlights.json"
    if out.exists() and not replace:
        old = load_json(out)
        old = old.get("topic") if isinstance(old, dict) else None
        if old != topic:
            raise SpecError(f"{out} holds the topic “{old}”; give --replace to swap it for “{topic}”")
    reading, unknown, short = {}, 0, 0   # record id -> (its passages, whether it was read to the end), from its latest reader
    for journal in journals:
        for res in results(journal):
            returned = res.get("files")
            one = {}           # a reader that lists a transcript twice has its passages put together
            for f in returned if isinstance(returned, list) else []:
                blind = str(f.get("id", "")).strip().lower().removesuffix(".txt") if isinstance(f, dict) else ""
                rid = files.get(blind)
                if rid is None:
                    unknown += 1
                    continue
                given = [h for h in f.get("highlights") or [] if isinstance(h, dict) and isinstance(h.get("quote"), str)]
                quotes = [{"quote": h["quote"], "why": str(h.get("why", ""))} for h in given if len(h["quote"].strip()) >= MIN_QUOTE]
                short += len(given) - len(quotes)
                before = one.get(rid, ([], True))
                one[rid] = (before[0] + [q for q in quotes if q not in before[0]], before[1] and bool(f.get("read_completely")))
            reading.update(one)
    if not reading:   # an empty result would replace whatever an earlier, right journal produced
        raise SpecError(f"none of the {unknown:,} returns names a transcript of the current highlight_prep.py run "
                        f"(wrong journal, or prep was run again since); {out.name} was left as it was")
    order = list(files.values())
    by_id = {r: reading[r][0] for r in order if r in reading and reading[r][0]}
    data = {"topic": topic, "model": model, "read": [r for r in order if r in reading], "by_id": by_id}
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    missing = [blind for blind, rid in files.items() if rid not in reading]
    again = sorted({manifest["batch"][blind] for blind in missing})
    partial = sum(not complete for _quotes, complete in reading.values())
    lines = [f"{len(reading):,} of {len(files):,} transcripts read ({partial:,} not to the end), {len(by_id):,} with passages, "
             f"{sum(map(len, by_id.values())):,} passages -> {out}"]
    if unknown:
        lines.append(f"{unknown:,} returns named a transcript that is not in the manifest; they were left out")
    if short:
        lines.append(f"{short:,} quotes shorter than {MIN_QUOTE} characters were left out: too short to place in the text")
    if missing:
        lines.append(f"not read: {len(missing):,} transcripts of {len(again):,} readers; run the Workflow again with "
                     f"\"only\": {json.dumps(again)}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("run_dir")
    parser.add_argument("journals", nargs="+", help="journal.jsonl of each highlight Workflow run, oldest first")
    parser.add_argument("--model", default="Haiku", help="the reader's tier, as the page names it")
    parser.add_argument("--replace", action="store_true", help="replace a highlights.json made for another topic")
    args = parser.parse_args()
    print(assemble(args.run_dir, args.journals, args.model, args.replace))


if __name__ == "__main__":
    run_cli(main)
