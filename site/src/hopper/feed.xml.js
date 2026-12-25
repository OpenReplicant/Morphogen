import { atom } from "../lib/hopper.mjs";
import { getHopper } from "./data.mjs";

export async function GET() {
  const h = await getHopper();
  const body = atom(h.data.written ? h.data : { ...h.data, written: "1970-01-01" }, h.cfg.url, `${h.site.title}: research hopper`);
  return new Response(body, { headers: { "Content-Type": "application/atom+xml; charset=utf-8" } });
}
