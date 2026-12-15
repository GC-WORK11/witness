// api-client.js — the shared Witness API client shell (IC-005, strict validation).
// engine ships — the UI never changes. Everything the contract forbids is validated
// at runtime, not assumed.

/* ---------------- structured errors ---------------- */
class WitnessError extends Error {
  constructor(code, message, { retryable = false, detail = null } = {}) {
    super(message);
    this.code = code;         // 'timeout' | 'network' | 'invalid_response' | 'failed_status' | 'forbidden_content' | 'privacy_violation'
    this.retryable = retryable;
    this.detail = detail;     // violations list / status body — renderable, never a raw exception
  }
  userMessage() {
    switch (this.code) {
      case "timeout": return "The search service did not answer in time. Nothing was saved — you can retry.";
      case "network": return "The search service is unreachable right now. Nothing was saved — you can retry.";
      case "invalid_response": return "The service answered in a shape this app cannot verify. The answer is hidden rather than trusted.";
      case "failed_status": return `The evaluation failed for a stated reason — nothing is claimed either way. ${this.message}`;
      case "forbidden_content": return "The response carried content this app is forbidden to display. It was rejected, not shown.";
      case "privacy_violation": return "Internal error: a request tried to carry personal state. It was blocked before sending.";
      case "challenge_incomplete": return this.message;
      default: return "Something went wrong — nothing was saved.";
    }
  }
}

