/* Witness reference apps — Recut + First Call. Live engine-backed; unreachable is reported honestly, never fabricated. */
const $ = (id) => document.getElementById(id);

// diagnostics are off the product path entirely — invisible unless explicit ?diag=1
if (!new URLSearchParams(location.search).has("diag")) {
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll(".diagflow, .diag").forEach((el) => { el.style.display = "none"; });
  });
} else {
  document.addEventListener("DOMContentLoaded", () => {
    const tc = document.getElementById("testing-controls");
    if (tc) tc.style.display = "";
  });
}
const announce = (msg) => { $("announcer").textContent = msg; };
const escUser = (t) => String(t == null ? "" : t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const safeHttpUrl = (u) => { try { const x = new URL(String(u || ""), window.location.href); return x.protocol === "https:" ? x.href : null; } catch (e) { return null; } };

/* ---------- entry / navigation ---------- */
function showApp(which) {
  $("entry").hidden = which !== null;
  $("app-recut").hidden = which !== "recut";
  $("app-firstcall").hidden = which !== "firstcall";
  document.body.classList.toggle("rc-theme", which === "recut");
  document.body.classList.toggle("fc-theme", which === "firstcall");
  if (which === "recut") {
    // re-entering resets to the primary paired flow — never strand the user in a sub-tool
    document.querySelector('[data-flow="paired"]').click();
  }
}
$("enter-recut").addEventListener("click", () => { showApp("recut"); announce("Recut — pick a film together"); });
$("enter-firstcall").addEventListener("click", () => { showApp("firstcall"); announce("First Call — which trial team to ask first"); });
document.querySelectorAll("[data-back]").forEach((b) => b.addEventListener("click", () => showApp(null)));
if (location.hash === "#recut" || location.hash === "#firstcall") {
  showApp(location.hash.slice(1));
}
// same-document hash navigation: a link to app.html#firstcall opened while already inside
// #recut changes only location.hash — without this listener the URL and the visible app
// contradict each other. hashchange keeps them in lockstep, including clearing back to entry.
window.addEventListener("hashchange", () => {
  if (location.hash === "#recut" || location.hash === "#firstcall") {
    showApp(location.hash.slice(1));
  } else if (!location.hash) {
    showApp(null);
  }
});

/* ---------- judge modes (inside inspector) ---------- */
let mode = "example";
document.querySelectorAll(".modebar button").forEach((b) => {
  b.addEventListener("click", () => {
    mode = b.dataset.mode;
    document.querySelectorAll(".modebar button").forEach((x) =>
      x.setAttribute("aria-pressed", String(x === b)));
    renderMode();
  });
});

function renderMode() {
  const ss = document.getElementById("seed-scope");
  if (ss) ss.hidden = mode !== "try";
  $("recut-results").hidden = true;
  $("recut-results").innerHTML = "";
}


/* ---------- Recut: paired flow ---------- */
function fillSeeds() {
  refreshRoles("your");
  refreshRoles("their");
}
const catalogCheckTimers = {};
function wireCatalogCheck(inputId, side) {
  const el = $(inputId);
  if (!el) return;
  el.addEventListener("input", () => {
    clearTimeout(catalogCheckTimers[inputId]);
    const hint = $(inputId + "-hint");
    if (hint) hint.remove();
    const text = el.value.trim();
    if (text.length < 3) return;
    catalogCheckTimers[inputId] = setTimeout(async () => {
      try {
        const resp = await fetch(`${window.API_BASE}/v1/catalog/resolve`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ q: text }),
        }).then((r) => r.json());
        if (el.value.trim() !== text) return;  // stale
        const old = $(inputId + "-hint");
        if (old) old.remove();
        const hint = document.createElement("p");
        hint.id = inputId + "-hint";
        hint.className = "catalog-hint";
        if (resp.status === "ok" && resp.matches && resp.matches.length === 1) {
          hint.textContent = `in the catalog — ${resp.matches[0].name}`;
          hint.dataset.state = "ok";
        } else if (resp.status === "ambiguous") {
          const n = (resp.ambiguity[0] || {}).choices ? resp.ambiguity[0].choices.length : "several";
          hint.textContent = `more than one film with this title — you'll pick which`;
          hint.dataset.state = "ambig";
        } else {
          hint.textContent = "not in this small catalog — the search will say so honestly";
          hint.dataset.state = "miss";
        }
        el.closest(".seed-block").appendChild(hint);
      } catch (e) { /* unreachable — the search itself reports honestly */ }
    }, 350);
  });
}
wireCatalogCheck("your-film", 0);
wireCatalogCheck("their-film", 1);

// ---- structured film suggestions: curated era-spanning dropdown (selection convenience, not coverage) ----
// unknown titles stay typeable and fall through to the live Wikipedia ingest path unchanged.
const FILMS = window.WITNESS_FILMS || [];
const filmByTitle = {};
FILMS.forEach((f) => { filmByTitle[f.t.toLowerCase()] = f; });
(function populateFilmSuggestions() {
  const dl = $("film-suggestions");
  if (!dl) return;
  dl.innerHTML = FILMS.map((f) => `<option value="${f.t.replace(/"/g, "&quot;")}">${f.y}</option>`).join("");
})();

// cascading refinement: once a curated film is recognized, the dimension default refines to how
// that film is actually remembered — auteur-remembered films lead with direction, ensemble films
// with cast — and the coverage hint gains era context. a manually changed select is never reset.
const roleTouched = { your: false, their: false };
["your", "their"].forEach((which) => {
  const sel = $(`${which}-role`);
  if (sel) sel.addEventListener("change", () => { roleTouched[which] = true; });
});
function refineForFilm(which) {
  const el = $(`${which}-film`);
  if (!el) return;
  const f = filmByTitle[(el.value || "").trim().toLowerCase()];
  if (!f) return;
  const sel = $(`${which}-role`);
  if (sel && !roleTouched[which]) {
    sel.value = f.auteur ? "directed" : "cast";
  }
  const era = `${Math.floor(f.y / 10) * 10}s`;
  const blk = el.closest(".seed-block");
  const hint = blk && blk.querySelector(".catalog-hint");
  if (hint && hint.dataset.state !== "ok") {
    hint.textContent = `${f.y} · ${era} — recognized title; the engine will resolve it or say so honestly`;
  }
}
["your-film", "their-film"].forEach((id, i) => {
  const el = $(id);
  if (el) el.addEventListener("change", () => refineForFilm(i === 0 ? "your" : "their"));
});

function refreshRoles(which) {
  // plain relations — WHO it is gets resolved from the typed input, not the select
  const relLabel = { directed: "whoever directed it", wrote: "whoever wrote it", cast: "someone in the cast" };
  const dflt = which === "their" ? "cast" : "directed";
  $(`${which}-role`).innerHTML = Object.entries(relLabel).map(([r, lab]) =>
    `<option value="${r}"${r === dflt ? " selected" : ""}>${lab}</option>`).join("");
}
fillSeeds();
// roles are plain relations now — no film-dependent refresh (a blur reset real user picks)

let recutState = { edited: false };
let diffResponse = null;


/* ---------- First Call polarity guard ----------
   Defense-in-depth: even if an extractor mis-parses negation, the client must never render
   a negated exclusion as a participation prerequisite. Exact-quote regression cases in
   fc-polarity-regression.js (loaded by the acceptance harness). */
// shared edge classification — the SAME verification and ambiguity filter everywhere:
// the initial lookup, the post-challenge rebuild, every path. a rebuild that classifies
// differently from the first render is how stale or phantom requirements appear.
function classifyFcEdges(prereqs) {
  return (prereqs || []).map((p) => {
    const supports = (p.support || []);
    const sup = supports[0];
    const target = p.target_nct || p.target_nct_id || p.parent_nct_id || null;
    const polarity = sup ? polarityClassify(sup.quote || "") : "no support";
    const verified = !!(sup && target && polarity === "positive" && (p.status || "current") === "current");
    // complex clauses: a positive requirement cue exists but negation-shaped phrasing also appears
    // (conditional windows, dose conditions) — the honest state is "ask what it means", not silence.
    const complex = !verified && !!(sup && target && polarity === "ambiguous" && (p.status || "current") === "current");
    return { p, sup, supports, target, polarity, verified, complex };
  });
}

function polarityClassify(quote) {
  // span-aware: a positive cue inside a negated span is not a positive signal.
  // positive-before-negation (different clauses) means genuinely mixed -> ambiguous.
  const q = (quote || "").toLowerCase();
  const negPats = [
    /\bnot completed\b/, /\bhave not\b/, /\bdid not complete\b/, /\bhas not completed\b/,
    /\bexclud\w*/, /\bineligible\b/, /\bnot eligible\b/, /\bnever participated\b/,
    /\bwithout having completed\b/, /\bno prior participation\b/,
  ];
  const posPats = [
    /\bwho have completed\b/, /\bhas completed\b/, /\bcompleted the\b/,
    /\bcompletion of\b/, /\bhave participated\b/, /\bmust have completed\b/,
    /\bmust have participated\b/, /\bparticipated in\b/, /\bpreviously vaccinated\b/,
    /\benrolled in\b/, /\breceived at least\b/, /\bpreviously enrolled\b/,
  ];
  let firstNeg = -1;
  for (const r of negPats) {
    const m2 = q.match(r);
    if (m2 && (firstNeg === -1 || m2.index < firstNeg)) firstNeg = m2.index;
  }
  let firstPos = -1;
  for (const r of posPats) {
    const m2 = q.match(r);
    if (m2 && (firstPos === -1 || m2.index < firstPos)) firstPos = m2.index;
  }
  const hasNeg = firstNeg !== -1;
  const posBeforeNeg = firstPos !== -1 && hasNeg && firstPos < firstNeg;
  const posOnly = firstPos !== -1 && !hasNeg;
  if (posBeforeNeg) return "ambiguous";        // genuinely mixed clauses
  if (hasNeg) return "negated";                // positives, if any, sit inside the negated span
  if (posOnly) return "positive";
  return "ambiguous";                          // no clear signal — never assume positive
}

/* ---------- consumer input resolution (contract-driven) ----------
   Typed text -> catalog entity. Never pass raw text blind:
   1. verified credit map (film -> its credited people for the relation; picker if several)
   2. engine exact person probe  3. engine exact film probe
   4. clarify with choices -> edition picker (IC-003 consequence.set_seed continuation)
   5. nothing -> honest not-in-catalog state. Returns null when UI took over. */
const consumerOverrides = {};  // "text|role" -> {label, kind, seed_id}

async function probeEntity(label, kind, role) {
  const engineRole = { cast: "appeared", directed: "directed", wrote: "wrote", appeared: "appeared" }[role] || role;
  const probe = witnessClient.buildRequest({
    seeds: [{ label, kind, role: engineRole }],
    clauses: [{ seed: label, kind, role: engineRole, operator: "and" }],
    mode: "live",
  });
  try {
    return await witnessClient.query(probe);
  } catch (e) {
    return null;
  }
}

function renderLiveEditionChoices(out, ing, text, rel, side) {
  const choices = (ing.choices || []).filter((ch) => ch && ch.consequence && ch.consequence.ingest_unseen_title);
  if (!choices.length) return false;
  out.hidden = false;
  out.innerHTML = `
    <p class="diffbar">Which “${escUser(text)}”? <span class="src">the public record has exact film editions — choose one; witness does not guess</span></p>
    ${choices.map((ch) => `
      <div class="card">
        <p class="film-title" style="font-size:1.1rem">${escUser(ch.label)}</p>
        <p class="reason">${escUser((ch.disambiguating_facts || []).join(" · "))}</p>
        <button class="chip big" data-live-ingest="${escUser(ch.consequence.ingest_unseen_title)}">This one</button>
      </div>`).join("")}`;
  out.querySelectorAll("[data-live-ingest]").forEach((btn) =>
    btn.addEventListener("click", () => { continueLiveIngest(btn.dataset.liveIngest, text, rel, out, side); }));
  return true;
}

async function continueLiveIngest(title, typedText, rel, out, side) {
  out.hidden = false;
  out.innerHTML = `<div class="empty-state"><strong>“${escUser(title)}” is not in this catalog — checking the public record…</strong><br><span class="src">one bounded lookup of the real Wikipedia article, extracted live by the engine. nothing is invented if it is not there.</span></div>`;
  let ing = null;
  try {
    ing = await fetch(`${window.API_BASE}/v1/catalog/ingest-unseen`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    }).then((r) => r.json());
  } catch (e) { ing = null; }
  if (ing && ing.status === "ambiguous" && renderLiveEditionChoices(out, ing, typedText, rel, side)) return;
  if (ing && (ing.status === "ingested" || ing.status === "known")) {
    const exactTitle = ing.title || title;
    const inputId = (side === 0 || side === "0" || side === "your") ? "your-film" : "their-film";
    const input = $(inputId);
    if (input && input.value.trim() !== exactTitle) input.value = exactTitle;
    delete consumerOverrides[`${side}|${typedText}|${rel}`];
    delete consumerOverrides[`${side}|${exactTitle}|${rel}`];
    announce(`${exactTitle} — ingested, resolving`);
    setTimeout(() => $("recut-go").click(), 0);
    return;
  }
  const honest = {
    thin_extraction: `<strong>“${escUser(title)}” was found in the public record, but no usable film credits could be extracted.</strong><br>Reported honestly rather than as a usable film.`,
    not_found: `<strong>“${escUser(title)}” is not in this catalog, and the public record answered: no usable film article exists under this title.</strong><br>A checked negative about the lookup — not a claim about the world.`,
    unavailable: `<strong>“${escUser(title)}” is not in this catalog, and the public record could not be reached just now.</strong><br>A failed lookup proves nothing either way — try again in a moment; nothing is assumed.`,
  };
  out.innerHTML = `<div class="empty-state">${honest[ing && ing.status] || `<strong>“${escUser(title)}” could not be looked up just now — the engine did not answer.</strong><br>Nothing is assumed either way.`}</div>`;
}

function renderClarifyPicker(out, item, text, rel, side) {
  out.hidden = false;
  // presentation order only: the original lookup — the exact title the user typed — leads.
  // when it exists, every catalog suggestion is definitionally a different film the user did
  // not ask for; sequels must never be the primary card. engine semantics unchanged.
  const ordered = [...item.choices].sort((x, y) =>
    (y.choice_id === "__original_lookup__" ? 1 : 0) - (x.choice_id === "__original_lookup__" ? 1 : 0));
  out.innerHTML = `
    <p class="diffbar">${escUser(item.question)} <span class="src">(status: clarify — one question, then we continue)</span></p>
    ${ordered.map((ch) => `
      <div class="card">
        <p class="film-title" style="font-size:1.1rem">${escUser(ch.label)}</p>
        <p class="reason">${escUser((ch.disambiguating_facts || []).join(" · "))}</p>
        <button class="chip big" data-pick="${escUser(ch.choice_id)}">This one</button>
      </div>`).join("")}
    ${item.allows_uncertain ? `<button class="chip" data-pick="unsure">I'm not sure</button>` : ""}`;
  out.querySelectorAll("[data-pick]").forEach((btn) =>
    btn.addEventListener("click", () => {
      if (btn.dataset.pick === "unsure") {
        out.innerHTML = `<div class="empty-state">No problem — nothing is assumed. A title alone never identifies a document.
          Pick one when you know, or search with a year or director instead.
          <p class="src">Ambiguity stays unresolved rather than silently resolved (IC-003: consequence machine-readable, allows_uncertain honored).</p></div>`;
        return;
      }
      const ch = item.choices.find((x) => x.choice_id === btn.dataset.pick);
      // consequence.ingest_unseen_title: this choice is not a catalog entity at all — it is the
      // offer to look the title up in the public record. set_seed is null there; seeding it
      // produced an undefined seed. ingest first, honestly, then resolve the same input fresh.
      if (ch.consequence && ch.consequence.ingest_unseen_title && !ch.consequence.set_seed) {
        continueLiveIngest(ch.consequence.ingest_unseen_title, text, rel, out, side);
        return;
      }
      consumerOverrides[`${side}|${text}|${rel}`] = { label: ch.label, kind: "entity", seed_id: ch.consequence.set_seed };
      { const h = $(side === 0 || side === "0" || side === "your" ? "your-film-hint" : "their-film-hint"); if (h) h.remove(); }
      announce(`${ch.label} — seed set, searching`);
      $("recut-go").click();
    }));
  announce("Which one — disambiguation before any answer");
}

window.__resolutionLog = window.__resolutionLog || [];
async function expandFilmCredits(entityId, filmName, text, rel, out, key, logit) {
  const roleMap = { appeared: "cast", cast: "cast", directed: "directed", wrote: "wrote", produced: "produced" };
  const wantRole = roleMap[rel] || rel;
  let cr = null;
  try {
    cr = await fetch(`${window.API_BASE}/v1/catalog/credits`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ entity_id: entityId }),
    }).then((r) => r.json());
  } catch (e) { cr = null; }
  if (!cr || cr.status === "failed") {
    logit("credits-unreachable", entityId);
    out.hidden = false;
    out.innerHTML = `<div class="empty-state"><strong>The credits of “${escUser(filmName)}” could not be verified right now.</strong><br>The engine did not answer — nothing was assumed, no search ran on unverified inputs.</div>`;
    return null;
  }
  const rows = (cr.credits || []).filter((row) => (row.roles || []).includes(wantRole));
  if (rows.length === 0) {
    logit("credits-empty-for-role", `${entityId} ${wantRole}`);
    out.hidden = false;
    out.innerHTML = `<div class="empty-state"><strong>No verified ${wantRole === "cast" ? "cast" : wantRole} credit for “${escUser(filmName)}” in this catalog.</strong><br>The engine's graph holds no such credit — it does not guess. Absence in this small catalog is not evidence of absence in the world.</div>`;
    return null;
  }
  if (rows.length === 1) {
    logit("credits-solo", rows[0].name);
    return { label: rows[0].name, kind: "person", role: rel, seed_id: rows[0].entity_id, film: filmName, filmEntityId: entityId };
  }
  logit("credits-picker", rows.map((r) => r.name).join(","));
  out.hidden = false;
  out.innerHTML = `<p class="diffbar">${escUser(filmName)} — several people ${wantRole === "cast" ? "in the cast" : wantRole === "directed" ? "who directed it" : "who wrote it"} in this catalog. Which one?</p>
    ${rows.map((r) => {
      // the credits endpoint carries counts, not spans — and the same document ships under two
      // source labels in this catalog (catalog-corroborating-madame IS quest row 562), so even a
      // neutral count would present one document twice as corroboration. no count is shown here.
      const tag = "";
      return `<button class="chip big" data-person="${escUser(r.name)}" data-person-id="${escUser(r.entity_id)}" style="margin:0.2rem 0.3rem 0 0">${escUser(r.name)}${tag}</button>`;
    }).join("")}`;
  out.querySelectorAll("[data-person]").forEach((btn) =>
    btn.addEventListener("click", () => {
      consumerOverrides[key] = { label: btn.dataset.person, kind: "person", seed_id: btn.dataset.personId, filmEntityId: entityId, film: filmName };
      $("recut-go").click();
    }));
  return null;
}

