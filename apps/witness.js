/* Witness developer surface — the interactive demo. every step engine-real:
   server-side extraction, sandbox overlay evaluation, zero client-computed answers. */
(function () {
  const $ = (id) => document.getElementById(id);
  // resolution is shared in config.js — same-origin default, never a hardcoded port. null means
  // explicitly unconfigured; every surface reports that honestly instead of guessing a host.
  const resolved = window.witnessResolveApiBase ? window.witnessResolveApiBase() : (window.WITNESS_API_BASE || "");
  const apiBase = (resolved === null ? "http://unconfigured.invalid" : resolved).replace(/\/$/, "");
  const state = { sources: [], facts: [], selection: [], answer: null, editedIdx: null };

  async function post(path, body) {
    let r;
    try {
      r = await fetch(apiBase + path, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
    } catch (e) {
      return { status: "failed", errors: [{ code: "unreachable", message: "engine API unreachable: " + (e && e.message ? e.message : "network error") }] };
    }
    if (!r.ok) {
      return { status: "failed", errors: [{ code: "http_" + r.status, message: "engine API returned HTTP " + r.status }] };
    }
    try {
      return await r.json();
    } catch (e) {
      return { status: "failed", errors: [{ code: "bad_json", message: "engine API returned a non-JSON response" }] };
    }
  }

  function respFailed(resp) {
    // fail closed: anything but a clean ok/empty with zero errors is an engine failure,
    // never an honest empty. partial/clarify/failed/malformed all land here.
    if (!resp || typeof resp !== "object") return true;
    if (resp.status !== "ok" && resp.status !== "empty") return true;
    if (Array.isArray(resp.errors) && resp.errors.length) return true;
    if (!Array.isArray(resp.matches)) return true;
    return false;
  }

  function esc(s) { return (s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;"); }

  // cold-start honesty: if the engine is waking (Render free tier sleeps when idle), the first
  // call can take up to a minute. say so after 5s rather than let the page look broken.
  function coldStartNotice(el, baseHtml) {
    el.innerHTML = baseHtml;
    const t = setTimeout(() => {
      if (el.querySelector(".cold-note")) return;
      const cur = el.innerHTML;
      if (!cur.includes("empty-state") && !cur.includes("Re-extracting")) return;
      el.innerHTML = cur + `<p class="src cold-note" style="margin-top:0.4rem">Still working — the demo engine sleeps when idle and this first answer can take up to a minute while it wakes. Nothing is stuck; there is no canned fallback to swap in.</p>`;
    }, 5000);
    return t;
  }

  $("extract-go").addEventListener("click", async () => {
    const out = $("demo-out");
    const srcs = [
      { title: $("src-a-title").value.trim() || "Source A", text: $("src-a").value.trim(), el: "src-a" },
      { title: $("src-b-title").value.trim() || "Source B", text: $("src-b").value.trim(), el: "src-b" },
    ].filter((s) => s.text.length >= 20);
    if (srcs.length < 2) {
      out.innerHTML = `<div class="empty-state answer-morph">Paste both sources — extraction needs real text, not a stub.</div>`;
      return;
    }
    coldStartNotice(out, `<div class="empty-state answer-morph">Extracting server-side…</div>`);
    let ingests;
    try {
      ingests = await Promise.all(srcs.map((s) => post("/v1/sandbox/ingest", { text: s.text, label: "visitor-sources", title: s.title })));
    } catch (e) {
      out.innerHTML = `<div class="empty-state answer-morph"><strong>The engine is unreachable.</strong> Nothing is extracted, nothing is assumed — the demo never falls back to canned output.</div>`;
      return;
    }
    state.sources = srcs;
    state.ingests = ingests;
    state.facts = ingests.flatMap((r, i) => (r.facts || []).map((f) => ({ ...f, srcIdx: i })));
    state.selection = [];
    state.withdrawn = [];   // new paste: every prior retraction/answer is invalid — never carried over
    state.answer = null;
    state.prevAnswer = null;
    state.backup = null;
    state.lastAnswered = false;
    state.impactHtml = "";
    renderExtraction();
    const bleed = $("graph-bleed");
    if (bleed) bleed.classList.add("on");
    const hint = $("graph-hint");
    if (hint) hint.style.display = "";
    if (window.WitGraph && $("evidence-graph")) {
      if (!$("evidence-graph").querySelector("svg")) window.WitGraph.mount($("evidence-graph"));
      window.WitGraph.build(state.facts);
      window.WitGraph.onEdgeClick = showReceipt;
      window.WitGraph.onNodeClick = showEntityReceipts;
    }
    spawnFloatCards();
    collapseInput();
    const gb = $("graph-bleed");
    if (gb && state.facts.length) gb.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  // once the game starts the form retires — the constellation is the screen.
  // a slim recap line is all that remains; one tap brings the form back.
  function collapseInput() {
    const iz = $("input-zone"), invite = $("invite");
    if (invite) invite.style.display = "none";
    if (iz) iz.hidden = true;
    let recap = $("input-recap");
    if (!recap) {
      recap = document.createElement("div");
      recap.id = "input-recap";
      recap.style.cssText = "text-align:center;margin:0.6rem 0 0;font-size:0.8rem;color:var(--soft);";
      const anchor = $("input-zone");
      if (anchor && anchor.parentNode) anchor.parentNode.insertBefore(recap, anchor);
    }
    const titles = (state.sources || []).map((s) => s.title).filter(Boolean);
    recap.innerHTML = "";
    const span = document.createElement("span");
    span.textContent = titles.length ? titles.join(" · ") + " — " : "";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "game-sub";
    btn.style.cssText = "background:none;border:none;cursor:pointer;font-size:0.8rem;";
    btn.textContent = "feed it different stories";
    btn.addEventListener("click", () => {
      recap.style.display = "none";
      const z = $("input-zone");
      if (z) { z.hidden = false; z.scrollIntoView({ behavior: "smooth", block: "center" }); }
    });
    recap.appendChild(span);
    recap.appendChild(btn);
    recap.style.display = "";
  }

  function nameOf(id) {
    // display names never leak the sandbox salt — it is structural isolation, not content
    return id.replace(/^(person|film):/, "").replace(/^sb-visitor-sources-/, "").replace(/^sb-/, "").replace(/^[0-9a-f]{6,} /, "").replace(/^[0-9a-f]{6,}-/, "").replace(/-film$/, "").replace(/[- ][0-9a-fA-F]{6,}$/, "").replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  }

  function renderExtraction() {
    const out = $("demo-out");
    if (!state.facts.length) {
      out.innerHTML = `<div class="empty-state answer-morph"><strong>No credits extracted.</strong> The extractor found no directed/wrote/starring lines in that text — reported honestly, never filled in. Try phrasing like “directed by …” or “starring …”.</div>`;
      return;
    }
    const perSrc = state.sources.map((s, i) => {
      const facts = state.facts.filter((f) => f.srcIdx === i);
      return `<p class="src" style="margin-top:0.3rem">${esc(s.title)} — <strong>${facts.length} credit${facts.length === 1 ? "" : "s"}</strong> extracted${facts.length ? "" : " — none found in this one"}</p>`;
    }).join("");
    out.innerHTML = perSrc + `
      <p class="stepnum" style="margin-top:1.4rem">now ask — tap exactly two people to connect</p>
      <p class="src" style="margin:0.2rem 0 0.4rem">after the answer renders, tap any credit card on the constellation — or the edge itself — to cut exactly that fact, and watch what falls. tap again to undo.</p>
      <div id="people-picks"></div>
      <div id="connect-out"></div>`;
    renderPeoplePicks();
  }

  function renderPeoplePicks() {
    const pp = $("people-picks");
    if (!pp) return;
    const people = [...new Set(state.facts.map((f) => f.from_id))];
    pp.innerHTML = people.map((p) => `<button class="chip" data-person="${p}" style="margin:0.2rem 0.25rem 0 0;${state.selection.includes(p) ? "background:#e5f3ee;" : ""}">${nameOf(p)}</button>`).join("");
    pp.querySelectorAll("[data-person]").forEach((b) =>
      b.addEventListener("click", () => {
        const id = b.dataset.person;
        if (state.selection.includes(id)) {
          state.selection = state.selection.filter((x) => x !== id);
          b.style.background = "";
        } else if (state.selection.length < 2) {
          state.selection.push(id);
          b.style.background = "#e5f3ee";
        }
        if (window.WitGraph && state.selection.includes(id)) window.WitGraph.pulse(id);
        if (state.selection.length === 2) renderShapeChoice();
      })
    );
  }


  // ---- receipt inspector: tap any edge or node in the constellation to open its receipt ----
  function ensureInspectorDom() {
    if (document.getElementById("wg-inspector")) return;
    const st = document.createElement("style");
    st.textContent = `
      #wg-inspector { position: fixed; left: 50%; bottom: 12px; transform: translateX(-50%); z-index: 60;
        width: min(30rem, calc(100vw - 24px)); background: #fbf7ee; border: 1px solid #d9d1c1; border-radius: 12px;
        box-shadow: 0 10px 30px rgba(27,26,23,0.18); padding: 0.8rem 0.9rem; font-size: 0.9rem; color: #1b1a17;
        font-family: var(--sans, system-ui); }
      #wg-inspector .wg-close { position: absolute; top: 6px; right: 10px; background: none; border: none;
        font-size: 1.1rem; cursor: pointer; color: #6b5f4a; }
      #wg-inspector .wg-kind { font-size: 0.72rem; letter-spacing: 0.08em; text-transform: uppercase; color: #8a4b12; margin: 0 0 0.2rem; }
      #wg-inspector .wg-assert { font-family: var(--serif, Georgia, serif); font-size: 1.05rem; margin: 0 0 0.35rem; }
      #wg-inspector blockquote { margin: 0.3rem 0; padding: 0.35rem 0.6rem; border-left: 2px solid #8a4b12;
        background: #f4efe3; font-style: italic; color: #45413a; font-size: 0.86rem; }
      #wg-inspector .wg-meta { font-size: 0.75rem; color: #6b5f4a; margin: 0.25rem 0 0; }
      #wg-inspector .wg-retracted { color: #8a4b12; font-weight: 600; }
    `;
    document.head.appendChild(st);
    const card = document.createElement("div");
    card.id = "wg-inspector";
    card.style.display = "none";
    document.body.appendChild(card);
  }

  function openInspector(html) {
    ensureInspectorDom();
    const card = document.getElementById("wg-inspector");
    card.innerHTML = `<button class="wg-close" aria-label="close">×</button>` + html;
    card.style.display = "block";
    card.querySelector(".wg-close").addEventListener("click", () => { card.style.display = "none"; });
  }

  function relPhrase(t) {
    return t === "APPEARED_IN" ? "appears in" : t === "DIRECTED" ? "directed" : t === "WROTE" ? "wrote" : String(t).toLowerCase();
  }

  function showReceipt(fid) {
    const f = (state.facts || []).find((x) => x.id === fid);
    if (!f) return;
    const ev = (f.evidence || [])[0] || {};
    const src = (state.sources || [])[f.srcIdx] || {};
    const retracted = (state.withdrawn || []).includes(fid);
    openInspector(`
      <p class="wg-kind">receipt — ${esc(f.type)}</p>
      <p class="wg-assert">${esc(nameOf(f.from_id))} ${esc(relPhrase(f.type))} ${esc(nameOf(f.to_id))}${retracted ? ' <span class="wg-retracted">— retracted</span>' : ""}</p>
      ${ev.quote ? `<blockquote>“${esc(ev.quote)}”</blockquote>` : ""}
      <p class="wg-meta">character offsets [${ev.start_offset ?? "?"}:${ev.end_offset ?? "?"}) · source: ${esc(src.title || "visitor-supplied")}</p>
      <p class="wg-meta">this is the whole point — extracted assertion evidence carries the exact passage it came from. tap the credit card on the constellation — or this edge — to retract or restore it.</p>
    `);
  }

  function showEntityReceipts(nid) {
    const rel = (state.facts || []).filter((x) => x.from_id === nid || x.to_id === nid);
    if (!rel.length) return;
    const rows = rel.slice(0, 6).map((f) => {
      const ev = (f.evidence || [])[0] || {};
      const retracted = (state.withdrawn || []).includes(f.id);
      return `<p class="wg-assert" style="font-size:0.95rem;margin:0.15rem 0">${esc(nameOf(f.from_id))} ${esc(relPhrase(f.type))} ${esc(nameOf(f.to_id))}${retracted ? ' <span class="wg-retracted">— retracted</span>' : ""}</p>
        ${ev.quote ? `<blockquote>“${esc(ev.quote)}”</blockquote>` : ""}`;
    }).join("");
    openInspector(`
      <p class="wg-kind">entity — everything the graph knows</p>
      <p class="wg-assert">${esc(nameOf(nid))}</p>
      ${rows}
      <p class="wg-meta">${rel.length} assertion${rel.length === 1 ? "" : "s"} touch this entity — each with its own receipt.</p>
    `);
  }

  // keyboard parity: interactive fact-cards and chips activate with Enter or Space through the
  // exact same click path — no parallel keyboard logic that could drift
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const t = e.target.closest("[data-fact], [data-person]");
    if (!t) return;
    e.preventDefault();
    t.click();
  });

  document.addEventListener("click", (e) => {
    const fc = e.target.closest("[data-fact]");
    if (!fc || !state.answer) return;  // retraction is meaningful only once an answer exists
    state.withdrawn = state.withdrawn || [];
    const fid = fc.dataset.fact;
    if (state.withdrawn.includes(fid)) {
      state.withdrawn = state.withdrawn.filter((x) => x !== fid);  // tap again un-retracts
      if (window.WitGraph) window.WitGraph.restoreEdge(fid);
    } else {
      state.withdrawn.push(fid);
      if (window.WitGraph) window.WitGraph.retractEdge(fid);
    }
    renderExtraction();
    syncFloatCards();
    if (state.selection.length === 2) {
      state.selection.forEach((id) => {
        const b = document.querySelector(`[data-person="${id}"]`);
        if (b) b.style.background = "#e5f3ee";
      });
      runConnection();
    }
  });

  // install honesty: clone instructions appear only for a configured real repository URL
  {
    const repoUrl = (typeof window !== "undefined" && window.WITNESS_REPO_URL) || "";
    const rs = document.getElementById("repo-snippet");
    if (repoUrl && rs) {
      rs.style.display = "block";
      rs.textContent = "git clone " + repoUrl + "\ncd witness\npython -m witness.quickstart";
    }
  }

  // worked-example filler: visibly fills the inputs — the visitor sees exactly what runs
  {
    const le = document.getElementById("load-example");
    if (le) le.addEventListener("click", () => {
      $("src-a-title").value = "Orbital Decay (film)";
      $("src-a").value = "Orbital Decay is a 2024 film directed by Nebula Chen. Orbital Decay stars Marcus Webb and Priya Anand.";
      $("src-b-title").value = "The Longest Night (film)";
      $("src-b").value = "The Longest Night is a 2025 film directed by Tomas Reyes. The Longest Night stars Marcus Webb.";
      le.textContent = "example loaded — edit anything, or extract as-is";
    });
  }

  // ---- game invite: progressive disclosure — one playful line hides the form ----
  {
    const iz = $("input-zone"), invite = $("invite");
    const open = () => {
      if (iz) iz.hidden = false;
      if (invite) invite.style.display = "none";
    };
    const own = $("play-own"), ex = $("play-example");
    if (own) own.addEventListener("click", () => {
      open();
      const ta = $("src-a"); if (ta) ta.focus();
    });
    if (ex) ex.addEventListener("click", () => {
      open();
      const le = document.getElementById("load-example");
      if (le) le.click();   // visibly fills the inputs — identical path as a paste
      if (iz) iz.scrollIntoView({ behavior: "smooth", block: "center" });
      // let the visitor see the inputs fill, then the identical extract path runs
      setTimeout(() => { const g = $("extract-go"); if (g) g.click(); }, 1400);
    });
  }

  // ---- floating annotation cards: credits pinned to the constellation, not a log list ----
  function relVerb(t) { return t === "APPEARED_IN" ? "appears in" : t === "DIRECTED" ? "directed" : t === "WROTE" ? "wrote" : t.toLowerCase(); }

  function spawnFloatCards() {
    document.querySelectorAll(".fcard").forEach((c) => c.remove());
    if (window.WitGraph && window.WitGraph.dropLeaders) window.WitGraph.dropLeaders();
    state.floatCards = [];
    const frame = document.querySelector(".graph-frame");
    if (!frame || !state.facts.length) return;
    state.facts.forEach((f, i) => {
      const ev = (f.evidence || [])[0] || {};
      const card = document.createElement("div");
      card.className = "fcard" + ((state.withdrawn || []).includes(f.id) ? " torn" : "");
      card.dataset.fact = f.id;
      card.setAttribute("role", "button");
      card.setAttribute("tabindex", "0");
      card.setAttribute("aria-pressed", (state.withdrawn || []).includes(f.id) ? "true" : "false");
      card.setAttribute("aria-label", ((state.withdrawn || []).includes(f.id) ? "restore" : "retract") + " this credit");
      card.innerHTML = `<span class="frel">${f.type}</span><div class="fbody">${nameOf(f.from_id)} ${relVerb(f.type)} ${nameOf(f.to_id)}</div>${ev.quote ? `<div class="fquote">“${esc(ev.quote)}”</div>` : ""}<div class="fundo">retracted — tap to undo</div>`;
      card.title = "tap to retract exactly this credit — again to undo";
      frame.appendChild(card);
      state.floatCards.push({ el: card, fid: f.id, i });
    });
    if (!state.floatRaf) floatLoop();
  }

  function floatLoop() {
    state.floatRaf = requestAnimationFrame(floatLoop);
    const cont = $("evidence-graph");
    const svg = cont && cont.querySelector("svg");
    const frame = document.querySelector(".graph-frame");
    if (!svg || !frame || !window.WitGraph || !state.floatCards || !state.floatCards.length) return;
    const vs = window.WitGraph.viewSize ? window.WitGraph.viewSize() : { w: 1060, h: 470 };
    const rect = svg.getBoundingClientRect();
    const frect = frame.getBoundingClientRect();
    const scale = rect.width / vs.w;
    const center = window.WitGraph.graphCenter ? window.WitGraph.graphCenter() : { x: vs.w / 2, y: vs.h / 2 };
    const stripMode = window.innerWidth <= 520;
    if (stripMode && !state.mobileLeadersDropped && window.WitGraph.dropLeaders) {
      window.WitGraph.dropLeaders();
      state.mobileLeadersDropped = true;
    }
    if (!stripMode) state.mobileLeadersDropped = false;
    for (const c of state.floatCards) {
      const mid = window.WitGraph.edgeMid ? window.WitGraph.edgeMid(c.fid) : null;
      if (!mid) { c.el.style.display = "none"; continue; }
      c.el.style.display = "";
      if (stripMode) {
        // phones use a readable two-column strip below the plate rather than pinned overlay
        // cards; hard position/leader logic is desktop-only.
        c.el.style.left = ""; c.el.style.top = "";
        continue;
      }
      // engraving-plate annotation bands: cards sit in the top/bottom margins of the plate,
      // leader lines dropping to their edge — never occluding the constellation itself.
      // horizontal positions are slot-assigned per band (ordered by edge x) so cards never overlap.
      const bandTop = (c.i % 2 === 0);
      const mates = state.floatCards.filter((x) => (x.i % 2 === 0) === bandTop)
        .map((x) => ({ x, m: window.WitGraph.edgeMid ? window.WitGraph.edgeMid(x.fid) : null }))
        .filter((x) => x.m)
        .sort((p, q) => p.m.mx - q.m.mx);
      const slot = mates.findIndex((x) => x.x === c);
      const nslots = Math.max(1, mates.length);
      const margin = Math.min(150, vs.w * 0.13);
      const span = vs.w - margin * 2;
      let cx = margin + (nslots === 1 ? span / 2 : (slot / (nslots - 1)) * span);
      // narrow portrait plates have only three card-widths of horizontal room; strict slots
      // are the overlap guarantee there. desktop can afford biasing toward the edge midpoint.
      if (vs.w >= 520) cx = cx * 0.55 + mid.mx * 0.45;
      const halfLogical = (c.el.offsetWidth / 2) / scale + 6;
      cx = Math.max(halfLogical, Math.min(vs.w - halfLogical, cx));  // never clip beyond the plate edges
      const ch = c.el.offsetHeight || 96;
      let cy = bandTop ? (ch / 2 + 10) : vs.h - (ch / 2 + 10);
      c.el.style.left = (cx * scale + (rect.left - frect.left)) + "px";
      c.el.style.top = (cy * scale + (rect.top - frect.top)) + "px";
      if (window.WitGraph.leader) {
        const torn = c.el.classList.contains("torn");
        window.WitGraph.leader(c.fid, cx, cy + (bandTop ? ch / 2 - 4 : -(ch / 2 - 4)), !torn);
      }
    }
  }

  function syncFloatCards() {
    if (!state.floatCards) return;
    for (const c of state.floatCards) {
      const torn = (state.withdrawn || []).includes(c.fid);
      c.el.classList.toggle("torn", torn);
      c.el.setAttribute("aria-pressed", torn ? "true" : "false");
    }
  }

  const personRolesOf = (pid) => {
    const order = { DIRECTED: "directed", WROTE: "wrote", APPEARED_IN: "appeared" };
    const types = [...new Set(state.facts.filter((f) => f.from_id === pid).map((f) => f.type))];
    return types.map((t) => order[t]).filter(Boolean);
  };
  const roleLabel = { directed: "whoever directed", wrote: "whoever wrote", appeared: "cast member of" };

  function renderShapeChoice() {
    const co = $("connect-out");
    const [a, b] = state.selection;
    state.rolePicks = state.rolePicks || {};
    // a person credited in several roles (shared actor who also directed) is genuinely ambiguous:
    // the question 'what connects them' means different things per role, and silently prioritising
    // DIRECTED inverts the answer. surface the roles explicitly — the visitor picks, nothing is assumed.
    let rolePickHtml = "";
    for (const pid of [a, b]) {
      const roles = personRolesOf(pid);
      if (roles.length > 1) {
        rolePickHtml += `<p class="src" style="margin:0.5rem 0 0.1rem">${nameOf(pid)} is credited in ${roles.length} roles in your sources — which do you mean?</p>
          <div>${roles.map((r) => `<button class="chip" data-role-pick="${pid}|${r}" aria-pressed="${state.rolePicks[pid] === r}" style="margin:0.15rem 0.25rem 0 0">${{ directed: "as director", wrote: "as writer", appeared: "as cast" }[r] || "as " + r}${state.rolePicks[pid] === r ? " ✓" : ""}</button>`).join("")}</div>`;
      } else if (roles.length === 1) {
        state.rolePicks[pid] = roles[0];
      }
    }
    co.innerHTML = `${rolePickHtml}<div style="margin-top:0.8rem">
      <button class="chip big" id="shape-connect" style="margin-right:0.4rem">What connects them</button>
      <button class="chip big" id="shape-without">What ${nameOf(a)} made without ${nameOf(b)}</button>
    </div>`;
    co.querySelectorAll("[data-role-pick]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const [pid, r] = btn.dataset.rolePick.split("|");
        state.rolePicks[pid] = r;
        renderShapeChoice();
      }));
    $("shape-connect").addEventListener("click", () => { state.exclusion = false; runConnection(); });
    $("shape-without").addEventListener("click", () => { state.exclusion = true; runConnection(); });
  }

  let connectSeq = 0;
  async function runConnection() {
    const seq = ++connectSeq;
    const stale = () => seq !== connectSeq;
    const [a, b] = state.selection;
    const co = $("connect-out");
    co.innerHTML = `<div class="empty-state answer-morph">Asking the engine — sandbox evaluation over exactly your two sources…</div>`;
    if (window.WitGraph) {
      window.WitGraph.dimAll();
      const liveEdges = window.WitGraph.factIdsFor(a, b).filter((fid) => !(state.withdrawn || []).includes(fid));
      window.WitGraph.traverse(liveEdges);
    }
    const roleOf = (pid) => {
      state.rolePicks = state.rolePicks || {};
      if (state.rolePicks[pid]) return state.rolePicks[pid];
      const types = [...new Set(state.facts.filter((f) => f.from_id === pid).map((f) => f.type))];
      const order = { DIRECTED: "directed", WROTE: "wrote", APPEARED_IN: "appeared" };
      const roles = types.map((t) => order[t]).filter(Boolean);
      return roles.length === 1 ? roles[0] : null;  // null = genuinely ambiguous, never silently prioritised
    };
    const ambiguous = [a, b].filter((pid) => !roleOf(pid));
    if (ambiguous.length) {
      renderShapeChoice();
      co.insertAdjacentHTML("afterbegin", `<div class="empty-state answer-morph"><strong>${ambiguous.map((x) => nameOf(x)).join(" and ")} ${ambiguous.length === 1 ? "is" : "are"} credited in more than one role in your sources.</strong><br>Pick the role below — the answer depends on it, and witness does not guess. Nothing was searched yet.</div>`);
      return;
    }
    const mk = (facts, overlayExtra) => ({
      seeds: [{ seed_id: a, label: nameOf(a), kind: "person" }, { seed_id: b, label: nameOf(b), kind: "person" }],
      clauses: [
        { seed: nameOf(a), seed_id: a, kind: "person", role: roleOf(a), operator: "and" },
        { seed: nameOf(b), seed_id: b, kind: "person", role: roleOf(b), operator: state.exclusion ? "not" : "and" },
      ],
      mode: "sandbox",
      overlay: { overlay_id: "dev-demo-" + Date.now(), added_facts: facts,
        ...((state.withdrawn || []).length ? { withdraw_assertions: state.withdrawn.slice() } : {}),
        ...(overlayExtra || {}) },
    });
    const factsPayload = state.facts.map(({ srcIdx, ...f }) => f);
    let resp, oracleDiff = null;
    try {
      if ((state.withdrawn || []).length) {
        // SDK impact contract: one oracle-computed diff call — base carries no withdrawals,
        // changed carries them; the engine's difference is the impact, never client-side diffing
        const mkBase = (extra) => {
          const q = mk(factsPayload, extra);
          q.overlay = { overlay_id: q.overlay.overlay_id, added_facts: factsPayload };
          return q;
        };
        const mkChanged = () => mk(factsPayload);
        const d = await post("/v1/query/diff", { base: mkBase(), changed: mkChanged() });
        resp = d.changed || (d.current_snapshot ? { matches: d.current_snapshot.matches } : null);
        if (resp && resp.matches === undefined && d.current_snapshot) resp = { matches: (d.current_snapshot || {}).matches || [] };
        oracleDiff = d.difference || null;
      } else {
        resp = await post("/v1/query", mk(factsPayload));
      }
    } catch (e) {
      if (stale()) return;
      co.innerHTML = `<div class="empty-state answer-morph"><strong>Engine unreachable mid-demo.</strong> Nothing is assumed.</div>`;
      return;
    }
    if (stale()) return;  // a newer lookup/undo superseded this request — its response never renders
    state.prevAnswer = state.answer;
    state.answer = resp;
    state.oracleDiff = oracleDiff;
    state.lastRequest = mk(factsPayload);
    renderAnswer(resp, a, b);
  }

  function answerDiffHtml(resp) {
    if (!(state.withdrawn || []).length) return "";
    if (state.oracleDiff) {
      // oracle-computed: the engine's own difference between base and corrected evaluation,
      // with exact decisive assertions and proof-change visibility — never client-side diffing.
      // honest framing: this is a two-query comparison of what the answer WOULD be, not proof
      // of how the engine maintains state internally — the copy says exactly that.
      const norm = (x) => (typeof x === "string" ? x : (x || {}).entity_id || "");
      const lostRaw = state.oracleDiff.lost || [];
      const gainedRaw = state.oracleDiff.added || [];
      const lost = lostRaw.map(norm).filter(Boolean);
      const gained = gainedRaw.map(norm).filter(Boolean);
      const proofChanged = state.oracleDiff.proof_changed || [];
      const decisive = [...new Set(lostRaw.flatMap((x) => ((x || {}).decisive_assertions || []).map((a) => a.assertion_id)).filter(Boolean))];
      let html = impactLines(lost, gained);
      if (proofChanged.length) {
        const pc = proofChanged.map((x) => norm(x)).filter(Boolean);
        html += `<p class="src" style="margin-top:0.2rem">proof changed for ${pc.map((x) => `<strong>${nameOf(x)}</strong>`).join(", ")} — still in the answer, now standing on different support.</p>`;
      }
      if (decisive.length) {
        html += `<p class="src" style="margin-top:0.2rem;font-size:10px">decisive assertion${decisive.length === 1 ? "" : "s"}: ${decisive.join(", ")} — the exact ids the answer depended on · comparison computed by the engine over both evaluations</p>`;
      }
      return html;
    }
    if (!state.prevAnswer) return "";
    // oracle diff unavailable (older engine shape) — honest label: this comparison is client-side
    const before = new Set(((state.prevAnswer || {}).matches || []).map((m) => m.entity_id));
    const now = new Set(((resp || {}).matches || []).map((m) => m.entity_id));
    const lost = [...before].filter((x) => !now.has(x));
    const gained = [...now].filter((x) => !before.has(x));
    return impactLines(lost, gained) + `<p class="src" style="font-size:10px;margin-top:0.2rem">comparison computed in this browser — the engine did not report a difference object for this correction</p>`;
  }

  function impactLines(lost, gained) {
    if (!lost.length && !gained.length) {
      return `<p class="src" style="margin-top:0.5rem">correction impact: the answer set is unchanged — the retracted credit was not load-bearing for this question.</p>`;
    }
    return `<p class="src" style="margin-top:0.5rem">correction impact: ${lost.length ? `${lost.map((x) => `<strong>${nameOf(x)}</strong>`).join(", ")} removed — nothing else holds ${lost.length === 1 ? "it" : "them"} up` : ""}${lost.length && gained.length ? " · " : ""}${gained.length ? `${gained.map((x) => `<strong>${nameOf(x)}</strong>`).join(", ")} surfaced — previously excluded, now matching: an unseen winner` : ""}</p>`;
  }

  function renderAnswer(resp, a, b) {
    const co = $("connect-out");
    if (respFailed(resp)) {
      const code = (((resp || {}).errors || [])[0] || {}).code || (resp && resp.status) || "malformed";
      co.innerHTML = `<div class="answer answer-morph"><p class="sentence">The engine could not answer this — reported as a failure, not an empty result.</p>
        <p class="why">Failure detail: ${esc(code)}. Nothing is inferred from a failed run; fix the input or the connection and try again.</p></div>
        ${editUi()}`;
      return;
    }
    const matches = (resp && resp.matches) || [];
    if (!matches.length) {
      const aVerbEmpty = { directed: "was directed by", wrote: "was written by", appeared: "stars", "is credited on": "is credited to" }[roleWord(resp, a)] || "is credited to";
      const bRoleNounEmpty = { directed: "as director", wrote: "as writer", appeared: "as a cast member", "is credited on": "in any credited role" }[roleWord(resp, b)] || "";
      co.innerHTML = `<div class="answer answer-morph"><p class="sentence">${state.exclusion
        ? `No film in your two sources ${aVerbEmpty} ${nameOf(a)} while excluding ${nameOf(b)} ${bRoleNounEmpty}.`
        : `No film in your two sources connects ${nameOf(a)} and ${nameOf(b)} that way.`}</p>
        <p class="why">Honest empty — nothing in these sources carries support for that combination. This is absence of support in the text you pasted, not a negative fact about the world.</p></div>
        ${answerDiffHtml(resp)}
        ${editUi()}`;
      return;
    }
    // every match renders — the answer is the whole set, never just the first hit.
    // exclusion wording is source-bounded and predicate-accurate: the negative claims only the
    // absence of the actual tested role within these two sources, never a blanket 'does not appear'.
    const negRoleWord = { directed: "has no directing credit on", wrote: "has no writing credit on", appeared: "has no cast credit on", "is credited on": "has no credit on" };
    const bRole = roleWord(resp, b);
    const negPhrase = negRoleWord[bRole] || `has no such credited role on`;
    const cards = matches.map((m) => {
      const steps = ((m.proof_paths || [])[0] || { steps: [] }).steps.map((s) =>
        `<div>${s.predicate === "APPEARED_IN" ? "cast" : s.predicate.toLowerCase()}: “<mark>${esc(s.excerpt || "")}</mark>” · offsets [${s.start_offset}:${s.end_offset}) · ${esc(s.provenance || "")}</div>`).join("");
      return `<div class="answer" style="margin-top:0.5rem">
        <p class="sentence">${state.exclusion
          ? `<strong>${esc((m.display_meta || {}).title || m.title || nameOf(m.entity_id))}</strong> — in your two sources ${nameOf(a)} ${roleWord(resp, a)} it, and ${nameOf(b)} ${negPhrase} it.`
          : `<strong>${esc((m.display_meta || {}).title || m.title || nameOf(m.entity_id))}</strong> connects them — ${nameOf(a)} ${roleWord(resp, a)} it, ${nameOf(b)} ${roleWord(resp, b)} it.`}</p>
        <div class="why">${steps}</div>
      </div>`;
    }).join("");
    if (window.WitGraph) window.WitGraph.ignite(matches.map((m) => m.entity_id));
    const countNote = matches.length > 1
      ? `<p class="src" style="margin-top:0.4rem">exactly ${matches.length} matches — every one is shown above, nothing truncated.</p>`
      : "";
    co.innerHTML = `${countNote}${cards}
    ${answerDiffHtml(resp)}
    ${editUi()}`;
  }

  function roleWord(resp, pid) {
    const roles = { directed: "directed", wrote: "wrote", appeared: "appears in" };
    const clause = ((state.lastRequest || {}).clauses || []).find((c) => c.seed_id === pid);
    return roles[(clause || {}).role] || "is credited on";
  }

  function editUi() {
    return `<div class="impact" id="edit-zone">
      <h3>Now change a credit</h3>
      ${(state.withdrawn || []).length ? `<p class="src" style="color:var(--amber)">${state.withdrawn.length} assertion${state.withdrawn.length === 1 ? "" : "s"} retracted — tap the struck-through credit above to restore it. nothing else was touched.</p>` : ""}
      <p class="src" style="margin-top:0">Edit either source — reopen them with “feed it different stories” above — change a name, delete a line, then re-run. Witness re-derives the answer engine-side and shows exactly what changed.</p>
      <button class="chip" id="reextract" style="margin-top:0.5rem">Re-extract with my edits</button>
      ${state.lastAnswered ? `<button class="chip" id="undo-edit" style="margin-top:0.5rem">Undo — restore the original sources</button>` : ""}
      <div id="impact-out">${state.impactHtml || ""}</div>
    </div>`;
  }

  document.addEventListener("click", async (e) => {
    if (e.target.id === "reextract") {
      // same sequence domain as connect: re-extraction replaces the facts wholesale, so any
      // in-flight connect is invalidated NOW (its response must never render against the new
      // facts), and this re-extract's own continuation is guarded against a newer action.
      const seq = ++connectSeq;
      const stale = () => seq !== connectSeq;
      const io = $("impact-out");
      coldStartNotice(io, `<p class="src">Re-extracting…</p>`);
      const srcs = state.sources.map((s) => ({ ...s, text: $(s.el).value.trim() }));
      let ingests;
      try {
        ingests = await Promise.all(srcs.map((s) => post("/v1/sandbox/ingest", { text: s.text, label: "visitor-sources", title: s.title })));
      } catch (err) {
        if (stale()) return;
        io.innerHTML = `<p class="src">engine unreachable — nothing assumed</p>`;
        return;
      }
      if (stale()) return;  // a newer connect/re-extract/undo superseded this one
      const oldFacts = state.facts;
      const newFacts = ingests.flatMap((r, i) => (r.facts || []).map((f) => ({ ...f, srcIdx: i })));
      state.withdrawn = [];   // re-extraction invalidates prior retractions — the facts are new objects
      state.answer = null;
      state.prevAnswer = null;
      // semantic correction diff: a credit is the same when its source slot, people/film
      // identity, and predicate are the same. evidence-quote movement/editing is reported as
      // proof change, never as the credit itself being removed and re-added.
      const creditKey = (f) => `${f.srcIdx}|${f.type}|${f.from_id}|${f.to_id}`;
      const evidenceKey = (f) => (f.evidence || []).map((e) => `${e.quote}`).sort().join(";");
      const oldKeys = new Set(oldFacts.map(creditKey));
      const newKeys = new Set(newFacts.map(creditKey));
      const lost = oldFacts.filter((f) => !newKeys.has(creditKey(f)));
      const gained = newFacts.filter((f) => !oldKeys.has(creditKey(f)));
      const oldByKey = new Map(oldFacts.map((f) => [creditKey(f), f]));
      const proofChanged = newFacts.filter((f) => {
        const prior = oldByKey.get(creditKey(f));
        return prior && evidenceKey(prior) !== evidenceKey(f);
      });
      state.backup = state.backup || {
        sources: state.sources.map((s) => ({ ...s })), facts: oldFacts,
        selection: state.selection.slice(), rolePicks: { ...(state.rolePicks || {}) }, exclusion: !!state.exclusion,
      };
      state.sources = srcs;
      state.facts = newFacts;
      state.lastAnswered = true;
      let impactHtml = `<p class="stepnum" style="margin-top:0.6rem">what your edit changed</p>`;
      impactHtml += lost.map((f) => `<span class="diffline del">− ${nameOf(f.from_id)} ${f.type} — “${esc((f.evidence[0] || {}).quote || "")}”</span>`).join("");
      impactHtml += gained.map((f) => `<span class="diffline add">+ ${nameOf(f.from_id)} ${f.type} — “${esc((f.evidence[0] || {}).quote || "")}”</span>`).join("");
      impactHtml += proofChanged.map((f) => `<span class="diffline change">~ ${nameOf(f.from_id)} ${f.type} — same credit; its exact evidence quote changed</span>`).join("");
      if (!lost.length && !gained.length && !proofChanged.length) impactHtml += `<p class="src">No extracted credit or evidence quote changed — same source slots, same credits, same exact quotes. Whether the answer itself is unchanged is shown by the re-run answer below, not assumed here.</p>`;
      state.impactHtml = impactHtml;
      io.innerHTML = impactHtml;
      spawnFloatCards();
      if (window.WitGraph) window.WitGraph.build(state.facts);
      const availablePeople = new Set(state.facts.map((f) => f.from_id));
      const missingSelection = state.selection.filter((id) => !availablePeople.has(id));
      state.selection = state.selection.filter((id) => availablePeople.has(id));
      renderPeoplePicks();
      if (state.selection.length === 2) {
        runConnection();
      } else {
        const co = $("connect-out");
        co.innerHTML = `<div class="answer answer-morph"><p class="sentence">${missingSelection.length ? `${missingSelection.map((id) => nameOf(id)).join(" and ")} no longer appear${missingSelection.length === 1 ? "s" : ""} in the extracted credits after your edit.` : "The selected people changed after your edit."}</p>
          <p class="why">The engine did not guess which replacement name you meant. Pick two people from the refreshed list above — or undo the edit to restore the original question exactly.</p></div>
          ${editUi()}`;
      }
    }
    if (e.target.id === "undo-edit" && state.backup) {
      const backup = state.backup;
      connectSeq++;  // invalidate any edited-state connect still in flight
      backup.sources.forEach((s) => { $(s.el).value = s.text; });
      state.sources = backup.sources;
      state.facts = backup.facts;
      state.selection = (backup.selection || []).slice();
      state.rolePicks = { ...(backup.rolePicks || {}) };
      state.exclusion = !!backup.exclusion;
      state.backup = null;
      state.lastAnswered = false;
      state.impactHtml = "";
      renderExtraction();
      spawnFloatCards();
      if (window.WitGraph) window.WitGraph.build(state.facts);
      if (state.selection.length === 2) runConnection();
    }
  });
})();

/* ================= personal lists — "which options still work for me" =================
   r16 CONFIRMED CONTRACT, engine-side end to end: pipe rows "Item | attribute" per line emit
   attribute -[SATISFIED_BY]-> item facts; intersection is a sandbox query over overlay added_facts
   with attribute seeds role satisfied_by; exclusion is a not-clause; update-delta is /v1/query/diff
   of saved-rows vs current-rows. nothing is computed in this browser except composing the rows the
   user can read exactly as pasted. */
(function listsModule() {
  const goBtn = document.getElementById("lists-go");
  if (!goBtn) return;
  const $l = (id) => document.getElementById(id);
  function escHtml(s) { return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  function coldStartNotice(el, baseHtml) {
    el.innerHTML = baseHtml;
    const t = setTimeout(() => {
      if (el.querySelector(".cold-note")) return;
      const cur = el.innerHTML;
      if (!cur.includes("empty-state")) return;
      el.innerHTML = cur + `<p class="src cold-note" style="margin-top:0.4rem">Still working — the demo engine sleeps when idle and this first answer can take up to a minute while it wakes. Nothing is stuck; there is no canned fallback to swap in.</p>`;
    }, 5000);
    return t;
  }
  const LS_KEY = "witness-lists-v2"; // legacy single-slot key, superseded by per-question keys
  const LS_LAST = "witness-lists-v3-last";
  const SHARED_LABEL = "visitor-lists";
  // every distinct question (the two criteria + the exclusion criterion) keeps its OWN baseline —
  // a visitor with several saved questions gets impact for each, never one overwriting another
  // case-aligned with the engine: criteria differing only in letter case are different
  // attributes engine-side, so they are different questions here too — no lowercasing.
  // v5 keys are the exact JSON tuple of the TESTED criteria — the engine's own attribute ids,
  // resolved after pipe-row inspection. the engine distinguishes 'open  today', 'Open Today' and
  // 'open today' (distinct attribute ids), and piped rows can change the tested criterion without
  // the input label changing — so neither typed labels nor whitespace/case-normalized forms can
  // key a question. exactly what was tested is exactly what is keyed.
  function lsKeyForIds(aaId, abId, aoId) {
    return "witness-lists-v5|" + JSON.stringify([aaId || "", abId || "", aoId || ""]);
  }
  // legacy keys (v4 whitespace-collapsed, v3 lowercased) exist only for migration-on-read of
  // a returning visitor's old baseline — never written anymore.
  function lsLegacyV4KeyFor(critA, critB, outCrit) {
    const slug = (x) => (x || "").trim().replace(/\s+/g, " ");
    return "witness-lists-v4|" + [slug(critA), slug(critB), slug(outCrit)].join("|");
  }
  function lsLegacyV3KeyFor(critA, critB, outCrit) {
    const slug = (x) => (x || "").trim().toLowerCase().replace(/\s+/g, " ");
    return "witness-lists-v3|" + [slug(critA), slug(critB), slug(outCrit)].join("|");
  }
  // legacy snapshots are validated before reuse: the stored criteria labels must match the typed
  // input labels BYTE-EXACTLY — the legacy keys normalized whitespace/case, so a key hit alone
  // cannot prove the stored snapshot is the question being asked now. anything unvalidated is
  // treated as absent, never silently reused for a different question.
  function lsValidatedLegacy(critA, critB, outCrit, key) {
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    let snap = null;
    try { snap = JSON.parse(raw); } catch (e) { return null; }
    if (!snap || !snap.rowsA) return null;
    if (snap.critA !== critA || snap.critB !== critB || (snap.outCrit || "") !== (outCrit || "")) return null;
    return snap;
  }
  function lsReadSnapshot(critA, critB, outCrit, ids) {
    if (ids) {
      const v5 = localStorage.getItem(lsKeyForIds(ids.aa, ids.ab, ids.ao));
      if (v5) {
        try { return JSON.parse(v5); } catch (e) { return null; }
      }
    }
    // legacy snapshots are NEVER written into the v5 key on label match alone: piped rows can
    // change the tested criteria without any label changing, so migration is deferred until the
    // baseline rows re-extract and the re-derived attribute ids prove byte-equal to the tested
    // tuple. the read returns the validated snapshot marked unmigrated; the diff path performs
    // the write only after that proof.
    const legacy = lsValidatedLegacy(critA, critB, outCrit, lsLegacyV4KeyFor(critA, critB, outCrit))
      || lsValidatedLegacy(critA, critB, outCrit, lsLegacyV3KeyFor(critA, critB, outCrit));
    if (legacy) legacy.__legacyUnmigrated = true;
    return legacy;
  }
  // backups live in their own namespace — never derivable from anything a visitor can type,
  // so no typed criterion can collide with (or overwrite) another question's undo state.
  function lsBackupKeyForIds(aaId, abId, aoId) {
    return "witness-lists-backup-v2|" + lsKeyForIds(aaId, abId, aoId);
  }

  const lines = (ta) => (ta.value || "").split("\n").map((x) => x.trim()).filter(Boolean);

  async function post(path, body) {
    const res2 = window.witnessResolveApiBase ? window.witnessResolveApiBase() : (window.WITNESS_API_BASE || "");
    const base = (res2 === null ? "http://unconfigured.invalid" : res2).replace(/\/$/, "");
    const resp = await fetch(`${base}${path}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    return resp.json();
  }

  function composeRows(items, criterion) {
    return items.map((x) => x.includes("|") ? x : `${x} | ${criterion}`);
  }

  async function ingestRows(rows, title) {
    return post("/v1/sandbox/ingest", { text: rows.join("\n"), label: SHARED_LABEL, title });
  }

  // attribute seed for a list: the distinct SATISFIED_BY subject in its facts. one criterion per
  // list is the designed path; several distinct attributes means the visitor piped their own varied
  // rows — the dominant one seeds and the variation is disclosed, never silently dropped.
  function attrOf(facts) {
    const counts = {};
    for (const f of facts) counts[f.from_id] = (counts[f.from_id] || 0) + 1;
    const ids = Object.keys(counts);
    if (!ids.length) return { id: null, ambiguous: false, count: 0 };
    ids.sort((x, y) => counts[y] - counts[x]);
    return { id: ids[0], ambiguous: ids.length > 1, count: ids.length };
  }

  function mkQuery(seeds, clauses, facts, oid) {
    return {
      schema_version: "ic-006", request_id: "lists-" + Date.now(), namespace: "film", mode: "sandbox",
      seeds, clauses, bounds: { max_results: 64, max_hops: 2, timeout_ms: 8000 }, snapshot_id: null,
      overlay: { overlay_id: oid || ("lists-ov-" + Date.now()), added_facts: facts },
    };
  }

  function displayName(match) {
    const step = (((match.proof_paths || [])[0] || {}).steps || [])[0] || {};
    const q = ((step.support || [])[0] || {}).quote || "";
    return q.split("|")[0].trim() || match.entity_id;
  }

  function rowsOf(match) {
    const rows = [];
    for (const pp of match.proof_paths || []) {
      for (const st of pp.steps || []) {
        for (const ev of st.support || []) if (ev.quote && !rows.includes(ev.quote)) rows.push(ev.quote);
      }
    }
    return rows;
  }

  // one builder for every question this module asks — the live intersection AND both sides of
  // the update diff. the r16 chain catch was the diff's changed side reusing the BASELINE's seeds:
  // adding a first exclusion or renaming a criterion then compared a different question than the
  // one on screen. both sides now come from this single construction, each with its own attributes.
  function buildSeedsClauses(attrA, attrB, attrOut) {
    const seeds = [
      { label: "criterion-a", kind: "Attribute", role: "satisfied_by", seed_id: attrA },
      { label: "criterion-b", kind: "Attribute", role: "satisfied_by", seed_id: attrB },
    ];
    const clauses = [
      { seed: "criterion-a", seed_id: attrA, kind: "Attribute", role: "satisfied_by", operator: "and" },
      { seed: "criterion-b", seed_id: attrB, kind: "Attribute", role: "satisfied_by", operator: "and" },
    ];
    if (attrOut) {
      seeds.push({ label: "ruled-out", kind: "Attribute", role: "satisfied_by", seed_id: attrOut });
      clauses.push({ seed: "ruled-out", seed_id: attrOut, kind: "Attribute", role: "satisfied_by", operator: "not" });
    }
    return { seeds, clauses };
  }

  async function engineIntersection(facts, attrA, attrB, attrOut) {
    const { seeds, clauses } = buildSeedsClauses(attrA, attrB, attrOut);
    return post("/v1/query", mkQuery(seeds, clauses, facts));
  }

  function renderLists(q, critA, critB, delta, excludedNote, storeKey) {
    const out = $l("lists-out");
    let html = "";
    if (!q || (q.status !== "ok" && q.status !== "empty") || !Array.isArray(q.matches)) {
      const code = (((q || {}).errors || [])[0] || {}).code || (q && q.status) || "malformed";
      out.innerHTML = `<div class="empty-state answer-morph"><strong>The engine could not answer this — reported as a failure, not an empty result.</strong><br>Failure detail: ${escHtml(code)}. Nothing is inferred from a failed run.</div>`;
      return;
    }
    const incomplete = (q.coverage && q.coverage.complete === false) || q.scratch_incomplete;
    if (incomplete) {
      html += `<div class="empty-state answer-morph"><strong>This answer is partial — the engine states its coverage is incomplete.</strong> What follows is everything it could verify, but items may be missing and nothing here should be saved as a baseline.</div>`;
    }
    const matches = q.matches || [];
    // exact counts, never a guessed truncation: matches_full carries the unsliced set, so the
    // total is known exactly — an answer of exactly 64 that IS the whole answer is not "truncated"
    const fullPool = Array.isArray(q.matches_full) ? q.matches_full : matches;
    const exactTotal = fullPool.length;
    const displayCap = matches.length;
    const truncated = exactTotal > displayCap;
    const totalCount = typeof q.match_count_total === "number" ? q.match_count_total : exactTotal;
    const truncNote = truncated
      ? `<p class="src" style="margin-top:0.5rem"><strong>exactly ${exactTotal} items satisfy both</strong> — ${displayCap} are shown above and the remaining ${exactTotal - displayCap} are listed in full below (the engine verified every one; nothing is hidden). narrow a criterion if you want a shorter list.</p>`
      : "";
    if (!matches.length) {
      html += `<div class="empty-state answer-morph"><strong>Nothing satisfies both criteria in these two lists.</strong> The overlap is honestly empty — witness does not guess. Check the names match exactly across lists; spelling differences are different entries, never merged silently.</div>`;
    } else {
      html += `<p class="stepnum" style="margin-top:0.6rem">still works — satisfies both, exactly:</p>`;
      for (const m of matches) {
        const rows = rowsOf(m).map((r) => `“${escHtml(r)}”`).join(" · ");
        html += `<div class="card" style="margin-top:0.4rem"><p class="film-title" style="font-size:1.05rem">${escHtml(displayName(m))}</p>
          <p class="reason">satisfies <strong>${escHtml(critA)}</strong> and <strong>${escHtml(critB)}</strong> — exact rows: ${rows}</p></div>`;
      }
      if (truncated) {
        const tail = fullPool.slice(displayCap);
        let tailHtml = "";
        for (const m of tail) {
          const rows = rowsOf(m).map((r) => `“${escHtml(r)}”`).join(" · ");
          tailHtml += `<div class="card" style="margin-top:0.4rem"><p class="film-title" style="font-size:1.05rem">${escHtml(displayName(m))}</p>
            <p class="reason">satisfies <strong>${escHtml(critA)}</strong> and <strong>${escHtml(critB)}</strong> — exact rows: ${rows}</p></div>`;
        }
        html += `<details style="margin-top:0.5rem"><summary style="cursor:pointer">the remaining ${tail.length} — every one engine-verified, none omitted</summary>${tailHtml}</details>`;
      }
    }
    if (truncNote) html += truncNote;
    const negHits = q.negative_hits || {};
    const negIds = Object.keys(negHits);
    if (negIds.length) {
      const names = negIds.map((iid) => {
        const steps = negHits[iid] || [];
        const q0 = (((steps[0] || {}).support || [])[0] || {}).quote || "";
        return { name: q0.split("|")[0].trim() || iid, quote: q0 };
      });
      html += `<p class="src" style="margin-top:0.6rem">excluded exactly because you ruled them out — the engine's not-clause removed them, with the exact row: ${names.map((x) => `<strong>${escHtml(x.name)}</strong> (“${escHtml(x.quote)}”)`).join(", ")}</p>`;
    }
    if (excludedNote) html += excludedNote;
    if (delta && delta.__failed) {
      html += `<div class="card" style="margin-top:0.7rem; border-left:3px solid var(--amber, #c2703d)"><p class="stepnum">the comparison against your saved lists could not be verified</p>
        <p class="reason">the engine's diff did not reproduce the answer on screen exactly — so no dropped/appeared claims are made at all (${escHtml(delta.__failed)}). the current answer above stands on its own; your saved baseline is untouched.</p></div>`;
      delta = null;
    }
    if (delta) {
      const idOf = (x) => (typeof x === "string" ? x : (x.entity_id || ""));
      // display names come from the proof rows of the current/baseline matches — never reversed
      // out of slugs (casing and punctuation are the visitor's own, exactly as pasted)
      const nameByRow = {};
      for (const m of (q.matches || [])) nameByRow[m.entity_id] = displayName(m);
      if (delta && delta.__names) Object.assign(nameByRow, delta.__names);
      const name = (x) => {
        const iid = idOf(x);
        return nameByRow[iid] || iid.replace(/^item:sb-[^-]+-/, "").replace(/-[0-9a-f]{8}$/, "").replace(/-/g, " ");
      };
      const still = (delta.retained || []).map(name);
      // losses are classified, never flattened: an item that still satisfies both positives but
      // is now ruled out is NOT 'no longer satisfies both' — the two classes carry different advice
      const ruledIds = delta.__ruledOutIds || new Set();
      const lostEntries = delta.lost || [];
      const ruledOut = lostEntries.filter((x) => ruledIds.has(idOf(x))).map(name);
      const dropped = lostEntries.filter((x) => !ruledIds.has(idOf(x))).map(name);
      const appeared = (delta.added || []).map(name);
      const proofChanged = (delta.proof_changed || []).map(name);
      const moveNotes = [
        delta.__questionMoved ? "you renamed a criterion — the saved question and this one differ; dropped/appeared below compares them exactly as asked" : "",
        delta.__exclusionChanged ? "your exclusion list changed — newly excluded items appear as dropped, exactly" : "",
      ].filter(Boolean);
      html += `<div class="card" style="margin-top:0.7rem; border-left:3px solid var(--teal)"><p class="stepnum">what changed since your saved lists — engine-compared exactly</p>
        ${moveNotes.length ? `<p class="src" style="font-size:10px">${moveNotes.join("<br>")}</p>` : ""}
        <p class="reason">still works: <strong>${still.length}</strong>${still.length ? ` — ${still.map(escHtml).join(", ")}` : ""}<br>
        dropped out: <strong>${dropped.length}</strong>${dropped.length ? ` — ${dropped.map(escHtml).join(", ")} — no longer satisfies both — compare the two lists' rows to see exactly which criterion it lost` : ""}<br>
        ${ruledOut.length ? `still qualifies but now ruled out: <strong>${ruledOut.length}</strong> — ${ruledOut.map(escHtml).join(", ")} — both of your criteria still hold for ${ruledOut.length === 1 ? "it" : "them"}; the exclusion is what removed ${ruledOut.length === 1 ? "it" : "them"}<br>` : ""}
        ${proofChanged.length && !(delta.__proofVersionedOnly || []).length && !(delta.__proofMaterial || []).length ? `still works, but the proof changed: <strong>${proofChanged.length}</strong> — ${proofChanged.map(escHtml).join(", ")} — the engine reports a proof difference it did not break down<br>` : ""}
        ${(delta.__proofVersionedOnly || []).length ? `still works, same rows — proof re-versioned: <strong>${delta.__proofVersionedOnly.length}</strong> — ${delta.__proofVersionedOnly.map(name).map(escHtml).join(", ")} — the supporting rows are byte-identical (same quotes, offsets, assertions); the source was re-issued under a new version. nothing material changed.<br>` : ""}
        ${(delta.__proofMaterial || []).length ? `still works, but the supporting rows themselves changed: <strong>${delta.__proofMaterial.length}</strong> — ${delta.__proofMaterial.map(name).map(escHtml).join(", ")} — the quotes, offsets or assertions backing ${delta.__proofMaterial.length === 1 ? "it" : "them"} are materially different from before<br>` : ""}
        newly appeared: <strong>${appeared.length}</strong>${appeared.length ? ` — ${appeared.map(escHtml).join(", ")}` : ""}</p>
        <button class="chip" id="lists-undo" style="margin-top:0.3rem">Undo — restore the saved lists</button>
        <button class="chip" id="lists-accept-baseline" style="margin-top:0.3rem; margin-left:0.3rem">Keep these as my new baseline</button></div>`;
    }
    out.innerHTML = html;
    const undo = document.getElementById("lists-undo");
    if (undo) undo.addEventListener("click", () => {
      const key = storeKey || LS_KEY;
      // undo after an accept reverts the accept itself: the pre-accept baseline is restored as
      // the baseline AND into the inputs, byte-exact. otherwise undo restores the current
      // baseline into the inputs — every input, exclusions and their criterion included.
      // undo on this card means undoing the CURRENT EDIT — it always restores the live baseline,
      // never a stale pre-accept snapshot. undoing an accept is a separate action offered exactly
      // once, at accept time, below. sequence proof: v1 saved → accept v2 → edit v3 → undo = v2.
      const cur = JSON.parse(localStorage.getItem(key) || "null");
      const snap = cur;
      if (!snap) return;
      $l("list-a").value = snap.rawA !== undefined ? snap.rawA : (snap.aItems || []).join("\n");
      $l("list-b").value = snap.rawB !== undefined ? snap.rawB : (snap.bItems || []).join("\n");
      $l("list-a-crit").value = snap.critA || "";
      $l("list-b-crit").value = snap.critB || "";
      if ($l("list-out")) $l("list-out").value = snap.rawOut !== undefined ? snap.rawOut : (snap.outItemsText || (snap.rowsOut || []).map((r) => r.split("|")[0].trim()).join("\n"));
      if ($l("list-out-crit")) $l("list-out-crit").value = snap.outCrit || "";
      out.innerHTML = `<p class="src">saved lists restored into the inputs byte-exact — exclusions and criteria too, exactly as saved. run again whenever you're ready.</p>`;
    });
  }

  // request ownership: every click — even one that fails validation — takes the sequence.
  // a stale in-flight run must never render, write storage, or touch undo state after a
  // newer submit: interleaving at any await would otherwise let an OLDER answer overwrite
  // a NEWER question's output, baseline and undo controls.
  let listsRunSeq = 0;

  goBtn.addEventListener("click", async () => {
    const seq = ++listsRunSeq;  // ownership starts BEFORE validation — even invalid blanks invalidate
    const stale = () => seq !== listsRunSeq;
    // per-run flags, never shared window state: concurrent runs must not read each other's
    // legacy-migration or attribute-mismatch facts
    const runFlags = { legacyProven: false, attrMismatch: [] };
    const critA = $l("list-a-crit").value.trim(), critB = $l("list-b-crit").value.trim();
    const aItems = lines($l("list-a")), bItems = lines($l("list-b")), outItems = lines($l("list-out"));
    const outCrit = ($l("list-out-crit") && $l("list-out-crit").value.trim()) || "ruled out";
    // capture the raw textarea strings NOW, before any network await — editing while requests
    // are in flight must never let the saved snapshot diverge from the inputs actually answered
    const rawA0 = $l("list-a").value, rawB0 = $l("list-b").value;
    const rawOut0 = $l("list-out") ? $l("list-out").value : "";
    const out = $l("lists-out");
    if (!critA || !critB || !aItems.length || !bItems.length) {
      out.innerHTML = `<div class="empty-state answer-morph"><strong>Both criteria and both lists are needed.</strong> Name what each list proves in your words, one name per line — nothing is assumed.</div>`;
      return;
    }
    coldStartNotice(out, `<div class="empty-state answer-morph">Asking the engine — extracting your rows exactly as pasted…</div>`);
    try {
      const rowsA = composeRows(aItems, critA);
      const rowsB = composeRows(bItems, critB);
      const rowsOut = outItems.length ? composeRows(outItems, outCrit) : [];
      let ro = null;
      const jobs = [ingestRows(rowsA, "list-a"), ingestRows(rowsB, "list-b")];
      if (rowsOut.length) jobs.push(ingestRows(rowsOut, "list-out").then((r) => r, (e) => ({ __failed: true, error: String(e && e.message || e) })));
      const settled = await Promise.all(jobs.map((p) => p.catch((e) => ({ __failed: true, error: String(e && e.message || e) }))));
      const ra = settled[0], rb = settled[1];
      ro = rowsOut.length ? settled[2] : null;
      if (stale()) return;  // a newer submit owns the output — stale ingests render nothing
      // never silently drop user input: every supplied list — including the exclusion list —
      // must extract successfully and account for every row. a short exclusion the engine
      // rejected, a network failure, a partial extraction: each is named exactly, nothing proceeds.
      const inputAudit = [];
      const auditList = (resp, rows, label, name) => {
        if (!rows.length) return;
        if (!resp || resp.__failed) { inputAudit.push(`${name}: extraction failed outright (${resp && resp.error || "no response"})`); return; }
        if (resp.status && resp.status !== "ok" && resp.status !== "extracted") {
          const msg = (((resp.errors || [])[0] || {}).message) || resp.error || resp.status;
          inputAudit.push(`${name}: the engine refused it — ${msg}`);
          return;
        }
        const nFacts = (resp.facts || []).length;
        const distinctRowList = [...new Set(rows.map((r) => r.trim()))];
        if (nFacts < distinctRowList.length) inputAudit.push(`${name}: ${distinctRowList.length} distinct row${distinctRowList.length === 1 ? "" : "s"} supplied, only ${nFacts} extracted — the unextracted row${distinctRowList.length - nFacts === 1 ? "" : "s"} would silently not count`);
        // per-row exactness: every supplied row must appear as a byte-exact evidence quote —
        // a multi-attribute row must not mask a row the engine never read
        const quotes = new Set();
        for (const f of resp.facts || []) {
          for (const ev of f.evidence || []) if (ev && ev.quote) quotes.add(ev.quote.trim());
          if (f.quote) quotes.add(f.quote.trim());
        }
        const unevidenced = distinctRowList.filter((r) => !quotes.has(r));
        if (unevidenced.length && nFacts >= distinctRowList.length) {
          inputAudit.push(`${name}: ${unevidenced.length} row${unevidenced.length === 1 ? "" : "s"} lack exact-quote evidence (${unevidenced.slice(0, 2).map((r) => "“" + (r.length > 40 ? r.slice(0, 40) + "…" : r) + "”").join(", ")}${unevidenced.length > 2 ? "…" : ""}) — extraction counted rows it cannot prove byte-exact`);
        }
      };
      auditList(ra, rowsA, "list-a", "First list");
      auditList(rb, rowsB, "list-b", "Second list");
      auditList(ro, rowsOut, "list-out", "Exclusion list");
      if (inputAudit.length) {
        out.innerHTML = `<div class="empty-state answer-morph"><strong>Input not processed — nothing was answered, because part of what you typed did not make it in.</strong><br>${inputAudit.map((x) => `• ${escHtml(x)}`).join("<br>")}<br><br>No list was partially applied: an exclusion that failed to extract cannot silently leave the item in your results. Fix the named input and run again.</div>`;
        return;
      }
      const factsA = ra.facts || [], factsB = rb.facts || [], factsOut = (ro && ro.facts) || [];
      const isCriteria = (ra.extraction || {}).engine === "deterministic-sandbox-criteria-rows-v1";
      if (!isCriteria || (!factsA.length && !factsB.length)) {
        out.innerHTML = `<div class="empty-state answer-morph"><strong>No rows extracted.</strong> The engine did not read these as criteria rows — an honest unsupported-input state, not a failure of your lists. Supported input: names one per line (we compose the pipe rows transparently), or paste your own <em>Item | attribute</em> rows verbatim. Nothing was invented to fill the gap.</div>`;
        return;
      }
      const aa = attrOf(factsA), ab = attrOf(factsB), ao = attrOf(factsOut);
      // conflicting row criteria are rejected upfront, positives AND exclusions: silently seeding
      // the dominant attribute would drop the minority rows' constraint without saying so — an
      // exclusion piped 'X | tried' beside 'Y | closed' must never half-apply. name the conflict exactly.
      const attrLabel = (id) => (id || "").replace(/^attribute:/, "").slice(0, 60);
      const conflicts = [];
      if (aa.ambiguous) conflicts.push(`the first list carries ${aa.count} distinct criteria in its rows`);
      if (ab.ambiguous) conflicts.push(`the second list carries ${ab.count} distinct criteria in its rows`);
      if (ao.ambiguous) conflicts.push(`the exclusion list carries ${ao.count} distinct criteria in its rows — applying only the dominant one would silently leave the others' items in your results`);
      if (conflicts.length) {
        out.innerHTML = `<div class="empty-state answer-morph"><strong>Conflicting criteria inside one list — nothing was answered.</strong><br>${conflicts.map((x) => `• ${escHtml(x)}`).join("<br>")}<br><br>Each list must test exactly one criterion. Split the rows so every row in a list pipes the same attribute — or run separate questions. Nothing was partially applied.</div>`;
        return;
      }
      // an exclusion criterion identical to a positive one blanket-removes everything — that is
      // never what the visitor means by 'ruled out', and the empty result would look like an answer
      if (ao.id && (ao.id === aa.id || ao.id === ab.id)) {
        out.innerHTML = `<div class="empty-state answer-morph"><strong>The exclusion rows test the same criterion a positive list requires.</strong> Ruling out items by the very attribute the other list demands would remove every item that could ever match — a trivially empty answer to a question you did not ask. Give the exclusion rows their own criterion (for example: already tried, closed down) or leave the exclusion list empty. Nothing was answered.</div>`;
        return;
      }
      if (!aa.id || !ab.id) {
        out.innerHTML = `<div class="empty-state answer-morph"><strong>One list extracted no attribute rows.</strong> Both lists need at least one row that names its criterion. Nothing is assumed.</div>`;
        return;
      }
      // piped rows carry their own attribute — when it disagrees with the criterion field, the
      // ENGINE TESTS THE ROWS' attribute, not the label. never display the field label as the
      // question asked when the rows say otherwise: disclose exactly which words were tested.
      const pipedAttrsOf = (items) => {
        const attrs = items.filter((x) => x.includes("|")).map((x) => x.split("|").pop().trim().toLowerCase().replace(/\s+/g, " "));
        return attrs.length && attrs.every((a) => a === attrs[0]) ? attrs[0] : null;
      };
      const norm = (x) => (x || "").trim().toLowerCase().replace(/\s+/g, " ");
      const mismatches = [];
      const pa = pipedAttrsOf(aItems), pb = pipedAttrsOf(bItems), po2 = pipedAttrsOf(outItems);
      if (pa && norm(critA) && pa !== norm(critA)) mismatches.push(`the first list's rows pipe "${pa}" but its criterion field says "${critA}" — the rows' own attribute is what was tested`);
      if (pb && norm(critB) && pb !== norm(critB)) mismatches.push(`the second list's rows pipe "${pb}" but its criterion field says "${critB}" — the rows' own attribute is what was tested`);
      if (po2 && norm(outCrit) && po2 !== norm(outCrit)) mismatches.push(`the exclusion rows pipe "${po2}" but the exclusion field says "${outCrit}" — the rows' own attribute is what was tested`);
      runFlags.attrMismatch = mismatches;
      if (aa.id === ab.id) {
        // identical criteria on both lists: the 'intersection' degenerates — both seeds are the
        // same attribute and the two lists union into one, silently inventing a different question
        out.innerHTML = `<div class="empty-state answer-morph"><strong>Both lists name the same criterion.</strong> With identical criteria there is no intersection to compute — every row in either list satisfies the single shared test, and merging them would answer a question you did not ask. Give each list its own criterion in your words — they can overlap in meaning, but they must not be the same label.</div>`;
        return;
      }
      const facts = factsA.concat(factsB, factsOut);
      const q = await engineIntersection(facts, aa.id, ab.id, ao.id);
      if (stale()) return;  // newer submit superseded this run before its answer arrived
      // engine-side delta vs the saved snapshot: re-extract the saved rows, diff base vs changed exactly.
      // CRITICAL correctness: each side uses its own seeds — the base side the baseline's attributes,
      // the changed side the CURRENT attributes. reusing base seeds for the changed side compared a
      // different question than the one on screen whenever an exclusion was first added or a
      // criterion renamed.
      let delta = null;
      if (stale()) return;
      const prevSnapshot = lsReadSnapshot(critA, critB, outCrit, { aa: aa.id, ab: ab.id, ao: ao.id });
      if (prevSnapshot && prevSnapshot.rowsA && q && (q.status === "ok" || q.status === "empty")) {
        try {
          const pj = [ingestRows(prevSnapshot.rowsA, "list-a"), ingestRows(prevSnapshot.rowsB, "list-b")];
          if (prevSnapshot.rowsOut && prevSnapshot.rowsOut.length) pj.push(ingestRows(prevSnapshot.rowsOut, "list-out"));
          const [pa, pb, po] = await Promise.all(pj);
          const baseInputsOk = [pa, pb].every((r) => r && !r.__failed && Array.isArray(r.facts))
            && (!prevSnapshot.rowsOut || !prevSnapshot.rowsOut.length || (po && !po.__failed && Array.isArray(po.facts)));
          if (!baseInputsOk) throw new Error("baseline rows failed re-extraction");
          // the baseline rows are audited exactly like live input — a silently degraded baseline
          // extraction would compare a different question than the one that was saved
          const baseAudit = [];
          const auditBase = (resp, rows, name) => {
            if (!rows || !rows.length) return;
            const distinctRowList = [...new Set(rows.map((r) => r.trim()))];
            const quotes = new Set();
            for (const f of resp.facts || []) {
              for (const ev of f.evidence || []) if (ev && ev.quote) quotes.add(ev.quote.trim());
              if (f.quote) quotes.add(f.quote.trim());
            }
            if ((resp.facts || []).length < distinctRowList.length || distinctRowList.some((r) => !quotes.has(r))) {
              baseAudit.push(`saved ${name} did not re-extract byte-exact`);
            }
          };
          auditBase(pa, prevSnapshot.rowsA, "first list");
          auditBase(pb, prevSnapshot.rowsB, "second list");
          if (prevSnapshot.rowsOut && prevSnapshot.rowsOut.length) auditBase(po, prevSnapshot.rowsOut, "exclusion list");
          if (baseAudit.length) throw new Error(baseAudit.join("; ") + " — the saved baseline cannot be re-proven, so no diff is claimed");
          const pfacts = (pa.facts || []).concat(pb.facts || [], (po && po.facts) || []);
          const paa = attrOf(pa.facts || []), pab = attrOf(pb.facts || []), pao = attrOf((po && po.facts) || []);
          if ((paa.ambiguous || pab.ambiguous || pao.ambiguous)) throw new Error("the saved baseline's rows carry conflicting criteria — the comparison question cannot be reconstructed exactly");
          // legacy tuple mismatch — the legacy snapshot is a DIFFERENT question entirely:
          // it is ignored for diff/accept/undo exactly as if absent, never copied, never compared.
          // comparing two different questions would render dropped/appeared claims across
          // unrelated answer sets — the exact fabrication this key design exists to prevent.
          const legacyMismatch = prevSnapshot.__legacyUnmigrated
            && (paa.id !== aa.id || pab.id !== ab.id || (pao.id || "") !== (ao.id || ""));
          if (legacyMismatch) throw new Error("legacy-baseline-tuple-mismatch — different question, not compared");
          if (paa.id && pab.id) {
            // deferred legacy migration: the re-extracted baseline attributes must equal the
            // tested tuple exactly — piped rows that resolve to different criteria prove the
            // legacy snapshot is a DIFFERENT question and must never occupy this question's key
            if (prevSnapshot.__legacyUnmigrated) {
              const clean = Object.assign({}, prevSnapshot);
              delete clean.__legacyUnmigrated;
              localStorage.setItem(lsKeyForIds(aa.id, ab.id, ao.id), JSON.stringify(clean));
              runFlags.legacyProven = true;
            }
            const baseQ = buildSeedsClauses(paa.id, pab.id, pao.id);
            const curQ = buildSeedsClauses(aa.id, ab.id, ao.id);
            const d = await post("/v1/query/diff", {
              base: mkQuery(baseQ.seeds, baseQ.clauses, pfacts, "lists-base-" + Date.now()),
              changed: mkQuery(curQ.seeds, curQ.clauses, facts, "lists-cur-" + Date.now()),
            });
            // verify the diff's changed side IS the visible answer — never compare unrelated questions
            // compare the FULL sets — matches_full carries the unsliced answer when the engine
            // truncates the display slice; visible-slice equality would ignore the tail entirely
            const visPool = Array.isArray(q.matches_full) ? q.matches_full : (q.matches || []);
            const chSide = d.changed || {};
            const chPool = Array.isArray(chSide.matches_full) ? chSide.matches_full : (chSide.matches || []);
            const visibleIds = new Set(visPool.map((m) => m.entity_id));
            const changedIds = new Set(chPool.map((m) => m.entity_id));
            const sameSet = visibleIds.size === changedIds.size && [...visibleIds].every((x) => changedIds.has(x));
            if (!sameSet) {
              throw new Error("diff-changed-set diverged from the visible answer");
            }
            // completeness on BOTH sides: difference.complete plus each side's coverage — a partial
            // diff is worse than no diff, because dropped/appeared claims look exact
            if (!d.difference || d.difference.complete !== true) throw new Error("difference not explicitly complete");
            for (const side of [d.base, d.changed]) {
              if (!side || !side.coverage || side.coverage.complete !== true) throw new Error("one side's coverage not explicitly complete");
              if (side.scratch_incomplete) throw new Error("one side flagged scratch-incomplete");
            }
            delta = d.difference || null;
            if (delta) {
              // distinguish re-versioned proof from materially changed supporting rows.
              // proof_changed fires on ANY fingerprint difference — including a pure source-version
              // bump where every quote, offset, evidence and assertion id is byte-identical.
              // the two are different facts: one is 'the same rows, re-issued under a new version',
              // the other is 'the rows themselves changed'. compare ignoring source_version exactly.
              const proofRows = (side) => {
                const out = {};
                const pool = ((side || {}).matches_full || (side || {}).matches) || [];
                for (const m of pool) {
                  const rows = [];
                  for (const pp of (m.proof_paths || [])) {
                    for (const st of (pp.steps || [])) {
                      for (const ev of (Array.isArray(st.support) ? st.support : [])) {
                        // identity four per the versioned-proof contract: quote, offsets, assertion.
                        // evidence ids are version-bound — a pure re-version re-issues them, so
                        // including them would classify every re-version as material.
                        rows.push([st.assertion_id || "", ev.quote || "",
                                   ev.start_offset, ev.end_offset].join("\u0001"));
                      }
                    }
                  }
                  out[m.entity_id] = rows.sort().join("\n");
                }
                return out;
              };
              const baseRows = proofRows(d.base), chRows = proofRows(d.changed);
              delta.__proofVersionedOnly = [];
              delta.__proofMaterial = [];
              for (const eid of (delta.proof_changed || [])) {
                const x = typeof eid === "string" ? eid : (eid.entity_id || "");
                if (!(x in baseRows) || !(x in chRows)) { delta.__proofMaterial.push(x); continue; }
                if (baseRows[x] === chRows[x]) delta.__proofVersionedOnly.push(x);
                else delta.__proofMaterial.push(x);
              }
              delta.__names = {};
              for (const side of [d.base, d.changed]) {
                // matches_full carries the unsliced set when the engine truncates the display
                // slice — names must never be reverse-engineered from salted slugs
                const pool = ((side || {}).matches_full || (side || {}).matches) || [];
                for (const m of pool) delta.__names[m.entity_id] = displayName(m);
                for (const m of ((side || {}).matches) || []) if (!delta.__names[m.entity_id]) delta.__names[m.entity_id] = displayName(m);
              }
              // negative hits name exactly what the not-clause removed — the 'ruled out' class
              // negative_hits is keyed by entity id — the engine's exact record of what the
              // not-clause removed. names come from the key slugs only as a last resort; the
              // exclusion rows themselves are the visitor's own words and name them better.
              const nhRaw = (d.changed || {}).negative_hits || (q || {}).negative_hits || {};
              const nhIds = Array.isArray(nhRaw)
                ? nhRaw.map((x) => (typeof x === "string" ? x : (x.entity_id || "")))
                : Object.keys(nhRaw);
              delta.__ruledOutIds = new Set(nhIds);
              // when the criteria themselves changed, say so — dropped/appeared is still factual,
              // but the visitor must know the question moved, not just the lists
              if (paa.id !== aa.id || pab.id !== ab.id) delta.__questionMoved = true;
              if ((pao.id || "") !== (ao.id || "")) delta.__exclusionChanged = true;
            }
          }
        } catch (e) {
          const msg = String(e && e.message || e);
          // a legacy tuple mismatch is not a failed comparison — it is correctly NO comparison:
          // the questions differ, so nothing is claimed and nothing is rendered as a failure.
          delta = msg.startsWith("legacy-baseline-tuple-mismatch") ? null : { __failed: msg };
        }
      }
      if (stale()) return;
      const mism = runFlags.attrMismatch || [];
      const ambNote = mism.length ? `<p class="src" style="font-size:10px; color:#8a6d1d">${mism.map(escHtml).join("<br>")}</p>` : "";
      const storeKey = lsKeyForIds(aa.id, ab.id, ao.id);
      // never accept an incomplete answer as a baseline: coverage.complete must be explicitly true,
      // scratch must not be flagged incomplete — a partial answer is displayed with its disclosure
      // but never becomes the thing tomorrow's diff is measured against
      const coverageComplete = q && q.coverage && q.coverage.complete === true && !q.scratch_incomplete;
      const runOk = q && (q.status === "ok" || q.status === "empty") && Array.isArray(q.matches) && coverageComplete;
      renderLists(q, critA, critB, delta, ambNote, storeKey);
      // never overwrite failed baselines, never create a baseline from a failed run:
      // storage writes happen only when the engine answered this exact question successfully
      if (runOk) {
        const snapshot = {
          critA, critB, outCrit, aItems, bItems, rowsA, rowsB, rowsOut,
          outItemsText: outItems.join("\n"),
          // raw textarea strings, byte-exact — undo restores what the visitor actually typed,
          // blank lines, spacing and trailing newline included. the trimmed item arrays are
          // provenance for the engine rows, never a substitute for the visitor's own text.
          rawA: rawA0, rawB: rawB0,
          rawOut: rawOut0,
          savedAt: new Date().toISOString().slice(0, 10),
        };
        const legacyUnproven = prevSnapshot && prevSnapshot.__legacyUnmigrated && !runFlags.legacyProven;
        if (!prevSnapshot || !prevSnapshot.rowsA || legacyUnproven) {
          // first run of THIS question only: becomes its baseline. other questions keep their own.
          localStorage.setItem(storeKey, JSON.stringify(snapshot));
          localStorage.setItem(LS_LAST, storeKey);
        }
        const acc = document.getElementById("lists-accept-baseline");
        if (acc) acc.addEventListener("click", () => {
          // keep the pre-accept state so undo can restore it exactly — the accept is reversible
          const prior = localStorage.getItem(storeKey);
          if (prior) localStorage.setItem(lsBackupKeyForIds(aa.id, ab.id, ao.id), prior);
          localStorage.setItem(storeKey, JSON.stringify(snapshot));
          localStorage.setItem(LS_LAST, storeKey);
          acc.textContent = "saved — this is the baseline now";
          acc.disabled = true;
          // undoing the ACCEPT is offered exactly once, here — distinct from undoing an edit.
          // it restores the pre-accept snapshot as the baseline AND into the inputs, byte-exact.
          const unAcc = document.createElement("button");
          unAcc.className = "chip";
          unAcc.style.marginLeft = "0.3rem";
          unAcc.textContent = "undo the accept";
          unAcc.addEventListener("click", () => {
            const backup = JSON.parse(localStorage.getItem(lsBackupKeyForIds(aa.id, ab.id, ao.id)) || "null");
            if (!backup) { unAcc.disabled = true; return; }
            localStorage.setItem(storeKey, JSON.stringify(backup));
            localStorage.removeItem(lsBackupKeyForIds(aa.id, ab.id, ao.id));
            $l("list-a").value = backup.rawA !== undefined ? backup.rawA : (backup.aItems || []).join("\n");
            $l("list-b").value = backup.rawB !== undefined ? backup.rawB : (backup.bItems || []).join("\n");
            $l("list-a-crit").value = backup.critA || "";
            $l("list-b-crit").value = backup.critB || "";
            if ($l("list-out")) $l("list-out").value = backup.rawOut !== undefined ? backup.rawOut : (backup.outItemsText || "");
            if ($l("list-out-crit")) $l("list-out-crit").value = backup.outCrit || "";
            unAcc.remove();
            out.innerHTML = `<p class="src">the accept is undone — your earlier saved lists are the baseline again, restored byte-exact into every input.</p>`;
          });
          acc.parentElement.appendChild(unAcc);
        });
      } else {
        const acc = document.getElementById("lists-accept-baseline");
        if (acc) { acc.disabled = true; acc.textContent = "baseline unchanged — this run did not complete"; }
      }
    } catch (e) {
      // errors respect ownership exactly like success: a stale run's failure must never
      // overwrite the newer run's output — not even with honest error copy.
      if (stale()) return;
      out.innerHTML = `<div class="empty-state answer-morph"><strong>The engine is unreachable.</strong> Nothing is extracted, nothing is assumed — the lists tool never falls back to canned output.</div>`;
    }
  });

  // return visit: the visitor's saved question is already in the inputs when the page opens —
  // exclusions and criteria too, byte-exact, so editing one list is a one-line change
  try {
    const lastKey = localStorage.getItem(LS_LAST);
    const snap = lastKey && JSON.parse(localStorage.getItem(lastKey) || "null");
    if (snap && snap.rowsA && !$l("list-a").value.trim()) {
      $l("list-a-crit").value = snap.critA || "";
      $l("list-b-crit").value = snap.critB || "";
      $l("list-a").value = snap.rawA !== undefined ? snap.rawA : (snap.aItems || []).join("\n");
      $l("list-b").value = snap.rawB !== undefined ? snap.rawB : (snap.bItems || []).join("\n");
      if ($l("list-out")) $l("list-out").value = snap.rawOut !== undefined ? snap.rawOut : (snap.outItemsText || "");
      if ($l("list-out-crit")) $l("list-out-crit").value = snap.outCrit || "";
      // returning visitor: their question is what matters — the explainer and example button step
      // back so the prefilled inputs (their actual question) are the first thing on screen
      const explainer = document.querySelector("h2#lists + p");
      if (explainer) {
        const det = document.createElement("details");
        det.style.cssText = "font-size:0.85rem; color:var(--soft); margin:0.2rem 0 0.4rem";
        det.innerHTML = "<summary>how this works + where your rows go</summary>" + explainer.innerHTML;
        explainer.replaceWith(det);
      }
      const exBtn = document.getElementById("lists-example");
      if (exBtn && exBtn.parentElement) exBtn.parentElement.style.display = "none";
    }
  } catch (e) { /* prefill is a convenience — the tool works without it */ }

  const ex = document.getElementById("lists-example");
  if (ex) ex.addEventListener("click", () => {
    $l("list-a-crit").value = "open when I'm free";
    $l("list-a").value = "Cedar Bakery\nNightowl Books\nRiverside Pool\nThe Copy Shop";
    $l("list-b-crit").value = "in my budget";
    $l("list-b").value = "Nightowl Books\nThe Copy Shop\nGranite Climbing Gym";
    $l("list-out").value = "The Copy Shop";
    ex.textContent = "example loaded — edit anything, or run as-is";
  });
})();
