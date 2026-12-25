// The hopper: the checks on its input, and a build of its pages from the made-up sample (hopper-sample.json).
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { atom, cleanHopper, CLAIM_STATES, hopperUrl, loadHopper, shortQuote, TEST_STATES } from "../src/lib/hopper.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SAMPLE = path.join(HERE, "hopper-sample.json");
const sample = () => JSON.parse(fs.readFileSync(SAMPLE, "utf8"));
const HOSTILE = '<script>alert("x")</script>';
const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), "hopper-"));
const write = (dir, name, data) => { const f = path.join(dir, name); fs.writeFileSync(f, typeof data === "string" ? data : JSON.stringify(data)); return f; };

test("only https links to arxiv.org and github.com become links", () => {
  assert.equal(hopperUrl("https://arxiv.org/abs/1"), "https://arxiv.org/abs/1");
  for (const bad of ["http://arxiv.org/abs/1", "javascript:alert(1)", "https://arxiv.org.evil.example/x", "https://u@github.com/x",
    "https://github.com:8080/x", "https://example.org/", 'https://github.com/"><b>', 3, null]) assert.equal(hopperUrl(bad), null, String(bad));
});

test("a quote is shown only if checked and one sentence at most", () => {
  assert.equal(shortQuote("It reaches 3.5 points, e.g. on this set.", true), "It reaches 3.5 points, e.g. on this set.");
  assert.equal(shortQuote("One sentence.", false), null);
  assert.equal(shortQuote("One sentence. And another.", true), null);
  assert.equal(shortQuote("x".repeat(401), true), null);
});

test("broken entries are left out and unknown fields dropped", () => {
  const raw = sample();
  raw.papers.push(null, { id: "0000.00009" }, { ...raw.papers[0] });
  raw.claims.push({ ...raw.claims[0], name: "no-paper", paper: "none" }, { ...raw.claims[0], name: "bad-state", state: "proven" }, "text");
  raw.tests.push({ name: "bad", state: "won", question: "q" });
  raw.papers[0].abstract = "A long abstract";
  raw.claims[0].chance = 7;
  raw.claims[0].statement = "a\u0000b";
  const { data, warnings } = cleanHopper(raw);
  assert.deepEqual([data.papers.length, data.claims.length, data.tests.length], [4, 6, 8]);
  assert.equal(warnings.length, 7);
  assert.ok(!JSON.stringify(data).includes("A long abstract"));
  const held = data.claims.find((c) => c.name === "claim-held");
  assert.deepEqual([held.chance, held.statement, held.tests], [null, "ab", ["t-merged"]]);
  assert.throws(() => cleanHopper({ version: 2 }));
  assert.throws(() => cleanHopper([]));
});

test("the sample has every state and says it is made up; the site's own copy is not it", () => {
  const s = sample();
  assert.equal(s.made_up, true);
  assert.deepEqual(new Set(s.claims.map((c) => c.state)), new Set(CLAIM_STATES));
  assert.deepEqual(new Set(s.tests.map((t) => t.state)), new Set(TEST_STATES));
  assert.notEqual(JSON.parse(fs.readFileSync(path.join(HERE, "..", "hopper.json"), "utf8")).made_up, true);
});

test("a source that cannot be read falls back to the committed copy, with its age", async () => {
  const dir = tmp();
  const copy = write(dir, "copy.json", { version: 1, written: "2001-01-01" });
  for (const source of ["https://127.0.0.1:1/hopper.json", "http://arxiv.org/x", path.join(dir, "missing.json"), write(dir, "bad.json", "{")]) {
    const got = await loadHopper({ source, copy }, { now: Date.parse("2001-01-11") });
    assert.equal(got.data.written, "2001-01-01", source);
    assert.ok(got.stale);
    assert.equal(got.age, 10);
  }
  assert.equal((await loadHopper({ source: copy, copy })).stale, null);
  assert.equal((await loadHopper({ source: SAMPLE, copy: path.join(dir, "none") })).data, null); // made up: refused
  fs.rmSync(dir, { recursive: true });
});

test("the feed escapes text and lists new tests and results", () => {
  const raw = sample();
  raw.tests[0].question = HOSTILE;
  const feed = atom(cleanHopper(raw).data, "https://example.org/", "T");
  assert.ok(!feed.includes("<script>"));
  assert.ok(feed.includes("New test: &lt;script&gt;"));
  assert.equal(feed.match(/<entry>/g).length, 8 + 5);
  assert.ok(feed.includes("Result, did not hold:"));
});

test("the pages build from the sample, escaped, with working cross-links", () => {
  const dir = tmp();
  const raw = sample();
  raw.claims[0].statement = HOSTILE;
  raw.papers[1].url = "javascript:alert(1)";
  raw.tests[1].url = "https://example.org/x";
  const out = path.join(dir, "out");
  const env = { ...process.env, MORPHOGEN_SITE_OUT: out, MORPHOGEN_SITE_HOPPER: write(dir, "h.json", raw), MORPHOGEN_SITE_SAMPLE: "1",
    MORPHOGEN_SITE_BASE: "", ASTRO_TELEMETRY_DISABLED: "1" };
  delete env.MORPHOGEN_SITE_CONFIG;
  execFileSync("npm", ["run", "--silent", "build"], { cwd: path.join(HERE, ".."), env, stdio: "pipe" });
  const read = (f) => fs.readFileSync(path.join(out, f), "utf8");
  const pages = ["hopper.html", "hopper/claims.html", "hopper/tests.html", "hopper/papers.html"];
  for (const page of pages) {
    const html = read(page);
    assert.ok(!html.includes("<script>alert"), page);
    assert.ok(!/href="(javascript:|https:\/\/example\.org)/.test(html), page);
    assert.ok(!html.includes(" style="), page);
    assert.ok(html.includes("No person reviewed the rest"), page);
    for (const [, href, id] of html.matchAll(/href="([^"#:?]*)#([^"]+)"/g)) {
      const target = href ? path.join(path.dirname(page), href) : page;
      assert.ok(read(target).includes(`id="${id}"`), `${page} -> ${target}#${id}`);
    }
  }
  assert.ok(read("hopper/tests.html").includes("did not hold"));
  assert.ok(read("index.html").includes('href="hopper.html"'));
  assert.equal(JSON.parse(read("hopper/hopper.json")).claims.length, 6);
  assert.ok(read("hopper/feed.xml").includes("https://openreplicant.github.io/Morphogen/hopper/tests.html#test-"));
  fs.rmSync(dir, { recursive: true });
});
