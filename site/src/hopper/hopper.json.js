// The data as the pages show it: the same form as the input, with broken entries and unshown fields left out.
import { getHopper } from "./data.mjs";

export async function GET() {
  const h = await getHopper();
  return new Response(JSON.stringify(h.data, null, 1) + "\n", { headers: { "Content-Type": "application/json" } });
}
