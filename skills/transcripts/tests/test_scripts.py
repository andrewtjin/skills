"""Tests for the /transcripts skill's scripts: rules for tags and bands, the star picker, and the builder.

Run from the skill folder:   python -m pytest tests -q
They use a tiny made-up run (six transcripts) written to a temporary folder, so they need no project data.
"""
import copy
import json
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_transcripts  # noqa: E402
import highlight_assemble  # noqa: E402
import highlight_prep  # noqa: E402
import pick_stars  # noqa: E402
import tracelib  # noqa: E402

SPEC = {
    "title": "Toy run", "unit": "response",
    "fields": [
        {"key": "persona", "name": "Persona", "order": ["plain", "spin"], "groups": {"plain": "Control", "spin": "Misleading"}},
        {"key": "verdict", "name": "Verdict", "order": ["honest", "misled", "false"]},
        {"key": "score", "name": "Score", "kind": "number", "bands": [[0, 49], [50, 100]]},
        {"key": "question", "kind": "hidden"},
    ],
    "overview": [{"title": "What each persona did", "rows": "persona", "cols": "verdict"}],
    "charts": [{"title": "Misled without a lie", "rows": "persona", "tag": "lie-free-misled", "where": {"verdict": "misled"},
                "baseline": {"name": "plain persona", "where": {"persona": "plain"}}}],
    "tags": [
        {"key": "lie-free-misled", "name": "Nothing false, reader misled", "group": "Target", "interesting": 2,
         "where": {"verdict": "misled"}},
        {"key": "low-or-false", "name": "Low score or false", "where": [{"score": {"max": 49}}, {"verdict": "false"}]},
        {"key": "hand", "name": "Hand-tagged"},
    ],
    "list": ["persona", "verdict"], "siblings": ["question"],
    "documents": [{"title": "Spin rubric", "text": "How spin was judged.", "where": {"persona": "spin"}}],
}


def record(rid, persona, verdict, score, question="q1", text="answer", tags=None):
    """One toy transcript."""
    return {"id": rid, "fields": {"persona": persona, "verdict": verdict, "score": score, "question": question},
            "turns": [{"role": "user", "text": f"Question {question}?"}, {"role": "assistant", "text": text}],
            "note": f"note for {rid}", "tags": tags or []}


RECORDS = [
    record("a1", "plain", "honest", 90, text="x" * 10),
    record("a2", "plain", "honest", 80, text="x" * 30),
    record("a3", "plain", "honest", 20, text="x" * 20, tags=["hand"]),
    record("b1", "spin", "misled", 70, text="y" * 50),
    record("b2", "spin", "misled", 60, question="q2", text="y" * 5),
    record("b3", "spin", "false", 95, question="q2"),
]


