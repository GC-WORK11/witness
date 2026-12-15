/* Witness evidence constellation — pure SVG force-lite graph, no dependencies.
   Phases: extraction bloom -> connect traversal -> answer ignition -> retraction ripple -> undo restore. */
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const G = {
    nodes: new Map(), edges: new Map(), svg: null, raf: null,
    W: 720, H: 340, dirty: true, photons: [], rings: [], frozen: false, settleFrames: 0,
  };

  function el(tag, attrs) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }

  function mount(container) {
    // portrait geometry on narrow screens: the 720-wide landscape viewBox shrinks to half-scale
    // on a phone, making labels illegible — a tall layout keeps fonts near true size
    const cw = container.clientWidth || window.innerWidth || 720;
    if (cw < 520) { G.W = 360; G.H = 520; G.portrait = true; } else { G.W = 1060; G.H = 560; G.portrait = false; }
    const svg = el("svg", { viewBox: `0 0 ${G.W} ${G.H}`, width: "100%", style: "display:block;border-radius:12px;background:linear-gradient(160deg, #f9f5ec 0%, #f3edde 100%);border:1px solid #d9d1c1;margin:0.9rem 0 0.4rem" });
    svg.innerHTML = `<defs>
      <radialGradient id="wg-glow" cx="50%" cy="50%" r="50%"><stop offset="0%" stop-color="#8a4b12" stop-opacity="0.35"/><stop offset="100%" stop-color="#8a4b12" stop-opacity="0"/></radialGradient>
      <radialGradient id="wg-glow-teal" cx="50%" cy="50%" r="50%"><stop offset="0%" stop-color="#14554c" stop-opacity="0.3"/><stop offset="100%" stop-color="#14554c" stop-opacity="0"/></radialGradient>
    </defs>`;
    G.edgeLayer = el("g", {}); G.nodeLayer = el("g", {}); G.fxLayer = el("g", {});
    svg.appendChild(G.edgeLayer); svg.appendChild(G.nodeLayer); svg.appendChild(G.fxLayer);
    container.innerHTML = ""; container.appendChild(svg);
    G.svg = svg;

    // bulletproof picking: hit-test in svg coordinate space — immune to paint order and pointer-events quirks
    svg.addEventListener("click", (ev) => {
      const pt = svg.createSVGPoint(); pt.x = ev.clientX; pt.y = ev.clientY;
      const loc = pt.matrixTransform(svg.getScreenCTM().inverse());
      // nodes first — tighter radius
      let bestN = null, bestNd = 26;
      for (const n of G.nodes.values()) {
        const d = Math.hypot(n.x - loc.x, n.y - loc.y);
        if (d < bestNd) { bestNd = d; bestN = n; }
      }
      if (bestN) { if (api.onNodeClick) api.onNodeClick(bestN.id); return; }
      // edges: point-to-segment distance
      let bestE = null, bestEd = 14;
      for (const e of G.edges.values()) {
        const a = G.nodes.get(e.from), b = G.nodes.get(e.to);
        if (!a || !b) continue;
        const dx = b.x - a.x, dy = b.y - a.y;
        const len2 = dx * dx + dy * dy || 1;
        let t = ((loc.x - a.x) * dx + (loc.y - a.y) * dy) / len2;
        t = Math.max(0, Math.min(1, t));
        const px = a.x + t * dx, py = a.y + t * dy;
        const d = Math.hypot(px - loc.x, py - loc.y);
        if (d < bestEd) { bestEd = d; bestE = e; }
      }
      if (bestE && api.onEdgeClick) api.onEdgeClick(bestE.id);
    });
    return svg;
  }

  function tick() {
    // force-lite: repulsion + springs + bipartite bias + center gravity
    const ns = [...G.nodes.values()];
    for (const a of ns) { a.fx = 0; a.fy = 0; }
    for (let i = 0; i < ns.length; i++) for (let j = i + 1; j < ns.length; j++) {
      const a = ns[i], b = ns[j];
      let dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy || 1;
      const f = Math.min((G.portrait ? 6800 : 9000) / d2, 7);
      a.fx += dx / Math.sqrt(d2) * f; a.fy += dy / Math.sqrt(d2) * f;
      b.fx -= dx / Math.sqrt(d2) * f; b.fy -= dy / Math.sqrt(d2) * f;
    }
    for (const e of G.edges.values()) {
      const a = G.nodes.get(e.from), b = G.nodes.get(e.to);
      if (!a || !b) continue;
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1;
      const f = (d - (G.portrait ? 130 : 205)) * 0.006;
      a.fx += dx / d * f * d * 0.02; a.fy += dy / d * f * d * 0.02;
      b.fx -= dx / d * f * d * 0.02; b.fy -= dy / d * f * d * 0.02;
    }
    for (const n of ns) {
      if (G.portrait) {
        const biasY = n.kind === "person" ? G.H * 0.18 : G.H * 0.82;
        n.fx += (G.W / 2 - n.x) * 0.004;
        n.fy += (biasY - n.y) * 0.022 + (G.H / 2 - n.y) * 0.0004;
      } else {
        const biasX = n.kind === "person" ? G.W * 0.2 : G.W * 0.8;
        n.fx += (biasX - n.x) * 0.022 + (G.W / 2 - n.x) * 0.0004;
        n.fy += (G.H / 2 - n.y) * (G.portrait ? 0.004 : 0.012);
      }
      n.vx = (n.vx + n.fx) * 0.82; n.vy = (n.vy + n.fy) * 0.82;
      if (!G.frozen) {
        n.x = Math.max(46, Math.min(G.W - 46, n.x + n.vx));
        if (G.portrait) {
          n.y = Math.max(34, Math.min(G.H - 30, n.y + n.vy));
        } else {
          n.y = Math.max(128, Math.min(G.H - 128, n.y + n.vy));
        }
      }
    }
    // settle detection: freeze the layout once motion is imperceptible — clickable edges, calmer canvas
    let ke = 0;
    for (const n of G.nodes.values()) ke += Math.abs(n.vx) + Math.abs(n.vy);
    if (!G.frozen && G.settleFrames !== undefined && ke < 0.35) {
      G.settleFrames++;
      if (G.settleFrames > 25) { G.frozen = true; for (const n of G.nodes.values()) { n.vx = 0; n.vy = 0; } }
    } else if (ke >= 0.35) { G.settleFrames = 0; }
    if (G.frozen && (G.photons.length || G.rings.length)) { /* keep fx animating on the frozen layout */ }
    render();
    // photons
    const now = performance.now();
    G.photons = G.photons.filter((p) => now - p.t0 < p.dur);
    G.rings = G.rings.filter((r) => now - r.t0 < r.dur);
    if (G.running) G.raf = requestAnimationFrame(tick);
  }

  function start() {
    if (!G.running) { G.running = true; G.raf = requestAnimationFrame(tick); }
  }

  function render() {
    if (!G.svg) return;
    for (const e of G.edges.values()) {
      const a = G.nodes.get(e.from), b = G.nodes.get(e.to);
      if (!a || !b || !e.el) continue;
      if (e.torn || e.heal) {
        let t0f = 0, t1f = 1;
        if (e.torn) {
          const t = Math.min(1, (performance.now() - e.tear.t0) / e.tear.dur);
          const ez = 1 - Math.pow(1 - t, 2.4);
          t0f = 0.5 - 0.42 * ez; t1f = 0.5 + 0.42 * ez;
          e.el.setAttribute("x1", a.x); e.el.setAttribute("y1", a.y);
          e.el.setAttribute("x2", a.x + (b.x - a.x) * t0f); e.el.setAttribute("y2", a.y + (b.y - a.y) * t0f);
          if (e.stub) {
            e.stub.setAttribute("x1", a.x + (b.x - a.x) * t1f); e.stub.setAttribute("y1", a.y + (b.y - a.y) * t1f);
            e.stub.setAttribute("x2", b.x); e.stub.setAttribute("y2", b.y);
          }
        } else {
          const t = Math.min(1, (performance.now() - e.heal.t0) / e.heal.dur);
          if (t >= 1) {
            e.heal = null;
            if (e.stub) { e.stub.remove(); e.stub = null; }
            e.el.setAttribute("x1", a.x); e.el.setAttribute("y1", a.y);
            e.el.setAttribute("x2", b.x); e.el.setAttribute("y2", b.y);
          } else {
            const ez = 1 - Math.pow(1 - t, 2.4);
            const g = 0.42 * (1 - ez);
            t0f = 0.5 - g; t1f = 0.5 + g;
            e.el.setAttribute("x1", a.x); e.el.setAttribute("y1", a.y);
            e.el.setAttribute("x2", a.x + (b.x - a.x) * t0f); e.el.setAttribute("y2", a.y + (b.y - a.y) * t0f);
            if (e.stub) {
              e.stub.setAttribute("x1", a.x + (b.x - a.x) * t1f); e.stub.setAttribute("y1", a.y + (b.y - a.y) * t1f);
              e.stub.setAttribute("x2", b.x); e.stub.setAttribute("y2", b.y);
            }
          }
        }
      } else {
      e.el.setAttribute("x1", a.x); e.el.setAttribute("y1", a.y);
      e.el.setAttribute("x2", b.x); e.el.setAttribute("y2", b.y);
      }
      if (e.hit) {
        e.hit.setAttribute("x1", a.x); e.hit.setAttribute("y1", a.y);
        e.hit.setAttribute("x2", b.x); e.hit.setAttribute("y2", b.y);
      }
      if (e.label) {
        e.label.setAttribute("x", (a.x + b.x) / 2); e.label.setAttribute("y", (a.y + b.y) / 2 - 4);
      }
    }
    for (const n of G.nodes.values()) {
      if (!n.g) continue;
      n.g.setAttribute("transform", `translate(${n.x},${n.y}) scale(${n.scale})`);
    }
    const now = performance.now();
    for (const p of G.photons) {
      const t = Math.min(1, (now - p.t0) / p.dur);
      const e = G.edges.get(p.edge);
      if (!e) continue;
      const a = G.nodes.get(e.from), b = G.nodes.get(e.to);
      if (!a || !b) continue;
      p.el.setAttribute("cx", a.x + (b.x - a.x) * t);
      p.el.setAttribute("cy", a.y + (b.y - a.y) * t);
      p.el.setAttribute("opacity", 1 - t * 0.3);
    }
    for (const r of G.rings) {
      const t = Math.min(1, (now - r.t0) / r.dur);
      r.el.setAttribute("r", 8 + t * r.maxR);
      r.el.setAttribute("opacity", 0.75 * (1 - t));
    }
  }

  function nameOf(id) {
    return id.replace(/^(person|film):/, "").replace(/^sb-visitor-sources-/, "").replace(/^sb-/, "").replace(/^[0-9a-f]{6,} /, "").replace(/^[0-9a-f]{6,}-/, "").replace(/-film$/, "").replace(/[- ][0-9a-fA-F]{6,}$/, "").replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  }

  const api = {
    onEdgeClick: null,
    onNodeClick: null,
    mount,
    build(facts) {
      G.frozen = false; G.settleFrames = 0;
      if (!G.svg) return;
      G.nodes.clear(); G.edges.clear(); G.photons = []; G.rings = [];
      G.edgeLayer.innerHTML = ""; G.nodeLayer.innerHTML = ""; G.fxLayer.innerHTML = "";
      const seen = new Set();
      let i = 0;
      for (const f of facts) {
        for (const [id, kind] of [[f.from_id, "person"], [f.to_id, "film"]]) {
          if (!seen.has(id)) {
            seen.add(id);
            const n = G.portrait ? {
              id, kind, x: G.W * 0.14 + Math.random() * G.W * 0.72,
              y: (kind === "person" ? G.H * 0.18 : G.H * 0.82) + (Math.random() - 0.5) * 160, vx: 0, vy: 0, scale: 0, born: performance.now() + i * 130,
            } : {
              id, kind, x: (kind === "person" ? G.W * 0.2 : G.W * 0.8) + (Math.random() - 0.5) * 260,
              y: G.H * 0.35 + Math.random() * G.H * 0.3, vx: 0, vy: 0, scale: 0, born: performance.now() + i * 130,
            };
            const g = el("g", { transform: `translate(${n.x},${n.y}) scale(0)`, style: "transition:none" });
            const glowR = kind === "film" ? 34 : 26;
            const glow = el("circle", { r: glowR, fill: kind === "film" ? "url(#wg-glow)" : "url(#wg-glow-teal)", opacity: 0, class: "wg-noglow" });
            const c = el("circle", { r: kind === "film" ? 15 : 11, fill: kind === "film" ? "#fbf7ee" : "#f4efe3", stroke: kind === "film" ? "#8a4b12" : "#1b1a17", "stroke-width": 1.8 });
            const fs = G.portrait ? "12" : "10.5";
            const t = el("text", { y: kind === "film" ? 32 : 27, "text-anchor": "middle", fill: "#1b1a17", "font-size": fs, "font-family": "inherit" });
            const lim = G.portrait ? 18 : 20;
            t.textContent = nameOf(id).length > lim ? nameOf(id).slice(0, lim - 1) + "…" : nameOf(id);
            g.style.cursor = "pointer";
            g.addEventListener("click", () => { if (api.onNodeClick) api.onNodeClick(id); });
            g.appendChild(glow); g.appendChild(c); g.appendChild(t);
            n.g = g; n.glow = glow; n.circle = c;
            G.nodes.set(id, n);
            G.nodeLayer.appendChild(g);
            i++;
          }
        }
        const hitEl = el("line", { stroke: "rgba(0,0,0,0)", "stroke-width": 22, "pointer-events": "stroke", style: "cursor:pointer" });
        hitEl.addEventListener("click", () => { if (api.onEdgeClick) api.onEdgeClick(f.id); });
        const edgeEl = el("line", { stroke: f.type === "DIRECTED" ? "#8a4b12" : f.type === "WROTE" ? "#5c4a7a" : "#14554c", "stroke-width": 1.7, opacity: 0.75, "stroke-linecap": "round", "pointer-events": "none" });
        const lab = el("text", { "text-anchor": "middle", fill: "#6b5f4a", "font-size": G.portrait ? "9.5" : "8.5", "pointer-events": "none" });
        lab.textContent = f.type === "APPEARED_IN" ? "cast" : f.type.toLowerCase();
        G.edgeLayer.appendChild(hitEl); G.edgeLayer.appendChild(edgeEl); G.edgeLayer.appendChild(lab);
        G.edges.set(f.id, { id: f.id, from: f.from_id, to: f.to_id, el: edgeEl, hit: hitEl, label: lab, type: f.type });
      }
      // staggered bloom
      const bloom = () => {
        const now = performance.now();
        let pending = false;
        for (const n of G.nodes.values()) {
          const t = Math.max(0, Math.min(1, (now - n.born) / 480));
          if (t < 1) pending = true;
          const ease = t === 0 ? 0 : 1 + 2.2 * Math.pow(t - 1, 3) + 1.2 * Math.pow(t - 1, 2); // soft back-out
          n.scale = Math.max(0, Math.min(1.06, ease)) * (t >= 1 ? 1 : 1);
          if (t >= 1) n.scale = 1;
        }
        render();
        if (pending) requestAnimationFrame(bloom);
      };
      requestAnimationFrame(bloom);
      start();
    },

    pulse(nodeId) {
      const n = G.nodes.get(nodeId);
      if (!n || !G.svg) return;
      n.circle.setAttribute("stroke-width", 3);
      const ring = el("circle", { cx: n.x, cy: n.y, r: 8, fill: "none", stroke: "#8a4b12", "stroke-width": 1.8, opacity: 0.8 });
      G.fxLayer.appendChild(ring);
      G.rings.push({ el: ring, t0: performance.now(), dur: 1100, maxR: 42 });
      const upd = () => { ring.setAttribute("cx", n.x); ring.setAttribute("cy", n.y); if (G.rings.find((r) => r.el === ring)) requestAnimationFrame(upd); };
      upd();
    },

    traverse(factIds, done) {
      if (!G.svg) { if (done) done(); return; }
      let k = 0;
      for (const fid of factIds) {
        const e = G.edges.get(fid);
        if (!e) continue;
        const a = G.nodes.get(e.from), b = G.nodes.get(e.to);
        if (!a || !b) continue;
        const dot = el("circle", { r: 4.5, fill: "#8a4b12", cx: a.x, cy: a.y });
        G.fxLayer.appendChild(dot);
        G.photons.push({ el: dot, edge: fid, t0: performance.now() + k * 260, dur: 900 });
        e.el.setAttribute("stroke-width", 2.6);
        e.el.setAttribute("opacity", 0.95);
        setTimeout(() => { const dead = G.photons.find((p) => p.el === dot); if (!dead) dot.remove(); }, k * 260 + 1400);
        k++;
      }
      if (done) setTimeout(done, k * 260 + 900);
    },

    ignite(entityIds) {
      if (!G.svg) return;
      for (const n of G.nodes.values()) n.glow.setAttribute("opacity", 0);
      for (const id of entityIds) {
        const n = G.nodes.get(id);
        if (!n) continue;
        const t0 = performance.now();
        const anim = () => {
          const t = Math.min(1, (performance.now() - t0) / 900);
          n.glow.setAttribute("opacity", String(0.28 + 0.5 * Math.abs(Math.sin(t * Math.PI * 2)) * (1 - t * 0.4) + t * 0.3));
          if (t < 1) requestAnimationFrame(anim);
          else n.glow.setAttribute("opacity", "0.75");
        };
        anim();
      }
    },

    dimAll() {
      for (const n of G.nodes.values()) n.glow.setAttribute("opacity", 0);
    },

    retractEdge(fid) {
      const e = G.edges.get(fid);
      if (!e) return;
      if (!e.stub) {
        e.stub = el("line", { stroke: e.el.getAttribute("stroke"), "stroke-width": 1.4, opacity: 0.5, "stroke-linecap": "round" });
        G.edgeLayer.appendChild(e.stub);
      }
      e.el.setAttribute("stroke-linecap", "round");
      e.tear = { t0: performance.now(), dur: 520 };
      e.torn = true;
      e.el.setAttribute("opacity", 0.5);
      e.el.setAttribute("stroke-width", 1.4);
      e.el.removeAttribute("stroke-dasharray");
      if (e.label) e.label.setAttribute("opacity", 0.25);
      // shockwave from the edge midpoint
      const a = G.nodes.get(e.from), b = G.nodes.get(e.to);
      if (a && b) {
        const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
        const ring = el("circle", { cx: mx, cy: my, r: 6, fill: "none", stroke: "#c2703d", "stroke-width": 1.8, opacity: 0.8 });
        G.fxLayer.appendChild(ring);
        G.rings.push({ el: ring, t0: performance.now(), dur: 1300, maxR: 90 });
        const upd = () => {
          const a2 = G.nodes.get(e.from), b2 = G.nodes.get(e.to);
          if (a2 && b2) { ring.setAttribute("cx", (a2.x + b2.x) / 2); ring.setAttribute("cy", (a2.y + b2.y) / 2); }
          if (G.rings.find((r) => r.el === ring)) requestAnimationFrame(upd); else ring.remove();
        };
        upd();
      }
    },

    restoreEdge(fid) {
      const e = G.edges.get(fid);
      if (!e) return;
      e.torn = false;
      e.heal = { t0: performance.now(), dur: 420 };
      e.el.removeAttribute("stroke-dasharray");
      e.el.setAttribute("opacity", 0.85);
      e.el.setAttribute("stroke-width", 1.8);
      if (e.label) e.label.setAttribute("opacity", 1);
      const a = G.nodes.get(e.from), b = G.nodes.get(e.to);
      if (a && b) {
        const dot = el("circle", { r: 4, fill: "#14554c", cx: a.x, cy: a.y });
        G.fxLayer.appendChild(dot);
        G.photons.push({ el: dot, edge: fid, t0: performance.now(), dur: 700 });
        setTimeout(() => dot.remove(), 900);
      }
    },

    edgeMid(fid) {
      const e = G.edges.get(fid);
      if (!e) return null;
      const a = G.nodes.get(e.from), b = G.nodes.get(e.to);
      if (!a || !b) return null;
      return { mx: (a.x + b.x) / 2, my: (a.y + b.y) / 2, dx: b.x - a.x, dy: b.y - a.y };
    },
    viewSize() { return { w: G.W, h: G.H }; },
    graphCenter() {
      const ns = [...G.nodes.values()];
      if (!ns.length) return { x: G.W / 2, y: G.H / 2 };
      return { x: ns.reduce((q, n) => q + n.x, 0) / ns.length, y: ns.reduce((q, n) => q + n.y, 0) / ns.length };
    },
    leader(fid, x2, y2, show) {
      const e = G.edges.get(fid);
      if (!e) return;
      if (!e.leaderEl) {
        e.leaderEl = el("line", { stroke: "#978a6e", "stroke-width": 1.1, "stroke-dasharray": "1.5 4", opacity: 0.85, "pointer-events": "none" });
        G.fxLayer.appendChild(e.leaderEl);
      }
      const a = G.nodes.get(e.from), b = G.nodes.get(e.to);
      if (!a || !b) return;
      e.leaderEl.setAttribute("x1", (a.x + b.x) / 2);
      e.leaderEl.setAttribute("y1", (a.y + b.y) / 2);
      e.leaderEl.setAttribute("x2", x2);
      e.leaderEl.setAttribute("y2", y2);
      e.leaderEl.style.display = show === false ? "none" : "";
    },
    dropLeaders() {
      for (const e of G.edges.values()) if (e.leaderEl) { e.leaderEl.remove(); e.leaderEl = null; }
    },

    factIdsFor(personA, personB) {
      // edges incident to either selected person — the traversal paths
      const out = [];
      for (const e of G.edges.values()) {
        if (e.from === personA || e.from === personB) out.push(e.id);
      }
      return out;
    },
  };

  window.WitGraph = api;
})();