async function resolveConsumerInput(text, rel, out, side, _ingestTried) {
  const logit = (path, detail) => { window.__resolutionLog.push({ input: text, rel, path, detail: (detail || "").slice(0, 120), t: Date.now() }); };
  if (!text) {
    out.hidden = false;
    out.innerHTML = `<div class="empty-state"><strong>Type a film or person first.</strong> Nothing was searched.</div>`;
    return null;
  }
  const key = `${side}|${text}|${rel}`;
  if (consumerOverrides[key]) {
    const o = consumerOverrides[key];
    // do NOT consume: multi-sided searches re-resolve every side on each continuation click,
    // and a one-shot override deadlocks the flow (picker re-appears for the sibling side).
    // overrides clear only when the user edits the input text or changes the role.
    logit("override-continuation", o.label);
    if (o.kind === "entity" && ["cast", "appeared", "directed", "wrote", "produced"].includes(rel)) {
      // edition-pinned film in a person role: continue into credits expansion for THAT exact entity —
      // never seed the film entity itself into a person-role clause (unmatchable, and skips the real picker)
      return await expandFilmCredits(o.seed_id, o.label, text, rel, out, key, logit);
    }
    return { label: o.label, kind: o.kind, role: rel, seed_id: o.seed_id, filmEntityId: o.filmEntityId, film: o.film };
  }
  // 2. contract resolution: POST /v1/catalog/resolve — ok / ambiguous / empty (IC, b92c768 shape)
  if (__useLive) {
    let resp = null;
    try {
      resp = await fetch(`${window.API_BASE}/v1/catalog/resolve`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ q: text }),
      }).then((r) => r.json());
    } catch (e) { resp = null; }
    // exact-singleton auto-resolution: post-lookup the engine marks status ok with
    // auto_seedable true even when prefix suggestions ride along (Alien exact + Alien 3 prefix).
    // the exact-class match is the resolution; prefix matches are never seeds here.
    const okSeedable = resp && resp.status === "ok" && resp.matches && resp.matches.length >= 1
      && resp.auto_seedable === true;
    if (okSeedable) {
      const m0 = resp.matches.find((m) => m.match_class === "exact") || resp.matches[0];
      const isFilm = (m0.type || "film").toLowerCase() === "film";
      const wantsPerson = ["cast", "appeared", "directed", "wrote", "produced"].includes(rel);
      if (isFilm && wantsPerson) {
        // film input in a person role: resolve the film's REAL credits from the engine — never fixtures
        return await expandFilmCredits(m0.entity_id, m0.name || text, text, rel, out, key, logit);
      }
      logit("resolve-entity", `${m0.entity_id} (${(m0.type || "film")})`);
      return { label: m0.name || text, kind: (m0.type || "film").toLowerCase(), role: rel, seed_id: m0.entity_id };
    }
    if (resp && resp.status === "ambiguous" && (resp.ambiguity || []).some((a) => (a.choices || []).length)) {
      renderClarifyPicker(out, resp.ambiguity.find((a) => (a.choices || []).length), text, rel, side);
      return null;
    }
    // on-demand ingestion: an empty resolution for a real film outside the seeded catalog triggers
    // ONE bounded live ingest from the public record, then a fresh resolution of the same input.
    // honest at every step: progress is labeled, failure shapes are distinct, nothing is fabricated.
    if (resp && resp.status === "empty" && !_ingestTried) {
      await continueLiveIngest(text, text, rel, out, side);
      return null;
    }
    // empty or unreachable: two distinct honest states — never guess at near-matches,
    // and never frame an unreachable engine as a catalog miss (nothing was searched at all)
    out.hidden = false;
    if (!resp) {
      out.innerHTML = `<div class="empty-state">
        <strong>The engine could not be reached — nothing was searched.</strong><br>
        No answer is shown and nothing is assumed. This is not a catalog result; it is a stopped lookup.
        Try again in a moment — if it persists, the service is down, not empty.
      </div>`;
      logit("not-in-catalog", "unreachable");
      announce("Engine unreachable — nothing searched");
      return null;
    }
    out.innerHTML = `<div class="empty-state">
      <strong>No catalog entity exactly matches “${escUser(text)}”.</strong><br>
      The engine does not guess at near-matches — an exact verified entity is required before any answer.
      Resolution status: <strong>${escUser(resp.status)}</strong>.${resp.error ? `<br><span class="src">${escUser(resp.error)}</span>` : ""}
      A miss here is not evidence of absence in the world — the catalog is whatever the engine currently holds.
    </div>`;
    logit("not-in-catalog", resp.status);
    announce("No catalog entity matches — nothing searched");
    return null;
  }
  // non-catalog input passes through as a raw film seed — the engine evaluates it or reports empty honestly
  return { label: text, kind: "film", role: rel };
}

// overrides are sticky across resolution passes but must never outlive the user's intent:
// editing either input or changing either role invalidates every pinned resolution
for (const id of ["your-film", "their-film", "your-role", "their-role"]) {
  const el = $(id);
  if (el) el.addEventListener("input", () => { for (const k of Object.keys(consumerOverrides)) delete consumerOverrides[k]; });
}

// cold-start honesty: the demo engine sleeps when idle; a first query can take up to a minute
// while it wakes. after 8 seconds of waiting, say so — there is no canned fallback to swap in.
function coldNoteAfter(el, stillWaiting, secs) {
  return setTimeout(() => {
    if (!stillWaiting()) return;
    if (!el || el.querySelector(".cold-note")) return;
    if (!el.innerHTML.includes("empty-state") && el.innerHTML.trim() !== "") {
      // no visible waiting state yet — surface one rather than annotate nothing
      el.hidden = false;
      if (!el.innerHTML.trim()) el.innerHTML = `<div class="empty-state">Asking the engine…</div>`;
    }
    el.hidden = false;
    el.innerHTML += `<p class="src cold-note" style="margin-top:0.4rem">Still working — the demo engine sleeps when idle and this first answer can take up to a minute while it wakes. Nothing is stuck; there is no canned fallback to swap in.</p>`;
  }, (secs || 8) * 1000);
}

let recutInflight = false;
// recut-enter-submit: Enter inside either film input submits — one-handed keyboard flow
["your-film", "their-film"].forEach((fid) => {
  const el = $(fid);
  if (el) el.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); $("recut-go").click(); }
  });
});
$("recut-go").addEventListener("click", async () => {
  if (recutInflight) return;
  recutInflight = true;
  // hints describe unresolved typed text — once a search runs, the resolution state lives in the
  // results, and a stale hint contradicts it (a resolved title still saying 'not in this catalog').
  for (const id of ["your-film-hint", "their-film-hint"]) { const h = $(id); if (h) h.remove(); }
  // a new search invalidates the old display immediately — stale results must never sit under
  // a fresh query (they mask resolution states and mislead about what was actually searched)
  $("recut-results").innerHTML = "";
  coldNoteAfter($("recut-results"), () => recutInflight && !$("recut-results").querySelector("[data-pick]"), 8);
  const yr = { role: $("your-role").value }, tr = { role: $("their-role").value };
  // resolve each typed input to a catalog entity — never pass raw text blind.
  // order: verified credit map (film -> credited person) -> engine exact person -> engine exact film -> clarify/honest failure
  const out0 = $("recut-results");
  const resolved = [];
  const sideInputs = [[$("your-film").value.trim(), yr.role, 0], [$("their-film").value.trim(), tr.role, 1]];
  for (const [text, rel, side] of sideInputs) {
    const r = await resolveConsumerInput(text, rel, out0, side);
    if (!r) { recutInflight = false; return; }  // resolution UI took over (clarify picker / honest not-found)
    resolved.push(r);
  }
  const seeds = resolved.map((r) => ({ label: r.label, kind: r.kind, role: r.role, seed_id: r.seed_id }));
  const roleMap = { directed: "directed", wrote: "wrote", cast: "appeared" };  // engine ROLE_MAP canonical verbs (witness_engine/api.py)
  const yourRole = roleMap[yr.role] || "directed";
  const theirRole = roleMap[tr.role] || "appeared";
  const mk = (role) => witnessClient.buildRequest({
    seeds,
    clauses: [
      { seed: seeds[0].label, seed_id: seeds[0].seed_id, kind: seeds[0].kind, role: role === null ? yourRole : role, operator: "and" },
      { seed: seeds[1].label, seed_id: seeds[1].seed_id, kind: seeds[1].kind, role: theirRole, operator: "and" },
    ], mode,
  });
  // already-seen exclusion: resolve each typed title exactly as the seed films resolve; matches
  // whose entity IS a resolved seen film are excluded by exact entity identity — never by fuzzy title.
  const seenTitles = ($("already-seen") ? $("already-seen").value : "").split(",").map((t) => t.trim()).filter(Boolean);
  const seenIds = [];
  const seenUnresolved = [];
  for (const st of seenTitles) {
    try {
      const rr = await fetch(`${window.API_BASE}/v1/catalog/resolve`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ q: st }) }).then((r) => r.json());
      // exact identity only: an exact name match, or the entity id IS the typed slug exactly.
      // a partial title or an ambiguous multi-edition hit is NEVER silently resolved — silently
      // excluding the wrong edition is worse than excluding nothing.
      // resolver exact semantics, identical to seed resolution: the resolver's own exact-class
      // verdict is the identity test — never raw-string equality ('Alien' vs 'Alien (film)') or
      // entity-id slug comparison ('film:alien' vs 'film:alien-film'), both of which rejected
      // genuinely exact resolutions. ambiguity is still honored: multiple exact-class films mean
      // editions share the title, and nothing is silently excluded.
      const films = (rr.matches || []).filter((m) => m.type === "Film");
      const exacts = films.filter((m) => m.match_class === "exact");
      const resolvable = rr.status === "ok" && exacts.length === 1
        && rr.auto_seedable === true;
      if (resolvable) {
        seenIds.push(exacts[0].entity_id);
      } else if (exacts.length > 1) {
        // ambiguous even at exactness — multiple editions carry this precise title; needs an
        // explicit choice the current input cannot express, so it is honestly unresolved
        seenUnresolved.push(`${st} (${exacts.length} editions share this exact title — exclude by year, e.g. "${st} (${(exacts[0].name || "").match(/\((\d{4})\)/)?.[1] || "year"})")`);
      } else {
        seenUnresolved.push(st);
      }
    } catch (e) { seenUnresolved.push(st); }
  }
  window.__lastSearch = { seeds, yourRole, theirRole, inputs: [$("your-film").value.trim(), $("their-film").value.trim()], inputFilmIds: resolved.map((r) => r && r.filmEntityId).filter(Boolean), seenIds, seenUnresolved };  // challenges must re-evaluate the ACTUAL searched state
  if (mode === "try") {
    const yf = $("your-film").value, tf = $("their-film").value;
  }
  const goBtn = $("recut-go");
  const ctrl = new AbortController();
  goBtn.setAttribute("aria-busy", "true");
  goBtn.textContent = "Searching — tap to cancel";
  let inflight = true;
  const cancel = (e) => {
    if (inflight) {
      e.stopImmediatePropagation();
      e.preventDefault();
      ctrl.abort();
    }
  };
  goBtn.addEventListener("click", cancel, true);
  const escCancel = (ev) => { if (ev.key === "Escape" && inflight) ctrl.abort(); };
  document.addEventListener("keydown", escCancel, { once: true });
  const t0 = performance.now();
  try {
    const client = witnessClient;
    diffResponse = await client.queryDiff(mk(null), mk(activeYourRole({ yourRole }, true)), {
      signal: ctrl.signal,
      composeAnswer: true,
      composerContext: {
        inputs: window.__lastSearch.inputs,
        input_film_ids: window.__lastSearch.inputFilmIds,
        seen_ids: window.__lastSearch.seenIds,
      },
    });
    recutState = { edited: false };
    renderRecut();
    // post-submit focus: the results block fills the first viewport — the first result, its why,
    // and the edit control are all on screen together. the recap restates the exact query, so the
    // inputs scrolling off loses nothing.
    setTimeout(() => {
      const res = $('recut-results');
      if (!res || res.hidden) return;
      const top = res.getBoundingClientRect().top + window.scrollY - 8;
      window.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
    }, 60);
  } catch (err) {
    if (err.name === "AbortError" || (err.code === "timeout")) {
      $("recut-results").hidden = false;
      $("recut-results").innerHTML = `<div class="empty-state"><strong>Search interrupted.</strong> Nothing was saved, nothing half-applied — the catalog never sees partial work. Your selection is unchanged above; search again whenever you like.</div>`;
      announce("Search interrupted — nothing was saved");
    } else {
      $("recut-results").hidden = false;
      $("recut-results").innerHTML = `<div class="empty-state"><strong>${escUser(err.userMessage ? err.userMessage() : "The search failed.")}</strong></div>`;
    }
  } finally {
    inflight = false;
    goBtn.removeAttribute("aria-busy");
    goBtn.textContent = "Find our movie";
    goBtn.removeEventListener("click", cancel, true);
    window.__lastQueryMs = Math.round(performance.now() - t0);
    recutInflight = false;
  }
});

// IC-005 §2: attribution from the response-level rights registry.
// If required attribution is absent, the passage text is HIDDEN — never fabricate.

function challengeButtonHtml(p) {
  // every claim retractable: any credit-bearing predicate is challengeable, nothing else.
  // no fixture assertion ids — a challenge names real engine identity or it does not exist.
  const liveChallengeable = ["DIRECTED", "WROTE", "APPEARED_IN"].includes(p.predicate);
  if (!liveChallengeable) return "";
  const label = "this credit looks wrong";
  return `<button class="chip challenge-btn" data-challenge="${escUser(p.assertion_id)}" data-evid="${escUser(p.evidence_id || "")}" data-supports="${escUser(p.support_count || "")}" data-source="${escUser(p.source_id)}" data-sv="${escUser(p.source_version)}" data-start="${escUser(p.start_offset)}" data-end="${escUser(p.end_offset)}" data-pred="${escUser(p.predicate)}" data-excerpt="${escUser(p.excerpt)}" style="font-size:var(--t-caption);min-height:44px;margin-top:0.2rem;padding:0.45rem 0.9rem">${label}</button><span class="src" style="font-size:10px">if this looks wrong — tap, or pull the line left</span>`;
}

