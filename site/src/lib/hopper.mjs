// The research hopper's one input, hopper.json (site/README.md, "The hopper"): read from a path or an https address
// at build time, checked entry by entry, and cut down to the fields the pages show. A broken entry is left out with a
// warning. A source that cannot be read falls back to the committed copy. Plain JavaScript: `node --test` runs it.

import fs from "node:fs";
import path from "node:path";
import { slugify, truncate } from "./text.mjs";

export const CLAIM_STATES = ["held here", "did not hold here", "not settled here", "to test", "predicted", "not testable here"];
export const TEST_STATES = ["merged", "offered", "held once", "did not hold", "not settled", "refused", "in trial", "waiting"];
export const PAPER_STATES = ["read", "found", "skipped"];
export const STATE_HELP = {
  "predicted": "A chance that it carries over was written; no test yet.",
  "to test": "Chosen to be tested here.",
  "held here": "Tested here, and the gain showed.",
  "did not hold here": "Tested here, and the gain did not show.",
  "not settled here": "Tested here; the result cannot tell either way.",
  "not testable here": "Cannot be tested on this system.",
  "waiting": "Written, not yet run.",
  "in trial": "Running now.",
  "held once": "Better in one trial; not yet offered as a change.",
  "did not hold": "No better, or worse, than before.",
  "not settled": "The trial cannot tell either way.",
  "offered": "Offered as a change to the system, not yet decided.",
  "merged": "The change was taken into the system.",
  "refused": "The change was turned down.",
};
export const REPORTING = {
  self: "reported by the method's own authors",
  independent: "reported by others than the method's authors",
  ours: "our own measurement",
};
const LINK_HOSTS = new Set(["arxiv.org", "github.com"]);
const MAX_BYTES = 5 * 1024 * 1024;

/** The URL if it is https to arxiv.org or github.com (no user, no port), else null. */
export function hopperUrl(url) {
  if (typeof url !== "string" || /[\s"'<>\\\u0000-\u001f]/.test(url)) return null;
  let u;
  try { u = new URL(url); } catch { return null; }
  if (u.protocol !== "https:" || u.username || u.password || u.port || !LINK_HOSTS.has(u.hostname)) return null;
  return u.href;
}

// Text from the file: one line, no control characters (XML forbids most), at most n characters.
function text(v, n = 600) {
  if (typeof v !== "string") return "";
  return truncate(v.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\ud800-\udfff\ufffe\uffff]/gu, ""), n);
}
const date = (v) => (typeof v === "string" && /^\d{4}-\d{2}-\d{2}([T ]|$)/.test(v) && !Number.isNaN(Date.parse(v.slice(0, 10))) ? v.slice(0, 10) : null);
const chance = (v) => (typeof v === "number" && v >= 0 && v <= 1 ? v : null);
const number = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const strings = (v) => (Array.isArray(v) ? v.filter((x) => typeof x === "string").map((x) => text(x, 200)).filter(Boolean) : []);
const isObject = (v) => v !== null && typeof v === "object" && !Array.isArray(v);

