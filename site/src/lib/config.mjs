// The site's config file (site/README.md, "The config file"): which catalog, claims, research and content folders to
// build from, whose system it is, the theme and the navigation. Paths in it are relative to the file. Read by
// astro.config.mjs (base, theme), content.config.mjs (the content folder) and data.mjs (everything else).
//
//   MORPHOGEN_SITE_CONFIG  the config file (default: site/config.toml, Morphogen's own demo)
//   MORPHOGEN_SITE_OUT     where the HTML goes (default: site/_build)
//   MORPHOGEN_SITE_BASE    the path the site is served under, e.g. /research (default: none; links are relative)

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parse as parseToml } from "smol-toml";
import { safeUrl } from "./text.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
// site/: astro.config.mjs sets SITE_DIR, since a bundled page no longer sits where this file does.
export const SITE_DIR = process.env.SITE_DIR || path.resolve(HERE, "..", "..");

/** The pages the header can list, by id, in the default order. */
export const NAV_PAGES = {
  claims: ["index.html", "Claims"],
  queue: ["queue.html", "Next to test"],
  predictions: ["predictions.html", "Predictions"],
  roles: ["roles.html", "Roles"],
  map: ["map.html", "Map"],
  notes: ["notes.html", "Notes"],
  search: ["search.html", "Search"],
  hopper: ["hopper.html", "Hopper"],
};
const DEFAULT_NAV = ["claims", "queue", "predictions", "roles", "map", "notes"];
const ACTIONS = ["prioritise", "reject", "dispute", "question", "propose-role", "propose-option"];

/** One `[nav] pages` entry: a page id (or `{page, text}`), or `{text, href}` for any other link. A link is external
 *  when it is an absolute URL (http or https), or starts with `/` (a path on this host, written as it is): neither
 *  gets the base path. Anything else is relative to the site and does. Other schemes (`javascript:`) stop the build. */