// lazy exact-highlight loading: opening a proof panel expands the excerpt into its real context
document.addEventListener("toggle", async (e) => {
  const det = e.target;
  if (!(det instanceof HTMLDetailsElement) || !det.open) return;
  // every proof row in the panel expands — both people's rows reopen independently,
  // never only the first holder in the details panel
  for (const holder of det.querySelectorAll("[data-hl-source]")) {
    if (holder.dataset.hlDone) continue;
    holder.dataset.hlDone = "1";
    const { source, sv, start, end } = holder.dataset;
    const s = Number(start), en = Number(end);
    if (!source || !sv || isNaN(s) || isNaN(en)) continue;
    try {
      const pad = 110;
      const u = `${window.API_BASE}/v1/sources/${encodeURIComponent(source)}/versions/${encodeURIComponent(sv)}/passage?start=${Math.max(0, s - pad)}&end=${en + pad}`;
      const resp = await fetch(u).then((r) => r.json());
      if (!resp || typeof resp.passage !== "string") continue;
      const q0 = s - Math.max(0, s - pad);
      const q1 = q0 + (en - s);
      // offsets are python-style codepoint indices — JS .slice() counts UTF-16 code units, which
      // misaligns the highlight the moment an astral character (an accented cap, an emoji, a
      // non-BMP script) sits before the span. slice by codepoints, always.
      const cps = Array.from(resp.passage);
      const before = cps.slice(0, q0).join(""), exact = cps.slice(q0, q1).join(""), after = cps.slice(q1).join("");
      const esc = (t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;");
      holder.innerHTML = `<div class="passage hl-context">…${esc(before)}<mark>${esc(exact)}</mark>${esc(after)}…
        <div class="src">the exact words, highlighted where they sit in the source · ${escUser(source)}${resp.title ? ` — ${escUser(resp.title)}` : ""}</div></div>`;
    } catch (err) { /* excerpt-only rendering stands */ }
  }
}, true);

// attribution rendering is keyed on the IC-006 origin.type enum — never on guesswork:
//  - live-wikipedia-fetch / wikimedia catalog rows: license + attribution link when the rights row carries them
//  - first-party studio rows: the studio's own published material, its URL and the normalized-text
//    offset basis — null license is correct here, NO license is invented and none is implied
//  - anything unknown/uncertain: stated as uncertain, never as no-attribution-required
function attributionHtml(p) {
  const r = p.rights || {};
  const otype = (p.origin && p.origin.type) || null;
  const ourl = (p.origin && (p.origin.article_url || p.origin.url)) || null;
  const escA = (t) => String(t == null ? "" : t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
  const linkA = (url, text) => { const safe = safeHttpUrl(url); return safe ? `<a href="${escA(safe)}" target="_blank" rel="noopener">${escA(text)}</a>` : escA(text); };
  const isWiki = otype === "live-wikipedia-fetch" || (!otype && r.attribution_url && /wikipedia/.test(r.attribution_url));
  if (isWiki && r.attribution_required && r.attribution_url && r.license_url) {
    return ` · text from the Wikipedia article “${linkA(r.attribution_url, r.attribution_title)}”, ${linkA(r.license_url, r.license)}, ${escA(r.modification_note || "modified")}`;
  }
  if (otype && otype !== "live-wikipedia-fetch" && /studio|first.party|publisher/i.test(otype)) {
    // first-party studio material: the studio speaks for itself; no license claim is made or needed here
    const title = r.attribution_title || p.source_id;
    const link = ourl ? linkA(ourl, title) : escA(title);
    return ` · from the studio's own published material — ${link} · normalized-text offsets [${escUser(p.start_offset)}:${escUser(p.end_offset)}) · no license claim made`;
  }
  if (r.provenance_uncertain || r.attribution_required == null) {
    return ` · attribution status unverified for this source — no license claim is made; check the source before redistribution`;
  }
  if (r.attribution_required && r.attribution_url) {
    return ` · attributed source “${linkA(r.attribution_url, r.attribution_title || p.source_id)}”${r.license_url ? `, ${linkA(r.license_url, r.license)}` : " · license terms unstated — none invented"}${r.modification_note ? `, ${escA(r.modification_note)}` : ""}`;
  }
  if (!r.attribution_required && r.attribution_title) {
    return ` · provenance: ${escA(r.attribution_title)} (no attribution required)`;
  }
  return ` · attribution status unstated for this source`;
}

function passageViewHtml(p) {
  // a wikimedia-derived row whose license attribution is incomplete stays hidden — showing it
  // would violate its license. first-party studio rows are NEVER hidden for a null license:
  // null license is the correct state for first-party material, not a missing attribution.
  const r = p.rights;
  const otype = (p.origin && p.origin.type) || null;
  const isWiki = otype === "live-wikipedia-fetch" || (!otype && r && r.attribution_url && /wikipedia/.test(r.attribution_url));
  if (isWiki && r && r.attribution_required && (!r.attribution_url || !r.license_url)) {
    return `<div class="passage"><em>this line stays hidden — its license attribution is incomplete, so it cannot be shown honestly</em></div>`;
  }
  return `<div class="passage">“${escUser(p.excerpt)}”
    <div class="src">${escUser(p.source_id)} · ${escUser(p.predicate)}${attributionHtml(p)}</div>
    <div data-hl-source data-source="${escUser(p.source_id)}" data-sv="${escUser(p.source_version)}" data-start="${escUser(p.start_offset)}" data-end="${escUser(p.end_offset)}"></div>
  </div>`;
}

function inspectorHtml(mv) {
  return `<details class="inspector"><summary>the proof, exactly</summary>
    ${mv.passages.map((p) => `<p class="src">${escUser(p.assertion_id)} · ${escUser(p.source_id)} @ ${escUser(p.source_version)} · half-open offsets [${escUser(p.start_offset)}:${escUser(p.end_offset)}) · predicate ${escUser(p.predicate)} · object ${escUser(p.object)}</p>`).join("")}
  </details>`;
}

function reasonLine(mv) {
  // live mode: derive the one-line reason from the actual proof predicates, nothing narrated
  const preds = [...new Set(mv.passages.map((p) => p.predicate))];
  const who = [...new Set(mv.passages.map((p) => {
    const m = (p.excerpt || "").trim();
    return m.length > 3 && m.length < 40 ? m : null;
  }).filter(Boolean))];
  if (!preds.length) return "";
  const rel = { DIRECTED: "directing", WROTE: "writing", APPEARED_IN: "cast" };
  return "It checks out — " + preds.map((p) => rel[p] || p.toLowerCase()).join(" and ") + " credits, quoted exactly below.";
}



// every citation of a credit renders as its own withdrawable line — never only the first.
// single-citation credits render exactly as before; multi-cited credits disclose the count
// and expose each line with its own challenge control.
function passagesWithCitationsHtml(p) {
  const cits = (p.citations || []).filter((c) => c.quote);
  if (cits.length <= 1) return passageViewHtml(p) + challengeButtonHtml(p);
  // multi-cited credit: every citation renders through the SAME passage path — rights, origin,
  // version, lazy highlight all preserved per citation; a studio citation is never labeled
  // visitor-supplied or stripped of its attribution rendering.
  return `<div class="passage">“${escUser(p.excerpt)}”
      <div class="src">${p.predicate === "APPEARED_IN" ? "cast credit" : "credit"} — cited in ${escUser(p.support_count || cits.length)} distinct document${(p.support_count || cits.length) === 1 ? "" : "s"}; each line below is independently withdrawable</div>
    </div>` + cits.map((c) => {
    const asPassage = {
      assertion_id: p.assertion_id, predicate: p.predicate, excerpt: c.quote,
      start_offset: c.start_offset, end_offset: c.end_offset,
      source_id: c.source_id, source_version: c.source_version,
      evidence_id: c.evidence_id, support_count: p.support_count,
      provenance: c.provenance, origin: c.origin, rights: c.rights,
    };
    return `<div style="margin:0.3rem 0 0.1rem">` + passageViewHtml(asPassage) + challengeButtonHtml(asPassage) + `</div>`;
  }).join("");
}

function tonightPickHtml(pick, ls) {
  const mv = pick.mv;
  const rolePred = { directed: "DIRECTED", wrote: "WROTE", appeared: "APPEARED_IN", cast: "APPEARED_IN" };
  const roleVerb = { directed: "directed it", wrote: "wrote it", appeared: "is in the cast", cast: "is in the cast" };
  const perPerson = (ls.seeds || []).map((seed, i) => {
    const role = i === 0 ? ls.yourRole : ls.theirRole;
    const pred = rolePred[role] || "APPEARED_IN";
    // exact seed AND predicate only — never fall back to another person's row: for two
    // different cast picks, quoting the first person's row for the second is a fabricated credit.
    const seedId = seed.seed_id || seed.id || null;
    const rows = seedId
      ? (mv.passages || []).filter((pp) => (pp.predicate || "").toUpperCase() === pred && pp.subject_id === seedId)
      : [];
    // when the seed carries no entity id, a subject-matched row is impossible — say so rather than guess
    if (!rows.length) {
      return `<p class="reason" style="margin:0.25rem 0"><strong>${i === 0 ? "for you" : "for them"}:</strong> ${escUser(seed.label)} ${roleVerb[role] || "is credited"} — <span class="src">no exact proof line in this pick's evidence for this person; see the full proof below</span></p>`;
    }
    const row = rows.find((pp) => (pp.citations || []).length) || rows[0];
    // provenance labels are exact: visitor-supplied means a live extraction supplied in this
    // session (never called catalog), catalog means the packaged catalog, anything else is unstated
    const otypeP = (row.origin && row.origin.type) || null;
    const provLabel = otypeP === "live-wikipedia-fetch"
      ? "extracted live from the public record in this session"
      : (otypeP && /studio|first.party|publisher/i.test(otypeP))
        ? "from the studio's own published material"
        : row.provenance === "catalog" ? "catalog source"
        : row.provenance === "visitor-supplied" ? "visitor-supplied source"
        : row.provenance === "scratch" ? "extracted live in this session"
        : "source provenance unstated";
    return `<p class="reason" style="margin:0.25rem 0"><strong>${i === 0 ? "for you" : "for them"}:</strong> ${escUser(seed.label)} ${roleVerb[role] || "is credited"} — “${escUser(row.excerpt || row.quote || "")}” <span class="src">exact line, ${provLabel}</span></p>`;
  }).join("");
  return `<div class="card survivor" data-entity="${escUser(mv.id)}" style="border:2px solid var(--teal); margin-top:0.4rem">
    <p class="src" style="margin:0; display:inline-block; background:var(--teal); color:#fff; font-weight:600; padding:2px 9px; border-radius:6px">tonight's pick — neither of your films, both of your tastes</p>
    <p class="film-title" style="font-size:1.35rem; margin:0.2rem 0">${escUser(mv.title)}${mv.year ? ` <span class="year">${escUser(mv.year)}</span>` : ""}</p>
    ${perPerson}
    <details><summary>every exact line behind this pick</summary>
      ${mv.passages.map((p) => passagesWithCitationsHtml(p)).join("")}
    </details>
  </div>`;
}

function matchCardHtml(mv, badge, extraClass) {
  return `<div class="card ${extraClass}" data-entity="${escUser(mv.id)}">
    <p class="film-title">${escUser(mv.title)}${mv.year ? ` <span class="year">${escUser(mv.year)}</span>` : ""}<span class="badge ${badge.cls}">${escUser(badge.text)}</span></p>
    <p class="reason">${escUser(reasonLine(mv))}</p>
    <details><summary>Why this film? — the exact lines</summary>
      ${mv.passages.map((p) => passagesWithCitationsHtml(p)).join("")}
          </details>
    ${inspectorHtml(mv)}
  </div>`;
}



async function executeChallenge(step, mode) {
  try {
    const diff = await runChallenge(step, null, mode);
    step.__mode = mode === "evidence" ? "evidence" : "assertion";
    renderChallenge(diff, step);
  } catch (err) {
    const banner = document.createElement("div");
    banner.className = "empty-state";
    banner.style.marginBottom = "0.5rem";
    banner.textContent = err.userMessage ? err.userMessage() : "The challenge could not be evaluated.";
    const res = $("recut-results");
    res.hidden = false;
    res.insertBefore(banner, res.firstChild);
  }
}

document.addEventListener("click", async (e) => {
  if (e.target.id === "save-search") { saveCurrentSearch(); return; }
  const pick = e.target.closest("[data-challenge-pick]");
  if (pick) {
    const step = JSON.parse(decodeURIComponent(pick.dataset.step));
    const host = pick.closest(".challenge-chooser");
    if (host) host.remove();
    executeChallenge(step, pick.dataset.challengePick);
    return;
  }
  const btn = e.target.closest("[data-challenge]");
  if (!btn) return;
  const step = {
    assertion_id: btn.dataset.challenge,
    evidence_id: btn.dataset.evid || null,
    source_id: btn.dataset.source,
    source_version: btn.dataset.sv,
    start_offset: btn.dataset.start !== undefined && btn.dataset.start !== "" && btn.dataset.start !== "undefined" ? Number(btn.dataset.start) : null,
    end_offset: btn.dataset.end !== undefined && btn.dataset.end !== "" && btn.dataset.end !== "undefined" ? Number(btn.dataset.end) : null,
    predicate: btn.dataset.pred || null,
    excerpt: btn.dataset.excerpt,
  };
  // citation-vs-whole-credit granularity, visible: when this credit is independently backed by
  // more than one source, the two withdrawals have different consequences and the user chooses
  const siblings = [...document.querySelectorAll("[data-challenge]")].filter((x) => x.dataset.challenge === btn.dataset.challenge);
  // document-level dedupe: citations carrying the identical excerpt at the identical offsets are
  // the same underlying document passage under two labels — corroboration inside one document is
  // not independent support, and the granularity choice is never dressed up as if it were.
  const spanOwner = {};
  const parent = {};
  const find = (x) => { while (parent[x] !== x) { parent[x] = parent[parent[x]]; x = parent[x]; } return x; };
  for (const x of siblings) if (x.dataset.source && !(x.dataset.source in parent)) parent[x.dataset.source] = x.dataset.source;
  for (const x of siblings) {
    if (!x.dataset.source) continue;
    const sk = `${x.dataset.excerpt}|${x.dataset.start}|${x.dataset.end}`;
    if (spanOwner[sk] && spanOwner[sk] !== x.dataset.source) parent[find(spanOwner[sk])] = find(x.dataset.source);
    else spanOwner[sk] = spanOwner[sk] || x.dataset.source;
  }
  const distinctDocs = new Set(siblings.map((x) => x.dataset.source).filter(Boolean).map((x) => find(x)));
  const inStep = Number(btn.dataset.supports || 0); // already document-deduped by the client mapping
  const independentCount = Math.max(distinctDocs.size, inStep);
  if (independentCount > 1 && step.evidence_id && !btn.dataset.granularityChosen) {
    const chooser = document.createElement("div");
    chooser.className = "card challenge-chooser";
    chooser.style.cssText = "border-left:3px solid var(--amber); margin-top:0.4rem; padding:0.5rem 0.7rem";
    const enc = encodeURIComponent(JSON.stringify(step));
    chooser.innerHTML = `<p class="stepnum" style="margin-top:0">this credit is cited in ${independentCount} distinct documents — choose exactly what to withdraw:</p>
      <button class="chip" data-challenge-pick="evidence" data-step="${enc}" style="margin-right:0.3rem">withdraw just this citation <span class="src" style="font-size:10px">— the line from ${escUser(step.source_id)}; the credit itself stays, standing on ${independentCount - 1 === 1 ? "the other document" : "the other documents"}</span></button>
      <button class="chip" data-challenge-pick="assertion" data-step="${enc}">withdraw the whole credit <span class="src" style="font-size:10px">— every citation, all ${independentCount} documents at once</span></button>`;
    btn.parentElement.insertBefore(chooser, btn.nextSibling);
    return;
  }
  try {
    const diff = await runChallenge(step);
    step.__mode = "assertion";
    renderChallenge(diff, step);
  } catch (err) {
    // a failed challenge changes nothing — the displayed results stay exactly as they were,
    // with the failure stated on top. never wipe the evidence the user was looking at.
    const banner = document.createElement("div");
    banner.className = "empty-state";
    banner.style.marginBottom = "0.5rem";
    banner.textContent = err.userMessage ? err.userMessage() : "The challenge could not be evaluated.";
    const res = $("recut-results");
    res.hidden = false;
    res.insertBefore(banner, res.firstChild);
  }
});




/* ---------- direct manipulation: swipe-to-challenge on proof passages ---------- */
// drag a passage left past the threshold to arm the challenge; release confirms. below threshold snaps back.
(function () {
  const THRESH = 96;
  let drag = null;
  document.addEventListener("pointerdown", (e) => {
    const btn = e.target.closest(".challenge-btn");
    if (!btn) return;
    const passage = btn.closest(".passage");
    if (!passage) return;
    drag = { passage, btn, x0: e.clientX, dx: 0, armed: false };
    passage.style.transition = "none";
  }, true);
  document.addEventListener("pointermove", (e) => {
    if (!drag) return;
    drag.dx = Math.min(0, e.clientX - drag.x0);
    const pull = Math.max(-THRESH - 24, drag.dx);
    drag.passage.style.transform = `translateX(${pull}px)`;
    const armed = -drag.dx >= THRESH;
    if (armed !== drag.armed) {
      drag.armed = armed;
      drag.passage.style.outline = armed ? "2px solid var(--amber)" : "";
      if (armed) announce("Release to challenge this evidence");
    }
  }, { passive: true });
  document.addEventListener("pointerup", () => {
    if (!drag) return;
    const { passage, btn, armed } = drag;
    passage.style.transition = "transform var(--dur) var(--ease)";
    passage.style.transform = "";
    passage.style.outline = "";
    if (armed) {
      window.__suppressNextChallengeClick = true;
      btn.click();
    } else if (drag.dx < -8) {
      window.__suppressNextChallengeClick = true;  // it was a drag, not a tap
    }
    drag = null;
  });
  document.addEventListener("click", (e) => {
    if (window.__suppressNextChallengeClick && e.target.closest(".challenge-btn")) {
      e.stopImmediatePropagation();
      e.preventDefault();
      window.__suppressNextChallengeClick = false;
    }
  }, true);
  document.addEventListener("pointercancel", () => {
    if (!drag) return;
    drag.passage.style.transition = "transform var(--dur) var(--ease)";
    drag.passage.style.transform = "";
    drag.passage.style.outline = "";
    drag = null;
  });
})();

/* ---------- evidence challenge — one-tap sandbox withdrawal + undo ---------- */
// Honest mechanics: challenging builds an IC-006 sandbox overlay whose replacement text
// is the source with the challenged span redacted; the live engine evaluates it for real.
let challengeState = null; // { assertionId, label, overlayId }

async function runChallenge(step, role, challengeMode) {
  // challengeMode 'assertion' (default) withdraws exactly one relation — no re-extraction, no source
  // mutation, zero collateral. 'span' is the legacy full-span deletion, kept ONLY as the labeled
  // negative control demonstrating collateral damage.
  // IMMUTABLE DISPLAYED STATE: the challenge re-evaluates exactly the search whose results are on
  // screen (captured at search time), never the current form — form edits after the search do not
  // change what is displayed, so they must not change what is evaluated either.
  const redaction = (step.predicate === "APPEARED_IN" || step.assertion_id === "a-ib-cast") ? "⟦redacted:cast-lead⟧" : "⟦redacted:written-lead⟧";
  const failClosed = (why) => { throw new WitnessError("challenge_incomplete", why, { retryable: false }); };
  const last = window.__lastSearch || {};
  if (!last.seeds || last.seeds.length !== 2) {
    if (__useLive) failClosed("No displayed search context — the challenge cannot name what it re-evaluates, so it does not run.");
  }
  let seeds, role0, role1;
  if (last.seeds && last.seeds.length === 2) {
    seeds = last.seeds; role0 = last.yourRole; role1 = last.theirRole;
    // the displayed state is authoritative: if the user edited the relation (directed<->wrote toggle),
    // the challenge re-evaluates the EDITED query actually on screen, never the stale original search
    if (recutState.edited) {
      role0 = activeYourRole(last, true);
    }
  } else {
    // no displayed search context: the challenge cannot name what it re-evaluates — refuse,
    // never substitute a hardcoded example pair as if it were the visitor's question
    failClosed("No displayed search context — the challenge cannot name what it re-evaluates, so it does not run.");
    return;
  }
  const clauses = [
    { seed: seeds[0].label, seed_id: seeds[0].seed_id, kind: seeds[0].kind, role: role0, operator: "and" },
    { seed: seeds[1].label, seed_id: seeds[1].seed_id, kind: seeds[1].kind, role: role1, operator: "and" },
  ];
  const base = witnessClient.buildRequest({ seeds, mode: "live", clauses });
  // live mode: redact exactly the challenged span at its immutable offsets inside the exact
  // source version displayed. FAIL CLOSED on any incompleteness — excerpt-level redaction or
  // truncation would silently change what is being tested.
  let replaceItem = null;
  if (__useLive && challengeMode !== "span" && step.assertion_id) {
    // assertion-level withdrawal: no document involved, nothing to pin or retrieve — the engine
    // removes exactly the named relation from evaluation. fail closed only if the id is absent.
    if (!step.assertion_id) failClosed("The displayed credit carries no relation identity — nothing exact to withdraw.");
  } else if (__useLive) {
    if (!step.source_id || !step.source_version) failClosed("The displayed evidence carries no source identity — the challenge cannot name what it withdraws.");
    if (typeof step.start_offset !== "number" || typeof step.end_offset !== "number") failClosed("The displayed evidence carries no exact offsets — the challenge cannot redact exactly what it names.");
    // IC-007 scoped server-side challenge: the browser NEVER ships the document. It pins the exact
    // evidence tuple the user saw (version + quote + offsets) and ships only the span edit.
    // Client-side preflight still verifies the pin against the retrieved passage — fail closed locally.
    let resp = null;
    try {
      const u = `${window.API_BASE}/v1/sources/${encodeURIComponent(step.source_id)}/versions/${encodeURIComponent(step.source_version)}/passage?start=${Math.max(0, step.start_offset - 5)}&end=${step.end_offset + 5}`;
      resp = await fetch(u).then((r) => r.json());
    } catch (e) { resp = null; }
    if (!resp || typeof resp.passage !== "string") failClosed("The exact source passage could not be retrieved — the pin cannot be verified, so the challenge does not run.");
    // pinned offsets are Python/codepoint offsets; slice by codepoints here too. JS .slice()
    // counts UTF-16 units and fail-closes valid challenges when an astral character sits in
    // the five-codepoint pre-context or inside the quoted span.
    const passCps = Array.from(resp.passage);
    const cpStart = step.start_offset - Math.max(0, step.start_offset - 5);
    const cpEnd = step.end_offset - Math.max(0, step.start_offset - 5);
    const spanInPassage = passCps.slice(cpStart, cpEnd).join("");
    if (spanInPassage !== step.excerpt) failClosed(`The displayed quote does not verify at its pinned offsets in the current source version — the challenge refuses to guess. (saw: "${Array.from(spanInPassage).slice(0, 60).join("")}")`);
    replaceItem = {
      source_id: step.source_id,
      pinned_source_version: step.source_version,
      pinned_evidence: {
        evidence_id: step.evidence_id || null,
        quote: step.excerpt,
        start: step.start_offset,
        end: step.end_offset,
        start_offset: step.start_offset,
        end_offset: step.end_offset,
      },
      edits: [{ start_offset: step.start_offset, end_offset: step.end_offset, replacement: redaction }],
    };
  }
  if (challengeMode === "evidence" && !step.evidence_id) failClosed("This citation carries no evidence identity — the exact line cannot be named for withdrawal, so nothing is withdrawn.");
  const useAssertion = challengeMode !== "span" && challengeMode !== "evidence" && step.assertion_id;
  const useEvidence = challengeMode === "evidence" && step.evidence_id;
  const overlayObj = useEvidence
    ? { overlay_id: `challenge-ev-${step.evidence_id}-${Date.now()}`, withdraw_evidence: [step.evidence_id] }
    : useAssertion
    ? { overlay_id: `challenge-${step.assertion_id}-${Date.now()}`, withdraw_assertions: [step.assertion_id] }
    : { overlay_id: `challenge-span-${step.assertion_id}-${Date.now()}`, replace_sources: [replaceItem] };
  const sandbox = witnessClient.buildRequest({
    seeds, mode: "sandbox",
    clauses,
    overlay: overlayObj,
  });
  challengeState = { assertionId: step.assertion_id, excerpt: step.excerpt, mode: useEvidence ? "evidence" : useAssertion ? "assertion" : "span", overlay: overlayObj };
  // preflight the sandbox evaluation itself: the engine fail-closes on oversized replacements
  // (overlay_invalid) — surface that honestly instead of letting a null diff read as an outcome
  const pre = await witnessClient.query(sandbox);
  if (pre.status === "failed" || (pre.errors || []).length) {
    const code = ((pre.errors || [])[0] || {}).code || "evaluation_failed";
    const msg = ((pre.errors || [])[0] || {}).message || "the engine could not evaluate the challenge";
    failClosed(`The engine refused this evaluation — ${msg} (${code}). No outcome is claimed: neither survival nor loss. This is reported, never hidden.`);
  }
  const diff = await witnessClient.queryDiff(base, sandbox);
  return diff;
}


// THE active-role helper: every view — query construction, challenge, save, recap, segment labels —
// derives the displayed relation from this single function. the edit toggle moves directed<->wrote;
// any other starting role (cast) moves to directed when edited. five sites used to flip
// independently and diverged exactly as chain caught.
function activeYourRole(ls, edited) {
  // the edit is a directed<->wrote toggle ONLY — it exists for questions about craft credit.
  // a cast/appeared question is never coerced: the toggle is not offered for it at all.
  if (!edited) return ls.yourRole;
  if (ls.yourRole === "directed") return "wrote";
  if (ls.yourRole === "wrote") return "directed";
  return ls.yourRole;
}
function roleVerb(r) {
  return { directed: "directed it", wrote: "wrote it", appeared: "is in the cast", cast: "is in the cast" }[r] || `is credited (${r})`;
}

function renderChallenge(diff, step) {
  const out = $("recut-results");
  out.hidden = false;
  // completeness gate: a partial challenge diff must never render survival/loss claims — they look
  // exact and are not. explicit true required on the difference AND both sides' coverage.
  const diffOK = diff && diff.difference && diff.difference.complete === true
    && [diff.before, diff.after].every((side) => side && (!side.coverage || side.coverage.complete === true) && !side.scratch_incomplete);
  if (!diffOK) {
    out.innerHTML = `<div class="empty-state"><strong>The correction could not be evaluated completely.</strong><br>
      The engine flagged the comparison incomplete — so nothing is claimed about what survives or falls. Your catalog is untouched; undo below restores the displayed state exactly.</div>
      <button class="chip big" id="undo-challenge" style="margin-top:0.7rem">Undo — put the credit back</button>`;
    const u = $("undo-challenge");
    if (u) u.addEventListener("click", () => { challengeState = null; renderRecut(); renderShortlist(); announce("Challenge undone — all evidence restored"); });
    return;
  }
  // exact-survival tracking: the CHALLENGED film survives only if its own entity id remains —
  // any other film remaining is a distinct outcome, never evidence of survival
  const idOf = (m) => m.entity_id || m.id || m.label;
  const titleOf = (m) => (m.display_meta || {}).title || (idOf(m) || "").replace(/^film:/, "").replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  // the challenge evaluates the DISPLAYED question — already-seen exclusions apply to every view,
  // this one included. an excluded film surfacing here would contradict what the visitor ruled out.
  const lsSeen = new Set(((window.__lastSearch || {}).seenIds) || []);
  const beforeMatches = ((diff.before && diff.before.matches) || []).filter((m) => !lsSeen.has(m.entity_id));
  const afterMatches = ((diff.after && diff.after.matches) || []).filter((m) => !lsSeen.has(m.entity_id));
  const afterIds = afterMatches.map(idOf);
  const challengedMatch = beforeMatches.find((m) =>
    (m.proof_paths || []).some((pp) => (pp.steps || []).some((s) => s.assertion_id === step.assertion_id))) || null;
  const fireImpact = () => {
    if (challengeState && challengeState.overlay && window.__collections && window.__collections.length) {
      evaluateCollectionImpact(challengeState.overlay).then((imp) => { if (imp) renderShortlist(imp); });
    }
  };
  const wireUndo = () => {
    const u = $("undo-challenge");
    if (u) u.addEventListener("click", () => {
      challengeState = null;
      renderRecut();
      renderShortlist();
      announce("Challenge undone — all evidence restored");
    });
  };
  if (!challengedMatch) {
    out.innerHTML = `<div class="empty-state"><strong>The challenged evidence does not appear in any displayed proof.</strong>
      The evaluation ran, but this page cannot say which film the evidence belonged to — so no survival claim is made either way.</div>
      <button class="chip big" id="undo-challenge" style="margin-top:0.7rem">Undo — put the credit back</button>`;
    wireUndo();
    fireImpact();
    return;
  }
  const challengedId = idOf(challengedMatch);
  const filmSurvived = challengedId !== null && afterIds.includes(challengedId);
  const survivingMatch = filmSurvived ? afterMatches.find((m) => idOf(m) === challengedId) : null;
  const othersRemain = afterMatches.filter((m) => idOf(m) !== challengedId);
  const removedMatches = beforeMatches.filter((m) => !afterIds.includes(idOf(m)));
  // document-level survival analysis, scoped to the CHALLENGED ASSERTION ONLY: aggregating every
  // proof step would count unrelated cast evidence as support for the withdrawn credit. canonical
  // document identity is the union-find over source locators + shared spans — one QUEST row under
  // two labels collapses; different rows are genuinely distinct documents.
  const survivingEvidence = [];
  if (survivingMatch) {
    for (const pp of survivingMatch.proof_paths || []) {
      for (const st of pp.steps || []) {
        if (step.assertion_id && st.assertion_id !== step.assertion_id) continue;
        for (const ev of st.support || []) survivingEvidence.push(ev);
      }
    }
  }
  // exclude the withdrawn citation itself from the remainder — survival is what stands WITHOUT it
  const citationNotCreditEarly = step.__mode === "evidence";
  const withdrawnEvKey = `${step.excerpt}|${step.start_offset}|${step.end_offset}`;
  const remainingEvidence = citationNotCreditEarly
    ? survivingEvidence.filter((ev) => !(ev.evidence_id && ev.evidence_id === step.evidence_id))
    : survivingEvidence;
  const survivingDocCount = WitnessClient.documentCount(remainingEvidence);
  const withdrawnDocSurvives = remainingEvidence.some((ev) =>
    `${ev.quote}|${ev.start_offset}|${ev.end_offset}` === withdrawnEvKey);
  // independence is measured against the WITHDRAWN document, not by counting survivors:
  // one remaining document that is NOT the withdrawn one is genuinely independent support —
  // 'one other source still credits Fincher'. counting-only logic made that branch unreachable.
  const withdrawnIsGone = !withdrawnDocSurvives;
  const genuinelyIndependent = survivingDocCount >= 1 && withdrawnIsGone && remainingEvidence.length > 0
    && !remainingEvidence.some((ev) => ev.source_id === step.source_id);
  // one document remains and it IS the withdrawn document (its duplicate label or another span
  // from the same row): corroboration inside one document, never independence
  const sameDocumentOnly = !genuinelyIndependent && survivingDocCount === 1 && (withdrawnDocSurvives || remainingEvidence.some((ev) => ev.source_id === step.source_id));
  const independenceUnknown = withdrawnDocSurvives && remainingEvidence.length > 0;
  // precise survivor line for the copy: the first remaining citation on this exact assertion
  const survivorEv = remainingEvidence.find((ev) => ev.quote) || null;
  const survivorLine = survivorEv ? { quote: survivorEv.quote, source: survivorEv.source_id } : null;
  const citationNotCredit = citationNotCreditEarly;
  const withdrawnNoun = citationNotCredit ? "citation" : "credit";
  const challengedWhat = (step.assertion_id === "a-ib-cast" || step.predicate === "APPEARED_IN")
    ? "the line that put them in the cast"
    : "the line crediting the writing or directing";

  // ===== OUTCOME-LED STRUCTURE: counts + titles + undo first, every mechanism behind a tap =====
  const removedN = removedMatches.length;
  const remainN = afterMatches.length;
  const headline = filmSurvived
    ? `${escUser(titleOf(challengedMatch))} still matches — the withdrawn ${withdrawnNoun} was not its only support`
    : removedN > 0
      ? `${removedN} film${removedN === 1 ? "" : "s"} removed · ${remainN} still match${remainN === 1 ? "es" : ""}`
      : `Nothing changed — the withdrawn ${withdrawnNoun} was not load-bearing here`;
  const subjectName = (step.excerpt || "").replace(/^(directed|written|screenplay) by /i, "");
  const survivalBasis = genuinelyIndependent
    ? `survives — ${survivingDocCount === 1 ? "one other source still credits" : "other distinct documents still credit"} this exact fact${survivorLine ? `: “${escUser(survivorLine.quote)}” (${escUser(survivorLine.source)})` : ""} — genuinely distinct from the withdrawn one`
    : sameDocumentOnly
      ? "survives on the same document cited elsewhere — corroboration inside one document, not independent support"
      : independenceUnknown
        ? "survives, but the remaining citations share a document with the withdrawn one — independence not asserted"
        : survivingDocCount === 1
          ? `survives on a single remaining document${survivorLine ? ` — “${escUser(survivorLine.quote)}” (${escUser(survivorLine.source)})` : ""} — one document is corroboration, not independent support`
          : "survives — the lineage of what remains could not be determined, independence not asserted";
  const titlesLine = filmSurvived
    ? `<strong>${escUser(titleOf(challengedMatch))}</strong> ${survivalBasis}${othersRemain.length ? ` — and ${othersRemain.map((m) => escUser(titleOf(m))).join(", ")} ${othersRemain.length === 1 ? "was" : "were"} never in question` : ""}.`
    : removedN > 0
      ? `<strong>${removedMatches.map((m) => escUser(titleOf(m))).join(", ")}</strong> no longer match${removedN === 1 ? "es" : ""}${othersRemain.length ? `. <strong>${othersRemain.map((m) => escUser(titleOf(m))).join(", ")}</strong> still ${othersRemain.length === 1 ? "matches" : "match"} — on their own evidence, which this withdrawal never touched` : ""}.`
      : `Every film that matched before still matches.`;

  let html = `
    <div class="sandbox-banner">You're trying a correction — just to see what changes. Nothing in the real catalog is touched.</div>
    <div class="card" style="border-left:4px solid var(--amber, #c2703d)">
      <p style="font-size:1.15rem; line-height:1.4; margin:0"><strong>${headline}</strong></p>
      <p style="font-size:0.98rem; margin:0.4rem 0 0">${titlesLine}</p>
      <button class="chip big" id="undo-challenge" style="margin-top:0.7rem">Undo — put the credit back</button>
    </div>`;

  // ----- detail layer 1: what the survival means, honestly (same-film multi-source semantics) -----
  if (filmSurvived && survivingMatch) {
    const mv = WitnessClient.matchView(survivingMatch, diff.after.rights_by_source || {});
    const lineageLabel = genuinelyIndependent
      ? "Surviving proof spans genuinely distinct documents"
      : sameDocumentOnly || independenceUnknown
        ? "Surviving proof is corroboration inside one document — not independent"
        : survivingDocCount === 1
          ? "Surviving proof is a single document — corroboration, not independence"
          : "Surviving proof lineage undetermined";
    html += `<details class="inspector" open><summary>Why ${escUser(titleOf(challengedMatch))} survives — the exact remaining proof</summary>`;
    html += matchCardHtml(mv, { cls: "kept", text: lineageLabel }, "survivor");
    html += `<p class="src">Same-film survival, stated exactly: withdrawing one ${withdrawnNoun} removed ${citationNotCredit ? "that citation" : "one proof"}. What remains is whatever support this same film carries — shown verbatim above. ${genuinelyIndependent
      ? "The remaining lines come from documents genuinely distinct from the withdrawn one — different passages, different offsets."
      : sameDocumentOnly
        ? "Here the remaining lines are the same document passage as the withdrawn one under another label — corroboration inside one document, honestly not independence."
        : independenceUnknown
          ? "The remaining lines include the very passage withdrawn, cited under another label — distinct labels can share one origin. Independence stays unasserted."
          : "One document remains. One document is corroboration, honestly not independence."}</p></details>`;
  }
  if (!filmSurvived && othersRemain.length) {
    // proof-only losses are NOT 'unaffected': a film still matching but with changed proof had its
    // evidence touched by this withdrawal — the badge must say so exactly
    const proofChangedIds = new Set((((diff.difference || {}).proof_changed) || []).map((x) => (typeof x === "string" ? x : x.entity_id)));
    const anyProofChanged = othersRemain.some((m) => proofChangedIds.has(idOf(m)));
    html += `<details class="inspector"><summary>${anyProofChanged ? "The other films — some with proof this withdrawal touched" : "The unaffected films, with their own proofs"}</summary>`;
    for (const m of othersRemain) {
      const touched = proofChangedIds.has(idOf(m));
      html += matchCardHtml(WitnessClient.matchView(m, diff.after.rights_by_source || {}), { cls: "kept", text: touched ? "Still matches — but its proof changed under this withdrawal, read the difference" : "Unaffected — own evidence untouched" }, "survivor");
    }
    html += `<p class="src">These are different films, still matching on their own support — they say nothing about the film you challenged. What brings the challenged film back: undoing, or independent evidence of the broken requirement somewhere in the catalog.</p></details>`;
  }
  if (!filmSurvived && !othersRemain.length) {
    const cov = diff.after.coverage || {};
    // coverage language stated to its exact scope: a partial weighing never grounds a whole-catalog claim
    const examined = cov.examined ?? 0, total = cov.total ?? null;
    // coverage units are clause-candidate-instances per the API — candidate occurrences weighed
    // across clauses, NOT distinct catalog films; repeats across clauses count separately
    const units = cov.units || "clause-candidate-instances";
    const covLine = total !== null && examined >= total
      ? `The engine weighed all ${total} ${units} — the candidate weighings are exhausted, so within this catalog nothing else holds it up. Beyond this catalog, unknown means unknown.`
      : total !== null
        ? `The engine weighed ${examined} of ${total} ${units} — within what was weighed, nothing else holds it up; the unweighed remainder was not checked. Beyond this catalog, unknown means unknown.`
        : `The engine weighed ${examined} ${units} — the full size is unknown in this response, so no whole-catalog claim is made. Beyond this catalog, unknown means unknown.`;
    const modeNote = challengeState && challengeState.mode === "evidence"
      ? "Exactly one citation — a single evidence row — was withdrawn; the credit itself and its other citations were never touched."
      : challengeState && challengeState.mode === "assertion"
        ? "Exactly one credit was withdrawn — nothing re-read, nothing else touched. Everyone else's correct credits keep their support."
        : "The whole sentence was struck — anything else it supported went with it. That collateral is why the precise withdrawal exists.";
    html += `<details class="inspector"><summary>Why nothing else holds it up</summary>
      <p class="src">${escUser(covLine)} ${modeNote}</p></details>`;
  }

  // ----- detail layer 2: mechanics, ids, snapshots — engineers only -----
  html += `<details class="inspector"><summary>Mechanics — exact ids, proof paths, snapshots</summary>
      <p class="src">challenged assertion ${escUser(step.assertion_id)} · entity ${escUser(challengedId)} · before: ${beforeMatches.map((m) => escUser(idOf(m))).join(", ") || "none"} → after: ${afterIds.map(escUser).join(", ") || "nothing"} · overlay ${escUser(diff.after.overlay_id || "n/a")} · snapshot ${escUser(diff.difference ? diff.difference.current_snapshot : "n/a")}${diff.difference && String(diff.difference.current_snapshot).startsWith("sandbox:") ? " (ephemeral)" : ""}</p>
    </details>`;
  out.innerHTML = html;
  wireUndo();
  fireImpact();
  announce(filmSurvived ? "The film survived your challenge — details one tap away" : `${removedN} film${removedN === 1 ? "" : "s"} removed`);
}

/* ---------- saved searches: a shortlist that credit changes propagate through ----------
   every impact number below comes from a real sandbox re-evaluation of the saved search
   under the challenge overlay — nothing is diffed or recomputed in this page. */
window.__collections = window.__collections || [];

function saveCurrentSearch() {
  const ls = window.__lastSearch || {};
  if (!ls.seeds || ls.seeds.length !== 2 || !diffResponse) return;
  // save the ACTIVE question, not the original one: after a wrote/directed toggle the baseline
  // is the edited view (.after) and the role is the toggled one — saving .before with the
  // original role would store a search the visitor is not looking at
  const edited = !!(typeof recutState !== "undefined" && recutState.edited);
  const activeRole = activeYourRole(ls, edited);
  const activeSide = edited ? (diffResponse.after || {}) : (diffResponse.before || {});
  // never save a baseline from an incomplete answer — a partial baseline turns tomorrow's comparison into a lie
  const sideComplete = activeSide && activeSide.coverage && activeSide.coverage.complete === true;
  const diffComplete = diffResponse && diffResponse.difference && diffResponse.difference.complete === true;
  if (!sideComplete || !diffComplete) {
    const out0 = $("recut-results");
    if (out0) {
      const note = document.createElement("p");
      note.className = "src";
      note.style.color = "#a33c2a";
      note.textContent = "Not saved — this answer is not complete (coverage or difference flagged incomplete), and a partial baseline would turn tomorrow's comparison into a lie.";
      out0.prepend(note);
    }
    announce("Not saved — the answer is incomplete");
    return;
  }
  // already-seen exclusions persist into the saved baseline — the saved question is the one
  // on screen, filtered exactly as displayed
  const seenSet = new Set(ls.seenIds || []);
  const proofFp = (m) => {
    // full SDK evidence tuple: id AND source identity AND byte-exact span — a citation moving to
    // a new source version or shifting offsets IS a changed proof even when the id survives
    const parts = [];
    for (const pp of m.proof_paths || []) for (const st of pp.steps || []) {
      for (const ev of st.support || []) parts.push([ev.evidence_id || "", ev.source_id || "", ev.source_version || "", ev.quote || "", ev.start_offset ?? "", ev.end_offset ?? "", ev.chunk_id || ""].join("|"));
      if (st.assertion_id) parts.push("assertion:" + st.assertion_id);
    }
    return parts.sort().join(";");
  };
  // baseline from the unsliced answer — matches_full when the engine carries it; the slice
  // would silently amputate every match beyond the display cap out of tomorrow's comparison
  const savePool = Array.isArray(activeSide.matches_full) ? activeSide.matches_full : (activeSide.matches || []);
  const matches = (savePool.filter((m) => !seenSet.has(m.entity_id))).map((m) => ({
    entity_id: m.entity_id,
    title: (m.display_meta || {}).title || m.entity_id,
    proof: proofFp(m),
  }));
  const label = `${ls.seeds[0].label} × ${ls.seeds[1].label}`;
  // dedupe by the full question identity — seeds AND active role — never by person labels alone:
  // the same pair with a different role is a different search and must not collapse
  const qkey = `${ls.seeds[0].seed_id || ls.seeds[0].label}|${ls.seeds[1].seed_id || ls.seeds[1].label}|${activeRole}|${ls.theirRole}|seen:${[...seenSet].sort().join(",")}`;
  if (window.__collections.some((c) => c.qkey === qkey)) { announce("Already in your shortlist"); return; }
  window.__collections.push({
    id: "col-" + Date.now(),
    label,
    qkey,
    seeds: ls.seeds, yourRole: activeRole, theirRole: ls.theirRole,
    inputs: ls.inputs, seenIds: ls.seenIds || [], baseline: matches, savedAt: new Date().toISOString(),
  });
  renderShortlist();
  announce("Search saved to your shortlist");
}

function renderShortlist(impact) {
  let panel = $("shortlist");
  if (!panel) {
    panel = document.createElement("div");
    panel.id = "shortlist";
    const anchor2 = $("recut-results");
    anchor2.parentNode.insertBefore(panel, anchor2.nextSibling);
  }
  if (!window.__collections.length) { panel.innerHTML = ""; return; }
  panel.innerHTML = `<h3 style="margin:1.2rem 0 0.4rem">Your saved searches</h3>` + window.__collections.map((c) => {
    const imp = (impact || {})[c.id];
    let impHtml = "";
    if (imp) {
      if (imp.error) {
        impHtml = `<p class="src" style="color:#a33c2a">impact unknown — the engine could not re-evaluate (${escUser(imp.error)}); nothing is claimed either way</p>`;
      } else if (!imp.lost.length && !imp.gained.length && !(imp.proofChanged || []).length) {
        impHtml = `<p class="src" style="color:var(--teal,#2c6e63)">unaffected — every match still stands on its evidence under this change</p>`;
      } else {
        impHtml = (imp.lost.length ? `<p class="src" style="color:#a33c2a">would become wrong: ${imp.lost.map((t) => `<strong>${escUser(t)}</strong>`).join(", ")} — nothing else in the catalog holds them up once this credit is withdrawn</p>` : "")
          + ((imp.proofChanged || []).length ? `<p class="src" style="color:#8a6d1d">still ${imp.proofChanged.length === 1 ? "matches" : "match"}, but the proof changed under this withdrawal: ${imp.proofChanged.map((t) => `<strong>${escUser(t)}</strong>`).join(", ")} — read what now holds them up before relying on them</p>` : "")
          + (imp.surviving.length ? `<p class="src">still ${imp.surviving.length === 1 ? "matches" : "match"}: ${imp.surviving.map(escUser).join(", ")} — their own support was never touched by this withdrawal</p>` : "")
          + (imp.gained.length ? `<p class="src">newly appearing: ${imp.gained.map(escUser).join(", ")}</p>` : "");
      }
    }
    return `<div class="card" data-col="${escUser(c.id)}" style="padding:0.8rem">
      <p style="margin:0;font-size:0.95rem"><strong>${escUser(c.label)}</strong> <span class="src">· ${c.baseline.length} match${c.baseline.length === 1 ? "" : "es"} saved</span></p>
      <p class="src" style="margin:0.2rem 0 0">${c.baseline.map((b) => escUser(b.title)).join(" · ") || "no matches"}</p>
      ${impHtml}
    </div>`;
  }).join("");
}

async function evaluateCollectionImpact(overlay) {
  // for each saved search: re-run ITS OWN query sandboxed under the challenge overlay, diff entity ids
  // against its saved baseline. all engine-side; this page only compares identity lists.
  if (!window.__collections.length) return null;
  const impact = {};
  for (const c of window.__collections) {
    try {
      const clauses = [
        { seed: c.seeds[0].label, seed_id: c.seeds[0].seed_id, kind: c.seeds[0].kind, role: c.yourRole, operator: "and" },
        { seed: c.seeds[1].label, seed_id: c.seeds[1].seed_id, kind: c.seeds[1].kind, role: c.theirRole, operator: "and" },
      ];
      const req = witnessClient.buildRequest({ seeds: c.seeds, mode: "sandbox", clauses, overlay: { ...overlay, overlay_id: overlay.overlay_id + "-colimpact" } });
      const resp = await witnessClient.query(req);
      if (!resp || (resp.status !== "ok" && resp.status !== "empty") || (Array.isArray(resp.errors) && resp.errors.length) || !Array.isArray(resp.matches)
          || !(resp.coverage && resp.coverage.complete === true) || resp.scratch_incomplete) {
        // fail closed: a failed/partial/clarify run is not evidence of loss — never render all-lost
        impact[c.id] = { error: "engine run not clean (" + ((resp && resp.status) || "unreachable") + "); impact unknown, nothing inferred" };
        continue;
      }
      // the impact answers the SAVED question — the one filtered by the exact seen ids at save
      // time. comparing unfiltered matches would resurrect excluded films as false 'newly appearing'.
      const cSeen = new Set(c.seenIds || []);
      const fpOf = (m) => {
        const parts = [];
        for (const pp of m.proof_paths || []) for (const st of pp.steps || []) {
          for (const ev of st.support || []) parts.push([ev.evidence_id || "", ev.source_id || "", ev.source_version || "", ev.quote || "", ev.start_offset ?? "", ev.end_offset ?? "", ev.chunk_id || ""].join("|"));
          if (st.assertion_id) parts.push("assertion:" + st.assertion_id);
        }
        return parts.sort().join(";");
      };
      const nowMap = {};
      const recheckPool = Array.isArray(resp.matches_full) ? resp.matches_full : (resp.matches || []);
      for (const m of recheckPool) { if (!cSeen.has(m.entity_id)) nowMap[m.entity_id] = m; }
      const now = new Set(Object.keys(nowMap));
      const base = new Set(c.baseline.map((b) => b.entity_id));
      const titleOf = (eid) => (c.baseline.find((b) => b.entity_id === eid) || {}).title || eid.replace(/^film:/, "").replace(/-/g, " ");
      // proof-only change detection: entity survives but its evidence/assertion fingerprint moved —
      // that is NOT 'unaffected', and the copy must say so.
      const proofChanged = [...base].filter((x) => now.has(x)).filter((x) => {
        const saved = (c.baseline.find((b) => b.entity_id === x) || {}).proof;
        return saved !== undefined && fpOf(nowMap[x]) !== saved;
      }).map(titleOf);
      impact[c.id] = {
        lost: [...base].filter((x) => !now.has(x)).map(titleOf),
        surviving: [...base].filter((x) => now.has(x)).filter((x) => !proofChanged.includes(titleOf(x))).map(titleOf),
        proofChanged,
        gained: [...now].filter((x) => !base.has(x)).map((x) => ((nowMap[x].display_meta || {}).title) || x.replace(/^film:/, "").replace(/-/g, " ")),
      };
    } catch (e) {
      impact[c.id] = { error: "unreachable" };
    }
  }
  return impact;
}

function renderRecut() {
  if (!diffResponse) return;
  const out = $("recut-results");
  out.hidden = false;
  const dv = WitnessClient.diffView(diffResponse);
  const composer = diffResponse.answer_composer || null;
  const composedText = composer && composer.status === "generated"
    ? (recutState.edited ? composer.changed_text : composer.base_text)
    : null;

  // first result at the top; edit control directly beneath it; engineering in inspector
  let html = "";
  const composedHeader = composedText ? `<div class="composed-answer">
    <p class="diffbar" style="margin-top:0">Witness answer — composed on the server from the verified result</p>
    <p>${escUser(composedText)}</p>
    <p class="src">composition model: ${escUser(composer.model || "server composer")} · exact receipts below remain the proof; wording never overrides them.</p>
  </div>` : "";
  html += composedHeader;
  // honest empty over any transport: no matches is a first-class outcome, never a bare control
  if (!recutState.edited && diffResponse.before.matches.length === 0) {
    const cov = diffResponse.before.coverage || {};
    // unresolved exclusions must be visible on every outcome path — an empty result is exactly
    // where a silently-dropped seen title would mislead most ('nothing fits' could be wrong).
    const ls0 = window.__lastSearch || {};
    const unresolvedNote = (ls0.seenUnresolved || []).length
      ? `<p class="src" style="margin:0.4rem 0 0"><strong>already-seen filter — not excludable:</strong> no exact catalog film for: ${ls0.seenUnresolved.map(escUser).join(", ")} — nothing was excluded for those, so this empty result does not account for them. resolve the exact title (with year or full name) and search again if one of them should filter.</p>`
      : (ls0.seenIds || []).length
        ? `<p class="src" style="margin:0.4rem 0 0">already-seen filter applied by exact film identity — exclusions held in this empty result too.</p>`
        : "";
    out.innerHTML = `${composedHeader}<div class="empty-state">
      <strong>No film in this catalog fits you both.</strong><br>
      The engine examined the evidence and found nothing satisfying both conditions — it does not guess.
      ${unresolvedNote}
      <details class="inspector"><summary>the coverage of this empty result, exactly</summary>
        <p class="src">status ${escUser(diffResponse.before.status)} · examined ${cov.examined ?? "?"} of ${cov.total ?? "?"} ${escUser(cov.units || "")} · complete: ${cov.complete} · an exhausted search of this small catalog is not evidence of absence in the world.</p>
      </details></div>
      <div id="solo-alternatives"><p class="src">Looking at what each of you might enjoy separately…</p></div>`;
    announce("No confirmed match in this catalog");
    // useful alternative: what connects to EACH person separately — real solo queries, honestly framed
    (async () => {
      const ls = window.__lastSearch || {};
      if (!ls.seeds || ls.seeds.length !== 2) { const el = $("solo-alternatives"); if (el) el.remove(); return; }
      const roleMap = { directed: "directed", wrote: "wrote", cast: "appeared", appeared: "appeared" };
      const relNoun = { directed: "directed", wrote: "wrote", cast: "stars in", appeared: "stars in" };
      const parts = [];
      for (const [i, seed] of ls.seeds.entries()) {
        const role = roleMap[(i === 0 ? ls.yourRole : ls.theirRole)] || "appeared";
        try {
          const body = { schema_version: "ic-006", namespace: "film", mode: "live",
            seeds: [{ label: seed.label, kind: "person", seed_id: seed.seed_id, role }],
            clauses: [{ seed: seed.label, seed_id: seed.seed_id, kind: "person", role, operator: "and" }],
            bounds: { max_results: 64, max_hops: 2, timeout_ms: 5000 } };
          const resp = await fetch(`${window.API_BASE}/v1/query`, {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
          }).then((r) => r.json());
          // exclude the seed films themselves — suggesting the film they already love is no alternative.
          // entity identity is primary; title normalization is only a fallback for older resolutions.
          const stripEdition = (t) => (t || "").toLowerCase().replace(/\s*\(\d{4}[^)]*\)\s*$/, "").trim();
          const seedTitles = (ls.inputs || []).map(stripEdition);
          const excludedFilmIds = new Set([...(ls.inputFilmIds || []), ...(ls.seenIds || [])]);
          const titles = (resp.matches || [])
            .filter((m) => !excludedFilmIds.has(m.entity_id))
            .map((m) => (m.display_meta || {}).title || m.display || m.entity_id)
            .filter(Boolean)
            .filter((t) => !seedTitles.some((st) => st && stripEdition(t) === st));
          if (titles.length) {
            parts.push(`<div class="card" style="margin-top:0.6rem"><p class="film-title" style="font-size:1.05rem">For the one who loves ${escUser((ls.inputs || [])[i] || seed.label)}</p>
              <p class="reason" style="margin-top:0.2rem">${titles.slice(0, 4).map((t) => `<strong>${escUser(t)}</strong>`).join(" · ")} — ${escUser(seed.label)} ${relNoun[(i === 0 ? ls.yourRole : ls.theirRole)] || "appears in"} ${titles.length === 1 ? "it" : "them"}. Not a shared pick — just theirs.</p></div>`);
          }
        } catch (e) { /* solo alternative is optional; the honest empty stands regardless */ }
      }
      const el = $("solo-alternatives");
      if (!el) return;
      if (parts.length) {
        el.innerHTML = `<p class="diffbar" style="margin-top:0.9rem">Nothing shared — but separately:</p>` + parts.join("");
      } else {
        el.innerHTML = `<p class="src" style="margin-top:0.7rem">Nothing separately either, in this small catalog — unknown means unknown here.</p>`;
      }
    })();
    return;
  }
  // resolution recap: the exact people/relation this search ran on — visible, never implicit
  const ls = window.__lastSearch || {};
  if (ls.seeds && ls.seeds.length === 2) {
    const relWord = { directed: "directed it", wrote: "wrote it", appeared: "in the cast", cast: "in the cast" };
    // the displayed state is authoritative: when edited, the recap names the EDITED relation,
    // never the stale original search roles
    const dispYour = activeYourRole(ls, recutState.edited);
    const sentence = { directed: "directed it", wrote: "wrote it", appeared: "stars in it", cast: "stars in it" };
    const sameCredit = ls.seeds[0].seed_id === ls.seeds[1].seed_id && (dispYour || "") === (ls.theirRole || "");
    if (sameCredit) {
      // degenerate input, honestly named: both sides picked the identical credit — there is nothing
      // to intersect, and a duplicated sentence would pretend otherwise
      html += `<p class="recap-sentence"><strong>${escUser(ls.seeds[0].label)}</strong> ${sentence[dispYour] || dispYour}.</p>`;
      html += `<p class="src">Both picks are the same credit — the interesting question is what ELSE matches it. Try a different film for one of you to compare two credits.</p>`;
    } else {
      html += `<p class="recap-sentence"><strong>${escUser(ls.seeds[0].label)}</strong> ${sentence[dispYour] || dispYour}. <strong>${escUser(ls.seeds[1].label)}</strong> ${sentence[ls.theirRole] || ls.theirRole}.</p>`;
    }
    html += `<button class="chip" id="save-search" style="margin:0.3rem 0 0.6rem">Save this search — track what credit changes do to it</button>`;
  }
  // discovery-first ordering: a match that is neither typed input is a DISCOVERY — the point of the
  // search — and leads. matches that are literally one of the input films remain accessible below,
  // honestly labeled. the full engine set is intact, only presentation order changes.
  const slugify = (t) => (t || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const inputSlugs = ((ls.inputs || [])).map(slugify).concat(((ls.seeds || []).map((s) => slugify(s.film || ""))));
  const inputNames = (ls.inputs || []).map((t) => (t || "").toLowerCase());
  const isInputFilm = (m) => {
    const eid = (m.entity_id || "").replace(/^film:/, "");
    const title = ((m.display_meta || {}).title || "").toLowerCase();
    // exact identity only — prefix matching silently absorbs editions that merely share a stem
    // ('seven' swallowing 'seven-1995-film' and every other edition is exactly the defect)
    if ((ls.inputFilmIds || []).includes(m.entity_id)) return true;
    return inputSlugs.some((s) => s && eid === s) || inputNames.some((n) => n && title === n);
  };
  if (!recutState.edited) {
    const all = diffResponse.before.matches.map((m) => ({ m, mv: WitnessClient.matchView(m, diffResponse.before.rights_by_source || {}) }));
    // truncation honesty: the query bound is 64 — a slice at the bound may not be the whole answer
    const beforeTotal = (diffResponse.before.match_count_total ?? null);
    if (diffResponse.before.scratch_incomplete) {
      html += `<p class="src" style="color:#a33c2a">the live-extracted portion of this answer is flagged incomplete by the engine — treat the answer as partial, not exhaustive.</p>`;
    }
    if (all.length >= 64) {
      html += `<p class="src" style="color:#8a6d1d">showing the first 64 matches the engine returned${beforeTotal !== null ? ` of ${escUser(beforeTotal)} total` : " — the engine did not report a total, so this answer may be incomplete"}; narrow the search for an exhaustive answer.</p>`;
    }
    // exact-entity exclusion of already-seen films — never fuzzy title matching; unresolved
    // typed titles are disclosed as not excludable rather than silently dropped.
    const seenSet = new Set(ls.seenIds || []);
    const excludedCount = all.filter((x) => seenSet.has(x.m.entity_id)).length;
    const visible = all.filter((x) => !seenSet.has(x.m.entity_id));
    if ((ls.seenIds || []).length || (ls.seenUnresolved || []).length) {
      html += `<p class="src" style="margin:0.2rem 0 0.5rem">already-seen filter: ${excludedCount} match${excludedCount === 1 ? "" : "es"} excluded by exact film identity${(ls.seenUnresolved || []).length ? ` · <strong>not excludable</strong> — no exact catalog film for: ${ls.seenUnresolved.map(escUser).join(", ")} (so nothing was excluded for those)` : ""}</p>`;
    }
    const discoveries = visible.filter((x) => !isInputFilm(x.m));
    const seedMatches = visible.filter((x) => isInputFilm(x.m));
    // tonight's pick: ONE defensible film leads, with why-each-person from its sourced credits.
    // next-pick cycles the discovery ordering; back-to-shortlist restores the full list.
    if (discoveries.length) {
      const pickIdx = (recutState.pickIdx || 0) % discoveries.length;
      const pick = discoveries[pickIdx];
      const others = discoveries.filter((_, i) => i !== pickIdx);
      html += tonightPickHtml(pick, ls);
      html += `<div style="margin:0.3rem 0 0.8rem">
        ${discoveries.length > 1 ? `<button class="chip big" id="next-pick">Next pick (${discoveries.length - 1} more)</button>` : ""}
        <button class="chip" id="show-shortlist" style="margin-left:0.3rem">the full shortlist</button>
      </div>`;
      if (recutState.showShortlist) {
        for (const x of others) {
          html += matchCardHtml(x.mv, { cls: "included", text: "Discovery — neither of your films" }, "survivor");
        }
      }
    }
    if (seedMatches.length && discoveries.length) {
      html += `<p class="src" style="margin:0.4rem 0 0.1rem">Also matching — directly one of your films:</p>`;
    }
    for (const x of seedMatches) {
      html += matchCardHtml(x.mv, { cls: "included", text: discoveries.length ? "One of your input films" : "One of your films — already known" }, "survivor");
    }
    if (!discoveries.length && !seedMatches.length) {
      html += `<div class="empty-state" style="margin-top:0.6rem">
        <strong>No remaining matches after your already-seen filter.</strong><br>
        ${excludedCount} exact match${excludedCount === 1 ? "" : "es"} ${excludedCount === 1 ? "was" : "were"} excluded by your own filter. The engine is not claiming nothing fit before that exclusion — remove or change the already-seen titles and search again.
      </div>`;
    }
    const ls2 = window.__lastSearch || {};
    const curRole = activeYourRole(ls2, false);
    if (curRole === "directed" || curRole === "wrote") {
      const altRole = curRole === "directed" ? "wrote" : "directed";
      html += `<p class="diffbar">${curRole === "directed" ? "Prefer the writing over the directing?" : "Prefer the directing over the writing?"} One tap:</p>
        <div class="segctl" id="edit-seg" role="group" aria-label="Change one word: ${curRole} or ${altRole}" aria-valuenow="${curRole}">
          <div class="seg-thumb" aria-hidden="true"></div>
          <button id="seg-directed" aria-pressed="true"><em>${roleVerb(curRole).replace(/ it$/, "")}</em> it</button>
          <button id="seg-wrote" aria-pressed="false"><em>${roleVerb(altRole).replace(/ it$/, "")}</em> it</button>
        </div>`;
    }
  } else {
    // already-seen exclusions persist through the edited view exactly as in the initial view —
    // an edit never resurrects a film the visitor ruled out
    const seenSetEdited = new Set(ls.seenIds || []);
    // one mask, applied to every side of the delta — the visitor never counts a film they ruled
    // out, in either direction. losses of already-seen films are invisible BY DESIGN and must
    // not inflate the dropped-out count (the '4 left' defect: 3 visible + 1 masked).
    const keptVisible = dv.retained.filter((mv) => !seenSetEdited.has(mv.id));
    const addedVisible = dv.added.filter((mv) => !seenSetEdited.has(mv.id));
    const lostVisible = dv.lost.filter((l) => !seenSetEdited.has(l.entity_id));
    const lostMasked = dv.lost.filter((l) => seenSetEdited.has(l.entity_id));
    const editExcluded = (dv.retained.length - keptVisible.length) + (dv.added.length - addedVisible.length) + lostMasked.length;
    if (editExcluded) html += `<p class="src" style="margin:0.2rem 0 0.5rem">already-seen filter still applies after the edit: ${editExcluded} match${editExcluded === 1 ? "" : "es"} excluded by exact film identity — the counts and names below are exactly what passes that filter, never the raw engine totals</p>`;
    for (const mv of keptVisible) html += matchCardHtml(mv, { cls: "kept", text: "Still matches" }, "survivor");
    for (const mv of addedVisible) html += matchCardHtml(mv, { cls: "added", text: "New — enters because" }, "entrant");
    const lsE = window.__lastSearch || {};
    const origRole = activeYourRole(lsE, false);
    const editRole = activeYourRole(lsE, true);
    const keptT = keptVisible.map((mv) => mv.title).filter(Boolean);
    const addedT = addedVisible.map((mv) => mv.title).filter(Boolean);
    const lostT = lostVisible.map((l) => (l.match && l.match.title) || l.entity_id).filter(Boolean);
    // the summary counts ONLY what the visitor can see — exact names, exact counts, masked items named separately
    const honestSummary = [
      keptT.length ? `still matching (${keptT.length}): ${keptT.map(escUser).join(", ")}` : "nothing still matches",
      addedT.length ? `entered (${addedT.length}): ${addedT.map(escUser).join(", ")}` : "nothing entered",
      lostT.length ? `dropped out (${lostT.length}): ${lostT.map(escUser).join(", ")}` : "nothing dropped out",
    ].join(" · ") + (lostMasked.length ? ` · (${lostMasked.length} already-seen film${lostMasked.length === 1 ? "" : "s"} also left the raw answer — invisible to you by your own exclusion, never counted above)` : "");
    html += `<div class="card departed"><p class="film-title" style="font-size:1.05rem">What changed — one word, exactly: <strong>${lsE.seeds ? escUser(lsE.seeds[0].label) : ""}</strong> now ${roleVerb(editRole)} (was ${roleVerb(origRole)})</p>
      <p>${honestSummary}</p>
      <div class="segctl" id="edit-seg" role="group" aria-label="Change one word: ${origRole} or ${editRole}" aria-valuenow="${editRole}">
        <div class="seg-thumb" aria-hidden="true"></div>
        <button id="seg-directed" aria-pressed="false"><em>${roleVerb(origRole).replace(/ it$/, "")}</em> it</button>
        <button id="seg-wrote" aria-pressed="true"><em>${roleVerb(editRole).replace(/ it$/, "")}</em> it</button>
      </div>
      <details class="inspector"><summary>Inspector</summary>
        <p class="src">Difference.complete = ${dv.complete} · typed losses: ${dv.lost.length} (${dv.lost.map((l) => escUser(l.kind)).join(", ") || "none"}) · snapshot ${escUser(diffResponse.difference.current_snapshot)}${diffResponse.difference.current_snapshot.startsWith("sandbox:") ? ' <span class="badge added">ephemeral</span>' : ""} · schema ic-004</p>
      </details></div>`;
  }
  out.innerHTML = html;
  if (recutState.edited) {
    const seenSetAnn = new Set((window.__lastSearch || {}).seenIds || []);
    // matchView shape: .title and .id at the top level — display_meta is the raw-match shape
    // and reads undefined here, which is exactly how every film became 'a film'
    const nameOf = (m) => m.title || (m.id || "").replace(/^film:/, "").replace(/-/g, " ") || "a film";
    const kept = dv.retained.filter((m) => !seenSetAnn.has(m.id)).map(nameOf);
    const added = dv.added.filter((m) => !seenSetAnn.has(m.id)).map(nameOf);
    announce(`After edit: ${kept.length + added.length} result${kept.length + added.length === 1 ? "" : "s"}. ${kept.length ? kept.join(", ") + " still match" + (kept.length === 1 ? "es" : "") + "." : ""} ${added.length ? added.join(", ") + " enter" + (added.length === 1 ? "s" : "") + "." : ""}`.replace(/\s+/g, " ").trim());
  } else {
    // the unedited announce reads the SAME masked, unsliced set the visitor sees — never the
    // raw before.matches (seen-excluded films are invisible; the display slice is not the answer)
    const seenSet0 = new Set((window.__lastSearch || {}).seenIds || []);
    const beforePool = Array.isArray(diffResponse.before.matches_full) ? diffResponse.before.matches_full : (diffResponse.before.matches || []);
    const names = beforePool.filter((m) => !seenSet0.has(m.entity_id)).map((m) => (m.display_meta || {}).title || m.entity_id || "a film");
    announce(names.length ? `${names.length} result${names.length === 1 ? "" : "s"}. ${names.join(", ")}.` : "No confirmed match in this catalog.");
  }

  const wire = (id, fn) => { const el = $(id); if (el) el.addEventListener("click", fn); };
  wire("next-pick", () => { recutState.pickIdx = (recutState.pickIdx || 0) + 1; recutState.showShortlist = false; renderRecut(); const el = $("next-pick"); if (el) el.focus(); });
  wire("show-shortlist", () => { recutState.showShortlist = !recutState.showShortlist; renderRecut(); });
  wire("chip-directed", () => { if (recutState.edited) { recutState.edited = false; renderRecut(); } });
  wire("chip-wrote", () => { if (!recutState.edited) { recutState.edited = true; renderRecut(); } });
  wire("chip-undo", () => { recutState.edited = false; renderRecut(); });
  wire("seg-wrote", () => { if (!recutState.edited) { recutState.edited = true; renderRecut(); } });
  wire("seg-directed", () => { if (recutState.edited) { recutState.edited = false; renderRecut(); } });
  // direct manipulation: horizontal drag across the segmented control flips the condition
  const seg = $("edit-seg");
  if (seg && !seg.dataset.dragWired) {
    seg.dataset.dragWired = "1";
    let startX = null;
    seg.addEventListener("pointerdown", (e) => { startX = e.clientX; });
    seg.addEventListener("pointerup", (e) => {
      if (startX === null) return;
      const dx = e.clientX - startX;
      startX = null;
      if (dx > 24 && !recutState.edited) { recutState.edited = true; renderRecut(); }
      else if (dx < -24 && recutState.edited) { recutState.edited = false; renderRecut(); }
    });
  }
}

/* ---------- Recut sub-flows ---------- */
document.querySelectorAll(".recut-flow").forEach((b) => {
  b.addEventListener("click", () => {
    document.querySelectorAll(".recut-flow").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    const flow = b.dataset.flow;
    $("recut-input").hidden = flow !== "paired";
    $("recut-results").hidden = true;
    $("recut-results").innerHTML = "";
  });
});

/* ---------- Titanic: driven by the IC-003 clarify/ambiguity shape ---------- */
/* ---------- First Call: reversible evidence challenge (local-only, IC-003 §8) ---------- */
// The conceptually meaningful challenge: the exact clause linking extension to parent.
// Without it, the extension is just another independent trial — the participation question
// has no object, and the honest guidance is to ask each team independently. Reversible.
let fcLinkChallenged = false;
document.addEventListener("click", (e) => {
  const chBtn = e.target.closest ? e.target.closest("[data-fc-kind]") : null;
  if (chBtn) {
    // one challenge in flight at a time: cumulative state updates when the response lands, so a
    // rapid second click before the first reply would send a stale overlay and its response
    // would be discarded by the sequence guard — worse than useless, it looks like nothing happened.
    if (window.__fcChallengeInFlight) return;
    window.__fcChallengeInFlight = true;
    fcLinkChallenged = true;
    // bind exactly what was clicked: this assertion, this evidence row, this target study.
    // clicking the second requirement's button must NEVER challenge the first — identity
    // comes from the clicked element, not from a global first-edge guess.
    const binding = {
      kind: chBtn.dataset.fcKind,
      assertion_id: chBtn.dataset.assertion || null,
      evidence_id: chBtn.dataset.evidence || null,
      target_nct: chBtn.dataset.target || null,
    };
    if (__useLive && window.__fcPrereq) {
      renderFcLiveChallenge(binding.kind, binding);
    }
  } else if (e.target.id === "fc-undo-challenge") {
    fcLinkChallenged = false;
    fcChallengeSeq++;  // invalidate any in-flight challenge response
    window.__fcWithdrawnEvidence = [];
    window.__fcWithdrawnAssertions = [];
    fcSuppressDependent(false);
    fcAnswer = null;
    // the undo control consumed itself: the challenge view it lived in must not survive the undo —
    // a second undo would re-run a restoration that already happened, and a stale banner would
    // describe a challenge that no longer exists
    const consumed = document.getElementById("fc-challenge-view");
    const undoId = window.__fcCurrentNct;
    if (undoId) renderFcLookup(undoId);
    if (consumed) consumed.remove();
    announce("Challenge undone — the linking clause is restored as evidence");
  }
});

// Live evidence challenge: withdraw the edge's assertion through the overlay contract.
// Supervisor 03:03 semantics — three materially distinct outcomes, one current conclusion each:
//  (a) assertion withdrawn -> relationship ABSENT: suppress everything that depends on the prerequisite
//  (b) evidence withdrawn only -> assertion stands with empty support: UNVERIFIED, not absent, not verified
//  (c) endpoint unreachable/unsupported -> unavailable, distinct from both
// Copy never implies the registry itself changed: the challenge is to THIS GRAPH's citation.
// Race safety: a monotonic token discards late/out-of-order responses after navigation or re-issue.
let fcChallengeSeq = 0;
// cumulative withdrawals: every challenge adds to the overlay until undo — a second click must
// never silently re-enable what the first withdrew. undo clears the whole set at once.
window.__fcWithdrawnEvidence = window.__fcWithdrawnEvidence || [];
window.__fcWithdrawnAssertions = window.__fcWithdrawnAssertions || [];

// Actionable content (question, answer state machine, call script) may render ONLY when a current,
// positive-polarity, supported edge to the target validates — the target is whatever the live
// verification actually verified, never a constant. window.__fcTargetNct is set at render time.
function fcTargetNct() { return window.__fcTargetNct || null; }

function fcTargetEdgeValid(resp) {
  // the edge to the specific target must be current AND carry non-empty support AND positive polarity
  const edges = (resp && resp.prerequisites) || [];
  return edges.find((p) =>
    p.target_nct === fcTargetNct() && p.status === "current" &&
    (p.support || []).length > 0 && polarityClassify((p.support[0] || {}).quote || "") === "positive") || null;
}

function fcGateActionable(allowed, gateHtml) {
  // the question card (first card in fc-results) and the answer area are the actionable surfaces
  const qcard = document.querySelector("#fc-results .card");
  const ans = document.getElementById("fc-answer");
  let gate = document.getElementById("fc-gate");
  if (!gate) {
    gate = document.createElement("div");
    gate.id = "fc-gate";
    if (qcard) qcard.parentNode.insertBefore(gate, qcard);
  }
  if (allowed) {
    if (qcard) qcard.style.display = "";
    if (ans) ans.style.display = "";
    gate.innerHTML = "";
    gate.hidden = true;
  } else {
    if (qcard) qcard.style.display = "none";
    if (ans) { ans.style.display = "none"; ans.innerHTML = ""; }
    fcAnswer = null;  // the participant answer resets — it was an answer to a question that no longer applies
    gate.hidden = false;
    gate.innerHTML = gateHtml || "";
  }
}

function fcSuppressDependent(suppress) {
  // everything whose rendering depends on the prerequisite link: the participation question,
  // the answer state machine, the copyable call script AND the evidence panel itself — when the
  // dependency is gone, the panel's rows no longer prove anything current: leaving them visible
  // with active challenge buttons and a 'Verified live' header would present withdrawn evidence
  // as standing proof. the panel is rebuilt surviving-only on restore/re-answer, never merely re-shown.
  for (const id of ["fc-answer", "fc-evidence"]) {
    const el = document.getElementById(id);
    if (el) el.style.display = suppress ? "none" : "";
  }
  const qcard = document.querySelector("#fc-results .card");
  if (qcard) qcard.style.display = suppress ? "none" : "";
  if (suppress) fcAnswer = null;  // the personal answer resets with the question it answered
}

async function renderFcLiveChallenge(kind, binding) {
  const out = $("fc-results");
  const seq = ++fcChallengeSeq;
  window.__fcChallengeLockSeq = seq;
  const existing = document.getElementById("fc-challenge-view");
  if (existing) existing.remove();
  const holder = document.createElement("div");
  holder.id = "fc-challenge-view";
  holder.innerHTML = `<div class="sandbox-banner" style="margin-top:0.6rem">Withdrawing the link's citation — re-evaluating…</div>`;
  // the challenge view lives OUTSIDE #fc-results: rebuilding the journey replaces that subtree,
  // and the banner/provisional warning/undo control must survive every rebuild.
  if (out.parentNode) out.parentNode.insertBefore(holder, out); else out.prepend(holder);
  // the challenge targets EXACTLY the clicked identity — the assertion/evidence/target carried
  // by the button itself. there is no first-edge fallback: if the click carried no identity,
  // the challenge honestly cannot run rather than hitting a different requirement.
  const assertionId = (binding && binding.assertion_id) || null;
  const evidenceId = (binding && binding.evidence_id) || null;
  const boundTarget = (binding && binding.target_nct) || fcTargetNct();
  if (!assertionId && kind !== "evidence") {
    holder.innerHTML = `<div class="empty-state" style="margin-top:0.6rem"><strong>Challenge unavailable — the verified edge carries no assertion id.</strong> Nothing changes; the citation stands.</div>
      <button class="chip big" id="fc-undo-challenge" style="margin-top:0.6rem">Close</button>`;
    window.__fcChallengeInFlight = false;
    return;
  }
  // never escalate: a citation challenge without an evidence id is refused, not widened into a
  // whole-assertion withdrawal — withdrawing MORE than the visitor clicked is not their choice.
  if (kind === "evidence" && !evidenceId) {
    holder.innerHTML = `<div class="empty-state" style="margin-top:0.6rem"><strong>Challenge unavailable — this citation carries no evidence id, so exactly what you clicked cannot be withdrawn.</strong> Nothing is withdrawn instead: widening the challenge beyond your click would not be your choice. Nothing changes; the citation stands.</div>
      <button class="chip big" id="fc-undo-challenge" style="margin-top:0.6rem">Close</button>`;
    window.__fcChallengeInFlight = false;
    return;
  }
  let resp = null, unreachable = false;
  try {
    resp = await fetch(`${window.API_BASE}/v1/firstcall/prerequisites`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        nct_id: window.__fcCurrentNct,
        overlay: kind === "evidence"
          ? { withdraw_evidence: [...new Set([...(window.__fcWithdrawnEvidence || []), evidenceId].filter(Boolean))],
              withdraw_assertions: (window.__fcWithdrawnAssertions || []) }
          : { withdraw_assertions: [...new Set([...(window.__fcWithdrawnAssertions || []), assertionId].filter(Boolean))],
              withdraw_evidence: (window.__fcWithdrawnEvidence || []) },
      }),
    }).then((r) => r.json());
  } catch (e) { unreachable = true; }
  // late/out-of-order discard: user navigated, re-issued, or changed study mid-flight.
  // the lock is released ONLY by the seq that acquired it — a stale response discarding must
  // never clear a newer in-flight challenge's lock, or rapid clicks interleave into chaos.
  if (seq !== fcChallengeSeq || !fcLinkChallenged || !document.getElementById("fc-challenge-view")) {
    if (window.__fcChallengeLockSeq === seq) {
      window.__fcChallengeInFlight = false;
      window.__fcChallengeLockSeq = 0;
    }
    return;
  }
  window.__fcChallengeInFlight = false;  // response accepted — the next click may run
  window.__fcChallengeLockSeq = 0;

  const engineDrove = resp && resp.evaluated_under && resp.evaluated_under.overlay_applied === true;
  if (engineDrove) {
    if (kind === "evidence" && evidenceId && !(window.__fcWithdrawnEvidence || []).includes(evidenceId)) window.__fcWithdrawnEvidence.push(evidenceId);
    if (kind === "assertion" && assertionId && !(window.__fcWithdrawnAssertions || []).includes(assertionId)) window.__fcWithdrawnAssertions.push(assertionId);
  }
  if (!engineDrove) {
    // outcome (c): unavailable — distinct from both absence and unverified
    holder.innerHTML = `
      <div class="sandbox-banner" style="margin-top:0.6rem">Evidence challenge unavailable — ${unreachable ? "the engine could not be reached" : "this engine does not evaluate overlays"}. Nothing below has changed; the link stands as it was. What follows is local reasoning, not an engine result.</div>
      <div class="empty-state" style="margin-top:0.6rem">
        <strong>If the linking citation did not hold, the participation question would have no object.</strong>
        Without it there is no dependency — each study team would be asked independently, starting from nothing.
      </div>
      <button class="chip big" id="fc-undo-challenge" style="margin-top:0.6rem">Close the challenge</button>`;
    announce("Challenge unavailable — nothing changed");
    return;
  }

  const prereqs = resp.prerequisites || [];
  const supported = prereqs.filter((p) => p.status === "current" && (p.support || []).length > 0);
  const unsupported = prereqs.filter((p) => !(p.support || []).length);
  // evaluated_under.snapshot is null in this contract — the provisional sandbox reference lives
  // in .reference. absent entirely is handled cleanly: no reference is named, never "Snapshot null".
  const snapRaw = resp.evaluated_under.reference || resp.evaluated_under.snapshot || null;
  const snap = snapRaw || "unreferenced sandbox evaluation";

  const targetSurvives = supported.filter((p) => p.target_nct === fcTargetNct() &&
    polarityClassify(((p.support || [])[0] || {}).quote || "") === "positive");
  const unrelatedSurviving = supported.filter((p) => p.target_nct !== fcTargetNct());
  // snapshot honesty: an unverified snapshot is stated as unverified, never presented as authoritative;
  // the reference is a provisional sandbox reference by nature — labeled as such, never as a registry state
  const snapUnverified = resp.evaluated_under && resp.evaluated_under.snapshot_verified === false;
  const snapNote = (snapUnverified ? ` <strong>(reference not verified current — treat this evaluation as provisional)</strong>` : "")
    + (snapRaw ? "" : " <strong>(the engine did not name an evaluation reference — shown for the visitor's own reasoning only)</strong>");
  if (targetSurvives.length > 0) {
    // the edge survives — but does the QUESTION'S OWN BASIS survive? matching only the target
    // NCT leaves a stale script when the surviving evidence carries a different predicate,
    // scope, or quoted words. compare against what the question was actually built from.
    const basis = window.__fcQuestionBasis || {};
    const survivor = targetSurvives[0];
    const survSup = (survivor.support || [])[0] || {};
    const survScope = survSup.completion_scope || survivor.completion_scope || null;
    const basisSame = basis.target === survivor.target_nct
      && basis.predicate === (survivor.predicate || basis.predicate)
      && (basis.scope || null) === (survScope || null)
      && (basis.quote || null) === (survSup.quote || basis.quote);
    if (!basisSame) {
      // stale: the question/script below was built from evidence that does not survive.
      // suppress it and rebuild the journey from the post-challenge truth — never leave the
      // old question standing on mismatched evidence.
      fcSuppressDependent(true);
      fcAnswer = null;
      holder.innerHTML = `
        <div class="sandbox-banner" style="margin-top:0.6rem">Sandbox evaluation — citation withdrawn. Sandbox reference <strong>${escUser(snap)}</strong>.${snapNote}</div>
        <div class="empty-state" style="margin-top:0.6rem">
          <strong>The question below was rebuilt — the evidence it was built from did not survive, though a verified link to ${escUser(fcTargetNct())} still stands on other citations.</strong><br><br>
          The earlier question, your answer, and the call script were removed because they quoted what was withdrawn. The question now shown derives only from what remains. This is a challenge to this graph's citation, not to ClinicalTrials.gov — the registry records themselves are unchanged.
        </div>
        <button class="chip big" id="fc-undo-challenge" style="margin-top:0.6rem">Undo the challenge — restore the citation</button>`;
      // rebuild the journey from the post-challenge response — same shape, SAME classifier
      try {
        const edges2 = classifyFcEdges(resp.prerequisites || []);
        const v2 = edges2.filter((x) => x.verified);
        if (v2.length) renderFcJourney(window.__fcCurrentNct, v2, edges2, resp);
      } catch (rebuildErr) { /* suppression already honest — rebuild failure leaves nothing stale */ }
      announce("Question rebuilt on surviving evidence — nothing stale left standing");
      return;
    }
    // the basis survives unchanged — but the EVIDENCE LIST must still be surviving-only:
    // a withdrawn sibling citation has no place in the rendered proof. re-render the journey
    // from the post-challenge truth; the banner and undo live outside the replaced subtree.
    holder.innerHTML = `
      <div class="sandbox-banner" style="margin-top:0.6rem">Sandbox evaluation — this citation withdrawn. Sandbox reference <strong>${escUser(snap)}</strong>.${snapNote}</div>
      <div class="empty-state" style="margin-top:0.6rem">
        <strong>The participation question still stands — carried by what remains, not by what was withdrawn.</strong> The evidence below now shows only the surviving citations; the withdrawn one is gone from the list because it no longer carries anything. Undo restores it exactly.
      </div>
      <button class="chip big" id="fc-undo-challenge" style="margin-top:0.6rem">Undo the challenge — restore the citation</button>`;
    try {
      const edges3 = classifyFcEdges(resp.prerequisites || []);
      const v3 = edges3.filter((x) => x.verified);
      if (v3.length) renderFcJourney(window.__fcCurrentNct, v3, edges3, resp);
    } catch (rebuildErr2) { /* the pre-challenge render stands — documented by the banner */ }
    announce("Question stands on surviving citations — evidence list rebuilt surviving-only");
    return;
  }
  if (unrelatedSurviving.length > 0) {
    // unrelated edges survive but the TARGET edge does not: Y-specific question/script/answer
    // are REMOVED, the participant answer resets, and the surviving edges earn only neutral
    // clarification — never the target study's text
    fcSuppressDependent(true);
    fcAnswer = null;
    holder.innerHTML = `
      <div class="sandbox-banner" style="margin-top:0.6rem">Sandbox evaluation — citation withdrawn. Sandbox reference <strong>${escUser(snap)}</strong>.${snapNote}</div>
      <div class="empty-state" style="margin-top:0.6rem">
        <strong>This page's question no longer applies — it was specifically about completion of ${escUser(fcTargetNct())}, and that link does not survive.</strong><br><br>
        The question, the answer you gave, and the call script are removed because they belonged to that link alone. The graph does still hold ${unrelatedSurviving.length === 1 ? "one verified prerequisite" : unrelatedSurviving.length + " verified prerequisites"} for this record — concerning ${unrelatedSurviving.map((p) => escUser(p.target_nct)).join(", ")} — but this page does not know what those studies are or what they would ask, and it does not guess. What they mean is a question for the study team, starting from nothing.<br><br>
        This is a challenge to this graph's citation, not to ClinicalTrials.gov — the registry records themselves are unchanged.
      </div>
      <button class="chip big" id="fc-undo-challenge" style="margin-top:0.6rem">Undo the challenge — restore the citation</button>`;
    announce("Target link gone — question removed, unrelated edges noted neutrally");
    return;
  }

  if (prereqs.length === 0) {
    // outcome (a): relationship ABSENT — suppress everything depending on the prerequisite
    fcSuppressDependent(true);
    holder.innerHTML = `
      <div class="sandbox-banner" style="margin-top:0.6rem">Sandbox evaluation — citation withdrawn. Sandbox reference <strong>${escUser(snap)}</strong>.${snapNote}</div>
      <div class="empty-state" style="margin-top:0.6rem">
        <strong>In this graph, the link between the two records is now absent.</strong><br><br>
        The participation question and the call script are hidden, because they only existed through that link. Were this the real state of the evidence, there would be no dependency — each study team would be asked independently, starting from nothing.<br><br>
        This is a challenge to this graph's citation, not to ClinicalTrials.gov — the registry records themselves are unchanged.
      </div>
      <button class="chip big" id="fc-undo-challenge" style="margin-top:0.6rem">Undo the challenge — restore the citation</button>`;
    announce("Link absent in sandbox — dependent question and script hidden");
    return;
  }

  // outcome (b): asserted but no cited support — unverified, neither absent nor verified
  fcSuppressDependent(true);
  holder.innerHTML = `
    <div class="sandbox-banner" style="margin-top:0.6rem">Sandbox evaluation — cited evidence withdrawn, assertion retained. Sandbox reference <strong>${escUser(snap)}</strong>.${snapNote}</div>
    <div class="empty-state" style="margin-top:0.6rem">
      <strong>The link is still asserted — but nothing cited supports it now.</strong><br><br>
      That is neither verification nor absence: it is an unverified claim. The participation question and call script are hidden because no actionable claim may rest on an empty support list — but the link is not gone either, and this page does not say it is. Were this the real state of the evidence, the honest move would be to ask the study team what verifies the requirement.<br><br>
      This is a challenge to this graph's citation, not to ClinicalTrials.gov — the registry records themselves are unchanged.
    </div>
    <button class="chip big" id="fc-undo-challenge" style="margin-top:0.6rem">Undo the challenge — restore the citation</button>`;
  announce("Asserted but unsupported — dependent question and script hidden");
}


