"""Writes the blind files that model readers mark passages in, for "/transcripts highlight X".

    python highlight_prep.py <run_dir> "<topic>" [--ids <file>] [--batch-chars 150000] [--batch-files 20]

Each reader gets one text file, <run_dir>/highlight/b00000.txt, holding a few transcripts: each under a line
"##### TRANSCRIPT h3fa9c21b07 #####", with only its turns. No fields, note or tags are in it, so the reader marks
what the text says rather than what a score suggests. A file holds about --batch-chars characters and at most
--batch-files transcripts (a longer transcript gets a file of its own). --ids limits the reading to the ids listed
in a text file, one per line. Also writes highlight/manifest.json, which maps each blind id to its record and
reader file, and prints the counts and a token estimate to tell the user before any reader starts.

The estimate is 60,000 tokens per reader plus twice the text. Measured: Haiku readers of 12 short answers (about 3k
tokens of text) used 63k tokens each, one of 3 long rollouts (28k tokens) used 117k, and readers of about 83k tokens
of text used 182k to 235k. Fewer, fuller readers
are cheaper, so raise --batch-files for short transcripts; smaller files keep a reader's quotes more exact.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # find tracelib however Python was started (also with -I)
from tracelib import SpecError, read_run, run_cli, text_length  # noqa: E402

OWN = re.compile(r"b\d{5}\.txt")   # the reader files this script makes; only these are ever deleted
PER_RUN = 900                      # reader files per Workflow run: a run may start at most 1,000 agents
PER_READER = 60000                 # tokens a reader uses before any text, measured (see above)


def batches(records, batch_chars, batch_files):
    """Records in file order, cut into consecutive groups of at most batch_chars characters and batch_files records."""
    out, size = [], 0
    for record in records:
        n = text_length(record)
        if not out or len(out[-1]) >= batch_files or size + n > batch_chars:
            out.append([])
            size = 0
        out[-1].append(record)
        size += n
    return out


def blind_text(record):
    """What the reader sees of one transcript: each turn under its role, nothing else."""
    return "\n\n".join(f"=== {t.get('role', 'text')} ===\n{t.get('text') or ''}" for t in record["turns"])


def write(run_dir, topic, batch_chars=150000, batch_files=20, ids=None):
    """Write the reader files and the manifest; return a short report."""
    if not topic.strip():
        raise SpecError("give the topic to highlight, in the user's words")
    _spec, records, _stars = read_run(run_dir)
    if ids is not None:
        unknown = sorted(set(ids) - {r["id"] for r in records})
        if unknown:
            raise SpecError(f"--ids names ids that are not in records.jsonl: {unknown[:10]}")
        records = [r for r in records if r["id"] in set(ids)]
    if not records:
        raise SpecError("there is no transcript to read")
    out = Path(run_dir) / "highlight"
    out.mkdir(exist_ok=True)
    for old in out.iterdir():   # an earlier preparation of this run; anything else in the folder stays
        if OWN.fullmatch(old.name):
            old.unlink()
    files, batch_of = {}, {}
    groups = batches(records, batch_chars, batch_files)
    # A blind id comes from the topic, the grouping and the record, so a reader cannot guess the id of a transcript it
    # was not given, and a return from an earlier preparation matches nothing in this one.
    stamp = hashlib.sha1(json.dumps([topic.strip(), [[r["id"] for r in group] for group in groups]]).encode("utf-8")).hexdigest()
    for b, group in enumerate(groups):
        parts = []
        for record in group:
            digest, size = hashlib.sha1(f"{stamp}\x1f{record['id']}".encode("utf-8")).hexdigest(), 10
            while "h" + digest[:size] in files:   # two ids alike in their first characters: take more of the second
                size += 1
            blind = "h" + digest[:size]
            parts.append(f"##### TRANSCRIPT {blind} #####\n{blind_text(record)}\n")
            files[blind], batch_of[blind] = record["id"], b
        (out / f"b{b:05d}.txt").write_text("\n".join(parts), encoding="utf-8")
    manifest = {"topic": topic.strip(), "batches": len(groups), "files": files, "batch": batch_of}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    chars = sum(text_length(r) for r in records)
    args = {"dir": out.resolve().as_posix(), "batches": len(groups), "lo": 0, "hi": min(len(groups), PER_RUN),
            "topic": topic.strip()}
    return (f"{len(records):,} transcripts, {chars:,} characters (about {chars // 4:,} tokens of text), for "
            f"{len(groups):,} readers -> {out}\n"
            f"Estimated cost: about {(PER_READER * len(groups) + chars // 2) / 1e6:.1f}M Haiku tokens "
            f"({PER_READER:,} per reader plus twice the text)\n"
            + (f"More than {PER_RUN} readers: run the Workflow again with the next lo and hi until hi = {len(groups)}.\n"
               if len(groups) > PER_RUN else "")
            + f"Workflow args: {json.dumps(args, ensure_ascii=False)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("run_dir")
    parser.add_argument("topic", help="what to highlight, in the user's words")
    parser.add_argument("--ids", help="a text file of record ids, one per line: read only these")
    parser.add_argument("--batch-chars", type=int, default=150000, help="most characters of text per reader")
    parser.add_argument("--batch-files", type=int, default=20, help="most transcripts per reader")
    args = parser.parse_args()
    ids = Path(args.ids).read_text(encoding="utf-8-sig").split() if args.ids else None
    print(write(args.run_dir, args.topic, args.batch_chars, args.batch_files, ids))


if __name__ == "__main__":
    run_cli(main)
