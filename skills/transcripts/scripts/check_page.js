// Functional check of a built transcripts page, run in jsdom (no browser needed).
//
// Why: the page is what people read, and tests of the builder do not show that the page's own script runs. This
// loads the page, then walks the paths a reader takes: the overview, a click on a count, the reader with its text
// (loaded from the folder next to the page), the keyboard, the starred sample, a direct link, and back. It prints
// what it found as JSON and exits non-zero if the page raised an error or a step did not behave.
//
// Run:   NODE_PATH=<folder holding node_modules with jsdom> node check_page.js <path to the page>
// jsdom has no layout, so this cannot tell you whether the page LOOKS right; open it in a browser for that.
const { JSDOM, VirtualConsole } = require("jsdom");
const url = require("url");

const page = process.argv[2];
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

(async () => {
  const errors = [], failed = [];
  const vc = new VirtualConsole();
  // window.scrollTo is a stub in jsdom that reports itself; that is not a fault of the page.
  vc.on("jsdomError", (e) => { if (!/Not implemented: (Window's |window\.)scrollTo/.test(String(e.message || e))) errors.push(String(e.message || e)); });
  vc.on("error", (e) => errors.push(String(e)));
  const dom = await JSDOM.fromFile(page, { runScripts: "dangerously", resources: "usable", pretendToBeVisual: true, virtualConsole: vc, url: url.pathToFileURL(page).href });
  const w = dom.window, d = w.document;
  const $ = (s) => d.querySelector(s), $$ = (s) => [...d.querySelectorAll(s)];
  const click = (el) => el.dispatchEvent(new w.MouseEvent("click", { bubbles: true }));
  const go = async (hash) => { w.location.hash = hash; w.dispatchEvent(new w.HashChangeEvent("hashchange")); await wait(500); };
  const expect = (name, ok) => { if (!ok) failed.push(name); };
  w.Element.prototype.scrollIntoView = function () {};  // a layout call jsdom lacks; browsers have it
  await wait(300);
  const out = {};
  const stop = (why) => {  // the page is broken at the root: nothing further would mean anything
    console.log(JSON.stringify({ passed: false, errors: errors, failed: [why] }, null, 1));
    process.exit(1);
  };
  let data;
  try { data = JSON.parse($("#data").textContent); } catch (e) { stop("the page's data block is readable (it is not: some text in the run has broken out of it)"); }
  if (errors.length) stop("the page's script runs without an error on load");
  const stars = Object.keys(data.stars);
  // Exactly the page's own two script blocks: a third would mean text from a transcript was read as markup.
  expect("no transcript text has become a script element", $$("script").length === 2);

  // overview
  out.title = $("#ov-title").textContent;
  out.rows = data.rows.length;
  out.grids = $$("table.grid").map((t) => t.querySelectorAll("td.cell").length);
  out.starRows = $$("table.stars tr[data-id]").length;
  out.flagLinks = $$("#ov-flags a").length;
  expect("the overview shows the title", out.title === data.title);
  expect("every grid in the spec is drawn with cells", out.grids.length === data.grids.length && out.grids.every((n) => n > 0));
  expect("every star is listed on the overview", out.starRows === stars.length);
  // The author ranks the stars by writing them in order, and a star's line sits on top of its sentence.
  const starRows = $$("table.stars tr[data-id]"), starLines = data.starLines;
  out.starLines = Object.keys(starLines).length;
  expect("the stars are listed in the order stars.json gives them", starRows.map((tr) => tr.getAttribute("data-id")).join("\n") === data.starOrder.join("\n"));
  expect("a star's line is shown on top of its sentence, as text", starRows.every((tr) => {
    const line = starLines[tr.getAttribute("data-id")], q = tr.querySelector("q.sl");
    return line ? !!q && q.textContent === line && tr.children[1].firstChild === q && !q.children.length : !q;
  }));
  // Flag bars: one track per flag, the fill's width equal to the flag's share (a linear scale from a shared start).
  const tracks = $$("#ov-flags .trk");
  out.flagBars = tracks.length;
  expect("every flag has a bar on a track", tracks.length === data.cats.length);
  expect("a flag bar's length is its share of all transcripts", tracks.every((t) => {
    const i = data.cats.findIndex((c) => c.k === t.getAttribute("data-k"));   // the table is ordered by group, so match by key
    const n = data.rows.filter((r) => r[2].indexOf(i) >= 0).length, fill = t.querySelector(".fill");
    return n === 0 ? !fill : Math.abs(parseFloat(fill.style.width) - 100 * n / data.rows.length) < 0.02;
  }));

  // a meter list: one row per name plus the comparison group; a click opens exactly the transcripts it counted
  out.meterRows = $$(".meters").map((m) => m.querySelectorAll(".mrow").length);
  expect("every chart in the spec is drawn with rows", out.meterRows.length === (data.charts || []).length && out.meterRows.every((n) => n > 0));
  const bar = $$(".mrow").find((m) => parseFloat(m.querySelector(".fill").style.width) > 0);
  if (bar) {
    out.bar = bar.getAttribute("data-tip");
    click(bar);
    await wait(500);
    out.barCount = $("#count").textContent;
    expect("a click on a bar lists the transcripts it counted", parseInt(out.barCount.replace(/,/g, ""), 10) === parseInt(out.bar.slice(out.bar.lastIndexOf(": ") + 2).replace(/,/g, ""), 10));
    await go("");
  }

  // click the first non-empty count, if there is a grid
  const cell = $("table.grid td.cell:not(.zero)");
  if (cell) {
    out.cell = cell.getAttribute("data-tip");
    click(cell);
    await wait(500);
    out.count = $("#count").textContent;
    out.listRows = $$("#rows tr[data-i]").length;
    out.turns = $$("#turns .turn").map((t) => t.textContent.slice(0, 60));
    out.meta = $$("#reader .meta div").length;
    // The open transcript is read from the reader, not the address bar: jsdom refuses to rewrite a file:// address.
    const open = () => $("#reader .rd-tags .muted").textContent;
    out.first = open().slice(0, 80);
    expect("a click on a count opens the browser", !$("#browse").hidden && $("#overview").hidden);
    expect("the list holds exactly the count that was clicked", parseInt(out.count.replace(/,/g, ""), 10) === parseInt(cell.firstChild.textContent.replace(/,/g, ""), 10));
    expect("the reader loads the transcript's text", out.turns.length > 0);
    expect("the reader shows every field", out.meta === data.fields.length + 1);
    d.dispatchEvent(new w.KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    await wait(300);
    out.afterNext = open().slice(0, 80);
    expect("the right arrow moves to another transcript when there is one", out.listRows < 2 || out.afterNext !== out.first);
  }

  // the starred sample, through its link
  if (stars.length) {
    await go("#cat-starred");
    out.starredCount = $("#count").textContent;
    out.why = $("#reader .why") ? $("#reader .why").textContent.slice(0, 160) : null;
    out.starColumn = $$("#rows tr[data-i]").slice(0, 3).map((tr) => tr.children[1].textContent);
    expect("the starred list holds every star", parseInt(out.starredCount, 10) === stars.length);
    const listed = $$("#rows tr[data-i]").map((tr) => tr.children[0].textContent);
    expect("the starred list runs in the order stars.json gives, and opens on the first star",
      listed.length > 0 && listed.join("\n") === data.starOrder.slice(0, listed.length).join("\n") && $("#rows tr.on") === $("#rows tr[data-i]"));
    expect("a starred transcript says why it is starred", !!out.why);
    click($("table.stars tr[data-id]") || d.body);
  }

  // a transcript by direct link (the last one, so a text file other than the first is loaded too)
  const last = data.rows[data.rows.length - 1][0];
  await go("#r-" + last);
  out.direct = $("#reader .rd-tags .muted").textContent.slice(0, 80);
  out.directTurns = $$("#turns .turn").length;
  expect("a direct link opens that transcript with its text", out.direct.indexOf(last) === 0 && out.directTurns > 0);

  // two turns the spec pairs sit in one row, left then right; a page that pairs nothing has no such row
  out.pairs = $$("#turns .sbs").map((row) => Array.from(row.children).map((side) => side.querySelector(".lbl").textContent));
  expect("paired turns sit side by side, left then right, and only when the spec pairs them",
    data.sbs ? out.pairs.length === 1 && JSON.stringify(out.pairs[0]) === JSON.stringify(data.sbs) : out.pairs.length === 0);

  // highlights: the passages a model reader marked are in the text as marks, each listed with its reason
  if (data.hl) {
    const fs = require("fs"), path = require("path"), files = {};
    const item = (i) => {  // a transcript's [note, turns, marks] straight from its text file, not through the page
      const k = Math.floor(i / data.chunk);
      if (!files[k]) {
        const text = fs.readFileSync(path.join(page.replace(/\.html$/i, ""), "s" + k + ".js"), "utf8");
        files[k] = JSON.parse(text.slice(text.indexOf(",") + 1, text.lastIndexOf(")")));
      }
      return files[k][i % data.chunk];
    };
    const marksOf = (i) => item(i)[2] || [];   // a transcript's passages; none when its text file holds none
    const hi = data.cats.findIndex((c) => c.k === "highlighted");
    const tagged = data.rows.map((r, i) => i).filter((i) => data.rows[i][2].indexOf(hi) >= 0);
    // Per turn of one transcript: [start, end, reason] of every occurrence of every passage that was found, in the
    // order they stand in the text. These are the characters the page should mark.
    const occurrences = (i) => {
      const marks = marksOf(i).filter((m) => m[2] && m[0] && !m[3]);
      return item(i)[1].map((t) => {
        const occ = [];
        marks.forEach((m) => { for (let k = t[1].indexOf(m[0]); k >= 0; k = t[1].indexOf(m[0], k + m[0].length)) occ.push([k, k + m[0].length, m[1]]); });
        return occ.sort((a, b) => a[0] - b[0] || b[1] - a[1]);
      });
    };
    // Every text file, read from disk: what they hold must be what the page's counts and its tag say, and a passage
    // is flagged as found exactly when its words stand in one of its transcript's turns.
    // A passage with a fourth item was ruled out by a second reader: it is counted apart and earns no tag and no mark.
    let found = 0, lost = 0, ruled = 0, placed = true;
    const listers = data.rows.map((r, i) => i).filter((i) => marksOf(i).length);
    const holders = listers.filter((i) => marksOf(i).some((m) => !m[3]));
    listers.forEach((i) => marksOf(i).forEach((m) => {
      if (m[3]) ruled++; else if (m[2]) found++; else lost++;
      placed = placed && !!m[2] === item(i)[1].some((t) => m[0] !== "" && t[1].indexOf(m[0]) >= 0);
    }));
    out.hlLine = $("#ov-hl").textContent.slice(0, 120);
    expect("the overview names the highlight topic", !$("#ov-hl").hidden && $("#ov-hl").textContent.indexOf(data.hl.topic) >= 0);
    expect("the overview says how the passages were marked", $("#ov-hl").textContent.indexOf(data.hl.how || "reader that saw only the text") >= 0);
    expect("the highlight tag is on exactly the transcripts whose text files hold passages",
      tagged.length === data.hl.marked && JSON.stringify(tagged) === JSON.stringify(holders));
    expect("the counts of passages found, not found and ruled out match the text files", found === data.hl.found && lost === data.hl.lost && ruled === data.hl.ruled);
    expect("the overview says how many passages a second reader ruled out", !ruled || $("#ov-hl").textContent.indexOf("ruled out " + ruled.toLocaleString("en-US") + " ") >= 0);
    expect("a passage counts as found exactly when its words stand in the transcript", placed);
    await go("#cat-highlighted");
    expect("the highlighted list holds every transcript with passages", parseInt($("#count").textContent.replace(/,/g, ""), 10) === data.hl.marked);
    // The page itself, on up to 20 marked transcripts. First two of each kind most likely to go wrong: a passage that
    // repeats, passages that overlap, a quote that was not found, markup characters, quote marks in a reason. Then
    // others spread over the whole run, so a late text file is looked at too.
    const kinds = [
      (i) => occurrences(i).reduce((n, occ) => n + occ.length, 0) > marksOf(i).filter((m) => m[2] && !m[3]).length,
      (i) => occurrences(i).some((occ) => occ.some((x, n) => n > 0 && x[0] < occ[n - 1][1])),
      (i) => marksOf(i).some((m) => !m[2]),
      (i) => marksOf(i).some((m) => m[3]),
      (i) => marksOf(i).some((m) => /[<>&]/.test(m[0] + m[1])),
      (i) => marksOf(i).some((m) => /["']/.test(m[1])),
    ];
    const first = [];
    kinds.forEach((kind) => tagged.filter((i) => first.indexOf(i) < 0 && kind(i)).slice(0, 2).forEach((i) => first.push(i)));
    const rest = tagged.filter((i) => first.indexOf(i) < 0), room = 20 - first.length;
    const sample = first.concat(rest.length <= room ? rest : Array.from({ length: room }, (_, n) => rest[Math.round(n * (rest.length - 1) / (room - 1))]))
      .concat(listers.filter((i) => holders.indexOf(i) < 0).slice(0, 2));   // every passage ruled out: listed, nothing marked
    const plain = (el) => el.getAttributeNames().every((a) => a === "class" || a === "title");
    let covered = true, listed = true, asText = true, drawn = 0, wanted = false;
    for (const i of sample) {
      const turns = item(i)[1], marks = marksOf(i), occ = occurrences(i);
      await go("#r-" + data.rows[i][0]);
      const boxes = $$("#turns .turn");
      turns.forEach((t, ti) => {
        if (t[1] === "") return;
        // Compare the characters that should be marked with the characters that sit inside a mark on the page. A mark
        // carries, as its hover text, the reasons of the passages it covers.
        const want = new Array(t[1].length).fill(false), got = new Array(t[1].length).fill(false);
        occ[ti].forEach((x) => { want.fill(true, x[0], x[1]); wanted = true; });
        let at = 0;
        boxes[ti].childNodes.forEach((node) => {
          const n = node.textContent.length;
          if (node.nodeType === 1 && node.matches("mark.hl")) {
            const reasons = [];
            occ[ti].forEach((x) => { if (x[0] >= at && x[0] < at + n && x[2] && reasons.indexOf(x[2]) < 0) reasons.push(x[2]); });
            got.fill(true, at, at + n); drawn++;
            covered = covered && node.getAttribute("title") === reasons.join(" · ");
          }
          at += n;
        });
        covered = covered && boxes[ti].textContent === t[1] && want.every((w, k) => w === got[k]);
      });
      const lines = $$("#hlq li");
      listed = listed && lines.length === marks.length && lines.every((li, n) =>
        li.textContent.indexOf(marks[n][0]) >= 0 && li.textContent.indexOf(marks[n][1]) >= 0 && !!li.querySelector("mark.hl") === !!(marks[n][2] && !marks[n][3]) &&
        /\(ruled out, so not marked\)/.test(li.textContent) === !!marks[n][3]);
      // A passage or a reason shown as text adds no element and no attribute of its own: only the page's marks and
      // grey notes exist, each with nothing but its class and hover text.
      asText = asText && $$("script").length === 2 && $$("#turns .turn *, #hlq li *").every((el) => el.matches("mark.hl, span.w, span.muted") && plain(el));
    }
    out.marks = drawn; out.sampled = sample.length + " of " + tagged.length;
    expect("exactly the passages' words are marked in the text, wherever they appear, each mark with its reasons", covered && (!wanted || drawn > 0));
    expect("every passage is listed above the text with its reason", listed);
    expect("passages and reasons are shown as text, never read as markup", asText);
    if (data.hl.unread.length) {
      await go("#r-" + data.rows[data.hl.unread[0]][0]);
      expect("a transcript the reader did not read says so", /did not read/.test($("#hlq").textContent) && !$$("#turns mark.hl").length);
    }
  } else expect("a page with no highlights shows no highlight line or mark", $("#ov-hl").hidden && $("#browse-hl").hidden);

  // the tag chips above the list: every tag has one; past 30 tags the groups are dropdowns, so the list stays in reach
  out.chips = $$("#chips .chip").length;
  out.dropdowns = $$("#chips details.cg").length;
  expect("every tag has a chip in the browser", data.cats.every((c) => $$("#chips .chip").some((b) => b.getAttribute("data-c") === c.k)));
  expect("past 30 tags the tag groups are dropdowns, and not before", (data.cats.length > 30) === (out.dropdowns > 0));

  // back to the overview
  await go("");
  expect("an empty link shows the overview", !$("#overview").hidden);

  out.errors = errors; out.failed = failed;
  out.passed = !errors.length && !failed.length;   // the one field to read: true means every step behaved
  console.log(JSON.stringify(out, null, 1));
  w.close();
  process.exit(errors.length || failed.length ? 1 : 0);
})().catch((e) => { console.error("PAGE CHECK FAILED", e); process.exit(1); });
