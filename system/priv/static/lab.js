// The page's side of LiveView. Phoenix and LiveView are the packages' own builds, each a global.
const token = document.querySelector('meta[name="csrf-token"]').content;
new LiveView.LiveSocket("/live", Phoenix.Socket, { params: { _csrf_token: token }, hooks: window.liveHooks }).connect();
// on a phone the menu is one row that scrolls: the page one is on is brought into it
const here = () => document.querySelector("nav a[aria-current]")?.scrollIntoView({ block: "nearest", inline: "nearest" });
window.addEventListener("phx:page-loading-stop", () => requestAnimationFrame(here));