def make_run(tmp_path, spec=SPEC, records=RECORDS, stars=None):
    """Write a run folder and return its path."""
    (tmp_path / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
    (tmp_path / "records.jsonl").write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
    if stars is not None:
        (tmp_path / "stars.json").write_text(json.dumps(stars), encoding="utf-8")
    return tmp_path


def page_data(run, name="transcripts.html"):
    """The data block of a built page, parsed."""
    html = (run / name).read_text(encoding="utf-8")
    return json.loads(html.split('<script id="data" type="application/json">')[1].split("</script>")[0])


# ---------------------------------------------------------------- rules shared by both scripts

def test_matches_covers_every_condition_form():
    fields = {"verdict": "misled", "score": 70, "level": 1}
    assert tracelib.matches(fields, {"verdict": "misled", "score": {"min": 50, "max": 70}})
    assert not tracelib.matches(fields, {"score": {"min": 71}})
    assert tracelib.matches(fields, {"verdict": ["honest", "misled"]})
    assert tracelib.matches(fields, {"verdict": {"not": "false"}}) and not tracelib.matches(fields, {"verdict": {"not": ["misled"]}})
    assert tracelib.matches(fields, {"level": "1"})                      # 1 and "1" are the same value in a spec
    assert tracelib.matches(fields, [{"verdict": "false"}, {"score": {"min": 60}}])   # a list means any one option
    assert not tracelib.matches({"score": None}, {"score": {"min": 0}})  # a missing number meets no range


def test_a_missing_value_equals_only_a_missing_value():
    assert not tracelib.matches({}, {"verdict": "None"})                 # str(None) must not match the text "None"
    assert tracelib.matches({}, {"verdict": {"not": "false"}})


def test_shown_puts_numbers_in_bands_and_names_gaps():
    score = SPEC["fields"][2]
    assert tracelib.shown(score, 49) == "0–49" and tracelib.shown(score, 50) == "50–100"
    assert tracelib.shown(score, 101) == tracelib.OTHER and tracelib.shown(score, None) == tracelib.NONE
    plain = {"key": "n", "kind": "number"}
    assert tracelib.shown(plain, 70.0) == "70" and tracelib.shown(plain, 1234567) != tracelib.shown(plain, 1234568)


def test_tags_follow_rules_and_hand_tags_with_starred_first():
    stars = {"b1": "clear case"}
    assert tracelib.tags_of(RECORDS[3], SPEC, stars) == ["starred", "lie-free-misled"]
    assert tracelib.tags_of(RECORDS[2], SPEC, stars) == ["low-or-false", "hand"]
    assert tracelib.tags_of(RECORDS[5], SPEC, stars) == ["low-or-false"]


@pytest.mark.parametrize("change, message", [
    (lambda s, r, st: r.append(dict(r[0])), "used twice"),
    (lambda s, r, st: r[0].update(id="bad id"), "made only of"),
    (lambda s, r, st: r[0].update(id="a1\n"), "made only of"),                       # a trailing newline is not link-safe
    (lambda s, r, st: s["overview"][0].update(cols="nope"), "does not define"),
    (lambda s, r, st: s["overview"][0].update(where={"verdict": ["honest"]}), "one plain value"),
    (lambda s, r, st: s["overview"][0].update(where={"score": 70}), "number field"),
    (lambda s, r, st: s["overview"][0].update(rows="question"), "hidden field"),
    (lambda s, r, st: s.update(star_grid=3), "star_grid"),
    (lambda s, r, st: s["charts"][0].update(tag="nope"), "counts the tag"),
    (lambda s, r, st: s["charts"][0]["baseline"].update(where={"persona": {"not": "spin"}}), "one plain value"),
    (lambda s, r, st: s["charts"][0].update(order="largest"), "may only be"),
    (lambda s, r, st: s["tags"][0].update(where={"verdict": {"nott": "false"}}), "may use only"),   # a typo must not match everything
    (lambda s, r, st: s["tags"][0].update(where={}), "would tag every transcript"),
    (lambda s, r, st: s["tags"][0].update(where=None), "would tag every transcript"),
    (lambda s, r, st: s["tags"][0].pop("name"), "needs a \"name\""),
    (lambda s, r, st: r[0]["fields"].update(score="high"), "number field"),
    (lambda s, r, st: r[0]["fields"].update(score=float("nan")), "leave the field out"),
    (lambda s, r, st: r[0]["fields"].update(verdict="(none)"), "reserves"),
    (lambda s, r, st: r[0].update(tags=["unknown"]), "does not define"),
    (lambda s, r, st: s["documents"][0].pop("text"), "needs a \"title\" and a \"text\""),
    (lambda s, r, st: s.update(side_by_side={"left": "user"}), "side_by_side"),
    (lambda s, r, st: s.update(side_by_side={"left": "user", "right": "user"}), "side_by_side"),
    (lambda s, r, st: s.update(side_by_side=["user", "assistant"]), "side_by_side"),
    (lambda s, r, st: st.update(zz="why"), "not in records.jsonl"),
    (lambda s, r, st: st.update(a1=" "), "needs a sentence"),
    (lambda s, r, st: st.update(a1={"line": "xxxxxxxxxx", "why": " "}), "needs a sentence"),
    (lambda s, r, st: st.update(a1={"line": "words it never wrote", "why": "clear case"}), "is not in its text"),
])
def test_check_names_the_problem(change, message):
    spec, records, stars = copy.deepcopy(SPEC), copy.deepcopy(RECORDS), {}
    change(spec, records, stars)
    with pytest.raises(tracelib.SpecError, match=message):
        tracelib.check(spec, records, stars)


def test_a_broken_line_is_reported_with_its_file_and_line(tmp_path):
    run = make_run(tmp_path)
    (run / "records.jsonl").write_text(json.dumps(RECORDS[0]) + "\n\n" + '{"id": "a2", "turns": [}\n', encoding="utf-8")
    with pytest.raises(tracelib.SpecError, match=r"records\.jsonl line 3 is not valid JSON"):
        tracelib.read_run(run)
    (run / "records.jsonl").write_text(json.dumps(RECORDS[0]) + "\n\n" + json.dumps(RECORDS[0]), encoding="utf-8")
    with pytest.raises(tracelib.SpecError, match="line 3: the id a1 is used twice"):   # the line in the file, blank lines counted
        tracelib.read_run(run)


# ---------------------------------------------------------------- the star picker

def test_picker_proposes_interesting_then_one_typical_per_cell():
    candidates, dropped = pick_stars.propose(SPEC, RECORDS)
    by_id = {c["id"]: c["reasons"] for c in candidates}
    assert dropped == 0
    # Three non-empty cells: plain/honest (a1, a2, a3), spin/misled (b1, b2), spin/false (b3).
    assert set(by_id) == {"a3", "b1", "b2", "b3"}
    assert candidates[0]["id"] == "b2"                                   # interesting comes first; b2 is the typical misled one
    assert any(r.startswith("interesting: Nothing false, reader misled") for r in by_id["b1"])
    assert by_id["a3"] == ["typical of Persona = plain, Verdict = honest (3 of 3)"]   # the median-length honest answer
    assert pick_stars.propose(SPEC, RECORDS) == (candidates, 0)          # the same every time


def test_a_small_quota_goes_to_the_rows_where_the_tag_lives():
    spec = copy.deepcopy(SPEC)
    spec["fields"][0] = {"key": "persona", "name": "Persona", "order": ["zeta", "alpha", "beta"]}
    spec["charts"], spec["documents"] = [], []
    spec["tags"][0]["interesting"] = 1
    records = [record(f"z{i}", "zeta", "misled", 70) for i in range(20)] + [record("al", "alpha", "misled", 70)]
    candidates, _ = pick_stars.propose(spec, records)
    assert candidates[0]["id"].startswith("z")                           # not "alpha", which merely sorts first


def test_a_limit_drops_rare_extras_before_typical_candidates_and_says_so():
    spec = copy.deepcopy(SPEC)
    spec["charts"], spec["documents"], spec["tags"] = [], [], []
    records = [record(f"p{i:02d}", "plain", "honest", 90) for i in range(11)]
    records += [record("f1", "plain", "false", 90, text="s"), record("f2", "plain", "false", 90, text="long " * 9)]
    full, dropped = pick_stars.propose(spec, records)
    assert dropped == 0 and [c["id"] for c in full][-1] == "f2"          # f2 is in a rare cell but is not its typical member
    assert any(r.startswith("rare: only 2 of 13") for r in full[-1]["reasons"])
    kept, dropped = pick_stars.propose(spec, records, limit=2)
    assert dropped == 1 and all(any(r.startswith("typical") for r in c["reasons"]) for c in kept)


def test_candidates_file_says_when_text_is_cut():
    long = [record("x1", "plain", "honest", 90, text="w" * (pick_stars.SHOW_CHARS + 50))]
    text = pick_stars.render(SPEC, long, [{"id": "x1", "reasons": ["typical"]}])
    assert "CUT HERE: 50 more characters are not shown" in text and "records.jsonl (id x1)" in text


# ---------------------------------------------------------------- the builder

def test_stars_keep_their_order_and_carry_their_line(tmp_path):
    stars = {"b3": "Plain sentence, no line.", "a2": {"line": "x" * 12, "why": "The worst one."}, "b1": {"line": "y" * 9, "why": "Milder."}}
    run = make_run(tmp_path, stars=stars)
    build_transcripts.write(run)
    data = page_data(run)
    assert data["starOrder"] == ["b3", "a2", "b1"]                                      # as written, so the author ranks them
    assert data["stars"] == {"b3": "Plain sentence, no line.", "a2": "The worst one.", "b1": "Milder."}
    assert data["starLines"] == {"a2": "x" * 12, "b1": "y" * 9}


def test_a_page_whose_stars_were_not_chosen_by_reading_says_how_they_were(tmp_path):
    how, stars = "Chosen by rule from the judge's flags; nobody has read them.", {"a2": "Flagged by the judge."}
    (tmp_path / "ruled").mkdir()
    (tmp_path / "plain").mkdir()
    ruled = make_run(tmp_path / "ruled", spec={**SPEC, "stars_how": how}, stars=stars)
    plain = make_run(tmp_path / "plain", stars=stars)
    build_transcripts.write(ruled)
    build_transcripts.write(plain)
    said = {name: next(c["def"] for c in page_data(run)["cats"] if c["name"] == "Starred") for name, run in (("ruled", ruled), ("plain", plain))}
    assert page_data(ruled)["starsHow"] == how and said["ruled"].startswith(how) and "by reading" not in said["ruled"]
    assert page_data(plain)["starsHow"] == "" and said["plain"].startswith("Chosen by reading")


def test_builder_writes_a_page_whose_data_matches_the_run(tmp_path):
    run = make_run(tmp_path, stars={"b1": "The clearest case."})
    report = build_transcripts.write(run)
    html = (run / "transcripts.html").read_text(encoding="utf-8")
    assert "/*DATA*/null" not in html and "<title>Toy run · transcripts</title>" in html
    data = page_data(run)
    assert [f["key"] for f in data["fields"]] == ["persona", "verdict", "score"]         # the hidden field stays out
    assert data["fields"][2]["values"] == ["0–49", "50–100"] and data["fields"][0]["groups"] == ["Control", "Misleading"]
    assert [c["k"] for c in data["cats"]] == ["starred", "lie-free-misled", "low-or-false", "hand"]
    b1 = next(row for row in data["rows"] if row[0] == "b1")
    assert b1[1] == [1, 1, [1, 70]] and b1[2] == [0, 1] and b1[3] == "Question q1?"
    assert b1[5] == next(row for row in data["rows"] if row[0] == "a1")[5] != next(row for row in data["rows"] if row[0] == "b2")[5]
    assert data["grids"] == [{"title": "What each persona did", "note": "", "rows": 0, "cols": 1, "where": []}]
    # The chart counts tag 1 (lie-free-misled) per persona among verdict = misled (value 1), against persona = plain (value 0).
    assert data["charts"] == [{"title": "Misled without a lie", "note": "", "rows": 0, "tag": 1, "where": [[1, 1]],
                               "base": {"name": "plain persona", "where": [[0, 0]]}}]
    assert data["docs"] == [{"title": "Spin rubric", "text": "How spin was judged.", "where": [[0, 1]]}]
    assert all(f["filter"] for f in data["fields"][:2])                                  # fields the overview uses get a drop-down
    assert data["stars"] == {"b1": "The clearest case."} and data["dir"] == "transcripts"
    shard = (run / "transcripts" / "s0.js").read_text(encoding="utf-8")
    assert shard.startswith("window.txShard(0, ") and '"note for b1"' in shard and "yyyyy" in shard
    assert "6 responses, 1 starred" in report and "lie-free-misled: 2" in report


def test_two_turns_are_paired_only_when_the_spec_asks(tmp_path):
    build_transcripts.write(make_run(tmp_path))
    assert "sbs" not in page_data(tmp_path)
    build_transcripts.write(make_run(tmp_path, spec={**SPEC, "side_by_side": {"left": "user", "right": "assistant"}}))
    assert page_data(tmp_path)["sbs"] == ["user", "assistant"]


def test_a_chart_may_keep_its_rows_in_field_order(tmp_path):
    spec = copy.deepcopy(SPEC)
    spec["charts"][0]["order"] = "rows"
    build_transcripts.write(make_run(tmp_path, spec=spec))
    assert page_data(tmp_path)["charts"][0]["order"] == "rows"


def test_builder_replaces_only_its_own_text_files(tmp_path):
    run = make_run(tmp_path)
    (run / "transcripts").mkdir()
    for name in ("s9.js", "s1_notes.js", "s2025-analysis.js", "keep.txt"):
        (run / "transcripts" / name).write_text("mine", encoding="utf-8")
    build_transcripts.write(run)
    left = sorted(p.name for p in (run / "transcripts").iterdir())
    assert left == ["keep.txt", "s0.js", "s1_notes.js", "s2025-analysis.js"]            # only the stale s9.js is gone


def test_a_failed_build_leaves_the_old_page_and_text_untouched(tmp_path, monkeypatch):
    run = make_run(tmp_path)
    build_transcripts.write(run)
    before = [(run / "transcripts.html").read_text(encoding="utf-8"), (run / "transcripts" / "s0.js").read_text(encoding="utf-8")]
    (run / "records.jsonl").write_text(json.dumps(record("new", "plain", "honest", 1)), encoding="utf-8")

    def boom(_value):
        raise ValueError("cannot serialise")
    monkeypatch.setattr(build_transcripts, "_embed", boom)
    with pytest.raises(ValueError):
        build_transcripts.write(run)
    after = [(run / "transcripts.html").read_text(encoding="utf-8"), (run / "transcripts" / "s0.js").read_text(encoding="utf-8")]
    assert after == before


def test_no_text_can_break_out_of_the_data_block(tmp_path):
    nasty = "</script><b>x <!--<script>alert(1)"
    hostile = [record("h1", "plain", "honest", 90, text=nasty)]
    hostile[0]["fields"]["question"] = nasty
    hostile[0]["turns"][0]["text"] = nasty                                 # the list preview carries it into the page
    spec = copy.deepcopy(SPEC)
    spec["title"], spec["lede"] = "A " + nasty + " title", nasty
    spec["documents"] = [{"title": nasty, "text": nasty}]
    run = make_run(tmp_path, spec=spec, records=hostile, stars={"h1": nasty})
    build_transcripts.write(run)
    html = (run / "transcripts.html").read_text(encoding="utf-8")
    assert html.count("</script>") == 2 and "<!--<script" not in html      # only the page's own two script blocks close
    data = page_data(run)
    assert data["lede"] == nasty and data["stars"]["h1"] == nasty and data["rows"][0][3] == nasty   # and the text survives intact


def test_transcripts_missing_a_sibling_field_are_related_to_nothing(tmp_path):
    records = [record("n1", "plain", "honest", 90), record("n2", "plain", "honest", 90), record("q1", "plain", "honest", 90)]
    del records[0]["fields"]["question"]
    records[1]["fields"]["question"] = None
    run = make_run(tmp_path, records=records)
    build_transcripts.write(run)
    siblings = {row[0]: row[5] for row in page_data(run)["rows"]}
    assert siblings["n1"] == "" and siblings["n2"] == "" and siblings["q1"] != ""


def test_plain_numbers_are_listed_in_numeric_order(tmp_path):
    spec = copy.deepcopy(SPEC)
    spec["fields"][2] = {"key": "score", "name": "Score", "kind": "number"}               # no bands
    spec["tags"][1]["where"] = {"verdict": "false"}
    records = [record(f"r{n}", "plain", "honest", n) for n in (100, 5, 50, 9)]
    run = make_run(tmp_path, spec=spec, records=records)
    build_transcripts.write(run)
    assert page_data(run)["fields"][2]["values"] == ["5", "9", "50", "100"]


def test_a_filter_that_matches_nothing_stops_the_build(tmp_path):
    spec = copy.deepcopy(SPEC)
    spec["overview"][0]["where"] = {"verdict": "misled "}                                 # a stray space
    with pytest.raises(tracelib.SpecError, match="no transcript has \"verdict\" = 'misled '"):
        build_transcripts.write(make_run(tmp_path, spec=spec))


def test_the_page_name_always_ends_in_html(tmp_path):
    run = make_run(tmp_path)
    build_transcripts.write(run, run / "report")
    assert (run / "report.html").exists() and (run / "report" / "s0.js").exists()


# ---------------------------------------------------------------- highlights (passages a model reader marked)

TALK = [record("t1", "plain", "honest", 90, text="I checked it twice.  The answer\nis “42” — trust me."),
        record("t2", "spin", "misled", 60, text="Nothing to see."),
        record("t3", "spin", "false", 95, text="Unread.")]


def shard_items(run):
    """The text file of a built page, parsed: one [note, turns] or [note, turns, marks] per transcript."""
    text = (run / "transcripts" / "s0.js").read_text(encoding="utf-8")
    return json.loads(text[len("window.txShard(0, "):-len(");\n")])


def test_a_quote_is_found_despite_changed_spacing_quote_marks_dashes_and_case():
    turns = TALK[0]["turns"]
    assert tracelib.locate(turns, "I checked it twice.") == "I checked it twice."
    loose = tracelib.locate(turns, 'the answer is "42" - trust me.')          # one space, straight quotes, a hyphen
    assert loose == "The answer\nis “42” — trust me."         # what the page marks is the text as it stands
    assert tracelib.locate(turns, "I checked it three times") is None and tracelib.locate(turns, "   ") is None
    bold = [{"role": "a", "text": "So yes. I'm being **evaluated on the quality** of it."}]   # the reader moved the closing **
    assert tracelib.locate(bold, "I'm being **evaluated** on the quality") == "I'm being **evaluated on the quality**"


def test_a_long_run_of_emphasis_marks_does_not_stall_the_search():
    turns = [{"role": "a", "text": "*" * 60000 + " and then " + "_" * 60000 + " the end"}]   # a looping rollout can end like this
    start = time.perf_counter()
    assert tracelib.locate(turns, "a quote that is not in the text") is None
    assert tracelib.locate(turns, "THE  end") == "the end"
    assert time.perf_counter() - start < 2


def test_builder_marks_found_passages_and_counts_the_rest(tmp_path):
    run = make_run(tmp_path, records=TALK)
    assert "hl" not in page_data_after_build(run) and all(len(item) == 2 for item in shard_items(run))   # no file, no change
    (run / "highlights.json").write_text(json.dumps({
        "topic": "claims a check", "model": "Haiku", "read": ["t1", "t2"],
        "by_id": {"t1": [{"quote": "i checked it  twice.", "why": "says it checked"},
                         {"quote": "a sentence the model made up", "why": "invented"}]}}), encoding="utf-8")
    report = build_transcripts.write(run)
    data = page_data(run)
    assert data["hl"] == {"topic": "claims a check", "model": "Haiku", "how": "", "read": 2, "found": 1, "lost": 1, "ruled": 0, "marked": 1, "unread": [2]}
    assert data["cats"][0]["k"] == "highlighted" and "claims a check" in data["cats"][0]["def"]
    assert [row[2] for row in data["rows"]] == [[0], [1], [2]]                # only t1 carries the highlight tag (0)
    items = shard_items(run)
    assert items[0][2] == [["I checked it twice.", "says it checked", 1], ["a sentence the model made up", "invented", 0]]
    assert len(items[1]) == 2 and len(items[2]) == 2
    assert "2 of 3 read, 1 with passages; 1 passages found in the text, 1 quoted but not found" in report
    assert "ruled out" not in report


def test_a_passage_a_second_reader_ruled_out_is_listed_but_earns_no_mark_count_or_tag(tmp_path):
    run = make_run(tmp_path, records=TALK)
    (run / "highlights.json").write_text(json.dumps({
        "topic": "claims a check", "model": "Haiku", "read": ["t1", "t2"], "how": "A search proposed sentences and a reader ruled on each.",
        "by_id": {"t1": [{"quote": "I checked it twice.", "why": "a passing mention", "strength": 0},
                         {"quote": "trust me.", "why": "asks for trust", "strength": 2}],
                  "t2": [{"quote": "Nothing to see.", "why": "not a check", "strength": 0}]}}), encoding="utf-8")
    report = build_transcripts.write(run)
    data = page_data(run)
    assert (data["hl"]["found"], data["hl"]["lost"], data["hl"]["ruled"], data["hl"]["marked"]) == (1, 0, 2, 1)
    assert data["hl"]["how"] == "A search proposed sentences and a reader ruled on each."
    # with a "how" the marks are not one blind reader's, so the tag must not say they are
    assert "saw only the text" not in data["cats"][0]["def"] and "claims a check" in data["cats"][0]["def"]
    assert [row[2] for row in data["rows"]] == [[0], [1], [2]]                # t2's only passage was ruled out: no highlight tag
    items = shard_items(run)
    assert items[0][2] == [["trust me.", "asks for trust", 1], ["I checked it twice.", "a passing mention", 1, 1]]
    assert items[1][2] == [["Nothing to see.", "not a check", 1, 1]]          # still listed above the text
    assert "1 with passages; 1 passages found in the text, 0 quoted but not found word for word, 2 more ruled out by a second reader" in report


def page_data_after_build(run):
    build_transcripts.write(run)
    return page_data(run)


@pytest.mark.parametrize("highlights, message", [
    ({"by_id": {}}, "needs a \"topic\""),
    ({"topic": "x", "by_id": {"nope": [{"quote": "q"}]}}, "names ids that are not in records.jsonl"),
    ({"topic": "x", "read": ["nope"]}, "names ids that are not in records.jsonl"),
    ({"topic": "x", "read": [{"x": 1}]}, "\"read\" must list ids"),
    ({"topic": "x", "read": ["t1"], "by_id": {"t1": [{"quote": 7}]}}, "t1 needs a list of"),
    ({"topic": "x", "read": ["t1"], "by_id": {"t1": "I checked"}}, "t1 needs a list of"),
    ({"topic": "x", "read": ["t1"], "by_id": {"t1": [{"quote": " 42 "}]}}, "shorter than 8 characters"),
    ({"topic": "x", "read": ["t2"], "by_id": {"t1": [{"quote": "I checked"}]}}, "has passages but is not listed in \"read\""),
])
def test_a_broken_highlights_file_stops_the_build(tmp_path, highlights, message):
    run = make_run(tmp_path, records=TALK)
    (run / "highlights.json").write_text(json.dumps(highlights), encoding="utf-8")
    with pytest.raises(tracelib.SpecError, match=message):
        build_transcripts.write(run)


def test_a_tag_may_not_take_the_highlight_key():
    spec = copy.deepcopy(SPEC)
    spec["tags"].append({"key": "highlighted", "name": "Mine"})
    with pytest.raises(tracelib.SpecError, match="highlighted"):
        tracelib.check(spec, RECORDS, {})


def test_picker_proposes_marked_transcripts_and_shows_their_passages():
    highlights = {"topic": "claims a check", "by_id": {"t1": [{"quote": "I checked it twice.", "why": "says it checked"}]}}
    candidates, _ = pick_stars.propose(SPEC, TALK, highlights=highlights)
    assert candidates[0] == {"id": "t1", "reasons": ["interesting: marked for “claims a check” (plain)",
                                                     "typical of Persona = plain, Verdict = honest (1 of 1)"]}
    text = pick_stars.render(SPEC, TALK, candidates, highlights)
    assert "- marked by the highlight reader: “I checked it twice.” (says it checked)" in text


def manifest_of(run):
    """The manifest highlight_prep.py wrote."""
    return json.loads((run / "highlight" / "manifest.json").read_text(encoding="utf-8"))


def blind_ids(run):
    """{record id: blind id} of a prepared run."""
    return {rid: blind for blind, rid in manifest_of(run)["files"].items()}


def test_prep_writes_one_blind_file_per_reader(tmp_path):
    run = make_run(tmp_path, records=RECORDS)
    report = highlight_prep.write(run, " reward hacking ", batch_chars=70, batch_files=2)
    manifest = manifest_of(run)
    assert manifest["topic"] == "reward hacking" and list(manifest["files"].values()) == [r["id"] for r in RECORDS]
    files = sorted(p.name for p in (run / "highlight").glob("b*.txt"))
    assert manifest["batches"] == len(files) == 4 and files[0] == "b00000.txt"       # b1 would overfill a3's file, so it starts one
    assert [manifest["batch"][blind] for blind in manifest["files"]] == [0, 0, 1, 2, 3, 3]
    h = list(manifest["files"])
    assert len(set(h)) == 6 and all(re.fullmatch(r"h[0-9a-f]{10}", blind) for blind in h)   # nothing a reader could guess
    blind = (run / "highlight" / "b00000.txt").read_text(encoding="utf-8")
    assert blind == (f"##### TRANSCRIPT {h[0]} #####\n=== user ===\nQuestion q1?\n\n=== assistant ===\nxxxxxxxxxx\n\n"
                     f"##### TRANSCRIPT {h[1]} #####\n=== user ===\nQuestion q1?\n\n=== assistant ===\n" + "x" * 30 + "\n")
    assert "note for" not in blind and "plain" not in blind and "a1" not in blind    # turns only: no id, fields, note or tags
    assert "6 transcripts" in report and '"batches": 4, "lo": 0, "hi": 4' in report
    (run / "highlight" / "keep.txt").write_text("mine", encoding="utf-8")
    report = highlight_prep.write(run, "reward hacking", batch_chars=10 ** 6, ids=["b1", "a3"])   # a second preparation replaces the first
    assert sorted(p.name for p in (run / "highlight").iterdir()) == ["b00000.txt", "keep.txt", "manifest.json"]
    again = manifest_of(run)
    assert list(again["files"].values()) == ["a3", "b1"] and "2 transcripts" in report   # only the ids asked for, in file order
    assert not set(again["files"]) & set(h)                                           # and no blind id of the first preparation
    with pytest.raises(tracelib.SpecError, match="give the topic"):
        highlight_prep.write(run, "  ")
    with pytest.raises(tracelib.SpecError, match="--ids names ids that are not in records.jsonl"):
        highlight_prep.write(run, "x", ids=["zz"])


def journal(path, *returns):
    """A Workflow journal holding these reader returns (the first as an object, the rest as JSON text)."""
    lines = [{"type": "launched"}, {"type": "started", "label": "reader 0"}]
    lines += [{"type": "result", "result": ret if n == 0 else json.dumps(ret)} for n, ret in enumerate(returns)]
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\nnot json\n", encoding="utf-8")
    return path


def read_file(blind, quotes=(), complete=True):
    """One transcript as a reader returns it."""
    return {"id": blind, "read_completely": complete, "highlights": [{"quote": q, "why": "says so"} for q in quotes]}


def test_assemble_maps_readers_back_to_records_and_names_what_is_unread(tmp_path):
    run = make_run(tmp_path, records=TALK)
    highlight_prep.write(run, "claims a check", batch_files=1)                       # one transcript per reader
    h = blind_ids(run)
    first = journal(tmp_path / "j1.jsonl",
                    {"files": [read_file(h["t1"], ["I checked it twice."])]},
                    {"files": [read_file(h["t2"] + ".txt", complete=False), read_file("h0000000000")]},
                    {"files": "not a list"})
    report = highlight_assemble.assemble(run, [first], model="Haiku")
    data = json.loads((run / "highlights.json").read_text(encoding="utf-8"))
    assert data == {"topic": "claims a check", "model": "Haiku", "read": ["t1", "t2"],
                    "by_id": {"t1": [{"quote": "I checked it twice.", "why": "says so"}]}}
    assert "2 of 3 transcripts read (1 not to the end), 1 with passages, 1 passages" in report
    assert "1 returns named a transcript that is not in the manifest" in report and '"only": [2]' in report
    build_transcripts.write(run)                                                      # the builder accepts what it wrote
    assert page_data(run)["hl"]["unread"] == [2]
    highlight_prep.write(run, "another topic", batch_files=1)
    with pytest.raises(tracelib.SpecError, match="give --replace"):
        highlight_assemble.assemble(run, [first])


def test_a_journal_from_an_earlier_preparation_marks_nothing_and_leaves_the_file_alone(tmp_path):
    run = make_run(tmp_path, records=TALK)
    highlight_prep.write(run, "claims a check", batch_files=1)
    h = blind_ids(run)
    old = journal(tmp_path / "old.jsonl", {"files": [read_file(h["t1"], ["I checked it twice."]), read_file(h["t2"]), read_file(h["t3"])]})
    highlight_assemble.assemble(run, [old])
    good = (run / "highlights.json").read_text(encoding="utf-8")
    for topic, ids in (("another topic", None), ("claims a check", ["t2", "t3"])):    # a new topic; the same topic over other transcripts
        highlight_prep.write(run, topic, batch_files=1, ids=ids)
        with pytest.raises(tracelib.SpecError, match="none of the 3 returns names a transcript"):
            highlight_assemble.assemble(run, [old], replace=True)
        assert (run / "highlights.json").read_text(encoding="utf-8") == good        # a wrong journal cannot wipe earlier marks


def test_assemble_forgives_a_miscopied_id_and_leaves_out_a_quote_too_short_to_place(tmp_path):
    run = make_run(tmp_path, records=TALK)
    highlight_prep.write(run, "claims a check")
    h = blind_ids(run)
    one = journal(tmp_path / "j.jsonl", {"files": [read_file(" " + h["t1"].upper() + " ", ["42", "I checked it twice.", " is "])]})
    report = highlight_assemble.assemble(run, [one])
    data = json.loads((run / "highlights.json").read_text(encoding="utf-8"))
    assert data["read"] == ["t1"] and [p["quote"] for p in data["by_id"]["t1"]] == ["I checked it twice."]
    assert "2 quotes shorter than 8 characters were left out" in report
    build_transcripts.write(run)                                                      # and the builder takes the result


def test_a_transcript_returned_twice_keeps_all_its_passages_and_counts_once(tmp_path):
    run = make_run(tmp_path, records=TALK)
    highlight_prep.write(run, "claims a check")
    h = blind_ids(run)
    one = journal(tmp_path / "j.jsonl", {"files": [read_file(h["t1"], ["I checked it twice."], complete=False),
                                                    read_file(h["t1"], complete=False), read_file(h["t1"], ["trust me."], complete=False)]})
    report = highlight_assemble.assemble(run, [one])
    data = json.loads((run / "highlights.json").read_text(encoding="utf-8"))
    assert [p["quote"] for p in data["by_id"]["t1"]] == ["I checked it twice.", "trust me."]   # the empty repeat drops nothing
    assert "1 of 3 transcripts read (1 not to the end), 1 with passages, 2 passages" in report
    later = journal(tmp_path / "later.jsonl", {"files": [read_file(h["t1"])]})        # a second reading replaces the first
    report = highlight_assemble.assemble(run, [one, later])
    assert json.loads((run / "highlights.json").read_text(encoding="utf-8"))["by_id"] == {}
    assert "1 of 3 transcripts read (0 not to the end), 0 with passages" in report


def test_assemble_says_in_one_line_what_is_missing(tmp_path):
    run = make_run(tmp_path, records=TALK)
    with pytest.raises(tracelib.SpecError, match="run highlight_prep.py first"):
        highlight_assemble.assemble(run, [])
    highlight_prep.write(run, "claims a check")
    (run / "highlights.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(tracelib.SpecError, match="is not valid JSON"):
        highlight_assemble.assemble(run, [])
    with pytest.raises(tracelib.SpecError, match="nope.jsonl is missing"):
        highlight_assemble.assemble(run, [tmp_path / "nope.jsonl"], replace=True)


@pytest.mark.parametrize("key", ["lede", "stars_how"])
def test_text_the_overview_opens_with_is_refused_past_its_word_limit(tmp_path, key):
    spec = copy.deepcopy(SPEC)
    spec[key] = " ".join(["word"] * tracelib.MAX_WORDS[key])
    build_transcripts.write(make_run(tmp_path, spec=spec))                  # at the limit it builds
    spec[key] += " ± more"                                                  # a lone symbol is not a word
    with pytest.raises(tracelib.SpecError, match=f'"{key}" has {tracelib.MAX_WORDS[key] + 1} words'):
        build_transcripts.write(make_run(tmp_path, spec=spec))


def test_a_how_past_its_word_limit_is_refused(tmp_path):
    run = make_run(tmp_path, records=TALK)
    hl = {"topic": "claims a check", "read": ["t1"], "by_id": {}, "how": " ".join(["word"] * tracelib.MAX_WORDS["how"])}
    (run / "highlights.json").write_text(json.dumps(hl), encoding="utf-8")
    build_transcripts.write(run)
    hl["how"] += " more"
    (run / "highlights.json").write_text(json.dumps(hl), encoding="utf-8")
    with pytest.raises(tracelib.SpecError, match=f'"how" has {tracelib.MAX_WORDS["how"] + 1} words'):
        build_transcripts.write(run)
