/** tests/test_note_render.mjs — node --test over tools/note-render.mjs's pure helpers (no browser). */
import test from "node:test";
import assert from "node:assert/strict";
import { args, docTab, expectedCounts, failures, segments, SEGMENT_PX } from "../tools/note-render.mjs";

const MD = "## A\n\nFor $x$ and $y$:\n\n$$\nx + y\n$$\n\n<table><tr><td>$1$</td></tr></table>\n\n## B\n";
const clean = { math: 4, display: 1, tables: 1, h2: 2, figures: 0, errors: 0, rawDollar: 0,
  overflow: [], overflow375: [], status: "Draft · v1" };

test("expectedCounts counts inline, display, tables, headings and figures", () => {
  assert.deepEqual(expectedCounts(MD, []), { math: 4, display: 1, tables: 1, h2: 2, figures: 0 });
  assert.equal(expectedCounts(MD, [{}, {}]).figures, 2);
});

test("failures: a clean measurement passes, stored needs Draft", () => {
  const exp = expectedCounts(MD, []);
  assert.deepEqual(failures(clean, exp), []);
  assert.deepEqual(failures(clean, exp, { stored: true }), []);
  assert.match(failures({ ...clean, status: "Verified" }, exp, { stored: true })[0], /not Draft/);
});

test("failures: every defect is named", () => {
  const exp = expectedCounts(MD, []);
  assert.deepEqual(failures(null, exp), ["note preview article not found"]);
  const bad = failures({ ...clean, math: 3, errors: 1, rawDollar: 2, overflow: ["a"], overflow375: ["b"] }, exp);
  assert.equal(bad.length, 5);
  assert.ok(bad.some((b) => /overflow at 375 px: b/.test(b)));
});

const ID = "00000000-0000-4000-8000-000000000001";

test("docTab maps --type to the Admin tab and refuses anything else", () => {
  assert.equal(docTab("note"), "Essentials note");
  assert.equal(docTab("guide"), "In-Depth guide");
  assert.throws(() => docTab("both"), /note or guide/);
  assert.throws(() => docTab("toString"), /note or guide/);
});

test("args defaults to the note and validates --type", () => {
  assert.equal(args(["--work", "w", "--lesson", ID, "--grade", "6"]).type, "note");
  assert.equal(args(["--work", "w", "--lesson", ID, "--grade", "6", "--type", "guide"]).type, "guide");
  assert.throws(() => args(["--work", "w", "--lesson", ID, "--grade", "6", "--type", "x"]), /note or guide/);
  assert.throws(() => args(["--work", "w", "--lesson", ID, "--grade", "6", "--tpye", "guide"]), /unknown argument --tpye/);
});

test("segments cover the article exactly, each under Chromium's capture limit", () => {
  for (const [top, h] of [[120, 500], [0, SEGMENT_PX], [37.5, 40000.25]]) {
    const s = segments(top, h);
    assert.equal(s[0].y, top);
    s.forEach((x, i) => { assert.ok(x.height > 0 && x.height <= SEGMENT_PX); if (i) assert.equal(x.y, s[i - 1].y + s[i - 1].height); });
    assert.equal(s.at(-1).y + s.at(-1).height, top + h);
  }
  assert.equal(segments(0, 40000).length, 7);
  assert.deepEqual(segments(10, 0), []);
});