/* ---------- First Call — question-first redesign ---------- */
// verified examples merely prefill the same input — one data-driven path for everything
document.addEventListener("click", (e) => {
  const fill = e.target.closest("[data-nct-fill]");
  if (!fill) return;
  $("unseen-nct").value = fill.dataset.nctFill;
  $("unseen-nct").focus();
});

let fcAnswer = null;

let fcSubmitInflight = false;
$("fc-go").addEventListener("click", () => {
  if (fcSubmitInflight) return;  // one logical submission in flight — rapid re-clicks are duplicates, not new intent
  fcSubmitInflight = true;
  $("fc-go").setAttribute("aria-busy", "true");
  fcAnswer = null;
  fcLinkChallenged = false;
  fcChallengeSeq++;
  fcLookupSeq++;  // invalidate any in-flight lookup FIRST — a stale response must never
  // overwrite whatever this submission concludes, valid or invalid
  // per-study reset, BEFORE validation: withdrawals belong to the study they were made on,
  // the challenge view belongs to the lookup that made it — a new submission, valid or not,
  // inherits neither. a leftover Undo must never look up the prior study behind a malformed id.
  window.__fcWithdrawnEvidence = [];
  window.__fcWithdrawnAssertions = [];
  window.__fcCurrentNct = null;
  window.__fcPrereq = null;
  window.__fcQuestionBasis = null;
  window.__fcTargetNct = null;
  window.__fcChallengeInFlight = false;
  window.__fcChallengeLockSeq = 0;
  const staleChallenge = document.getElementById("fc-challenge-view");
  if (staleChallenge) staleChallenge.remove();
  fcSuppressDependent(false);
  // the arbitrary id input is the primary path — examples merely prefill it.
  // the id must be EXACTLY NCT + 8 digits, or the canonical clinicaltrials.gov study URL/host path —
  // never silently corrected: a mistyped NCT071057099 is a different trial than NCT07105709,
  // and guessing which one the family means is how people call the wrong team.
  let id = null;
  {
    const raw = ($("unseen-nct").value || "").trim();
    // Match case-insensitively only to recognize the identifier shape, then preserve the
    // visitor's exact case in the backend request. The backend canonicalizes NCT ids and
    // returns canonicalization_disclosed; correcting case here would hide that disclosure.
    const urlm = raw.match(/^(?:https?:\/\/)?(?:www\.)?clinicaltrials\.gov\/(?:study|ct2\/show)\/(nct\d{8})(?:\/?(?:[?#][^\s]*)?)?$/i);
    if (urlm) {
      id = urlm[1];
    } else if (/^nct\d{8}$/i.test(raw)) {
      id = raw;
    } else {
      id = null;  // rejected below — never partially matched into a real but wrong trial id
    }
  }
  if (!id || !/^nct\d{8}$/i.test(id)) {
    const out = $("fc-results");
    out.hidden = false;
    out.innerHTML = `<div class="empty-state">
      <strong>That doesn't look like an exact registry id.</strong><br>
      Registry numbers are exactly NCT followed by 8 digits — paste the full id or the clinicaltrials.gov study link.
      Nothing was looked up, and nothing was guessed: a mistyped id can be a different real trial.
    </div>`;
    announce("That doesn't look like an exact registry number — nothing looked up");
    fcSubmitInflight = false;
    $("fc-go").removeAttribute("aria-busy");
    return;
  }
  window.__fcCurrentNct = id;
  const lookupDone = renderFcLookup(id);
  // restore the submit control exactly when this logical submission settles — success,
  // honest failure, or unreachable all land here; a stale-sequence early return settles too
  Promise.resolve(lookupDone).finally(() => {
    fcSubmitInflight = false;
    $("fc-go").removeAttribute("aria-busy");
  });
  // same focus discipline as recut: the question/result reaches the first viewport without losing the controls
  setTimeout(() => {
    const res = $("fc-results");
    if (!res || res.hidden) return;
    const top = res.getBoundingClientRect().top + window.scrollY - 8;
    window.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
  }, 480);
});

let fcLookupSeq = 0;

// ============ FIRST CALL — ONE DATA-DRIVEN PATH ============
// Every study, verified example or freshly pasted, runs this exact path:
// ask the engine what it can verify -> render ONLY what verifies -> nothing hardcoded,
// nothing fixture-shaped, no fallback when the backend is gone. The two documented
// examples are shortcuts that paste their registry id into this same path.
function fcComposerBlock(resp) {
  const comp = resp && resp.answer_composer && resp.answer_composer.status === "generated" ? resp.answer_composer : null;
  if (!comp || !comp.text) return "";
  return `<div class="composed-answer"><p class="diffbar" style="margin-top:0">Witness answer — composed on the server from the verified record</p><p>${escUser(comp.text)}</p><p class="src">composition model: ${escUser(comp.model || "server composer")} · exact registry receipts remain the proof.</p></div>`;
}

async function renderFcLookup(id) {
  const out = $("fc-results");
  out.hidden = false;
  out.innerHTML = `<div class="empty-state"><strong>Checking ${id} against the registry graph…</strong></div>`;
  const seq = ++fcLookupSeq;
  coldNoteAfter(out, () => seq === fcLookupSeq && out.innerHTML.includes("against the registry graph"), 8);
  let resp = null, failed = null;
  try {
    resp = await fetch(`${window.API_BASE}/v1/firstcall/prerequisites`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nct_id: id }),
    }).then((r) => r.json());
  } catch (e) { failed = "unreachable"; }
  if (seq !== fcLookupSeq) return;  // stale — visitor moved on
  if (failed || !resp) {
    out.innerHTML = `<div class="empty-state">
      <strong>The verification service is unreachable right now.</strong><br>
      Nothing is assumed and nothing is filled in. The checkable record is at
      <a href="https://clinicaltrials.gov/study/${id}" target="_blank" rel="noopener">clinicaltrials.gov/study/${id}</a>.
      <p class="src">No fallback: this page never answers from memory when the engine cannot be asked.</p>
    </div>`;
    announce("Verification unreachable — nothing assumed");
    return;
  }
  window.__fcPrereq = resp;
  // hardened failure classes (server-side classification): each renders distinctly and honestly —
  // a failed lookup NEVER implies absence; a 404 is the registry's own answer, not ours.
  if (resp.failure_class && !(resp.prerequisites || []).length) {
    const fc = resp.failure_class;
    const link = `<a href="https://clinicaltrials.gov/study/${id}" target="_blank" rel="noopener">clinicaltrials.gov/study/${id}</a>`;
    const copy = {
      invalid_id: [`<strong>${id} is not a valid registry id — the registry itself rejected it as malformed.</strong>`,
        `This says nothing about any trial: the id does not parse, so no lookup was even possible. Check the digits and try again.`],
      not_found: [`<strong>The registry answered: no record exists under ${id}.</strong>`,
        `That is the registry's own answer — a checked negative about the record, not a guess. Retrying will not change it. You can check directly: ${link}.`],
      unavailable: [`<strong>The registry could not be reached just now — nothing is known either way.</strong>`,
        `A failed lookup is never evidence of absence: the record may exist and we could not check. Try again in a moment; nothing is assumed.`],
      unparseable_response: [`<strong>The registry answered, but in a form the engine cannot read.</strong>`,
        `We cannot tell whether the record is absent or the registry's format changed — an honest unknown about the lookup itself. Nothing is assumed; the record may be checkable directly: ${link}.`],
    }[fc] || [`<strong>The lookup did not complete.</strong>`, `Nothing is assumed either way.`];
    out.innerHTML = `<div class="empty-state">${copy[0]}<br>${copy[1]}
      <p class="src">lookup class: ${escUser(fc)}${resp.retryable ? " · retryable — worth trying again" : " · not retryable — the answer is final"}</p>
    </div>`;
    announce("Registry lookup: " + fc);
    return;
  }
  // registry-fetch fallback: nothing in the graph — the backend may offer live registry ingestion
  if ((!resp || resp.status !== "ok" || !(resp.prerequisites || []).length) && resp && resp.status !== "failed") {
    try {
      const reg = await fetch(`${window.API_BASE}/v1/firstcall/registry/${id}`).then((r) => r.ok ? r.json() : null);
      if (seq !== fcLookupSeq) return;
      if (reg && reg.status === "ok" && (reg.prerequisites || []).length) {
        resp = reg;  // ingested live from the registry — provenance carried in the response
        window.__fcPrereq = resp;
      } else if (reg && !(reg.prerequisites || []).length && (
        reg.ingested === true || reg.status === "ingested" || reg.status === "known"
        || ((reg.provenance === "live-registry-fetch" || reg.provenance === "known") && reg.status === "empty")
      )) {
        // fetched live and genuinely nothing to extract — a stronger honest empty than not-in-catalog
        // honesty rule (chain review): absence of a detected clause is NEVER a negative.
        // only an explicit negation in the source text, quoted exactly, earns "negative" —
        // and this extraction produces no such artifact, so this is an unknown, plainly labeled.
        const neg = (reg.negations || []).find((n) => n.quote && n.predicate === "REQUIRES_COMPLETION_OF");
        if (neg) {
          out.innerHTML = `<div class="empty-state">
            <strong>${id} — the record explicitly negates a prior-completion requirement.</strong><br>
            Exact text: "${escUser(neg.quote)}" — a backed negative, not an inference.
            <p class="src">source: clinicaltrials.gov/api/v2/studies/${id}, retrieved and extracted just now.</p>
          </div>`;
          announce("Explicit negation in the record");
          return;
        }
        // fetch-date honesty: freshly-ingested is distinguished from already-in-catalog, with the
        // actual retrieval date when the record carries it — never 'just retrieved' for a cached study
        const fresh = reg.ingested === true || reg.status === "ingested" || reg.provenance === "live-registry-fetch"
          || !!(resp && resp.registry_freshness && resp.registry_freshness.live_fetch_performed)
          || !!(reg && reg.registry_freshness && reg.registry_freshness.live_fetch_performed);
        const when = reg.fetched_at ? ` on ${reg.fetched_at}` : "";
        const freshnessRule = (resp && resp.registry_freshness && resp.registry_freshness.display_rule)
          || (reg && reg.registry_freshness && reg.registry_freshness.display_rule) || null;
        const provenanceLine = freshnessRule
          ? `${freshnessRule} — extracted by the engine`
          : (fresh
            ? `retrieved live from the registry${when || " just now"} and extracted by the engine`
            : `already in this catalog — retrieved from the registry${when} when first ingested`);
        const liveWord = fresh ? "was checked against the live ClinicalTrials.gov record" : `was checked against its ClinicalTrials.gov record as retrieved${when || " earlier"} — a cached check, not a live one`;
        const unknownTitle = resp.study_title ? `<p style="font-size:0.92rem; color:var(--fc-ink-soft, #52707a); margin:0.3rem 0 0"><em>${escUser(resp.study_title)}</em></p>` : "";
        const retrievedLine = resp.source_retrieved ? ` · record retrieved ${String(resp.source_retrieved).slice(0, 10)}` : (when ? ` · record retrieved${when}` : "");
        const fcCompEmpty = resp && resp.answer_composer && resp.answer_composer.status === "generated" ? resp.answer_composer : null;
        const neutralQ = (fcCompEmpty && fcCompEmpty.opening_question) || `Does ${id} require taking part in or completing an earlier study, and where should I check exactly what is required?`;
        out.innerHTML = `<div class="empty-state">
          ${fcComposerBlock(resp)}
          <strong>${id} ${liveWord} — and no prerequisite link was detected in it.</strong><br>
          ${unknownTitle}
          That is an <strong>unknown</strong>, not a negative: the extraction may miss phrasings it does not know, so absence of a detected clause is not evidence of absence. The record itself is the source of truth.
          <div class="question-box" id="fc-question-text" style="margin-top:0.6rem">“${escUser(neutralQ)}”</div>
          <button class="chip" id="fc-copy-question" style="margin:0.35rem 0 0.2rem">Copy the question</button><span class="src" id="fc-copy-note" style="font-size:10px; margin-left:0.4rem"></span>
          <p class="src">source: <a href="https://clinicaltrials.gov/study/${id}" target="_blank" rel="noopener">clinicaltrials.gov/study/${id}</a>${escUser(retrievedLine)} — ${escUser(provenanceLine)}; eligibility questions remain with the study team.</p>
        </div>`;
        const cp2 = document.getElementById("fc-copy-question");
        if (cp2) cp2.addEventListener("click", async () => {
          const note = document.getElementById("fc-copy-note");
          try {
            await navigator.clipboard.writeText(neutralQ);
            if (note) note.textContent = "copied — paste it anywhere";
          } catch (e) {
            const box = document.getElementById("fc-question-text");
            if (box && window.getSelection) {
              const range = document.createRange();
              range.selectNodeContents(box);
              const sel = window.getSelection();
              sel.removeAllRanges(); sel.addRange(range);
              if (note) note.textContent = "clipboard unavailable here — the question is selected; copy it with your browser";
            }
          }
        });
        announce(fresh
          ? "Live registry check — no prerequisite link detected; an unknown, not a negative"
          : `Cached registry check from${when || " an earlier retrieval"} — no prerequisite link detected; an unknown, not a negative`);
        return;
      }
    } catch (e) { /* endpoint absent or unreachable — fall through to honest unknown */ }
  }
  const prereqs = (resp && resp.prerequisites) || [];
  const edges = classifyFcEdges(prereqs);
  const verifiedEdges = edges.filter((e) => e.verified);
  const complexEdges = edges.filter((e) => e.complex);
  if (!verifiedEdges.length && complexEdges.length) {
    const ce = complexEdges[0];
    const linkFor2 = (n) => /^nct\d{8}$/i.test(String(n || "")) ? `<a href="https://clinicaltrials.gov/study/${n}" target="_blank" rel="noopener">${escUser(n)}</a>` : escUser(n || "unknown target");
    out.innerHTML = `<div class="empty-state">
      ${fcComposerBlock(resp)}
      <strong>${id} links to ${linkFor2(ce.target)} — but the wording is complex, and this page will not simplify it.</strong><br>
      The exact clause in the registry record:
      <div class="passage" style="margin:0.6rem 0">“${escUser(ce.sup.quote)}”</div>
      It appears to require something about the earlier study — but parts of the clause are conditional, so the words do not settle what it means on their own. What it means for any person is a question for the study team, not for this page.
      <p class="src">A suggested question, verbatim: "I'm calling about study ${id}. Its record mentions study ${escUser(ce.target)} in the entry criteria — can you tell me exactly what is required about that study, and how it is confirmed?" · verified offsets [${escUser(ce.sup.start_offset)}:${escUser(ce.sup.end_offset)}) · check the record yourself: ${linkFor2(id)}</p>
    </div>`;
    announce("Complex clause — exact text shown, question suggested, nothing simplified");
    return;
  }
  if (!verifiedEdges.length) {
    out.innerHTML = `<div class="empty-state">
      ${fcComposerBlock(resp)}
      <strong>${id} — no verified prerequisite link in this catalog.</strong><br>
      ${edges.length ? "The engine found possible links but none with cited positive support — they are reported as unverified, never treated as requirements." : "The engine holds no verified record for it — an honest unknown, not a negative."}
      The checkable record is always at <a href="https://clinicaltrials.gov/study/${id}" target="_blank" rel="noopener">clinicaltrials.gov/study/${id}</a>.
      ${edges.length ? `<div style="margin-top:0.6rem">${edges.map((e) => {
        const safeTarget = /^nct\d{8}$/i.test(String(e.target || ""))
          ? `<a href="https://clinicaltrials.gov/study/${e.target}" target="_blank" rel="noopener">${escUser(e.target)}</a>`
          : escUser(e.target || "unknown target");
        return `<p class="src">possible link to ${safeTarget} — <strong>not verified</strong> (${escUser(e.polarity)}); never a requirement until verified</p>`;
      }).join("")}</div>` : ""}
      <p class="src">engine status: ${escUser(resp.status)} — absence is reported, never assumed either way.</p>
    </div>`;
    announce("No verified record — honest unknown");
    return;
  }
  renderFcJourney(id, verifiedEdges, edges, resp);
}


// every question/citation/script word derives from the typed predicate — never inferred.
// REQUIRES_COMPLETION_OF -> completion wording; REQUIRES_PRIOR_PARTICIPATION_IN -> participation.
function predWording(pred) {
  if (pred === "REQUIRES_PRIOR_PARTICIPATION_IN") {
    return {
      questionVerb: "taken part in",
      question: "Did the person joining <strong>take part in the earlier study</strong>?",
      criterion: "taking part in it",
      criterionNoun: "participation",
      stateStarted: "Started, but did not finish",
      stateCompleted: "Took part in it",
      confirmHow: "how participation is confirmed",
      chipLegend: "Participation state for the earlier study",
      notTheSame: "Being enrolled elsewhere is not the same as taking part in this study — check the exact clause below for what counts.",
      linkNoun: "participation requirement",
    };
  }
  if (pred === "REQUIRES_COMPLETION_OF") {
    return {
      questionVerb: "completed",
      question: "Did the person joining <strong>complete the earlier study</strong>?",
      criterion: "completion of it",
      criterionNoun: "completion",
      stateStarted: "Started, but did not complete",
      stateCompleted: "Completed it",
      confirmHow: "how completion is confirmed",
      chipLegend: "Completion state for the earlier study",
      notTheSame: "Being enrolled is not the same as completing the required period.",
      linkNoun: "completion requirement",
    };
  }
  // unknown predicate: never infer completion or participation — the exact clause is
  // the only honest rendering, and the question defers to it verbatim.
  return {
    questionVerb: "met the requirement in",
    question: "The registry text ties this study to an earlier one in words this page will not simplify — read the exact clause below and ask the study team what it means.",
    criterion: "the exact condition quoted below",
    criterionNoun: "prior-study condition",
    stateStarted: "Partially or unclear",
    stateCompleted: "Yes, as the clause states",
    confirmHow: "how this is confirmed",
    chipLegend: "Prior-study condition for the earlier study",
    notTheSame: "Only the exact clause below says what counts — nothing else is asserted here.",
    linkNoun: "prior-study requirement",
  };
}


// Specific qualifiers in the verbatim clause (vaccinated/enrolled/treated/received) are more
// specific than generic participation — the prompt, choices and call script must preserve them
// or defer to the verbatim clause. Never collapse them into "participated".
function predicateIsCompletion(p) { return p === "REQUIRES_COMPLETION_OF"; }
function clauseQualifier(quote) {
  const q = (quote || "").toLowerCase();
  if (/\bvaccinated\b/.test(q)) return { verb: "been vaccinated", specific: true };
  if (/\benrolled\b/.test(q)) return { verb: "been enrolled", specific: true };
  if (/\btreated\b/.test(q)) return { verb: "been treated", specific: true };
  if (/\breceived\b/.test(q)) return { verb: "received the intervention described", specific: true };
  if (/\bparticipated\b/.test(q)) return { verb: "taken part", specific: false };
  return { verb: null, specific: false };
}

// The verified journey — question first, answer in-tab, read-aloud script, exact evidence.
// Everything below is derived from the verified edges; titles come from the registry only
// when the engine surfaces them — NCT ids are always accurate links.
function renderFcJourney(nctId, verifiedEdges, allEdges, resp) {
  nctId = (resp && resp.nct_id) || nctId;
  const out = $("fc-results");
  const primary = verifiedEdges[0];
  const W = predWording((primary.p || {}).predicate);
  window.__fcTargetNct = primary.target;   // challenge logic targets exactly what verified
  // the exact basis the visible question/script was built from — after a challenge, a surviving
  // edge that differs in predicate, scope, or quoted words makes the rendered script STALE;
  // it must be rebuilt or suppressed, never left standing on mismatched evidence
  window.__fcQuestionBasis = {
    target: primary.target,
    predicate: (primary.p || {}).predicate || null,
    scope: (primary.sup && primary.sup.completion_scope) || (primary.p || {}).completion_scope || null,
    quote: (primary.sup && primary.sup.quote) || null,
  };
  const linkFor = (n) => /^nct\d{8}$/i.test(String(n || "")) ? `<a href="https://clinicaltrials.gov/study/${n}" target="_blank" rel="noopener">${escUser(n)}</a>` : escUser(n || "unknown target");
  const others = verifiedEdges.slice(1);
  const retrievalDate = (resp && resp.source_retrieved) || (primary.sup && (primary.sup.retrieved_at || primary.sup.retrieval_date)) || null;
  const studyTitle = (resp && resp.study_title) || (resp && resp.title) || null;
  const sourceUrl = (resp && resp.source_url) || null;
  const qual = clauseQualifier(primary.sup && primary.sup.quote);
  const participation = (primary.p || {}).predicate === "REQUIRES_PRIOR_PARTICIPATION_IN";
  const completion = (primary.p || {}).predicate === "REQUIRES_COMPLETION_OF";
  // exact scope from the ENGINE, per-edge — never regexed from the quote. 'the Treatment Period'
  // is NOT the whole study; absent scope defers to the verbatim clause rather than inflating.
  // per-support scope is authoritative — when assertions merge, the edge-level scope can be
  // the wrong row's. the support row that actually carries the citation owns its scope.
  const completionScope = (primary.sup && primary.sup.completion_scope) || (primary.p || {}).completion_scope || null;
  // when the clause is more specific than generic participation, the question preserves the
  // qualifier verbatim rather than collapsing it — and defers interpretation to the study team.
  const questionText = participation && qual.specific
    ? `Has the person joining <strong>${escUser(qual.verb)} in the earlier study</strong> — exactly as the registry words below describe?`
    : completion && completionScope
      ? `Did the person joining <strong>complete ${escUser(completionScope)} of the earlier study</strong> — exactly as the registry words below describe?`
      : completion && !completionScope
        ? `The registry ties this study to an earlier one with a completion requirement whose exact scope the record does not settle — read the exact clause below; what counts is a question for the study team.`
        : W.question;
  const fcComposer = resp && resp.answer_composer && resp.answer_composer.status === "generated" ? resp.answer_composer : null;
  const questionHtml = fcComposer && fcComposer.opening_question ? escUser(fcComposer.opening_question) : questionText;
  const escHtml = (t) => String(t == null ? "" : t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
  const canonicalizationNote = resp && resp.canonicalization_disclosed
    ? `<p class="src" style="margin:0 0 0.45rem">${escHtml(resp.canonicalization_disclosed)}</p>`
    : "";
  out.innerHTML = `
    <div class="card">
      <h2 style="margin-top:0">One question first</h2>
      ${canonicalizationNote}
      ${fcComposer && fcComposer.text ? `<div class="composed-answer"><p class="diffbar" style="margin-top:0">Witness answer — composed on the server from the verified record</p><p>${escUser(fcComposer.text)}</p><p class="src">composition model: ${escUser(fcComposer.model || "server composer")} · exact registry receipts below remain the proof.</p></div>` : ""}
      <p style="font-size:1.2rem; line-height:1.55; font-weight:500">${questionHtml}</p>
      <div class="passage" style="margin:0.5rem 0 0.6rem">“${escUser(primary.sup.quote)}”
        <div class="src">the exact words in ${escUser(nctId)}'s entry criteria${retrievalDate ? ` · retrieved from the registry on ${escUser(String(retrievalDate).slice(0, 10))}` : ""}${safeHttpUrl(sourceUrl) ? ` · <a href="${escUser(safeHttpUrl(sourceUrl))}" target="_blank" rel="noopener">the source record</a>` : ""}</div>
      </div>
      ${participation && qual.specific ? `<p class="src" style="margin:0 0 0.4rem">The clause is more specific than simply taking part — what the exact words mean for any person is a question for the study team, and the read-aloud question below quotes them verbatim.</p>` : ""}
      ${studyTitle ? `<p style="font-size:0.92rem; color:var(--fc-ink-soft, #52707a); margin:0.2rem 0 0.4rem"><em>${escUser(studyTitle)}</em></p>` : ""}
      <p style="font-size:0.95rem; color:var(--fc-ink-soft, #52707a); margin-top:0.1rem">The earlier study is ${linkFor(primary.target)}. Both records can be checked any time at clinicaltrials.gov.</p>
      <div role="group" aria-label="${W.chipLegend}" class="ansgrid">
        <button class="chip big" data-ans="never">${participation ? "No — never" : (predicateIsCompletion((primary.p || {}).predicate) ? "Never took part" : "No — does not meet it")}</button>
        ${participation ? "" : `<button class="chip big" data-ans="started">${W.stateStarted}</button>`}
        <button class="chip big" data-ans="completed">${participation ? (qual.specific ? `Yes — ${escUser(qual.verb)}, as described` : "Yes — took part in it") : completion && completionScope ? `Yes — completed ${escUser(completionScope)}` : W.stateCompleted}</button>
        <button class="chip big" data-ans="unsure">Not sure</button>
      </div>
      <p class="src">Your answer never leaves this browser tab. Not stored, not sent — anywhere.</p>
    </div>
    <div id="fc-answer"></div>
    <div id="fc-evidence" hidden>
      <h2>Where this comes from</h2>
      <p class="dated">Verified live against the graph just now${retrievalDate ? `; the underlying registry text was retrieved ${escUser(retrievalDate)}` : ""}. The registry may have changed since — anything we cannot verify is marked unknown, never filled in.${resp && resp.registry_freshness ? ` <span class="src">registry freshness: <strong>${escUser(resp.registry_freshness.display_rule)}</strong>${resp.registry_freshness.ingested_at ? ` · in this catalog since ${escUser(resp.registry_freshness.ingested_at)}` : ""}${resp.registry_freshness.fetched_at ? ` · live-fetched ${escUser(resp.registry_freshness.fetched_at)}` : ""}</span>` : ""}</p>
      ${verifiedEdges.map((e) => {
        const rows = (e.supports && e.supports.length ? e.supports : (e.sup ? [e.sup] : []));
        return `
      <div class="card">
        <p style="font-size:0.95rem; margin:0"><strong>The exact ${rows.length === 1 ? "line" : rows.length + " lines"} that link${rows.length === 1 ? "s" : ""} ${escUser(nctId)} to ${linkFor(e.target)}</strong></p>
        <details open><summary>the cited registry text — ${rows.length === 1 ? "one citation" : rows.length + " citations, each independently challengeable"}</summary>
          ${rows.map((supRow, ri) => {
            const evId = supRow.evidence_id || supRow.id || "";
            const rowScope = supRow.completion_scope || null;
            return `<div class="passage" style="margin:0.5rem 0 0.2rem">“${escUser(supRow.quote)}”
              <div class="src">from ${escUser(nctId)}'s entry criteria on ClinicalTrials.gov · verified offsets [${escUser(supRow.start_offset)}:${escUser(supRow.end_offset)})${rowScope ? ` · scope: ${escUser(rowScope)}` : ""}${supRow.source_version ? ` · ${escUser(supRow.source_version)}` : ""}</div>
            </div>
            <button class="chip challenge-btn" data-fc-kind="evidence" data-assertion="${escUser(e.p.assertion_id || "")}" data-evidence="${escUser(evId)}" data-target="${escUser(e.target || "")}" style="font-size:var(--t-caption);min-height:44px;padding:0.45rem 0.9rem">What if this exact citation did not hold?</button>`;
          }).join("")}
          <p class="src" style="margin-top:0.5rem">${(() => {
            const qq = clauseQualifier(e.sup && e.sup.quote);
            if ((e.p || {}).predicate === "REQUIRES_PRIOR_PARTICIPATION_IN" && qq.specific) {
              return `Taking part in some other study is not the same as having ${escUser(qq.verb)} in this one — check the exact clause above for what counts.`;
            }
            return predWording((e.p || {}).predicate).notTheSame;
          })()}</p>
          ${e.p.assertion_id ? `<button class="chip challenge-btn" data-fc-kind="assertion" data-assertion="${escUser(e.p.assertion_id)}" data-evidence="" data-target="${escUser(e.target || "")}" style="font-size:var(--t-caption);min-height:44px;padding:0.45rem 0.9rem">What if the whole requirement — every citation of it — did not hold?</button>` : ""}
        </details>
      </div>`;
      }).join("")}
      ${others.length ? `<p class="src">Additional verified requirements also link this study to: ${others.map((e) => `${linkFor(e.target)} (${predWording((e.p || {}).predicate).linkNoun})`).join(", ")} — each stands on its own cited line.</p>` : ""}
      ${allEdges.filter((e) => !e.verified).map((e) => `<p class="src">a possible link to ${linkFor(e.target || "")} was found but is <strong>not verified</strong> (${escUser(e.polarity)}) — never treated as a requirement.</p>`).join("")}
    </div>`;
  out.querySelectorAll("[data-ans]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const prev = fcAnswer;
      fcAnswer = btn.dataset.ans;
      renderFcJourneyAnswer(prev, nctId, primary.target, (primary.p || {}).predicate, primary.sup && primary.sup.quote, (primary.sup && primary.sup.completion_scope) || (primary.p || {}).completion_scope || null);
    })
  );
  announce("Verified record rendered — one question first");
}

