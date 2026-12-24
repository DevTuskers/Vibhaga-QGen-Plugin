import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { claimsFor, pushFigure, claimsForWarn, pairRenderedFigures, groupStagedFigures, sqlProofQ3Argv, authSessionInPage } from "../tools/session-db.mjs";
import { assess } from "../tools/visual-metrics.mjs";

test("claimsFor: --claims-dir resolves <id>-claims.txt (the vdd_templates name) too", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "vc-claims-"));
  // Only the dash name exists — a staged doc's figure id Q3 must still find it.
  fs.writeFileSync(path.join(dir, "Q3-claims.txt"), "claims:\n  K1 none x | stem |\n");
  const hit = claimsFor("Q3", null, dir);
  assert.equal(hit.path, path.join(dir, "Q3-claims.txt"));
  assert.match(hit.text, /K1 none x/);
  // <id>.claims.txt still wins when both exist beside it.
  fs.writeFileSync(path.join(dir, "Q3.claims.txt"), "claims:\n  K9 none y | stem |\n");
  assert.equal(claimsFor("Q3", null, dir).path, path.join(dir, "Q3.claims.txt"));
  // A dotted part id works the same way; a missing figure resolves to null.
  fs.writeFileSync(path.join(dir, "Q3.b-claims.txt"), "x");
  assert.equal(claimsFor("Q3.b", null, dir).path, path.join(dir, "Q3.b-claims.txt"));
  assert.equal(claimsFor("Q9", null, dir), null);
  // Beside a VDD input file the sibling names are unchanged.
  const base = path.join(dir, "fig");
  fs.writeFileSync(`${base}-claims.txt`, "x");
  assert.equal(claimsFor("fig", base, dir).path, `${base}-claims.txt`);
});

test("pushFigure: a duplicate id lands as <id>~k but claims resolve by the BASE id", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "vc-dup-"));
  fs.writeFileSync(path.join(dir, "Q3-claims.txt"), "claims:\n  K1 none x | stem |\n");
  const figures = [], seen = new Map();
  pushFigure(figures, seen, "Q3", {}, "t", null, dir);
  pushFigure(figures, seen, "Q3", {}, "t", null, dir);
  assert.equal(figures[0].id, "Q3");
  assert.equal(figures[1].id, "Q3~2");       // the dup keeps its display suffix
  assert.equal(figures[1].baseId, "Q3");
  // …but `Q3~2.claims.txt` is never a real filename — the dup shares Q3's claim set.
  assert.equal(figures[0].claims.path, path.join(dir, "Q3-claims.txt"));
  assert.equal(figures[1].claims.path, path.join(dir, "Q3-claims.txt"));
});

test("claimsForWarn: warns only under --claims-dir and only when nothing resolved", () => {
  const dir = "/tmp/vc-claims-dir";
  assert.equal(claimsForWarn("Q3", dir, null),
    `WARN no claim set for Q3 (looked for Q3.claims.txt / Q3-claims.txt in ${dir})`);
  assert.equal(claimsForWarn("Q3", dir, { path: "p", text: "t" }), null); // resolved → silent
  assert.equal(claimsForWarn("Q3", null, null), null);                    // no --claims-dir → silent
});

test("--session --staged/--claims-dir: the staged figure's claim set applies the same allow/target outcome as mode 1", () => {
  // visual-check --session reads the staged doc from --staged and resolves each rendered
  // figure's claims via pushFigure/claimsFor, then calls the same assess() batch mode does — a
  // numeral floating
  // far from paint is a `target` finding claims-less, `allowed` with `allow: label:"…"`, and
  // the session-mode call and the batch-mode call produce byte-identical findings.
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "vc-session-claims-"));
  fs.writeFileSync(path.join(dir, "Q5-claims.txt"), [
    'labels: "3502"',
    "claims:",
    '  K1 describe "a numeral card inside the ring" | inferred |',
    'allow: label:"3502"',
  ].join("\n"));
  const doc = {
    schema: "vibhaga.diagram", schemaVersion: 1,
    canvas: { width: 300, height: 260 }, defaults: { strokeWidth: 2, fontSize: 18 },
    elements: [{ id: "ring", type: "circle", center: [150, 130], r: 80 }],
  };
  // what __vc.measure() would hand back: one text label 60u from the nearest paint
  const measured = [{ width: 375, pxPerUnit: 1, labels: [{
    i: 0, text: "3502", kind: "text", bbox: [140, 120, 40, 18],
    fontFamily: "Inter, sans-serif", fontSizeU: 18, edge_u: 60, stroke_u: 60, geom_u: 60,
  }] }];
  const figures = [], seen = new Map();
  pushFigure(figures, seen, "Q5", doc, "the session doc", null, dir);
  const fig = figures[0];
  const sessionMode = assess({ doc: fig.doc, claims: fig.claims?.text ?? null, widths: measured });
  const batchMode = assess({ doc: fig.doc, claims: fig.claims?.text ?? null, widths: measured });
  const claimsLess = assess({ doc: fig.doc, claims: null, widths: measured });
  assert.equal(fig.claims.path, path.join(dir, "Q5-claims.txt"));
  assert.deepEqual(sessionMode.findings, batchMode.findings);
  assert.ok(claimsLess.findings.some((f) => f.rule === "target" && f.severity === "fail"));
  assert.equal(claimsLess.verdict, "FAIL");
  assert.ok(sessionMode.findings.some((f) => f.rule === "target" && f.severity === "allowed"));
  assert.equal(sessionMode.findings.filter((f) => f.severity === "fail").length, 0);
  assert.equal(sessionMode.verdict, "PASS");
});

