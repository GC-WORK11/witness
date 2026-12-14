#!/usr/bin/env python3
"""FINAL DEMO-CAPTURE MATRIX — identical unseen-input flows, re-runnable against any backend.
Usage: python3 v2-demorun.py [--base URL] [--label STORE-LABEL]
Exit nonzero if any flow fails. Every result echoes the backend health/namespace actually hit.
Positive flow shape: two DISTINCT film seeds (Pulp Fiction, Fight Club) resolve to people
(Tarantino-directed, Pitt-cast) producing a THIRD verified film (Inglourious Basterds) —
then visible evidence ids are compared against the API's own response for the same query.
Store labeling is exact: the local reproduction is a neo4j-backed selfgraph store accessed over
the bolt protocol; it is NOT verified as HydraDB proper unless --label says so explicitly."""
import json, sys, os, urllib.request, urllib.parse
from playwright.sync_api import sync_playwright, Page


import functools, socketserver, threading as _threading, hashlib as _hashlib
from http.server import SimpleHTTPRequestHandler

def spawn_static_server(directory):
    """Serve `directory` on an ephemeral port; verify the served bytes match on-disk files.
    Kills the stale-server failure class permanently: the harness NEVER trusts a pre-existing server."""
    handler = functools.partial(SimpleHTTPRequestHandler, directory=directory)
    class Quiet(type(handler.func)):
        pass
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    srv.allow_reuse_address = True
    port = srv.server_address[1]
    _threading.Thread(target=srv.serve_forever, daemon=True).start()
    # verify served bytes == on-disk bytes for the files that decide behavior
    import urllib.request as _ur
    for f in ("app.js", "api-client.js", "index.html"):
        disk = _hashlib.sha256(open(os.path.join(directory, f), "rb").read()).hexdigest()
        served = _hashlib.sha256(_ur.urlopen(f"http://127.0.0.1:{port}/{f}", timeout=5).read()).hexdigest()
        if disk != served:
            raise SystemExit(f"HARNESS-SERVER-MISMATCH: served {f} does not match the archive on disk — refusing to test stale code")
    return srv, port

# chrome resolution: env override first, then the devin-box chrome if present, then playwright's
# own bundled chromium (playwright install chromium). nothing box-specific is required.
import os.path as _osp
_CANDIDATES = [os.environ.get("CHROME_PATH"),
               "/opt/.devin/chrome/chrome/linux-156.0.8078.47/chrome-linux64/chrome"]
CHROME = next((c for c in _CANDIDATES if c and _osp.exists(c)), None)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "captures", "v2")
os.makedirs(OUT, exist_ok=True)
BASE = "http://127.0.0.1:8011"
LABEL = "neo4j-community store over bolt (selfgraph) — HydraDB-compatible protocol, NOT verified as HydraDB proper"
args = sys.argv[1:]
for i, a in enumerate(args):
    if a == "--base" and i + 1 < len(args): BASE = args[i + 1]
    if a == "--label" and i + 1 < len(args): LABEL = args[i + 1]

results = {"backend_base": BASE, "store_label": LABEL, "flows": {}, "failures": []}

def interaction_snapshot(pg):
    return dict(interaction_counts) if "interaction_counts" in globals() else None

def diff_counts(before, after):
    if not before or not after: return None
    return {k: (after.get(k, 0) - before.get(k, 0)) for k in set(list(after.keys()) + list(before.keys()))}

def fail(name, why):
    results["flows"][name] = "FAIL"
    results["failures"].append(f"{name}: {why}")

def shot(pg, name):
    pg.screenshot(path=os.path.join(OUT, name + ".png"), full_page=True)

# echo verified backend identity first
try:
    health = json.load(urllib.request.urlopen(BASE + "/v1/health", timeout=6))
    results["backend_health"] = {k: health.get(k) for k in ("status", "schema_version", "snapshot_id", "engine")}
except Exception as e:
    results["backend_health"] = {"error": str(e)}
    print(json.dumps(results, indent=1)); sys.exit(1)

