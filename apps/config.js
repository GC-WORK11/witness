// Witness deployment config — the hosting step edits exactly one line, or none at all.
//
// API base resolution order (shared by every app surface):
//   1. ?api= query parameter — explicit harness/debug override
//   2. window.WITNESS_API_BASE set below — explicit deployment configuration
//   3. same-origin when the page itself is served from a non-localhost origin —
//      the packaged Vercel deployment rewrites /v1/* to the engine on the same
//      origin, so a correct hosted bundle needs zero configuration
//   4. localhost fallback for local development only
// Every route is live-by-default for every visitor; if no engine answers the apps
// report unreachable honestly — no fabricated data is ever a default or a fallback.
//
// A hosted bundle that still carries an explicit localhost base is a broken
// deployment, not a working one: resolution then reports UNCONFIGURED (null)
// rather than silently pointing every visitor's browser at their own machine.
window.WITNESS_API_BASE = window.WITNESS_API_BASE || "";

window.witnessResolveApiBase = function () {
  if (typeof location === "undefined") return "";
  const param = (location.search.match(/[?&]api=([^&]+)/) || [])[1];
  if (param) return decodeURIComponent(param).replace(/\/$/, "");
  const configured = (window.WITNESS_API_BASE || "").replace(/\/$/, "");
  if (configured) {
    // a hosted bundle carrying an explicit localhost base is a broken deployment —
    // the ONLY unconfigured state. everything else resolves.
    const hosted = !/^(localhost|127\.)/.test(location.hostname);
    if (hosted && /^https?:\/\/(localhost|127\.)/.test(configured)) return null;
    return configured;
  }
  // same-origin default on ANY port, local or hosted: the packaged app is served by the
  // engine itself (uvicorn mounts the public tree), so relative /v1/* reaches it exactly.
  return "";
};

// WITNESS_REPO_URL: set at deployment once the open-source repository is public.
// When set, the landing renders clone instructions; when unset, no URL is fabricated.
window.WITNESS_REPO_URL = window.WITNESS_REPO_URL || "";