test("pairRenderedFigures: the k-th svg host pairs with the k-th staged figure — m.index counts svg-less hosts", () => {
  // StudentPreview renders a "Diagram coming soon" plate (role=img, no svg) for an unparseable
  // figure; that host still takes an index in measure()'s list. Pairing by m.index would shift
  // every figure behind it onto the wrong claim set — the pairing must count only svg entries.
  const figs = [{ id: "Q1" }, { id: "Q1.a" }, { id: "Q1.ans1" }];
  const measured = [
    { index: 0, svg: false, labels: [] },                    // unparseable-figure plate, no svg
    { index: 1, svg: true, pxPerUnit: 1, labels: [] },
    { index: 2, svg: false, labels: [] },                    // another plate, mid-list
    { index: 3, svg: true, pxPerUnit: 1, labels: [] },
  ];
  const pairs = pairRenderedFigures(measured, figs);
  assert.equal(pairs.length, 2);                             // only svg hosts pair
  assert.equal(pairs[0].measured.index, 1);
  assert.equal(pairs[0].fig.id, "Q1");                       // svg #1 → figs[0], not figs[1]
  assert.equal(pairs[1].measured.index, 3);
  assert.equal(pairs[1].fig.id, "Q1.a");                     // svg #2 → figs[1], not figs[3]
  // More rendered figures than staged → the extras get fig null (claims-less, never a
  // wrong-figure claim set); no staged list at all → every fig null.
  const short = pairRenderedFigures(measured, [figs[0]]);
  assert.equal(short[1].fig, null);
  assert.ok(pairRenderedFigures(measured, null).every((p) => p.fig === null));
  assert.deepEqual(pairRenderedFigures([], figs), []);
});

test("groupStagedFigures: a staged figure that renders no svg takes NO pairing slot", () => {
  // StudentPreview draws a <p> note for an unparseable (or element-less) diagram — no
  // [role="img"] host, no measure() entry at all. Keeping it in figsByQ would pair the first
  // rendered host with the BROKEN figure's claims and shift every figure behind it.
  const figs = [
    { id: "Q3", baseId: "Q3", renders: false, why: "does not parse" },   // note, no svg
    { id: "Q3.a", baseId: "Q3.a", renders: true },
    { id: "Q4", baseId: "Q4", renders: true },
  ];
  const { byQ, skipped } = groupStagedFigures(figs);
  assert.deepEqual(skipped, [{ q: 3, id: "Q3", why: "does not parse" }]);
  assert.equal(byQ.get(3).length, 1);
  assert.equal(byQ.get(4)[0].id, "Q4");
  // the ONE rendered host in Q3's preview pairs with Q3.a — not with the unrendered Q3
  const pairs = pairRenderedFigures([{ index: 0, svg: true, pxPerUnit: 1, labels: [] }], byQ.get(3));
  assert.equal(pairs[0].fig.id, "Q3.a");
  // renders unset (undefined) counts as rendered — only an explicit false is a slot-taker
  const { byQ: all } = groupStagedFigures([{ id: "Q1" }]);
  assert.equal(all.get(1)[0].id, "Q1");
});

test("sqlProofQ3Argv: --auth-env goes along only when the URL came from an env FILE", () => {
  const argv = sqlProofQ3Argv("/plugin", "00000000-0000-4000-8000-000000000042", "session-uuid", "/adm/.env.local");
  assert.deepEqual(argv.slice(0, 3), ["/plugin/tools/sql-proof.py", "q3", "--actor"]);
  assert.deepEqual(argv.slice(-2), ["--auth-env", "/adm/.env.local"]);
  // URL from the process env → sql-proof inherits it; no file flag
  const bare = sqlProofQ3Argv("/plugin", "actor-uuid", "session-uuid", null);
  assert.deepEqual(bare.slice(2), ["--actor", "actor-uuid", "--session", "session-uuid"]);
  assert.ok(!bare.includes("--auth-env"));
});

test("authSessionInPage: reads a chunked cookie, returns no token, and ends only that session", async () => {
  const claims = Buffer.from(JSON.stringify({ session_id: "sess-1", n: "ÿÿ>>" })).toString("base64url");
  const token = `h.${claims}.s`;
  const raw = "base64-" + Buffer.from(JSON.stringify({ access_token: token, user: { id: "user-1" } })).toString("base64url");
  const jar = new Map([["sb-ref-auth-token.0", raw.slice(0, 40)], ["sb-ref-auth-token.1", raw.slice(40)], ["theme", "dark"]]);
  const saved = { document: globalThis.document, localStorage: globalThis.localStorage, fetch: globalThis.fetch };
  const calls = [];
  const set = (k, value) => Object.defineProperty(globalThis, k, { value, configurable: true, writable: true });
  set("document", {
    get cookie() { return [...jar].map(([k, v]) => `${k}=${v}`).join("; "); },
    set cookie(v) { jar.delete(v.split("=")[0]); },
  });
  set("localStorage", { length: 0, key: () => null, getItem: () => null, removeItem() {} });
  set("fetch", async (url, init) => { calls.push([url, init]); return { status: 204 }; });
  try {
    assert.deepEqual(await authSessionInPage(null), { userId: "user-1", sessionId: "sess-1" });
    assert.equal(calls.length, 0);
    const out = await authSessionInPage({ url: "https://sb.invalid/", anonKey: "anon" });
    assert.deepEqual(out, { userId: "user-1", sessionId: "sess-1", logoutStatus: 204 });
    assert.equal(calls[0][0], "https://sb.invalid/auth/v1/logout?scope=local");
    assert.equal(calls[0][1].headers.Authorization, `Bearer ${token}`);
    assert.deepEqual([...jar.keys()], ["theme"]);
    assert.equal(await authSessionInPage(null), null);
  } finally { for (const [k, v] of Object.entries(saved)) set(k, v); }
});
