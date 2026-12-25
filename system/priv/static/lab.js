// The page's side of LiveView. Phoenix and LiveView are the packages' own builds, each a global.
const token = document.querySelector('meta[name="csrf-token"]').content;
new LiveView.LiveSocket("/live", Phoenix.Socket, { params: { _csrf_token: token }, hooks: window.liveHooks }).connect();