/* ---------------- runtime validation ---------------- */
const FORBIDDEN_CONTENT_KEYS = [
  "gold", "gold_answers", "answer_key", "logical_template", "answer_cardinality",
  "scorer", "scorer_fields", "split_id", "hidden_metadata",
];
const MEDIA_KEY_RE = /^(image|thumbnail|avatar|poster|video|audio|media)_?(url|uri|src)?$/i;
const MEDIA_URL_RE = /\.(jpe?g|png|gif|webp|svg|mp4|mp3|avif|webm)(\?|#|$)/i;

function scanForbiddenContent(obj, path = "root", out = []) {
  if (obj === null || typeof obj !== "object") return out;
  if (Array.isArray(obj)) {
    obj.forEach((v, i) => scanForbiddenContent(v, `${path}[${i}]`, out));
    return out;
  }
  for (const [k, v] of Object.entries(obj)) {
    const kl = k.toLowerCase();
    if (FORBIDDEN_CONTENT_KEYS.some((f) => kl.includes(f))) {
      out.push(`${path}.${k}: forbidden key (scorer/gold class)`);
    }
    if (MEDIA_KEY_RE.test(k)) out.push(`${path}.${k}: media key forbidden by IC-005 §3`);
    if (typeof v === "string" && MEDIA_URL_RE.test(v)) out.push(`${path}.${k}: media URL forbidden by IC-005 §3`);
    scanForbiddenContent(v, `${path}.${k}`, out);
  }
  return out;
}

function isObj(v) { return v !== null && typeof v === "object" && !Array.isArray(v); }

function validateRightsObject(r, path) {
  const v = [];
  for (const k of ["license", "license_url", "attribution_title", "attribution_url", "attribution_required", "modified", "modification_note"]) {
    if (!(k in r)) v.push(`${path}: rights missing required "${k}"`);
  }
  return v;
}

function validateProofStep(s, path) {
  const v = [];
  for (const k of ["assertion_id", "predicate", "object_id", "source_id", "source_version", "start_offset", "end_offset", "excerpt", "provenance"]) {
    if (!(k in s)) v.push(`${path}: proof step missing "${k}"`);
  }
  if ("provenance" in s && !["catalog", "visitor-supplied"].includes(s.provenance)) {
    v.push(`${path}: unknown provenance "${s.provenance}" (IC-006 §1)`);
  }
  if (typeof s.start_offset === "number" && typeof s.end_offset === "number" && s.end_offset <= s.start_offset) {
    v.push(`${path}: half-open offsets inverted [${s.start_offset}:${s.end_offset})`);
  }
  return v;
}

function validateMatch(m, path) {
  const v = [];
  if (!m.entity_id) v.push(`${path}: match missing entity_id`);
  if (!Array.isArray(m.proof_paths)) v.push(`${path}: proof_paths not array`);
  else m.proof_paths.forEach((pp, i) => (pp.steps || []).forEach((s, j) => v.push(...validateProofStep(s, `${path}.proof_paths[${i}].steps[${j}]`))));
  return v;
}

function validateDecisiveAssertion(a, path) {
  const v = [];
  for (const k of ["assertion_id", "subject_id", "predicate", "object_id", "status", "revision", "invalidated_at", "invalidated_by", "support"]) {
    if (!(k in a)) v.push(`${path}: decisive assertion missing "${k}" (IC-004 §1)`);
  }
  if (a.status === "retired" && (!a.invalidated_at || !a.invalidated_by)) {
    v.push(`${path}: retired assertion lacks invalidation metadata — absence may not be hidden (IC-004 §1)`);
  }
  if (a.status === "current" && (a.invalidated_at !== null || a.invalidated_by !== null)) {
    v.push(`${path}: current assertion carries invalidation metadata — contradiction`);
  }
  if (!["current", "retired"].includes(a.status)) v.push(`${path}: unknown status "${a.status}"`);
  (a.support || []).forEach((s, i) => {
    if (!("provenance" in s)) v.push(`${path}.support[${i}]: provenance mandatory (IC-006 §1)`);
    else if (!["catalog", "visitor-supplied"].includes(s.provenance)) v.push(`${path}.support[${i}]: unknown provenance "${s.provenance}"`);
  });
  return v;
}

function validateCoverage(resp, path) {
  const v = [];
  if ((resp.status === "empty" || resp.status === "partial") && !isObj(resp.coverage)) {
    v.push(`${path}: coverage mandatory on empty/partial (IC-003 §7)`);
  }
  if (isObj(resp.coverage)) {
    for (const k of ["examined", "total", "units", "complete"]) {
      if (!(k in resp.coverage)) v.push(`${path}.coverage: missing "${k}"`);
    }
  }
  return v;
}

function validateQueryResponse(resp) {
  const v = [];
  if (!isObj(resp)) return ["response is not an object"];
  if (resp.schema_version !== "ic-006") v.push(`schema_version "${resp.schema_version}" — expected ic-006`);
  if (!["ok", "empty", "partial", "clarify", "failed"].includes(resp.status)) v.push(`unknown status "${resp.status}"`);
  (resp.errors || []).forEach((e, i) => {
    for (const k of ["code", "message", "retryable_hint"]) {
      if (!(k in (e || {}))) v.push(`errors[${i}] missing "${k}" (IC-006 §3)`);
    }
  });
  if (!Array.isArray(resp.matches)) v.push("matches not array");
  else resp.matches.forEach((m, i) => v.push(...validateMatch(m, `matches[${i}]`)));
  v.push(...validateCoverage(resp, "response"));
  if (isObj(resp.rights_by_source)) {
    for (const [key, r] of Object.entries(resp.rights_by_source)) v.push(...validateRightsObject(r, `rights_by_source["${key}"]`));
  }
  // First Call namespace: registry objects must be complete when present
  for (const m of resp.matches || []) {
    const reg = m.display_meta && m.display_meta.registry;
    if (reg) {
      for (const k of ["source", "attribution", "retrieved_at", "record_last_update_posted", "modified", "modification_note", "snapshot_status"]) {
        if (!(k in reg)) v.push(`match ${m.entity_id}: registry missing "${k}" (IC-005 §4)`);
      }
      if (reg.snapshot_status && !["historical", "live-verified"].includes(reg.snapshot_status)) {
        v.push(`match ${m.entity_id}: unknown snapshot_status "${reg.snapshot_status}"`);
      }
    }
  }
  return v;
}

function validateDiffResponse(resp) {
  const v = [];
  if (!isObj(resp) || !isObj(resp.difference)) return ["diff response malformed"];
  const d = resp.difference;
  for (const k of ["added", "lost", "retained", "unresolved", "complete"]) {
    if (!(k in d)) v.push(`difference missing "${k}"`);
  }
  for (const loss of d.lost || []) {
    if (!["lost_support", "ruled_out"].includes(loss.kind)) v.push(`lost entry unknown kind "${loss.kind}" (IC-003 §2)`);
    if (!loss.reason) v.push("lost entry missing reason");
    (loss.decisive_assertions || []).forEach((a, i) => v.push(...validateDecisiveAssertion(a, `lost.decisive_assertions[${i}]`)));
  }
  (d.decisive_assertions || []).forEach((a, i) => v.push(...validateDecisiveAssertion(a, `decisive_assertions[${i}]`)));
  // IC-004 §2: snapshot identity format
  for (const k of ["previous_snapshot", "current_snapshot"]) {
    const s = d[k];
    if (typeof s === "string" && !/^(published|sandbox):/.test(s)) v.push(`${k} not in IC-004 §2 format: "${s}"`);
  }
  // IC-004 §2 overlay segment: the integrated engine names it 'overlay' (id-bound) or
  // 'overlay-content' (content-hash-bound, optionally trailing an honesty label) — both are
  // the overlay segment; rejecting the content-bound form hid every valid sandbox answer.
  if (typeof d.current_snapshot === "string" && d.current_snapshot.startsWith("sandbox:") &&
      !/^sandbox:.+:.+:(overlay|overlay-content):.+$/.test(d.current_snapshot)) {
    v.push("sandbox snapshot missing overlay segment (IC-004 §2)");
  }
  return v;
}

// First Call privacy invariant (IC-003 §8): no query field may carry user-state answers.
const USER_STATE_KEYS = ["participation", "answer", "user_state", "patient", "medical_state", "completed_study", "health"];
function validateRequestPrivacy(req) {
  const bad = [];
  (function scan(o, path) {
    if (!isObj(o) && !Array.isArray(o)) return;
    for (const [k, v] of Object.entries(o)) {
      if (USER_STATE_KEYS.some((u) => k.toLowerCase().includes(u))) bad.push(`${path}.${k}`);
      if (isObj(v) || Array.isArray(v)) scan(v, `${path}.${k}`);
    }
  })(req, "request");
  return bad;
}

// HTTP transport: the ONLY substitution point for engine integration.
class HttpTransport {
  constructor(baseUrl, timeoutMs = 8000) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.timeoutMs = timeoutMs;
  }
  async post(path, body) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), this.timeoutMs);
    try {
      const res = await fetch(`${this.baseUrl}${path}`, {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify(body), signal: ctrl.signal, /* caller aborts race via timeout; external signal chaining added at integration */
      });
      if (!res.ok) throw new WitnessError("failed_status", `HTTP ${res.status}`, { retryable: res.status >= 500 });
      return await res.json();
    } catch (e) {
      if (e instanceof WitnessError) throw e;
      if (e.name === "AbortError") throw new WitnessError("timeout", `exceeded ${this.timeoutMs}ms`, { retryable: true });
      throw new WitnessError("network", e.message, { retryable: true });
    } finally {
      clearTimeout(timer);
    }
  }
}