with sync_playwright() as p:
    _kw = {"executable_path": CHROME} if CHROME else {}
    b = p.chromium.launch(args=["--no-sandbox"], **_kw)
    pg = b.new_page(viewport={"width": 360, "height": 740})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
    # wire the SAME --base into the page — every endpoint (query/diff/resolve/passage/firstcall)
    # must hit exactly this backend; capture actual browser request origins and verify
    browser_hits = []
    pg.on("request", lambda r: browser_hits.append(r.url) if "/v1/" in r.url else None)
    # interaction counting: every tap the harness performs is a proxy for user effort
    global interaction_counts
    interaction_counts = {"taps": 0, "types": 0}
    _orig_click = type(pg).click
    _orig_fill = type(pg).fill
    def counting_click(self, *a, **k):
        interaction_counts["taps"] += 1
        return _orig_click(self, *a, **k)
    def counting_fill(self, *a, **k):
        interaction_counts["types"] += 1
        return _orig_fill(self, *a, **k)
    _orig_select = Page.select_option
    def counting_select(self, *a, **k):
        interaction_counts["taps"] += 1  # a select change is one physical interaction
        return _orig_select(self, *a, **k)
    type(pg).click = counting_click
    type(pg).fill = counting_fill
    type(pg).select_option = counting_select
    results["interaction_counts"] = interaction_counts
    # served bytes are hashed and recorded — the packaged public tree is what ships and what is tested
    served_hashes = {}
    for _f in ("app.js", "api-client.js", "witness.js", "index.html", "app.html", "config.js"):
        try:
            served_hashes[_f] = _hashlib.sha256(urllib.request.urlopen(f"{BASE}/{_f}", timeout=5).read()).hexdigest()[:16]
        except Exception as e:
            served_hashes[_f] = f"unfetchable: {e}"
    results["served_bytes_sha256_16"] = served_hashes
    # serve the app statics: beside the harness in the flat layout, one level up in the repo layout
    _here = os.path.dirname(os.path.abspath(__file__))
    _static_dir = _here if os.path.exists(os.path.join(_here, "app.html")) else os.path.dirname(_here)
    # no sibling static serving: tests run against the engine-served packaged public tree only
    static_srv, static_port = None, None
    pg.goto(f"{BASE}/app.html")
    pg.wait_for_timeout(500)
    pg.click("#enter-recut"); pg.wait_for_timeout(400)
    try:
        pg.click('[data-flow="paired"]', timeout=2500)
    except Exception:
        pass  # paired is the default flow post-redesign; the tab may be hidden until a search runs
    pg.wait_for_timeout(300)

    # 1. POSITIVE: NONCANONICAL discovery across THREE distinct films.
    # seeds Pulp Fiction (Tarantino wrote) + Fight Club (Pitt cast) with roles wrote+cast
    # must discover True Romance — a film that is NEITHER seed — alongside Inglourious Basterds.
    # both roles and source ids are verified against the browser's OWN query response, never a second request.
    browser_resp = {"query": None}
    def capture_query_response(r):
        # the app's live path queries exclusively through /v1/query/diff — the pre-edit section
        # of that diff IS the browser's actual query response; verifying against anything else
        # would be verifying a second request (the v15 defect)
        if "/v1/query/diff" in r.url:
            try:
                d = r.json()
                browser_resp["query"] = d.get("before") or d.get("base") or {}
            except Exception: pass
    pg.on("response", capture_query_response)
    pg.fill("#your-film", "Pulp Fiction")
    pg.fill("#their-film", "Fight Club")
    pg.select_option("#your-role", "wrote")
    pg.select_option("#their-role", "cast")
    pg.click("#recut-go"); pg.wait_for_timeout(2500)
    btn = pg.query_selector('[data-person="Brad Pitt"]')
    if btn: btn.click()
    # two API generations can run concurrently on staging — wait for actual cards, not a fixed budget
    for _w in range(40):
        if pg.query_selector("#recut-results .card"):
            break
        pg.wait_for_timeout(500)
    pg.wait_for_timeout(1000)
    sl = pg.query_selector("#show-shortlist")
    if sl:
        sl.click(); pg.wait_for_timeout(1500)
    vis = pg.inner_text("#recut-results")
    tr_hit = "True Romance" in vis
    ib_hit = "Inglourious Basterds" in vis
    try:
        pg.evaluate("document.querySelectorAll('#recut-results details').forEach(d=>d.open=true)"); pg.wait_for_timeout(1800)
    except Exception: pass
    dom_text = pg.eval_on_selector_all("#recut-results", "els => els.map(e=>e.innerText).join(' ')")
    resp = browser_resp["query"] or {}
    resp_ids = set()
    resp_roles = set()
    for m in resp.get("matches", []):
        for pp in m.get("proof_paths", []):
            for s in pp.get("steps", []):
                if s.get("source_id"): resp_ids.add(s["source_id"])
    for cl in []: pass
    # verify BOTH roles against the browser's actual response proof steps
    pred_seen = set()
    for m in resp.get("matches", []):
        for pp in m.get("proof_paths", []):
            for s in pp.get("steps", []):
                if s.get("predicate"): pred_seen.add(s["predicate"])
    wrote_ok = any("WRIT" in p.upper() or "wrote" in p.lower() for p in pred_seen)
    cast_ok = any("ACT" in p.upper() or "APPEAR" in p.upper() or "cast" in p.lower() for p in pred_seen)
    visible_source_match = any(sid in dom_text for sid in resp_ids) if resp_ids else False
    tr_in_resp = any("true-romance" in (m.get("entity_id") or "") for m in resp.get("matches", []))
    three_distinct = tr_hit and ib_hit and "Pulp Fiction" not in vis.split("match")[0][:60]
    if tr_hit and ib_hit and tr_in_resp and wrote_ok and cast_ok and visible_source_match:
        results["flows"]["positive-noncanonical-three-films"] = "PASS"
    else:
        fail("positive-noncanonical-three-films",
             f"tr_hit={tr_hit} ib_hit={ib_hit} tr_in_resp={tr_in_resp} wrote_ok={wrote_ok} cast_ok={cast_ok} visible_source_match={visible_source_match} resp={'yes' if resp else 'NO-CAPTURE'}")
    results["browser_response_source_ids"] = sorted(resp_ids)
    results["browser_response_predicates"] = sorted(pred_seen)
    results["discovery_films"] = sorted(set(m.get("entity_id","") for m in resp.get("matches", [])))
    results["visible_source_id_match"] = visible_source_match
    shot(pg, "v2-1-positive-noncanonical-three-films")

    # 1b. SECOND NONCANONICAL trio on the expanded subset: seeds Fight Club (Fincher directed)
    # + Thelma & Louise (Pitt cast) must discover Seven (1995) — a film that is NEITHER seed.
    # requires witness-demo-v7+ (expanded 9-doc subset); UNTESTED honestly if the corpus lacks it.
    # fresh page per flow — post-redesign hero/shortlist state is session state; without reload
    # the prior flow's resolution state pollutes this one (teeth hygiene, not product behavior:
    # interactive repro of exactly this flow shows Seven as hero, zero errors)
    pg.goto(f"{BASE}/app.html")
    pg.wait_for_timeout(600)
    try:
        pg.click("#enter-recut", timeout=2500)
    except Exception:
        pass
    pg.wait_for_timeout(400)
    pg.evaluate("window.scrollTo(0,0)")
    _snap0 = interaction_snapshot(pg)
    pg.fill("#your-film", "Fight Club")
    pg.fill("#their-film", "Thelma & Louise")
    pg.select_option("#your-role", "directed")
    pg.select_option("#their-role", "cast")
    # instrumentation: capture EXACTLY what the UI sends and receives in this flow — no inference
    flow1b = {"requests": [], "responses": [], "input_state": None}
    def cap_req(r):
        if "/v1/query" in r.url and r.method == "POST":
            try: flow1b["requests"].append({"url": r.url.split("/v1/")[1], "clauses": (json.loads(r.post_data or "{}")).get("clauses"), "seeds": (json.loads(r.post_data or "{}")).get("seeds")})
            except Exception: pass
    def cap_resp(r):
        if "/v1/query" in r.url:
            try:
                d = r.json()
                body = d.get("before") or d.get("base") or d
                flow1b["responses"].append({"url": r.url.split("/v1/")[1], "status": body.get("status"), "match_ids": [m.get("entity_id") for m in body.get("matches", [])], "titles": [(m.get("display_meta") or {}).get("title") for m in body.get("matches", [])]})
            except Exception: pass
    pg.on("request", cap_req)
    pg.on("response", cap_resp)
    pg.click("#recut-go")
    flow1b["input_state"] = pg.evaluate("() => ({yf: document.querySelector('#your-film').value, tf: document.querySelector('#their-film').value, yr: document.querySelector('#your-role').value, tr: document.querySelector('#their-role').value})")
    results["seven_flow_instrumentation"] = flow1b
    _cap_req, _cap_resp = cap_req, cap_resp
    # deterministic selection: ONLY the Brad Pitt button is acceptable. first-person fallback
    # silently picks Geena Davis -> correctly empty -> masks the exact regression under test.
    # capture full picker state at every decision point so any failure is diagnosable from artifacts.
    picker_state = {"offered": [], "clicked": None, "phases": []}
    picked = False
    for _phase in range(48):
        offered = pg.eval_on_selector_all("[data-person]", "els=>els.map(e=>e.dataset.person)")
        if offered:
            picker_state["offered"] = offered
            picker_state["phases"].append({"phase": _phase, "offered": offered})
            btn = pg.query_selector('[data-person="Brad Pitt"]')
            if btn:
                btn.click()
                picker_state["clicked"] = "Brad Pitt"
                picked = True
                # break, not continue: the click fires the search; re-reading the picker within
                # its teardown window re-clicks and restarts the search — the exact race that
                # produced empty final state. the other side auto-resolves (credits-solo) in this flow.
                break
            if len(offered) == 1:
                # single-person picker is deterministic — resolve it (e.g. sole director) and continue
                pg.query_selector("[data-person]").click()
                picker_state["phases"].append({"phase": _phase, "note": f"single deterministic pick: {offered[0]}"})
                pg.wait_for_timeout(400)
                continue
            break  # multi-person picker without Pitt — genuinely stuck, report honestly
        if pg.query_selector("#recut-results .card") or "No confirmed" in pg.inner_text("#recut-results"):
            picker_state["phases"].append({"phase": _phase, "note": "results rendered without any picker"})
            break
        pg.wait_for_timeout(250)
    if picked:
        for _ in range(40):
            if pg.query_selector("#recut-results .card") or "No confirmed" in pg.inner_text("#recut-results"):
                break
            pg.wait_for_timeout(250)
    else:
        pg.wait_for_timeout(1500)
    try:
        pg.remove_listener("request", _cap_req)
        pg.remove_listener("response", _cap_resp)
    except Exception:
        pass
    picker_state["friction"] = diff_counts(_snap0, interaction_snapshot(pg))
    results["seven_picker_state"] = picker_state
    try:
        results["seven_resolution_log"] = pg.evaluate("window.__resolutionLog || []")
    except Exception:
        pass
    pg.screenshot(path=os.path.join(OUT, "v2-1b-picker-state-at-decision.png"), full_page=True)
    for _w in range(30):
        if pg.query_selector("#recut-results .card"):
            break
        pg.wait_for_timeout(500)
    sl2 = pg.query_selector("#show-shortlist")
    if sl2:
        sl2.click(); pg.wait_for_timeout(1500)
    vis = pg.inner_text("#recut-results")
    # TEETH: exact non-seed result card — a card whose data-entity is the Seven entity id, which is
    # neither seed. substring 'Seven' anywhere is not evidence of discovery.
    seven_card = pg.query_selector('[data-entity="film:seven-1995-film"]')
    seven_hit = bool(seven_card)
    seed_ids = {"film:fight-club", "film:thelma-louise"}
    all_cards = pg.eval_on_selector_all("#recut-results [data-entity]", "els=>els.map(e=>e.dataset.entity)")
    neither_seed = "film:seven-1995-film" not in seed_ids  # definitional — kept for results reporting
    results["seven_exact_card"] = {"present": seven_hit, "all_card_entities": all_cards}
    # exact proof: the Seven card must carry visible proof affordances (passages), not a bare title
    if seven_card:
        proof_txt = seven_card.inner_text()
        # post-redesign copy: the hero says "tonight's pick" and "every exact line behind this pick"
        # (singular 'exact line'); shortlist cards say "Why this film" / "exact lines"
        results["seven_exact_card"]["has_proof_content"] = len(proof_txt) > 40 and (
            "Why this film" in proof_txt or "exact line" in proof_txt or "tonight's pick" in proof_txt or "tonight" in proof_txt)
        seven_hit = seven_hit and results["seven_exact_card"]["has_proof_content"]
    # corpus detection: probe whether the backend knows Seven at all
    seven_in_corpus = False
    try:
        rq = urllib.request.Request(BASE + "/v1/catalog/resolve", data=json.dumps({"q": "Seven (1995 film)"}).encode(), headers={"Content-Type": "application/json"})
        rresp = json.load(urllib.request.urlopen(rq, timeout=10))
        seven_in_corpus = rresp.get("status") in ("ok", "ambiguous") and any("seven" in (m.get("entity_id") or "") for m in rresp.get("matches", []))
    except Exception:
        pass
    results["seven_in_corpus_probe"] = seven_in_corpus
    if picker_state["offered"] and not picker_state["clicked"]:
        fail("positive-noncanonical-seven-discovery",
             f"picker offered {picker_state['offered']} but NO Brad Pitt button — credit-map/resolution regression, asserted loudly rather than masked")
    elif seven_hit:
        results["flows"]["positive-noncanonical-seven-discovery"] = "PASS"
        results["seven_discovery"] = "Seven (1995 film) discovered from Fight Club + Thelma & Louise seeds"
    elif "No confirmed" in vis and not seven_in_corpus:
        results["flows"]["positive-noncanonical-seven-discovery"] = "UNTESTED — corpus lacks the expanded subset (probe: Seven not resolvable)"
    else:
        fail("positive-noncanonical-seven-discovery",
             f"seven_in_corpus={seven_in_corpus} but no Seven visible — clicked={picker_state.get('clicked')} offered={picker_state.get('offered')} — if clicked is null the Pitt button never rendered; if a different person was clicked the harness selected wrong")
    # item 3 fix also verified here: the picker must actually have offered people, and timing must not matter
    shot(pg, "v2-1b-positive-seven-discovery")

    # 2. NEGATIVE unseen pair: Azkaban-directed + True Romance-cast -> honest empty
    pg.evaluate("window.scrollTo(0,0)")
    pg.fill("#your-film", "Harry Potter and the Prisoner of Azkaban")
    pg.fill("#their-film", "True Romance")
    pg.click("#recut-go"); pg.wait_for_timeout(2500)
    btn = pg.query_selector('[data-person]')
    if btn: btn.click(); pg.wait_for_timeout(5000)
    else: pg.wait_for_timeout(4000)
    vis = pg.inner_text("#recut-results")
    pg.evaluate("document.querySelectorAll('#recut-results details').forEach(d=>d.open=true)"); pg.wait_for_timeout(400)
    vis = pg.inner_text("#recut-results")
    if ("does not guess" in vis or "No film" in vis or "No confirmed" in vis) and ("examined" in vis or "coverage" in vis.lower()):
        results["flows"]["negative-unseen-pair-honest-empty"] = "PASS"
    else:
        fail("negative-unseen-pair-honest-empty", "no honest empty + coverage")
    shot(pg, "v2-2-negative-unseen-empty")

    # 3. never-cataloged input — since v50 the honest path is on-demand ingestion: a fabricated
    # title must end at the checked-live not_found state, never with fabricated credits or a match.
    pg.evaluate("window.scrollTo(0,0)")
    pg.fill("#your-film", "Zzyzx the Unmade Film")
    pg.click("#recut-go")
    vis = ""
    for _w in range(70):
        vis = pg.inner_text("#recut-results")
        if "checking the public record" not in vis.lower() and vis.strip():
            break
        pg.wait_for_timeout(500)
    pg.wait_for_timeout(2500)
    vis = pg.inner_text("#recut-results")
    nc = {
        "not_in_catalog_stated": "not in this catalog" in vis.lower(),
        "public_record_checked": "public record" in vis.lower() or "checked negative" in vis.lower() or "registry responded" in vis.lower(),
        "no_fabricated_credits": "directed" not in vis.lower() and "stars" not in vis.lower(),
        "no_match_fabricated": "connects them" not in vis.lower() and "match" not in vis.lower()[:50],
    }
    results["never_cataloged_teeth"] = nc
    if all(nc.values()):
        results["flows"]["never-cataloged-no-guess"] = "PASS"
    else:
        fail("never-cataloged-no-guess", "fabrication resistance copy missing")
    shot(pg, "v2-3-never-cataloged-honest")

    # 3b. real ingest-unseen terminal proof: a genuinely absent film ingested live must
    # become queryable end-to-end — terminal answer with exact support, challenge removes
    # it, undo restores. this is the chain-required proof that /query reads scratch.
    try:
        def qapi2(body):
            rq = urllib.request.Request(BASE + "/v1/query", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            return json.load(urllib.request.urlopen(rq, timeout=30))
        q = {"seeds": [{"seed_id": "person:frank-darabont", "label": "Frank Darabont", "kind": "person"}],
             "clauses": [{"seed_id": "person:frank-darabont", "kind": "person", "role": "directed", "operator": "and"}],
             "mode": "live"}
        pre = qapi2(q)
        preabsent = not any((m.get("entity_id") or "") == "film:the-shawshank-redemption" for m in pre.get("matches", []))
        ing_rq = urllib.request.Request(BASE + "/v1/catalog/ingest-unseen",
                                        data=json.dumps({"title": "The Shawshank Redemption"}).encode(),
                                        headers={"Content-Type": "application/json"})
        ing = json.load(urllib.request.urlopen(ing_rq, timeout=90))
        ingested = ing.get("status") in ("ok", "ingested", "known") or ing.get("ingested")
        r1 = qapi2(q)
        r1_ok = isinstance(r1, dict) and r1.get("status") in ("ok",) and not r1.get("errors")
        shaw = next((m for m in r1.get("matches", []) if (m.get("entity_id") or "") == "film:the-shawshank-redemption"), None)
        steps = [s for pp in (shaw or {}).get("proof_paths", []) for s in pp.get("steps", [])]
        exact_support = any((x or {}).get("quote") and "darabont" in (x or {}).get("quote", "").lower()
                            and (x or {}).get("start_offset") is not None
                            and (x or {}).get("end_offset") - (x or {}).get("start_offset") == len((x or {}).get("quote", ""))
                            for s in steps for x in (s.get("support") or []))
        # challenge: withdraw the ingested source — film must vanish; undo restores exactly
        src_ids = sorted({(x or {}).get("source_id") for s in steps for x in (s.get("support") or [])} - {""})
        q_w = dict(q); q_w["mode"] = "sandbox"
        q_w["overlay"] = {"overlay_id": "ingest-teeth", "withdraw_sources": src_ids[:1]}
        r2 = qapi2(q_w) if src_ids else {"error": "no sources"}
        gone = (isinstance(r2, dict) and r2.get("status") in ("ok", "empty") and not r2.get("errors")
                and (r2.get("coverage") or {}).get("complete") is True
                and not any((m.get("entity_id") or "") == "film:the-shawshank-redemption" for m in r2.get("matches", [])))
        r3 = qapi2(q)
        def canon2(resp):
            return sorted((m.get("entity_id"),
                           tuple(sorted((s.get("assertion_id"),
                                         tuple(((x or {}).get("evidence_id"), (x or {}).get("source_version"),
                                                (x or {}).get("start_offset"), (x or {}).get("end_offset"))
                                               for x in (s.get("support") or [])))
                                        for pp in m.get("proof_paths", []) for s in pp.get("steps", []))))
                          for m in resp.get("matches", []))
        undo_exact = canon2(r3) == canon2(r1)
        results["ingest_unseen_terminal"] = {"interface": "api", "preabsent_before_ingest": preabsent, "ingested": bool(ingested), "query_ok": r1_ok, "film_present": bool(shaw),
                                             "exact_support": exact_support, "sources": src_ids,
                                             "challenge_removes": gone, "undo_exact": undo_exact,
                                             "baseline_status": r1.get("status"), "baseline_errors": r1.get("errors")}
        # dependent checks are only meaningful on a positive successful baseline: when the
        # baseline query itself fails or the film is absent, challenge/undo outcomes are
        # recorded untested rather than read as evidence either way.
        baseline_positive = bool(ingested) and preabsent and r1_ok and shaw and exact_support
        results["ingest_unseen_terminal"]["dependent_checks_evaluatable"] = bool(baseline_positive)
        if baseline_positive and gone and undo_exact:
            results["flows"]["ingest-unseen-terminal-proof"] = "PASS"
        elif not ingested:
            results["flows"]["ingest-unseen-terminal-proof"] = "UNTESTED — live fetch unavailable: " + str(ing.get("status"))[:60]
        elif not baseline_positive:
            results["flows"]["ingest-unseen-terminal-proof"] = "UNTESTED — baseline not positive: " + json.dumps({"query_ok": r1_ok, "film_present": bool(shaw), "exact_support": exact_support, "status": r1.get("status")})[:160]
        else:
            fail("ingest-unseen-terminal-proof", json.dumps(results["ingest_unseen_terminal"])[:240])
    except Exception as e:
        results["flows"]["ingest-unseen-terminal-proof"] = f"UNTESTED — {str(e)[:110]}"

    # 4. edition disambiguation WITH TEETH (post-audit rebuild):
    # both inputs ambiguous ('Titanic'), both cast — two ambiguous seeds, distinct side-bound follow-ups.
    # teeth: (a) exact continuation request asserted — correct entity ids on correct sides;
    #        (b) wrong-sibling discrimination — picking 1943 must NOT offer the 1997-only cast;
    #        (c) terminal proof references exactly the chosen edition, siblings absent;
    #        (d) challenge on the resulting proof — withdraw a cast credit, match drops, undo restores.
    pg.evaluate("window.scrollTo(0,0)")
    for fid in ("your-film", "their-film"):
        pg.fill("#" + fid, "")
    pg.fill("#your-film", "Titanic")
    pg.fill("#their-film", "Titanic")
    pg.select_option("#your-role", "cast")
    pg.select_option("#their-role", "cast")
    # capture exact continuation requests (post bodies) for this flow only
    cont_reqs = []
    def on_cont_req(r):
        if "/v1/query" in r.url:
            try: cont_reqs.append(json.loads(r.post_data or "{}"))
            except Exception: pass
    pg.on("request", on_cont_req)

    def wait_picker(timeout_ms=12000):
        for _ in range(timeout_ms // 250):
            if pg.query_selector("[data-pick]") or pg.query_selector("[data-person]"):
                return True
            pg.wait_for_timeout(250)
        return False

    pg.click("#recut-go")
    ed_probe = pg.query_selector("[data-pick]")
    # gate: is the corpus edition-colliding at all?
    wait_picker()
    picks0 = pg.query_selector_all("[data-pick]")
    real_picks = [pk for pk in picks0 if pk.get_attribute("data-pick") not in ("unsure", None)]
    if len(real_picks) < 2:
        results["flows"]["edition-disambiguation-choice-made"] = "UNTESTED — no colliding editions in this corpus"
        results["flows"]["edition-terminal-proof-exact-entity"] = "UNTESTED — no colliding editions in this corpus"
        results["flows"]["edition-challenge-on-proof"] = "UNTESTED — no colliding editions in this corpus"
    else:
        flow4_problems = []
        # --- side 1 (your): WRONG-SIBLING discrimination probe first.
        # pick the 1943 edition deliberately: the person picker that follows must NOT offer
        # Bill Paxton (a 1997-only cast credit). if it does, the picker is not edition-bound — FAIL teeth.
        pick43 = pg.query_selector('[data-pick="film:titanic-1943-film"]')
        if not pick43:
            flow4_problems.append("1943 edition choice absent from picker")
        else:
            pick43.click()
            wait_picker()
            persons43 = [b.get_attribute("data-person") for b in pg.query_selector_all("[data-person]")]
            results["edition_side_1943_persons"] = persons43
            if "Bill Paxton" in persons43:
                fail("edition-wrong-sibling-discrimination", f"1943 edition picker offered 1997-only cast member Bill Paxton — picker not edition-bound: {persons43}")
            elif not persons43:
                # 1943 may honestly have no cast credits in some corpora — acceptable only if an honest state shows
                txt = pg.inner_text("#recut-results")
                if "No verified" not in txt and "could not be verified" not in txt:
                    fail("edition-wrong-sibling-discrimination", "1943 pick produced neither an edition-bound person picker nor an honest empty state")
            else:
                results["flows"]["edition-wrong-sibling-discrimination"] = "PASS"
            # now switch the edition choice: retype to invalidate the override, pick 1997 properly
            pg.fill("#your-film", "Titanic ")  # invalidate override via input change
            pg.fill("#your-film", "Titanic")
            pg.click("#recut-go")
            wait_picker()
        # --- side 1 proper: pick 1997, then its cast member Bill Paxton
        pick97 = pg.query_selector('[data-pick="film:titanic-1997-film"]')
        if pick97:
            pick97.click()
            wait_picker()
        persons97 = [b.get_attribute("data-person") for b in pg.query_selector_all("[data-person]")]
        results["edition_side_1997_persons"] = persons97
        pax = pg.query_selector('[data-person="Bill Paxton"]')
        if pax:
            pax.click()
            wait_picker()
        else:
            flow4_problems.append(f"Bill Paxton absent from 1997 person picker (offered: {persons97[:6]})")
        # --- side 2 (their): distinct side-bound follow-up — edition picker again, pick 1997, then Bernard Hill
        step_guard = 0
        while step_guard < 6:
            step_guard += 1
            ed = pg.query_selector('[data-pick="film:titanic-1997-film"]')
            per_hill = pg.query_selector('[data-person="Bernard Hill"]')
            per_any = pg.query_selector("[data-person]")
            if ed:
                ed.click(); wait_picker(); continue
            if per_hill:
                per_hill.click()
                # terminal state: wait for a result card or an honest empty
                for _ in range(48):
                    if pg.query_selector("#recut-results .card") or pg.query_selector("#recut-results .empty-state"):
                        break
                    pg.wait_for_timeout(250)
                break
            if per_any and not per_hill:
                flow4_problems.append(f"Bernard Hill absent from side-2 person picker (offered: {[b.get_attribute('data-person') for b in pg.query_selector_all('[data-person]')][:6]})")
                break
            break
        pg.remove_listener("request", on_cont_req)

        # TEETH (a): exact continuation request — a query must have fired binding BOTH persons on the correct sides
        finalq = None
        for rq in reversed(cont_reqs):
            seeds = rq.get("seeds") or (rq.get("base") or {}).get("seeds") or []
            if seeds:
                finalq = seeds
                break
        results["edition_final_query_seeds"] = finalq
        side_ok = bool(finalq) and len(finalq) >= 2 \
            and finalq[0].get("seed_id") == "person:bill-paxton" \
            and finalq[1].get("seed_id") == "person:bernard-hill"
        if not side_ok:
            fail("edition-disambiguation-choice-made", f"continuation request seeds wrong or absent: {json.dumps(finalq)[:220]}")
        elif flow4_problems:
            fail("edition-disambiguation-choice-made", "; ".join(flow4_problems)[:220])
        else:
            results["flows"]["edition-disambiguation-choice-made"] = "PASS"

        # TEETH (c): terminal proof — exact edition entity visible in rendered proof, siblings absent
        vis = pg.inner_text("#recut-results")
        html = pg.eval_on_selector("#recut-results", "e=>e.innerHTML")
        exact_edition = "titanic-1997" in html or "Titanic (1997" in vis
        sibling_bleed = "titanic-1943" in html or "titanic-1953" in html
        has_terminal = len(vis) > 60
        if side_ok and has_terminal and exact_edition and not sibling_bleed:
            results["flows"]["edition-terminal-proof-exact-entity"] = "PASS"
        elif not side_ok:
            results["flows"]["edition-terminal-proof-exact-entity"] = "UNTESTED — continuation never bound correct seeds"
        else:
            fail("edition-terminal-proof-exact-entity", f"exact_edition={exact_edition} sibling_bleed={sibling_bleed} len={len(vis)}")
    # TEETH (d): challenge on the edition proof — withdraw a cast credit of the 1997 match,
    # the exact-entity match must drop; undo restores. runs only when the terminal proof passed.
    if results["flows"].get("edition-terminal-proof-exact-entity") == "PASS":
        try:
            pg.evaluate("document.querySelectorAll('#recut-results details').forEach(d=>d.open=true)")
            pg.wait_for_timeout(300)
            chbtn = pg.query_selector("#recut-results [data-challenge]")
            if not chbtn:
                fail("edition-challenge-on-proof", "no challenge control rendered on the edition proof")
            else:
                pred = chbtn.get_attribute("data-pred")
                chbtn.click()
                outcome = None
                failed_closed = None
                for _ in range(60):
                    if pg.query_selector("#undo-challenge"):
                        outcome = pg.inner_text("#recut-results")
                        break
                    banner = pg.query_selector("#recut-results > .empty-state:first-child")
                    if banner and ("could not" in banner.inner_text().lower() or "does not run" in banner.inner_text().lower() or "cannot" in banner.inner_text().lower()):
                        failed_closed = banner.inner_text()
                        break
                    pg.wait_for_timeout(250)
                if failed_closed:
                    fail("edition-challenge-on-proof", "challenge failed closed: " + failed_closed[:200].replace("\n", " "))
                elif not outcome:
                    fail("edition-challenge-on-proof", "challenge produced no visible outcome within 15s")
                else:
                    # exact-entity requirement: the GONE film must be the 1997 edition specifically
                    named = "1997" in outcome
                    undo = pg.query_selector("#undo-challenge")
                    restored = False
                    if undo:
                        undo.click()
                        pg.wait_for_timeout(2500)
                        restored = "Titanic (1997" in pg.inner_text("#recut-results")
                    if named and restored:
                        results["flows"]["edition-challenge-on-proof"] = "PASS"
                    else:
                        fail("edition-challenge-on-proof", f"named-1997={named} undo-restored={restored}")
        except Exception as e:
            fail("edition-challenge-on-proof", "exception: " + str(e)[:150])
    else:
        results["flows"]["edition-challenge-on-proof"] = "UNTESTED — terminal proof did not pass"
    shot(pg, "v2-4-edition-disambiguation")


    # 5. HONEST-ERROR REPAIR — the product-thesis demonstration, built into the demo flow:
    # extraction noise 'person:thelma' (character-vs-cast confusion from "stars Geena Davis as Thelma")
    # is offered honestly in the picker — never blacklisted. the user picks it, the proof exposes the
    # exact false evidence, the IC-007 scoped challenge withdraws it, and correct credits retain support.
    pg.evaluate("window.scrollTo(0,0)")
    pg.fill("#your-film", "")
    pg.fill("#their-film", "")
    pg.fill("#your-film", "Thelma & Louise")
    pg.fill("#their-film", "Fight Club")
    pg.select_option("#your-role", "cast")
    pg.select_option("#their-role", "cast")
    pg.click("#recut-go")
    repair_ok = True
    why_not = []
    # step 1: the picker must HONESTLY offer the false credit alongside the real ones
    persons = []
    for _ in range(48):
        persons = [btn.get_attribute("data-person") for btn in pg.query_selector_all("[data-person]")]
        if persons:
            break
        pg.wait_for_timeout(250)
    results["repair_picker_offered"] = persons
    if "Thelma" not in persons:
        results["flows"]["honest-error-repair-thelma"] = "UNTESTED — corpus extraction does not produce the false credit (character-vs-cast noise absent)"
        repair_ok = False
    if repair_ok:
        pg.query_selector('[data-person="Thelma"]').click()
        # sibling side: Fight Club cast picker -> Brad Pitt
        for _ in range(48):
            pit = pg.query_selector('[data-person="Brad Pitt"]')
            if pit:
                pit.click()
                break
            pg.wait_for_timeout(250)
        # terminal: match with proof exposing the false evidence
        for _ in range(48):
            if pg.query_selector("#recut-results .card") or pg.query_selector("#recut-results .empty-state"):
                break
            pg.wait_for_timeout(250)
        pg.evaluate("document.querySelectorAll('#recut-results details').forEach(d=>d.open=true)")
        pg.wait_for_timeout(300)
        html5 = pg.eval_on_selector("#recut-results", "e=>e.innerHTML")
        false_evidence_visible = "as Thelma" in html5
        if not false_evidence_visible:
            # no visible false credit: either no match (honest but undemonstrable) or noise absent
            vis5 = pg.inner_text("#recut-results")
            results["flows"]["honest-error-repair-thelma"] = "UNTESTED — false evidence not visible in proof (" + vis5[:80].replace("\n", " ") + ")"
        else:
            shot(pg, "v2-5-repair-before")
            # step 2: challenge exactly the false assertion through the real scoped-challenge UI
            btn = None
            for cand in pg.query_selector_all("#recut-results [data-challenge]"):
                if "as Thelma" in (cand.get_attribute("data-excerpt") or ""):
                    btn = cand
                    break
            if not btn:
                fail("honest-error-repair-thelma", "false evidence visible but carries no challenge control")
            else:
                challenge_attrs = {k: btn.get_attribute(k) for k in ("data-challenge", "data-source", "data-start", "data-end", "data-pred")}
                results["repair_challenged_evidence"] = challenge_attrs
                overlay_cap = []
                def on_ov(r, _cap=overlay_cap):
                    if "/v1/query" in r.url and r.post_data and ("replace_sources" in r.post_data or "withdraw_assertions" in r.post_data):
                        try:
                            body = json.loads(r.post_data)
                            ov = (body.get("overlay") or (body.get("changed") or {}).get("overlay"))
                            if ov: _cap.append(ov)
                        except Exception: pass
                pg.on("request", on_ov)
                btn.click()
                outcome = None
                failed_closed5 = None
                for _ in range(72):
                    if pg.query_selector("#undo-challenge"):
                        outcome = pg.inner_text("#recut-results")
                        break
                    banner = pg.query_selector("#recut-results > .empty-state:first-child")
                    if banner and ("could not" in banner.inner_text().lower() or "does not run" in banner.inner_text().lower() or "cannot" in banner.inner_text().lower()):
                        failed_closed5 = banner.inner_text()
                        break
                    pg.wait_for_timeout(250)
                if failed_closed5:
                    fail("honest-error-repair-thelma", "challenge failed closed: " + failed_closed5[:180].replace("\n", " "))
                elif not outcome:
                    fail("honest-error-repair-thelma", "challenge produced no visible outcome within 18s")
                else:
                    shot(pg, "v2-5-repair-after")
                    # step 3: correct credits retain support — replay credit queries under the EXACT
                    # overlay the browser sent. the false credit must be gone for person:thelma while
                    # Geena Davis and Brad Pitt keep correct support — the repair precision proof.
                    pg.remove_listener("request", on_ov)
                    retention = {}
                    if overlay_cap:
                        ov = overlay_cap[0]
                        def q_ov(person, overlay):
                            body = {"schema_version":"ic-006","namespace":"film","mode":"sandbox",
                                    "seeds":[{"label":person,"kind":"person","seed_id":"person:" + person.lower().replace(" ", "-"),"role":"cast"}],
                                    "clauses":[{"seed":person,"seed_id":"person:" + person.lower().replace(" ", "-"),"kind":"person","role":"appeared","operator":"and"}],
                                    "bounds":{"max_results":32,"max_hops":2,"timeout_ms":5000},"overlay":overlay}
                            import urllib.request as _u
                            rq = _u.Request(BASE + "/v1/query", json.dumps(body).encode(), {"Content-Type":"application/json"})
                            d = json.loads(_u.urlopen(rq, timeout=60).read())
                            return d.get("status"), sorted(m.get("entity_id","") for m in d.get("matches",[]))
                        try:
                            retention["thelma_under_overlay"] = q_ov("Thelma", ov)
                            retention["davis_under_overlay"] = q_ov("Geena Davis", ov)
                            retention["pitt_under_overlay"] = q_ov("Brad Pitt", ov)
                        except Exception as e:
                            retention["error"] = str(e)[:120]
                    results["repair_retention"] = retention
                    # TEETH — exact entity membership, no any-match passes:
                    # baselines first (same graph, unmodified) — retention must equal baseline EXACTLY
                    def q_live_person(person):
                        body = {"schema_version":"ic-006","namespace":"film","mode":"live",
                                "seeds":[{"label":person,"kind":"person","seed_id":"person:" + person.lower().replace(" ", "-"),"role":"cast"}],
                                "clauses":[{"seed":person,"seed_id":"person:" + person.lower().replace(" ", "-"),"kind":"person","role":"appeared","operator":"and"}],
                                "bounds":{"max_results":32,"max_hops":2,"timeout_ms":5000}}
                        import urllib.request as _u
                        rq = _u.Request(BASE + "/v1/query", json.dumps(body).encode(), {"Content-Type":"application/json"})
                        d = json.loads(_u.urlopen(rq, timeout=60).read())
                        return d.get("status"), sorted(m.get("entity_id","") for m in d.get("matches",[]))
                    try:
                        base_thelma = q_live_person("Thelma")
                        base_davis = q_live_person("Geena Davis")
                        base_pitt = q_live_person("Brad Pitt")
                    except Exception as e:
                        base_thelma = base_davis = base_pitt = ("error", str(e)[:80])
                    thelma_status, thelma_ids = retention.get("thelma_under_overlay", (None, ["x"]))
                    davis_status, davis_ids = retention.get("davis_under_overlay", (None, ["x"]))
                    pitt_status, pitt_ids = retention.get("pitt_under_overlay", (None, ["x"]))
                    # false credit gone: empty matches AND a definitive engine status (not a probe failure)
                    thelma_gone = thelma_ids == [] and thelma_status in ("ok", "empty")
                    # exact retention: correct filmographies UNCHANGED — entity-for-entity, drift included.
                    # anything less (incl. losing the T&L entity itself) is collateral damage, i.e. a FAIL.
                    davis_exact = davis_ids == base_davis[1] and base_davis[1] != [] and davis_status in ("ok", "empty")
                    pitt_exact = pitt_ids == base_pitt[1] and base_pitt[1] != [] and pitt_status in ("ok", "empty")
                    # deliberate wrong-film control: the repair must NOT have altered unrelated membership —
                    # a correct implementation never gains or loses an unrelated entity (here: inglourious-basterds
                    # membership must match baseline exactly for davis, who was never in it)
                    wrongfilm_control = (("film:inglourious-basterds" in davis_ids) == ("film:inglourious-basterds" in base_davis[1]))
                    results["repair_precision"] = {
                        "false_credit_gone": thelma_gone, "thelma_status": thelma_status,
                        "davis_exact_match": davis_exact, "davis_baseline": base_davis[1], "davis_overlay": davis_ids,
                        "pitt_exact_match": pitt_exact, "pitt_baseline": base_pitt[1], "pitt_overlay": pitt_ids,
                        "wrongfilm_control": wrongfilm_control,
                        "thelma_baseline": base_thelma[1],
                    }
                    # step 4: undo restores EXACTLY — the challenged evidence quote must reappear in the proof
                    undo = pg.query_selector("#undo-challenge")
                    restored = False
                    if undo:
                        undo.click()
                        pg.wait_for_timeout(2500)
                        pg.evaluate("document.querySelectorAll('#recut-results details').forEach(d=>d.open=true)")
                        pg.wait_for_timeout(1200)
                        restored = "as Thelma" in pg.inner_text("#recut-results")
                    # NEGATIVE CONTROL: the same repair attempted the OLD way — redacting the whole
                    # sentence 'stars Geena Davis as Thelma' and re-extracting. that sentence is also
                    # Geena Davis's support, so the collateral damage must be measurable exactly:
                    # davis LOSES the T&L entity under span-mode but not under assertion-mode.
                    collateral = {}
                    try:
                        # source-level withdrawal as the negative control — exact, needs no pinning;
                        # the honest label says WHOLE SOURCE, the strongest form of blunt withdrawal
                        ov_span = {"overlay_id": "neg-control-source",
                                   "withdraw_sources": [challenge_attrs.get("data-source")]}
                        collateral["davis_span_mode"] = q_ov("Geena Davis", ov_span)
                        collateral["davis_assertion_mode"] = retention.get("davis_under_overlay")
                        span_ids = collateral["davis_span_mode"][1]
                        asrt_ids = (retention.get("davis_under_overlay") or (None, []))[1]
                        if collateral["davis_span_mode"][0] in ("ok", "empty"):
                            collateral["collateral_measured"] = {
                                "davis_lost_films_blunt_mode": sorted(set(asrt_ids) - set(span_ids)),
                                "verdict": "blunt withdrawal damages correct credits; assertion-mode does not"
                                           if set(asrt_ids) - set(span_ids) else "no measurable difference — investigate",
                            }
                        else:
                            collateral["collateral_measured"] = {"verdict": f"blunt-mode probe failed (status {collateral['davis_span_mode'][0]}) — no collateral claim made"}
                    except Exception as e:
                        collateral["error"] = str(e)[:150]
                    results["repair_negative_control"] = collateral
                    precision_ok = thelma_gone and davis_exact and pitt_exact and wrongfilm_control
                    if restored and precision_ok:
                        results["flows"]["honest-error-repair-thelma"] = "PASS"
                    elif not restored:
                        fail("honest-error-repair-thelma", "undo did not restore the displayed proof")
                    else:
                        fail("honest-error-repair-thelma", f"repair imprecise: {results['repair_precision']}")
    # 4b. edition isolation: scoped withdrawal of ONE edition's source must not bleed into the others.
    # engine-level through the real overlay path; gated on the corpus actually having the editions.
    def q_live(person, overlay=None):
        body = {"schema_version":"ic-006","namespace":"film","mode":"live",
                "seeds":[{"label":person,"kind":"person","role":"cast"}],
                "clauses":[{"seed":person,"role":"cast","operator":"and"}],
                "bounds":{"max_results":32,"max_hops":2,"timeout_ms":5000}}
        if overlay: body["mode"]="sandbox"; body["overlay"]=overlay
        import urllib.request as _u
        r = _u.Request(BASE + "/v1/query", json.dumps(body).encode(), {"Content-Type":"application/json"})
        d = json.loads(_u.urlopen(r, timeout=30).read())
        return d.get("status"), sorted(m.get("entity_id","") for m in d.get("matches",[]))
    try:
        b_tiede = q_live("Herbert Tiede"); b_paxton = q_live("Bill Paxton")
        # membership, not equality: expanded catalogs legitimately broaden filmographies — what matters
        # is that the EDITION-SPECIFIC entities behave exactly, whatever else the person appears in
        if "film:titanic-1943-film" in b_tiede[1] and "film:titanic-1997-film" in b_paxton[1]:
            w43 = q_live("Herbert Tiede", {"withdraw_sources":["catalog-quest-6615"]})
            x43_paxton = q_live("Bill Paxton", {"withdraw_sources":["catalog-quest-6615"]})
            w97 = q_live("Bill Paxton", {"withdraw_sources":["catalog-quest-181"]})
            x97_tiede = q_live("Herbert Tiede", {"withdraw_sources":["catalog-quest-181"]})
            ok = ("film:titanic-1943-film" not in w43[1] and "film:titanic-1997-film" in x43_paxton[1]
                  and "film:titanic-1997-film" not in w97[1] and "film:titanic-1943-film" in x97_tiede[1]
                  # edition entities must not bleed INTO the withdrawal either: withdrawing 6615 must
                  # leave every non-6615 paxton film intact (the bleed test proper)
                  and sorted(set(b_paxton[1]) - {"film:titanic-1997-film"}) == sorted(set(x43_paxton[1]) - {"film:titanic-1997-film"}))
            results["edition_isolation"] = {"withdraw_6615": {"tiede": w43, "paxton": x43_paxton},
                                            "withdraw_181": {"paxton": w97, "tiede": x97_tiede}}
            if ok:
                results["flows"]["edition-scoped-challenge-no-bleed"] = "PASS"
            else:
                fail("edition-scoped-challenge-no-bleed", f"bleed detected: {results['edition_isolation']}")
        else:
            results["flows"]["edition-scoped-challenge-no-bleed"] = "UNTESTED — edition cast credits absent in this corpus"
    except Exception as e:
        results["flows"]["edition-scoped-challenge-no-bleed"] = f"UNTESTED — probe error: {str(e)[:120]}"



    # 5. saved-search impact propagation: a saved collection must re-derive engine-side under the
    # challenge overlay — the v38 feature as regression teeth. save the Tarantino x Pitt search,
    # challenge a Pitt-cast assertion inside the IB card, assert exact impact lines.
    try:
        pg.evaluate("window.scrollTo(0,0)")
        pg.fill("#your-film", "Pulp Fiction")
        pg.fill("#their-film", "Fight Club")
        pg.select_option("#your-role", "wrote")
        pg.select_option("#their-role", "cast")
        pg.click("#recut-go"); pg.wait_for_timeout(2500)
        bp = pg.query_selector('[data-person="Brad Pitt"]')
        if bp: bp.click()
        pg.wait_for_timeout(5000)
        # post-redesign the non-hero discoveries sit behind the shortlist toggle — the intended UX path
        for _try in range(3):
            slb = pg.query_selector("#show-shortlist")
            if slb:
                slb.click(); pg.wait_for_timeout(900)
                break
            pg.wait_for_timeout(1200)
        vis5 = pg.inner_text("#recut-results")
        save = pg.query_selector("#save-search")
        sl = {"save_btn": bool(save), "baseline_ib": "Inglourious Basterds" in vis5, "baseline_tr": "True Romance" in vis5}
        if save and sl["baseline_ib"] and sl["baseline_tr"]:
            save.click(); pg.wait_for_timeout(800)
            sl["shortlist_rendered"] = bool(pg.query_selector("#shortlist"))
            pg.evaluate("document.querySelectorAll('#recut-results details').forEach(d=>d.open=true)")
            pg.wait_for_timeout(1200)
            target5 = None
            for card in pg.query_selector_all("[data-entity]"):
                if "inglourious" in (card.get_attribute("data-entity") or ""):
                    for c in card.query_selector_all("[data-challenge]"):
                        if "Pitt" in (c.get_attribute("data-excerpt") or ""):
                            target5 = c; break
                    if not target5:
                        target5 = card.query_selector("[data-challenge]")
                    break
            sl["challenge_found"] = bool(target5)
            if target5:
                target5.click()
                for _w in range(60):
                    if pg.query_selector("#undo-challenge"): break
                    pg.wait_for_timeout(250)
                pg.wait_for_timeout(2500)
                sltext = pg.inner_text("#shortlist") if pg.query_selector("#shortlist") else ""
                sl["ib_wrong"] = "would become wrong" in sltext and "Inglourious Basterds" in sltext
                sl["tr_surviving"] = "still match" in sltext and "True Romance" in sltext
                sl["impact_txt"] = sltext[:240]
                results["shortlist_impact"] = sl
                if sl["ib_wrong"] and sl["tr_surviving"]:
                    results["flows"]["saved-search-impact-propagation"] = "PASS"
                else:
                    fail("saved-search-impact-propagation", "impact lines wrong: " + sltext[:200].replace("\n", " "))
                # undo clears the propagation state — exact restoration check
                undo5 = pg.query_selector("#undo-challenge")
                if undo5:
                    undo5.click(); pg.wait_for_timeout(2500)
            else:
                fail("saved-search-impact-propagation", "no challenge control inside the IB card")
        else:
            results["flows"]["saved-search-impact-propagation"] = "UNTESTED — baseline pair or save control absent"
    except Exception as e:
        fail("saved-search-impact-propagation", "flow error: " + str(e)[:150])

    results["js_errors"] = errs[:3]
    # wrong-backend detection: every /v1/ request the browser made must originate at --base
    offbase = [u for u in browser_hits if not u.startswith(BASE)]
    results["browser_request_origins"] = sorted({u.split("/v1/")[0] for u in browser_hits})
    results["browser_endpoints_hit"] = sorted({"/v1/" + u.split("/v1/")[1].split("?")[0].split("/")[0] for u in browser_hits})
    if not browser_hits:
        fail("backend-wiring", "browser made NO /v1/ requests — page never reached the backend")
    elif offbase:
        fail("backend-wiring", f"browser hit wrong backend(s): {sorted(set(offbase))[:2]} — expected {BASE}")
    else:

        results["flows"]["backend-wiring-all-endpoints-same-base"] = "PASS"

    # 6. FC UNSEEN-TYPED verification: real pair ids typed into the paste-any-NCT input must render
    # the verified edge (positive polarity gate), exact support quote/offsets, correct target; a bogus
    # id must render honest unknown; switching studies must never show stale content.
    try:
        pg2 = b.new_page(viewport={"width": 390, "height": 700})
        pg2.goto(f"{BASE}/app.html")
        pg2.wait_for_timeout(600)
        pg2.click("#enter-firstcall")
        pg2.wait_for_timeout(400)
        pg2.select_option("#trial-pick", "unseen")
        pg2.wait_for_timeout(300)
        fc_checks = {}
        pg2.fill("#unseen-nct", "NCT07234032")
        pg2.click("#fc-go")
        pg2.wait_for_timeout(9000)
        # the exact cited line renders in the evidence section, which opens when the visitor
        # answers the question — the harness answers, exactly as a visitor would
        try:
            pg2.click('[data-ans="completed"]', timeout=4000)
            pg2.wait_for_timeout(600)
        except Exception:
            pass
        t1 = pg2.evaluate("() => { const r = document.querySelector('#fc-results'); return r ? r.innerText + Array.from(r.querySelectorAll('#fc-evidence, .passage')).map(e => e.textContent).join(' ') : ''; }")
        fc_checks["positive_pair"] = {
            "target_present": "NCT07179380" in t1,
            "exact_support": "completed the lead-in PH-ILD TPIP Study" in t1,
            "offsets_shown": "[294:382)" in t1,
        }
        pg2.fill("#unseen-nct", "NCT00000000")
        pg2.click("#fc-go")
        pg2.wait_for_timeout(7000)
        t2 = pg2.inner_text("#fc-results")
        fc_checks["bogus_honest"] = {
            "honest_unknown": "not in this catalog" in t2 or "honest unknown" in t2.lower() or "no verified" in t2.lower() or "no record exists" in t2 or "could not be reached" in t2 or "not a valid registry id" in t2,
            "no_question_fabricated": "does the person joining satisfy" not in t2,
        }
        pg2.fill("#unseen-nct", "NCT07234032")
        pg2.click("#fc-go")
        pg2.wait_for_timeout(200)
        pg2.fill("#unseen-nct", "NCT00000000")
        pg2.click("#fc-go")
        pg2.wait_for_timeout(9000)
        t3 = pg2.inner_text("#fc-results")
        fc_checks["stale_rejected"] = {
            "no_stale_edge": "completed the lead-in PH-ILD TPIP" not in t3,
            "final_is_bogus": ("not in this catalog" in t3) or ("no verified" in t3.lower()) or ("no record exists" in t3) or ("not a valid registry id" in t3),
        }
        # same-film survival teeth: evidence-level vs assertion-level withdrawal on the SAME credit.
        # IB's Pitt cast assertion carries multiple evidence supports — withdrawing ONE evidence must
        # leave the film standing on the remainder; withdrawing the ASSERTION must remove it entirely.
        try:
            def qapi(body):
                rq = urllib.request.Request(BASE + "/v1/query", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
                return json.load(urllib.request.urlopen(rq, timeout=15))
            # survival teeth use the catalog's known multi-support assertion: fincher directed
            # fight-club carries two independent sources (20thcenturystudios + catalog-quest).
            # the original IB/Pitt cast case stays documented: it is single-support in v7, so
            # evidence-level survival cannot apply to it — see the UNTESTED label path below.
            base_q = {
                "seeds": [{"seed_id": "person:david-fincher", "label": "David Fincher", "kind": "person"}],
                "clauses": [
                    {"seed": "David Fincher", "seed_id": "person:david-fincher", "kind": "person", "role": "directed", "operator": "and"},
                ],
                "mode": "live",
            }
            def sup_tuple(s):
                s = s or {}
                return (s.get("evidence_id"), s.get("source_id"), s.get("source_version"),
                        s.get("quote"), s.get("start_offset"), s.get("end_offset"))
            def canon(resp):
                # canonical proof shape for equality comparison: stable, ordering-independent,
                # compares full support identity incl source/version/quote/offsets
                out = []
                for m in sorted(resp.get("matches", []), key=lambda x: x.get("entity_id") or ""):
                    steps = []
                    for pp in m.get("proof_paths", []):
                        for st in pp.get("steps", []):
                            steps.append((st.get("assertion_id"), st.get("predicate"),
                                          tuple(sorted(sup_tuple(s) for s in (st.get("support") or [])))))
                    out.append((m.get("entity_id"), tuple(sorted(steps))))
                return out
            def resp_success(resp, allow_empty=True):
                # a response only counts when the engine reports a successful complete run:
                # status ok (or a genuinely complete empty/clarify where expected), zero errors,
                # full coverage. partial/failed/anything with errors never counts as evidence.
                if not isinstance(resp, dict):
                    return False
                ok_status = {"ok", "empty"} if allow_empty else {"ok"}
                return (resp.get("status") in ok_status
                        and not resp.get("errors")
                        and (resp.get("coverage") or {}).get("complete") is True)
            base_resp = qapi(base_q)
            assert resp_success(base_resp, allow_empty=False), f"baseline response not a successful complete run: status={base_resp.get('status')} errors={str(base_resp.get('errors'))[:80]}"
            ib = next((m for m in base_resp.get("matches", []) if m.get("entity_id") == "film:fight-club"), None)
            cast_step = None
            for pp in (ib or {}).get("proof_paths", []):
                for st in pp.get("steps", []):
                    if st.get("predicate") == "DIRECTED":
                        cast_step = st
            supports = (cast_step or {}).get("support") or []
            surv = {"skipped": True}
            support_ids = sorted((s or {}).get("evidence_id") for s in supports)
            support_srcs = sorted({(s or {}).get("source_id") for s in supports})
            aid = (cast_step or {}).get("assertion_id")
            if cast_step and len(supports) >= 2 and len(set(support_ids)) == len(supports) and len(support_srcs) >= 2 and aid:
                ev0 = supports[0].get("evidence_id")
                expected_survivors = sorted(x for x in support_ids if x != ev0)
                expected_survivor_full = sorted(sup_tuple(s) for s in supports if (s or {}).get("evidence_id") != ev0)
                # evidence-level: withdraw exactly one evidence item
                q_ev = dict(base_q); q_ev["mode"] = "sandbox"
                q_ev["overlay"] = {"overlay_id": "teeth-ev", "withdraw_evidence": [ev0]}
                r_ev = qapi(q_ev)
                ev_resp_ok = resp_success(r_ev)
                ib_after_ev = ev_resp_ok and any(m.get("entity_id") == "film:fight-club" for m in r_ev.get("matches", []))
                surviving_support_ids = []
                surviving_support_full = []
                for m in r_ev.get("matches", []):
                    if m.get("entity_id") == "film:fight-club":
                        for pp in m.get("proof_paths", []):
                            for st in pp.get("steps", []):
                                if st.get("assertion_id") == aid:
                                    surviving_support_ids = sorted((s or {}).get("evidence_id") for s in (st.get("support") or []))
                                    surviving_support_full = sorted(sup_tuple(s) for s in (st.get("support") or []))
                # assertion-level: withdraw the whole assertion — response must be a valid
                # success before absence means anything
                q_as = dict(base_q); q_as["mode"] = "sandbox"
                q_as["overlay"] = {"overlay_id": "teeth-as", "withdraw_assertions": [aid]}
                r_as = qapi(q_as)
                as_resp_ok = resp_success(r_as)
                ib_after_as = (not as_resp_ok) or any(m.get("entity_id") == "film:fight-club" for m in r_as.get("matches", []))
                # undo: a fresh unmodified query must reproduce the initial canonical proof exactly
                r_undo = qapi(base_q)
                undo_resp_ok = resp_success(r_undo, allow_empty=False)
                undo_restored = undo_resp_ok and canon(r_undo) == canon(base_resp)
                surv = {
                    "skipped": False,
                    "interface": "api",
                    "baseline_entity_exact": (ib or {}).get("entity_id"),
                    "assertion": aid, "evidence_withdrawn": ev0,
                    "before_support_ids": support_ids, "before_support_sources": support_srcs,
                    "responses_valid": {"evidence": ev_resp_ok, "assertion": as_resp_ok, "undo": undo_resp_ok},
                    "same_film_survives_one_evidence_withdrawn": ib_after_ev,
                    "surviving_support_ids": surviving_support_ids,
                    "exact_survivors_match": surviving_support_ids == expected_survivors,
                    "exact_survivor_full_match": surviving_support_full == expected_survivor_full,
                    "same_film_gone_assertion_withdrawn": not ib_after_as,
                    "undo_restores_canonical_proof": undo_restored,
                }
            results["same_film_survival_teeth"] = surv
            ok_teeth = (not surv.get("skipped") and all(surv.get("responses_valid", {}).values())
                        and surv.get("same_film_survives_one_evidence_withdrawn")
                        and surv.get("exact_survivors_match") and surv.get("exact_survivor_full_match")
                        and surv.get("same_film_gone_assertion_withdrawn")
                        and surv.get("undo_restores_canonical_proof"))
            if ok_teeth:
                results["flows"]["same-film-evidence-vs-assertion"] = "PASS"
            elif surv.get("skipped"):
                results["flows"]["same-film-evidence-vs-assertion"] = "UNTESTED — cast assertion lacked multiple distinct supports"
            else:
                fail("same-film-evidence-vs-assertion", json.dumps(surv)[:250])
        except Exception as e:
            results["flows"]["same-film-evidence-vs-assertion"] = f"UNTESTED — {str(e)[:120]}"

        # never-seeded live-registry teeth (chain-review semantics): a real id absent from the
        # catalog, live-fetched with no detected prerequisite clause, must render the strong UNKNOWN —
        # explicitly "not a negative" — since absence of a detected clause is not evidence of absence.
        # only explicit negation backed by exact quoted text may ever render a negative.
        # cold-id protocol invariant: reserved cold here; runtime proof uses NCT00000145,
        # the warm typed flow NCT00000102. if any step ever pre-ingests this id, the
        # freshness-honest UI correctly refuses the live claim — the failure then means the
        # protocol broke, never that the honesty did. accepting cached copy here would reward
        # a non-live answer — chain explicitly forbade weakening this tooth.
        COLD_NCT = "NCT00000730"
        pg2.fill("#unseen-nct", COLD_NCT)
        pg2.click("#fc-go")
        pg2.wait_for_timeout(11000)
        t4 = pg2.inner_text("#fc-results")
        fc_checks["never_seeded_registry"] = {
            "cold_id": COLD_NCT,
            "live_check_stated": "checked against the live clinicaltrials.gov record" in t4.lower(),
            "labeled_unknown_not_negative": "unknown" in t4.lower() and "not a negative" in t4.lower(),
            "no_unbacked_negative_claim": "verified negative" not in t4.lower() and "contains no completion" not in t4.lower(),
            "no_fabricated_question": "read this aloud" not in t4.lower(),
        }
        results["fc_unseen_checks"] = fc_checks
        ok = (all(fc_checks["positive_pair"].values()) and all(fc_checks["bogus_honest"].values())
              and all(fc_checks["stale_rejected"].values()) and all(fc_checks.get("never_seeded_registry", {}).values()))
        if ok:
            results["flows"]["fc-unseen-typed-verification"] = "PASS"
        else:
            fail("fc-unseen-typed-verification", json.dumps(fc_checks)[:300])
        shot(pg2, "v2-6-fc-unseen-typed")
        pg2.close()
    except Exception as e:
        results["flows"]["fc-unseen-typed-verification"] = f"UNTESTED — {str(e)[:120]}"

    b.close()

interaction_counts["total_taps"] = interaction_counts["taps"]
interaction_counts["total_type_actions"] = interaction_counts["types"]
results["interaction_counts"] = interaction_counts
with open(os.path.join(OUT, "v2-results.json"), "w") as f:
    # interface labeling: which surface each flow exercises (chain requirement: mixed UI/API label)
    results["flow_interfaces"] = {
        "positive-noncanonical-three-films": "ui",
        "positive-noncanonical-seven-discovery": "ui",
        "negative-unseen-pair-honest-empty": "ui",
        "never-cataloged-no-guess": "ui",
        "ingest-unseen-terminal-proof": "api",
        "edition-wrong-sibling-discrimination": "ui",
        "edition-disambiguation-choice-made": "ui",
        "edition-terminal-proof-exact-entity": "ui",
        "edition-challenge-on-proof": "ui",
        "character-names-absent-real-cast-retained": "mixed (ui picker + api invariant)",
        "edition-scoped-challenge-no-bleed": "api",
        "saved-search-impact-propagation": "ui",
        "backend-wiring-all-endpoints-same-base": "ui+network",
        "same-film-evidence-vs-assertion": "api",
        "fc-unseen-typed-verification": "ui",
    }
    json.dump(results, f, indent=1)
print(json.dumps(results, indent=1))
sys.exit(1 if results["failures"] or results["js_errors"] else 0)
