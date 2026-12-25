// The Astro side of the hopper: read once per build, with the ids and links the pages share.
import { anchors, loadHopper } from "../lib/hopper.mjs";
import { loadConfig } from "../lib/config.mjs";
import { getSite } from "../lib/site.mjs";
import { slugify } from "../lib/text.mjs";

let cached = null;

export async function getHopper() {
  if (cached && import.meta.env.PROD) return cached;
  const site = await getSite();
  const { hopper: cfg } = loadConfig();
  const loaded = await loadHopper(cfg, { sample: process.env.MORPHOGEN_SITE_SAMPLE === "1" });
  for (const w of loaded.warnings) console.warn(`build: ${w}`);
  const data = loaded.data || { version: 1, written: null, system: {}, topics: [], papers: [], claims: [], tests: [] };
  const paper = new Map(data.papers.map((p) => [p.id, p]));
  const claim = new Map(data.claims.map((c) => [c.name, c]));
  const test = new Map(data.tests.map((t) => [t.name, t]));
  const claimId = anchors(data.claims, "name", "claim");
  const testId = anchors(data.tests, "name", "test");
  const paperId = anchors(data.papers, "id", "paper");
  const topicsOfClaim = (c) => paper.get(c.paper).topics;
  const topicsOfTest = (t) => [...new Set(t.claims.flatMap((n) => topicsOfClaim(claim.get(n))))];
  cached = { ...loaded, data, site, cfg, paper, claim, test, claimId, testId, paperId, topicsOfClaim, topicsOfTest,
    topicKeys: (names) => names.map(slugify).join(" ") };
  return cached;
}