/** A quote of one sentence at most that the engine's program found in the paper's text, else null. */
export function shortQuote(quote, checked) {
  if (checked !== true || typeof quote !== "string") return null;
  const q = text(quote, 10000);
  return q && q.length <= 400 && !/[.!?]["'”’)\]]?\s+["'“‘(\[]?[A-Z]/.test(q) ? q : null;
}

function result(v) {
  if (!isObject(v)) return null;
  const r = { gain: number(v.gain), from: number(v.from), to: number(v.to), pairs: number(v.pairs),
    measure: text(v.measure, 120) || null, better: ["higher", "lower"].includes(v.better) ? v.better : null };
  return Object.values(r).some((x) => x !== null) ? r : null;
}

const newest = (key) => (a, b) => String(key(b) || "").localeCompare(String(key(a) || ""));

/** Check the parsed file. Throws when the file as a whole is not version 1; a broken entry is only left out. */
export function cleanHopper(raw) {
  if (!isObject(raw) || raw.version !== 1) throw new Error("not a hopper.json of version 1");
  const written = date(raw.written) && text(raw.written, 40);
  if (!written) throw new Error("hopper.json has no `written` date");
  const warnings = [];
  const each = (field, key, make) => {
    const out = [], seen = new Set();
    for (const [i, e] of (Array.isArray(raw[field]) ? raw[field] : []).entries()) {
      const item = isObject(e) ? make(e) : null;
      if (!item || seen.has(item[key])) warnings.push(`hopper: ${field}[${i}] left out (${item ? "a second one of its name" : "broken"})`);
      else { seen.add(item[key]); out.push(item); }
    }
    return out;
  };
  const topics = each("topics", "name", (e) => {
    const name = text(e.name, 120);
    return name ? { name, question: text(e.question), terms: strings(e.terms), categories: strings(e.categories) } : null;
  });
  const papers = each("papers", "id", (e) => {
    const id = text(e.id, 60), title = text(e.title, 300);
    return id && title ? { id, title, url: hopperUrl(e.url), published: date(e.published), found: date(e.found), topics: strings(e.topics),
      status: PAPER_STATES.includes(e.status) ? e.status : "found", why: text(e.why) || null } : null;
  }).sort(newest((p) => p.found));
  const paperIds = new Map(papers.map((p) => [p.id, p]));
  const claims = each("claims", "name", (e) => {
    const name = text(e.name, 200), statement = text(e.statement), paper = text(e.paper, 60);
    if (!name || !statement || !paperIds.has(paper) || !CLAIM_STATES.includes(e.state)) return null;
    const quote = shortQuote(e.quote, e.quote_checked);
    return { name, paper, statement, quote, quote_checked: quote !== null, about: text(e.about, 200), role: text(e.role, 200),
      reporting: Object.hasOwn(REPORTING, e.reporting) ? e.reporting : null, chance: chance(e.chance), reason: text(e.reason),
      state: e.state, tests: strings(e.tests) };
  }).sort(newest((c) => paperIds.get(c.paper).found));
  const tests = each("tests", "name", (e) => {
    const name = text(e.name, 200), question = text(e.question), change = text(e.change);
    if (!name || !(question || change) || !TEST_STATES.includes(e.state)) return null;
    return { name, question, claims: strings(e.claims), part: text(e.part, 200), change, chance: chance(e.chance), state: e.state,
      result: result(e.result), url: hopperUrl(e.url), written: date(e.written), ended: date(e.ended) };
  }).sort(newest((t) => t.ended || t.written));

  // A claim and its test point at each other even when only one of the two says so.
  const claimOf = new Map(claims.map((c) => [c.name, c])), testOf = new Map(tests.map((t) => [t.name, t]));
  for (const c of claims) c.tests = [...new Set(c.tests)].filter((n) => testOf.has(n));
  for (const t of tests) t.claims = [...new Set(t.claims)].filter((n) => claimOf.has(n));
  for (const c of claims) for (const n of c.tests) if (!testOf.get(n).claims.includes(c.name)) testOf.get(n).claims.push(c.name);
  for (const t of tests) for (const n of t.claims) if (!claimOf.get(n).tests.includes(t.name)) claimOf.get(n).tests.push(t.name);

  const system = isObject(raw.system) ? raw.system : {};
  const data = { version: 1, written, system: { name: text(system.name, 120), repo: hopperUrl(system.repo) }, topics, papers, claims, tests };
  return { data, warnings, madeUp: raw.made_up === true };
}

async function readSource(source) {
  if (/^[a-z][a-z0-9+.-]*:\/\//i.test(source)) {
    if (!/^https:\/\//i.test(source)) throw new Error("only an https address or a path can be read");
    const res = await fetch(source, { signal: AbortSignal.timeout(20000) });
    if (!res.ok) throw new Error(`the server answered ${res.status}`);
    if (!res.url.startsWith("https://")) throw new Error("redirected away from https");
    const chunks = [];
    let size = 0;
    for await (const chunk of res.body) {
      if ((size += chunk.length) > MAX_BYTES) throw new Error("larger than 5 MB");
      chunks.push(chunk);
    }
    return Buffer.concat(chunks).toString("utf8");
  }
  if (fs.statSync(source).size > MAX_BYTES) throw new Error("larger than 5 MB");
  return fs.readFileSync(source, "utf8");
}

/** {data, warnings, stale, age}: `stale` says why the committed copy is shown instead of the source; `data` is null
 *  when neither can be read. A file marked `made_up` (the tests' sample) is refused unless `sample` is true. */
export async function loadHopper({ source, copy }, { sample = false, now = Date.now() } = {}) {
  const warnings = [];
  let stale = null;
  for (const from of [...new Set([source, copy])]) {
    try {
      const clean = cleanHopper(JSON.parse(await readSource(from)));
      if (clean.madeUp && !sample) throw new Error("it is marked as made up");
      const age = Math.max(0, Math.floor((now - Date.parse(clean.data.written.slice(0, 10))) / 86400000));
      return { data: clean.data, warnings: [...warnings, ...clean.warnings], stale, age };
    } catch (err) {
      stale = from === source && source !== copy ? "the source could not be read" : stale || "the file could not be read";
      warnings.push(`hopper: ${/^https:/i.test(from) ? "the https source" : path.basename(from)} not used: ${err.message}`);
    }
  }
  return { data: null, warnings, stale, age: null };
}

/** Ids for anchors, unique within one list. */
export function anchors(items, key, prefix) {
  const ids = new Map(), used = new Set();
  for (const item of items) {
    const base = `${prefix}-${slugify(item[key])}`;
    let id = base;
    for (let n = 2; used.has(id); n++) id = `${base}-${n}`;
    used.add(id);
    ids.set(item[key], id);
  }
  return ids;
}

const xml = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" })[c]);

export function resultText(r) {
  if (!r) return "";
  const parts = [];
  if (r.measure) parts.push(r.measure + (r.better ? ` (${r.better} is better)` : ""));
  if (r.from !== null && r.to !== null) parts.push(`from ${r.from} to ${r.to}`);
  if (r.gain !== null) parts.push(`gain ${r.gain}`);
  if (r.pairs !== null) parts.push(`${r.pairs} paired runs`);
  return parts.join(", ");
}

/** The Atom feed: a new test, and its result when it has ended. `base` is the site's address, ending in `/`. */
export function atom(data, base, title) {
  const ids = anchors(data.tests, "name", "test");
  const entries = [];
  for (const t of data.tests) {
    const link = `${base}hopper/tests.html#${ids.get(t.name)}`;
    const what = t.question || t.change;
    if (t.written) entries.push({ id: `${link}:new`, link, on: t.written, title: `New test: ${what}`, body: t.change || what });
    if (t.ended) entries.push({ id: `${link}:result`, link, on: t.ended, title: `Result, ${t.state}: ${what}`,
      body: [STATE_HELP[t.state], resultText(t.result), "It holds for this one system under its conditions."].filter(Boolean).join(" ") });
  }
  entries.sort(newest((e) => e.on));
  const written = new Date(Date.parse(data.written) || Date.parse(data.written.slice(0, 10))).toISOString();
  return `<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<title>${xml(title)}</title>
<id>${xml(base)}hopper.html</id>
<link rel="self" href="${xml(base)}hopper/feed.xml"/>
<link rel="alternate" type="text/html" href="${xml(base)}hopper.html"/>
<updated>${written}</updated>
<author><name>${xml(title)}</name></author>
${entries.slice(0, 100).map((e) => `<entry><id>${xml(e.id)}</id><title>${xml(e.title)}</title><link href="${xml(e.link)}"/><updated>${e.on}T00:00:00Z</updated><summary>${xml(e.body)}</summary></entry>`).join("\n")}
</feed>
`;
}