/* ---------------- client shell ---------------- */
class WitnessClient {
  constructor(transport, { validate = true } = {}) {
    this.transport = transport;
    this.validate = validate;
  }

  buildRequest({ seeds, clauses, mode, overlay }) {
    const req = {
      schema_version: "ic-006",
      request_id: `c-${Date.now()}-${Math.floor(Math.random() * 1e6)}`,
      namespace: "film",
      mode: mode || "live",
      raw_input: null,
      seeds, clauses,
      bounds: { max_results: 64, max_hops: 2, timeout_ms: 5000 },
      snapshot_id: null,
    };
    if (overlay && mode === "sandbox") req.overlay = overlay;
    // privacy invariant checked at BUILD time — a violating request never leaves
    const leaks = validateRequestPrivacy(req);
    if (leaks.length) throw new WitnessError("privacy_violation", `user-state keys in request: ${leaks.join(", ")}`, { detail: leaks });
    return req;
  }

  _check(resp, validator) {
    if (!this.validate) return;
    const violations = [...scanForbiddenContent(resp), ...validator(resp)];
    if (violations.length) throw new WitnessError("invalid_response", `${violations.length} contract violations`, { detail: violations });
    if (resp.status === "failed") { const e0 = (resp.errors || [{}])[0] || {}; throw new WitnessError("failed_status", e0.message || "search failed", { retryable: !!e0.retryable_hint, detail: resp.errors }); }
  }

  async query(req, { signal } = {}) {
    const resp = await this.transport.post("/v1/query", req, { signal });
    this._check(resp, validateQueryResponse);
    return resp;
  }

  async queryDiff(base, changed, { signal, composeAnswer = false, composerContext = null } = {}) {
    const body = { base, changed };
    if (composeAnswer) {
      body.compose_answer = true;
      if (composerContext) body.composer_context = composerContext;
    }
    const resp = await this.transport.post("/v1/query/diff", body, { signal });
    this._check(resp, validateDiffResponse);
    // engine emits base/changed; fixtures historically used before/after — normalize both directions
    if (resp.base && !resp.before) resp.before = resp.base;
    if (resp.changed && !resp.after) resp.after = resp.changed;
    if (resp.before) this._check(resp.before, validateQueryResponse);
    if (resp.after) this._check(resp.after, validateQueryResponse);
    return resp;
  }