function navEntry(x) {
  if (x && typeof x === "object" && x.href != null) {
    const href = String(x.href).trim();
    if (!x.text) throw new Error(`site: [nav] pages: a link needs text, ${href} has none`);
    const absolute = /^https?:\/\//i.test(href), rooted = /^\//.test(href);
    if (absolute ? !safeUrl(href) : /^[a-z][a-z0-9+.-]*:/i.test(href) || /[\s"'<>\\]/.test(href) || !href) {
      throw new Error(`site: [nav] pages: ${href} must be an http(s) URL, a /path or a path in the site`);
    }
    return { id: null, href, text: String(x.text), asIs: absolute || rooted, offsite: absolute || href.startsWith("//") };
  }
  const id = typeof x === "string" ? x : x?.page;
  if (!NAV_PAGES[id]) throw new Error(`site: [nav] pages: ${id} is not one of ${Object.keys(NAV_PAGES).join(", ")}, or {text, href}`);
  return { id, href: NAV_PAGES[id][0], text: (typeof x === "object" && x.text) || NAV_PAGES[id][1] };
}

/** The "fund this" link for an id from `[funding] url_template` (`{id}` is replaced, URL-encoded), or null. */
export function fundUrl(template, id) {
  if (!template) return null;
  const url = template.replaceAll("{id}", encodeURIComponent(String(id)));
  return /^\/(?!\/)/.test(url) ? url : safeUrl(url);
}

/** `/research` -> `/research/`; empty -> "" (relative links). */
export function normalizeBase(base) {
  const b = String(base || "").trim();
  if (!b || b === ".") return "";
  if (/^[a-z][a-z0-9+.-]*:|^\/\//i.test(b) || /["'<>\s\\]/.test(b)) throw new Error(`site: --base must be a path such as /research, not ${b}`);
  return `/${b.replace(/^\/+|\/+$/g, "")}/`.replace(/^\/\/$/, "/");
}

/** The directory holding .git above `dir`, or null. Claim files are linked on GitHub by their path from there. */
function gitRoot(dir) {
  for (let d = path.resolve(dir); ; d = path.dirname(d)) {
    if (fs.existsSync(path.join(d, ".git"))) return d;
    if (path.dirname(d) === d) return null;
  }
}

const list = (v) => (v == null ? [] : Array.isArray(v) ? v : [v]);

/** The `[hopper]` table (site/README.md, "The hopper"), or null. MORPHOGEN_SITE_HOPPER replaces its source and
 *  MORPHOGEN_SITE_URL the site's address, which the feed needs. */
function hopperConfig(t, dir, repo) {
  if (!t) return null;
  const isUrl = (v) => /^[a-z][a-z0-9+.-]*:\/\//i.test(v);
  const copy = path.resolve(dir, String(t.copy || "hopper.json"));
  const env = process.env.MORPHOGEN_SITE_HOPPER;
  const source = env ? (isUrl(env) ? env : path.resolve(env)) : t.source ? (isUrl(t.source) ? t.source : path.resolve(dir, String(t.source))) : copy;
  const [owner, name] = repo.split("/");
  const url = safeUrl(process.env.MORPHOGEN_SITE_URL || t.site_url || `https://${owner.toLowerCase()}.github.io/${name}/`);
  if (!url) throw new Error("site: [hopper] site_url must be an http(s) URL");
  return { source, copy, url: url.replace(/\/*$/, "/") };
}

/** Read and check the config file; every path comes back absolute. */
export function loadConfig(file = process.env.MORPHOGEN_SITE_CONFIG || path.join(SITE_DIR, "config.toml")) {
  const config = path.resolve(file);
  if (!fs.existsSync(config)) throw new Error(`site: no config file at ${config} (morphogen site init writes one)`);
  const dir = path.dirname(config);
  const raw = parseToml(fs.readFileSync(config, "utf8"));
  const at = (p) => (p == null || p === "" ? null : path.resolve(dir, String(p)));
  const s = raw.site || {};
  const src = raw.sources || {};
  const theme = raw.theme || {};
  for (const k of ["repo", "system"]) {
    if (!s[k]) throw new Error(`site: ${config} needs [site] ${k} (e.g. ${k === "repo" ? '"you/your-repo"' : '"system:default/yours"'})`);
  }
  if (!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(s.repo)) throw new Error(`site: [site] repo must be owner/name, not ${s.repo}`);
  const labels = raw.labels || {};
  for (const k of Object.keys(labels)) {
    if (!ACTIONS.includes(k)) throw new Error(`site: [labels] ${k} is not one of ${ACTIONS.join(", ")}`);
  }
  const nav = list(raw.nav?.pages ?? DEFAULT_NAV).map(navEntry);
  const f = raw.funding || {};
  if (f.url_template != null && (typeof f.url_template !== "string" || !f.url_template.includes("{id}") || !fundUrl(f.url_template, "x"))) {
    throw new Error(`site: [funding] url_template must be an http(s) URL or a /path containing {id}, not ${f.url_template}`);
  }
  const funding = { url_template: f.url_template || null, label: f.label || "Fund this" };
  const files = { css: at(theme.css), logo: at(theme.logo) };
  for (const [k, f] of Object.entries(files)) {
    if (f && !fs.existsSync(f)) throw new Error(`site: [theme] ${k} = ${theme[k]}: no such file`);
  }
  if (files.logo && !/\.(svg|png|webp|jpe?g)$/i.test(files.logo)) throw new Error("site: [theme] logo must be .svg, .png, .webp or .jpg");
  const hopper = hopperConfig(raw.hopper, dir, s.repo);
  if (!hopper && nav.some((n) => n.id === "hopper")) throw new Error("site: [nav] pages names hopper, but there is no [hopper] table");
  return {
    config,
    hopper,
    // claim files are linked on GitHub by their path from the repository root
    root: at(s.repo_dir) || gitRoot(dir) || dir,
    title: s.title || "Research",
    description: s.description || "Claims from papers about options for the system's roles, with conditions, transfer predictions and outcomes.",
    owner: s.owner || s.repo.split("/")[0],
    repo: s.repo,
    branch: s.branch || "main",
    system: s.system,
    labels,
    sources: {
      claims: list(src.claims).map(at),
      catalog: list(src.catalog).map(at),
      research: at(src.research),
      content: at(src.content),
      schema: at(src.schema) || path.resolve(SITE_DIR, "..", "schemas", "evidence-claim.v1.json"),
    },
    theme: files,
    nav,
    funding,
    base: normalizeBase(process.env.MORPHOGEN_SITE_BASE),
  };
}

/** The theme's files as they are served: {"theme.css": abs, "logo.svg": abs}, under assets/user/. */
export function themeFiles(theme) {
  const out = {};
  if (theme.css) out["theme.css"] = theme.css;
  if (theme.logo) out[`logo${path.extname(theme.logo).toLowerCase()}`] = theme.logo;
  return out;
}