// Read-aloud script derived from the actual ids — never medical advice, always the team's call.
function renderFcJourneyAnswer(prev, nctId, targetNct, predicate, quote, completionScope) {
  const el = document.querySelector("#fc-answer");
  document.querySelector("#fc-evidence").hidden = false;
  const changed = prev && prev !== fcAnswer;
  const W = predWording(predicate);
  const participation = predicate === "REQUIRES_PRIOR_PARTICIPATION_IN";
  const qual = clauseQualifier(quote);
  const specificPart = participation && qual.specific;
  const completion = predicate === "REQUIRES_COMPLETION_OF";
  const neutral = !participation && !completion;
  const stateWords = {
    never: specificPart ? `has not ${qual.verb} in it` : neutral ? "does not meet it, as far as we know" : "never took part in it",
    started: participation ? "started it but did not finish" : completion ? (completionScope ? `started but did not complete ${completionScope}` : "started but did not finish the requirement quoted above") : "partially or unclearly meets it",
    completed: specificPart ? `has ${qual.verb} in it, as the clause describes` : participation ? "took part in it" : completion ? (completionScope ? `completed ${completionScope} of it` : "met the requirement quoted above") : "meets it exactly as the clause states",
    unsure: specificPart ? `may have ${qual.verb} — we're not sure` : neutral ? "may meet it — we're not sure" : participation ? "may have taken part, but we're not sure" : "may have taken part, but we're not sure of the completion status",
  }[fcAnswer];
  // the first contact is always the follow-on study's own team — never the earlier trial's team,
  // which cannot answer for this study's eligibility (and may itself be terminated)
  const which = "the follow-on study";
  const knownCompletion = predicate === "REQUIRES_COMPLETION_OF";
  const criterionPhrase = participation
    ? (qual.specific
        ? `a prior-study condition involving study ${targetNct} — the exact registry words are: "${quote || ""}"`
        : `taking part in study ${targetNct}`)
    : knownCompletion
      ? `completing study ${targetNct}`
      : `a prior-study condition involving study ${targetNct} — the exact registry words are: "${quote || ""}"`;
  // scope exactness from the ENGINE's per-edge completion_scope — never regexed. a scoped
  // requirement ('the Treatment Period') is NOT completion of the whole study: the question carries
  // the scope's own words. when the engine reports no scope the question defers to the verbatim
  // clause entirely — never implying all doses, the whole trial, or eligibility either way.
  const confirmHow = specificPart ? "how that is confirmed in your records" : W.confirmHow;
  let q = completion && completionScope
    ? `I'm calling about study ${nctId}. Its registry record says completing ${completionScope} of study ${targetNct} is part of the entry criteria — the exact words are: "${quote || ""}". What counts as completing ${completionScope} in ${targetNct}, and how can the team confirm it? The person hoping to join ${stateWords}.`
    : completion && !completionScope
      ? `I'm calling about study ${nctId}. Its registry record mentions a completion requirement tied to study ${targetNct} — the exact words are: "${quote || ""}". What exactly counts toward that requirement, and how can the team confirm it? The person hoping to join ${stateWords}.`
      : `I'm calling about study ${nctId}. Its registry record says ${criterionPhrase} is part of the entry criteria. The person hoping to join ${stateWords}. Can you tell me what that means for whether they can join — and ${confirmHow}?`;
  const fcComposer = window.__fcPrereq && window.__fcPrereq.answer_composer && window.__fcPrereq.answer_composer.status === "generated"
    ? window.__fcPrereq.answer_composer : null;
  if (fcComposer && fcComposer.answer_scripts && typeof fcComposer.answer_scripts[fcAnswer] === "string") {
    q = fcComposer.answer_scripts[fcAnswer];
  }
  el.innerHTML = `
    ${changed ? `<p class="diffbar">Your answer changed — the question below updated. Nothing else was settled.</p>` : ""}
    <div class="question-box" id="fc-question-text">“${escUser(q)}”</div>
    <button class="chip" id="fc-copy-question" style="margin:0.35rem 0 0.2rem">Copy the question</button><span class="src" id="fc-copy-note" style="font-size:10px; margin-left:0.4rem"></span>
    <p class="copyline">Read this aloud when you call. The first team to contact is ${which}'s team — contact details, where the registry lists any, are on the study's own page at clinicaltrials.gov; some records list none. Nothing is sent automatically.</p>
    ${fcAnswer === "started" ? `<p class="pending"><strong>Started but did not finish is not the same as never participating</strong> — and this page cannot say what it means for the follow-on study. Only the study team can. That is exactly what the question above asks.</p>` : ""}
    ${fcAnswer === "unsure" ? `<p class="pending"><strong>Not knowing is not evidence either way</strong> — it does not mean the person failed the requirement, and it does not count as meeting it. The question above asks how to confirm, nothing more.</p>` : ""}
    <p class="pending">Still pending no matter what you answered: every other eligibility requirement, the site's current availability, and the study team's own screening decision. Meeting the earlier-study requirement does not mean eligibility — and this page gives no eligibility verdict, ever.</p>`;
  announce("Question ready to read aloud");
  el.scrollIntoView({ behavior: "instant", block: "nearest" });
  const cp = document.getElementById("fc-copy-question");
  if (cp) cp.addEventListener("click", async () => {
    const note = document.getElementById("fc-copy-note");
    try {
      // copy exactly what the visitor reads on screen — never a different string
      const disp = document.getElementById("fc-question-text");
      await navigator.clipboard.writeText(disp && disp.textContent ? disp.textContent.trim() : q);
      if (note) note.textContent = "copied — paste it anywhere";
    } catch (e) {
      // clipboard API unavailable (insecure context or permission) — select the text instead, honestly stated
      const box = document.getElementById("fc-question-text");
      if (box && window.getSelection) {
        const range = document.createRange();
        range.selectNodeContents(box);
        const sel = window.getSelection();
        sel.removeAllRanges(); sel.addRange(range);
        if (note) note.textContent = "clipboard unavailable here — the question is selected; copy it with your browser";
      }
    }
  });
}