  /* ---- rights + provenance view helpers (IC-005 §2, IC-003 §1) ---- */
  static rightsFor(passage, response) {
    const reg = (response && response.rights_by_source) || {};
    return reg[`${passage.source_id}/${passage.source_version}`] || null;
  }

  // 'render' | 'hidden' — the hiding decision centralized so every surface obeys it
  static attributionState(passage, response) {
    const r = WitnessClient.rightsFor(passage, response);
    if (r && r.attribution_required && (!r.attribution_url || !r.license_url)) return "hidden";
    return "render";
  }

  // sandbox provenance separation — IC-006 §1: the field is authoritative, no inference
  static provenanceClass(stepOrSupport, response) {
    return stepOrSupport.provenance || "catalog";
  }

  /* ---- view-model mapping (unchanged interface) ---- */
// document-level independence, deduplicated by content span: two citations carrying the identical
// quote at the identical offsets are the same underlying document passage, whatever their source
// labels say (the packaged catalog aliases catalog-corroborating-madame onto QUEST row 562 — same
// document, same spans). distinct source ids with no shared span are genuinely distinct documents.
  static documentCount(evidences) {
  const evs = (evidences || []).filter((ev) => ev && ev.source_id);
  if (!evs.length) return 0;
  const parent = {};
  const find = (x) => { while (parent[x] !== x) { parent[x] = parent[parent[x]]; x = parent[x]; } return x; };
  const union = (a, b) => { parent[find(a)] = find(b); };
  for (const ev of evs) if (!(ev.source_id in parent)) parent[ev.source_id] = ev.source_id;
  const spanOwners = {};
  for (const ev of evs) {
    if (typeof ev.start_offset !== "number" || typeof ev.end_offset !== "number" || !ev.quote) continue;
    const spanKey = `${ev.quote}|${ev.start_offset}|${ev.end_offset}`;
    if (spanOwners[spanKey] && spanOwners[spanKey] !== ev.source_id) union(spanOwners[spanKey], ev.source_id);
    else spanOwners[spanKey] = spanOwners[spanKey] || ev.source_id;
  }
  return new Set(evs.map((ev) => find(ev.source_id))).size;
}

  static matchView(match, rightsBySource = {}) {
    // display can be absent entirely on out-of-catalog (scratch/overlay) matches — dereferencing
    // match.display.title there broke rendering of a successful query. titles resolve in order:
    // display_meta, catalog display, then the exact proof-row quote's item side (before the pipe)
    // — the visitor's own words, never the salted entity slug. year is null when unknown, never invented.
    const disp = match.display || {};
    const meta = match.display_meta || {};
    let resolvedTitle = meta.title || disp.title || null;
    if (!resolvedTitle) {
      // ONLY actual generic item rows yield a title here: a pipe-delimited row whose left side
      // is the item name. a pipe-free quote is prose ('directed by Penny Marshall') — using it
      // as a title invents a name the source never claimed for the entity.
      const firstStep = ((((match.proof_paths || [])[0] || {}).steps || [])[0]) || {};
      const sup = Array.isArray(firstStep.support) && firstStep.support.length ? (firstStep.support[0] || {}).quote : null;
      const rowText = sup || firstStep.excerpt || "";
      if ((rowText || "").includes("|")) {
        const left = (rowText || "").split("|")[0].trim();
        if (left) resolvedTitle = left;
      }
    }
    if (!resolvedTitle) {
      // last resort: the entity's own identifier de-salted — never the string "null", never a
      // fabricated name. salted scratch ids strip their workspace prefix and trailing hash.
      resolvedTitle = (match.entity_id || "")
        .replace(/^[a-z]+:sb-[^-]+-/, "").replace(/-[0-9a-f]{8}$/, "")
        .replace(/^(film|person|item):/, "").replace(/-/g, " ") || match.entity_id || "unnamed";
    }
    return {
      id: match.entity_id,
      title: resolvedTitle,
      year: meta.year != null ? meta.year : (disp.year != null ? disp.year : null),
      status: match.status,
      unresolved: match.unresolved,
      conflicts: match.conflicts,
      reasons: match.reasons || [],
      display_meta: match.display_meta || {},
      passages: match.proof_paths.flatMap((pp) =>
        pp.steps.map((s) => {
          const support = Array.isArray(s.support) ? s.support : [];
          // the row backing THIS step is bound by source identity AND version AND span AND quote —
          // a row that merely shares a document or a span is a different claim, never a fallback.
          const own = support.find((ev) => ev && ev.source_id === s.source_id
            && ev.source_version === s.source_version
            && typeof ev.start_offset === "number" && ev.start_offset === s.start_offset
            && typeof ev.end_offset === "number" && ev.end_offset === s.end_offset
            && (!ev.quote || !s.excerpt || ev.quote === s.excerpt)) || null;
          return {
            path_id: pp.path_id,
            assertion_id: s.assertion_id,
            subject_id: s.subject_id || null,
            predicate: s.predicate,
            object: s.object_id,
            excerpt: s.excerpt,
            start_offset: s.start_offset,
            end_offset: s.end_offset,
            source_id: s.source_id,
            source_version: s.source_version,
            evidence_id: (own && (own.evidence_id || own.id)) || null,
            provenance: (own && own.provenance) || s.provenance || null,
            origin: (own && own.origin) || null,
            support_count: WitnessClient.documentCount(support) || null,
            // every citation of this credit, each independently withdrawable — a citation that
            // exists but can never be challenged violates the every-claim-retractable contract
            citations: support.filter((ev) => ev && ev.quote).map((ev) => ({
              evidence_id: ev.evidence_id || ev.id || null,
              quote: ev.quote,
              source_id: ev.source_id,
              source_version: ev.source_version,
              start_offset: ev.start_offset,
              end_offset: ev.end_offset,
              provenance: ev.provenance || null,
              origin: ev.origin || null,
              rights: rightsBySource[`${ev.source_id}/${ev.source_version}`] || null,
            })),
            rights: rightsBySource[`${s.source_id}/${s.source_version}`] || null,
          };
        })),
    };
  }

  static diffView(diffResponse) {
    const d = diffResponse.difference;
    // the live API carries change_summary at the RESPONSE root, not inside difference — and
    // matches is the display slice: matches_full carries the unsliced set. reading the slice
    // here silently drops every retained/added/lost match beyond it from the edited view.
    const afterPool = Array.isArray(diffResponse.after.matches_full) ? diffResponse.after.matches_full : diffResponse.after.matches;
    const beforePool = Array.isArray(diffResponse.before.matches_full) ? diffResponse.before.matches_full : diffResponse.before.matches;
    const afterById = Object.fromEntries(afterPool.map((m) => [m.entity_id, m]));
    const beforeById = Object.fromEntries(beforePool.map((m) => [m.entity_id, m]));
    const view = {
      retained: [], added: [], lost: [], unresolved: d.unresolved,
      complete: d.complete, summary: d.change_summary ?? diffResponse.change_summary,
      overlay_applied: !!diffResponse.after.overlay_applied,
    };
    const afterRights = diffResponse.after.rights_by_source || {};
    const beforeRights = diffResponse.before.rights_by_source || {};
    const eid = (x) => (typeof x === "string" ? x : x.entity_id);
    for (const e of d.retained) {
      const id = eid(e);
      const m = afterById[id] || beforeById[id];
      if (m) view.retained.push(WitnessClient.matchView(m, afterById[id] ? afterRights : beforeRights));
    }
    for (const e of d.added) {
      const id = eid(e);
      if (afterById[id]) view.added.push(WitnessClient.matchView(afterById[id], afterRights));
    }
    for (const loss of d.lost) {
      const m = beforeById[loss.entity_id];
      view.lost.push({
        entity_id: loss.entity_id,
        kind: loss.kind,
        reason: loss.reason,
        match: m ? WitnessClient.matchView(m, beforeRights) : null,
      });
    }
    return view;
  }
}

// every route is live: a configured deployment uses config.js's WITNESS_API_BASE; unconfigured
// local development targets the localhost engine; and if no engine answers, the apps report
// unreachable honestly rather than serving fabricated data.
const __useLive = true;
// ONE configured backend base for every endpoint (query, diff, catalog/resolve, sources passage,
// firstcall). Resolution is shared in config.js: ?api= override, explicit WITNESS_API_BASE,
// same-origin when hosted (the packaged deployment rewrites /v1/* same-origin), localhost only
// for local development; a hosted bundle carrying a localhost base resolves null = unconfigured.
const API_BASE = typeof window !== "undefined" && window.witnessResolveApiBase
  ? window.witnessResolveApiBase()
  : (window.WITNESS_API_BASE || "http://127.0.0.1:8011");
if (typeof window !== "undefined") window.API_BASE = API_BASE;
const witnessClient = API_BASE !== null && API_BASE !== undefined
  ? new WitnessClient(new HttpTransport(API_BASE, 8000))
  : new WitnessClient(new HttpTransport("http://unconfigured.invalid", 1));
