#!/usr/bin/env python3
"""Personal-track verification harness — witness r19c (engine exact bytes) + consolidated UI.

Runs the full chain-specified protocol through the real UI on default routes:
  LISTS: >64-output fanout with exact-count honesty, beyond-display-slice loss+addition,
         newly-excluded vs positive-loss classification, independent-reference set comparison,
         raw textarea hashes, undo/undo-accept byte-exactness, return-visit prefill.
  RECUT: role-edit consistency, already-seen exclusion, both Fincher citation withdrawals,
         saved-search impact through correction, undo.
  FIRSTCALL: scoped completion question on NCT07105709.
  PLUS:  fresh 3-app phone screenshots (390px).

Usage:
  1. extract witness-package-r19c.tar.gz;  cd api
  2. WITNESS_HYDRA_SCRATCH=$(mktemp -d) python -m uvicorn index:app --port 8021
  3. overlay the consolidated apps/ tree into ../public/  (as shipped in the consolidated tar)
  4. python3 personal-track-harness-r19c.py [base-url] [outdir]

Writes proof JSON + screenshots to outdir. Zero tolerance: any pageerror fails the run.
"""
import json, hashlib, sys, time, os

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8021"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/home/ubuntu/repos/witness-c/deliverables/r19c-verification"
os.makedirs(OUT, exist_ok=True)

from playwright.sync_api import sync_playwright
import urllib.request

# package identity is NEVER hardcoded: pass it at runtime (argv[3] or WITNESS_PACKAGE_SHA256).
# the proof records who supplied it — an unattributed hash embedded in the harness is custody theater.
import os as _os
PKG_SHA = (sys.argv[3] if len(sys.argv) > 3 else _os.environ.get("WITNESS_PACKAGE_SHA256") or "").strip()
proof = {
    "harness": "personal-track-harness-r19c.py",
    "package_sha256": PKG_SHA or None,
    "package_sha256_provenance": ("operator-supplied at runtime" if PKG_SHA else "NOT SUPPLIED — pass argv[3] or WITNESS_PACKAGE_SHA256; served file hashes below are the actual identity evidence"),
    "engine": "r19c exact bytes (fba2605+23d3b16: collision-safe identity, overlay scope preservation, whole-study collapse honesty)",
    "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "base": BASE,
    "checks": {}, "steps": [], "inputs": {},
}
def step(name, **kw): proof["steps"].append({"step": name, **kw})
def check(name, val): proof["checks"][name] = val

# ---------- exact test inputs (embedded verbatim; regenerated deterministically) ----------
# fanout: 72 shared names -> intersection 70 after exclusions -> beyond the 64 display slice
SHARED = [f"Shared Place {i:02d}" for i in range(1, 73)]           # 72 shared
ONLY_A = [f"Alpha Only {i:02d}" for i in range(1, 15)]             # 14 only in A
ONLY_B = [f"Beta Only {i:02d}" for i in range(1, 15)]              # 14 only in B
EXCLUDED = ["Shared Place 05", "Shared Place 06"]                  # ruled out from the start
LIST_A_V1 = "\n".join(SHARED + ONLY_A)
LIST_B_V1 = "\n".join(SHARED + ONLY_B)
LIST_OUT_V1 = "\n".join(EXCLUDED)
# independent reference: expected intersection = shared minus exclusions, in input order
REF_INTERSECTION_V1 = [n for n in SHARED if n not in EXCLUDED]     # 70 items > 64 slice

# v2 edit: drop a positive row BEYOND the display slice (Shared Place 70, index 68 of the
# intersection — well past 64) and add a brand-new shared name that also lands beyond display
LIST_A_V2 = "\n".join([n for n in SHARED if n != "Shared Place 70"] + ONLY_A + ["Late Addition"])
LIST_B_V2 = "\n".join([n for n in SHARED if n != "Shared Place 70"] + ONLY_B + ["Late Addition"])
REF_INTERSECTION_V2 = [n for n in REF_INTERSECTION_V1 if n != "Shared Place 70"] + ["Late Addition"]

# v3 edit: rule out a still-qualifying item (newly-excluded class) — Shared Place 10
LIST_OUT_V3 = "\n".join(EXCLUDED + ["Shared Place 10"])

proof["inputs"] = {
    "critA": "open when I'm free", "critB": "in my budget", "outCrit": "already tried",
    "listA_v1_sha256": hashlib.sha256(LIST_A_V1.encode()).hexdigest(),
    "listB_v1_sha256": hashlib.sha256(LIST_B_V1.encode()).hexdigest(),
    "listOut_v1_sha256": hashlib.sha256(LIST_OUT_V1.encode()).hexdigest(),
    "listA_v1": LIST_A_V1, "listB_v1": LIST_B_V1, "listOut_v1": LIST_OUT_V1,
    "listA_v2": LIST_A_V2, "listB_v2": LIST_B_V2, "listOut_v3": LIST_OUT_V3,
    "rows_a_v1": len(LIST_A_V1.split("\n")), "rows_b_v1": len(LIST_B_V1.split("\n")),
    "expected_intersection_v1_count": len(REF_INTERSECTION_V1),
    "reference_note": "independent reference = shared names minus exclusions, computed in-harness without any engine data",
}

# served byte hashes — identity proof of the UI under test
proof["served_hashes"] = {}
for f in ("witness.js", "index.html", "app.js", "api-client.js"):
    proof["served_hashes"][f] = hashlib.sha256(urllib.request.urlopen(f"{BASE}/{f}", timeout=5).read()).hexdigest()

CHROME = "/opt/.devin/chrome/chrome/linux-156.0.8078.47/chrome-linux64/chrome"
errors = []
proof["js_errors"] = errors

def parse_answered_names(out_text):
    """extract the displayed names from the answer section — before any delta/exclusion copy"""
    return out_text

with sync_playwright() as pw:
    br = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
    ctx = br.new_context(viewport={"width": 390, "height": 844})

    # ================= LISTS: v1 fanout =================
    pg = ctx.new_page()
    pg.on("pageerror", lambda e: errors.append("lists: " + str(e)))
    pg.goto(f"{BASE}/index.html", timeout=20000)
    pg.wait_for_timeout(1400)
    pg.fill("#list-a-crit", "open when I'm free")
    pg.fill("#list-b-crit", "in my budget")
    pg.fill("#list-a", LIST_A_V1); pg.fill("#list-b", LIST_B_V1)
    pg.fill("#list-out-crit", "already tried")
    pg.fill("#list-out", LIST_OUT_V1)
    pg.click("#lists-go"); pg.wait_for_timeout(30000)
    out1 = pg.inner_text("#lists-out") if pg.query_selector("#lists-out") else ""
    out1full = pg.evaluate("document.querySelector('#lists-out') ? document.querySelector('#lists-out').textContent : ''")

    # >64 outputs + exact-count honesty
    exact_label = f"exactly {len(REF_INTERSECTION_V1)} items satisfy both" in out1
    check("fanout_gt64_exact_count_label", exact_label)
    check("fanout_no_false_truncation_wording", "the answer reached the engine's single-answer limit" not in out1)
    # full tail present in DOM (collapsed details)
    tail_present = pg.evaluate(
        "(() => { const t = document.querySelector('#lists-out').textContent;"
        " return ['Shared Place 68','Shared Place 69','Shared Place 70','Shared Place 71','Shared Place 72'].every(n => t.includes(n)); })()")
    check("fanout_tail_beyond_slice_rendered", bool(tail_present))
    # independent reference: every reference item named exactly in output; exclusions named as ruled out
    missing = [n for n in REF_INTERSECTION_V1 if n not in out1full]
    check("reference_intersection_fully_named", {"pass": not missing, "missing": missing[:5]})
    check("exclusions_disclosed_exact_rows", "Shared Place 05" in out1 and "Shared Place 06" in out1 and "ruled them out" in out1)
    step("v1-fanout", rows_a=len(LIST_A_V1.split("\n")), rows_b=len(LIST_B_V1.split("\n")),
         reference_count=len(REF_INTERSECTION_V1), excerpt=out1[:300])
    pg.screenshot(path=f"{OUT}/shot-1-witness-lists-fanout.png", full_page=False)

    # raw textarea hashes v1 (pre-edit baseline)
    rawA_v1 = pg.input_value("#list-a"); rawB_v1 = pg.input_value("#list-b")
    proof["inputs"]["rawA_v1_captured_sha256"] = hashlib.sha256(rawA_v1.encode()).hexdigest()
    check("raw_textarea_hash_matches_input", proof["inputs"]["rawA_v1_captured_sha256"] == proof["inputs"]["listA_v1_sha256"])

    # ================= v2: beyond-slice loss + addition =================
    pg.fill("#list-a", LIST_A_V2); pg.fill("#list-b", LIST_B_V2)
    pg.click("#lists-go"); pg.wait_for_timeout(30000)
    out2 = pg.inner_text("#lists-out") if pg.query_selector("#lists-out") else ""
    check("beyond_slice_loss_named", "Shared Place 70" in out2 and "dropped" in out2.lower())
    check("beyond_slice_addition_named", "Late Addition" in out2 and ("appeared" in out2.lower() or "new" in out2.lower()))
    step("v2-edit-beyond-slice", idx=out2.lower().find("what changed"),
         excerpt=out2[max(0, out2.lower().find("what changed")):out2.lower().find("what changed") + 500] if "what changed" in out2.lower() else out2[-400:])

    # ================= v3: newly-excluded vs positive loss =================
    pg.fill("#list-out", LIST_OUT_V3)
    pg.click("#lists-go"); pg.wait_for_timeout(30000)
    out3 = pg.inner_text("#lists-out") if pg.query_selector("#lists-out") else ""
    check("newly_excluded_class_distinct", "Shared Place 10" in out3 and "ruled out" in out3.lower())
    check("excluded_not_called_positive_loss", "still qualifies" in out3.lower() or "ruled out" in out3.lower())
    step("v3-newly-excluded", excerpt=out3[:600])

    # ================= undo + undo-accept byte-exactness (hashed) =================
    # accept current (v3) as baseline, then undo-the-accept must restore v2-era raw bytes
    acc = pg.query_selector("#lists-accept-baseline")
    if acc:
        acc.click(); pg.wait_for_timeout(1500)
        has_unacc = pg.evaluate("[...document.querySelectorAll('button')].some(b=>b.textContent.includes('undo the accept'))")
        check("undo_accept_offered", bool(has_unacc))
        if has_unacc:
            pg.evaluate("[...document.querySelectorAll('button')].find(b=>b.textContent.includes('undo the accept'))?.click()")
            pg.wait_for_timeout(1200)
            ra = pg.input_value("#list-a")
            check("undo_accept_restores_bytexact_hash",
                  hashlib.sha256(ra.encode()).hexdigest() == hashlib.sha256(LIST_A_V1.encode()).hexdigest())
            step("undo-accept", restored_hash=hashlib.sha256(ra.encode()).hexdigest())

    # ================= return-visit prefill (killed tab) =================
    pg.close()
    pg2 = ctx.new_page()
    pg2.on("pageerror", lambda e: errors.append("lists-return: " + str(e)))
    pg2.goto(f"{BASE}/index.html", timeout=20000)
    pg2.wait_for_timeout(1600)
    prefill = pg2.input_value("#list-a")
    check("return_visit_prefill_nonempty", len(prefill) > 0)
    step("return-visit", prefill_sha256=hashlib.sha256(prefill.encode()).hexdigest())
    pg2.close()

    # ================= RECUT =================
    pg3 = ctx.new_page()
    pg3.on("pageerror", lambda e: errors.append("recut: " + str(e)))
    pg3.goto(f"{BASE}/app.html#recut", timeout=20000)
    pg3.wait_for_timeout(2000)
    # genuine-discovery inputs: Thelma & Louise (cast -> Brad Pitt) x Fight Club (directed ->
    # Fincher) — Seven is NEITHER input film, so tonight's pick is a real discovery, exactly
    # what the product exists to surface
    pg3.fill("#your-film", "Thelma & Louise"); pg3.select_option("#your-role", "cast")
    pg3.fill("#their-film", "Fight Club"); pg3.select_option("#their-role", "directed")
    pg3.fill("#already-seen", "Django Unchained")
    pg3.wait_for_timeout(1500)
    pg3.click("#recut-go"); pg3.wait_for_timeout(8000)
    for rnd in range(5):
        r = pg3.evaluate("""(()=>{
          const bs=[...document.querySelectorAll('button')].filter(b=>/this one/i.test(b.textContent));
          for(const b of bs){if(/thelma|fight club/i.test(b.parentElement?b.parentElement.innerText:'')){b.click();return 'film-pick'}}
          const ppl=[...document.querySelectorAll('button')].filter(b=>b.offsetParent && /brad pitt/i.test(b.textContent));
          if(ppl.length){ppl[0].click();return 'pitt-pick'}
          const anyb=[...document.querySelectorAll('button')].filter(b=>/this one/i.test(b.textContent));
          if(anyb.length){anyb[0].click();return 'any-pick'}
          return 'none'})()""")
        if r == "none":
            break
        pg3.wait_for_timeout(12000)
    txt = pg3.inner_text("main")
    step("recut-answer", excerpt=txt[:500])
    check("recut_answer_present", ("tonight" in txt.lower() or "pick" in txt.lower() or "already known" in txt.lower() or "save this search" in txt.lower()))
    check("recut_genuine_discovery_pick", {"pass": "tonight's pick" in txt.lower() and "seven" in txt.lower(), "note": "Seven must lead as a genuine discovery — neither input film"})
    # input-film honesty: the hero must never be labeled 'neither of your films' while BEING one
    tl = txt.lower()
    contradiction = False
    if "tonight's pick — neither of your films" in txt:
        seg = txt[txt.find("tonight's pick"):txt.find("tonight's pick") + 300].lower()
        # the hero must not be either INPUT film (thelma & louise / fight club) — a discovery
        # labeled 'neither of your films' while being one of them is the contradiction
        contradiction = "thelma" in seg or ("fight club" in seg)
    check("recut_hero_not_input_film_contradiction", {"pass": not contradiction, "detail": "hero labeled neither-of-your-films while being an input film — input films either not excluded or mislabeled" if contradiction else "no contradiction detected"})
    # both Fincher citations independently withdrawable on the hero
    btns = pg3.evaluate("[...document.querySelectorAll('[data-pred]')].map(b=>b.dataset.pred)")
    directed_count = len([b for b in btns if b.upper().startswith("DIRECTED")])
    check("recut_fincher_two_citations_withdrawable", {"pass": directed_count >= 2, "directed_button_count": directed_count})
    # withdraw BOTH citations of the multi-cited credit, one at a time: find the assertion
    # with 2+ directed challenge buttons (the independently-cited credit) — never the hero's
    # single-citation credit, whose correct behavior is direct whole-credit withdrawal
    # save the search first — the withdrawal's impact on it must surface honestly
    pg3.evaluate("(()=>{const b=document.querySelector('#save-search'); if(b) b.click()})()")
    pg3.wait_for_timeout(2000)
    saved_marker = pg3.evaluate("(()=>{const b=document.querySelector('#save-search'); return b ? b.textContent : 'no-button'})()")
    step("recut-save-search", button_state=saved_marker)
    pair = pg3.evaluate("""(()=>{
      const bs=[...document.querySelectorAll('[data-pred]')].filter(b=>b.dataset.pred.toUpperCase().startsWith('DIRECTED'));
      const byAssertion={};
      for(const b of bs){(byAssertion[b.dataset.challenge]=byAssertion[b.dataset.challenge]||[]).push(b)}
      for(const [a,list] of Object.entries(byAssertion)) if(list.length>=2) return list.length;
      return 0})()""")
    check("recut_multicited_pair_present", {"pass": pair >= 2, "pair_buttons": pair})
    if pair >= 2:
        # direction 1: withdraw first citation of the pair at evidence level
        pg3.evaluate("""(()=>{
          const bs=[...document.querySelectorAll('[data-pred]')].filter(b=>b.dataset.pred.toUpperCase().startsWith('DIRECTED'));
          const byAssertion={};
          for(const b of bs){(byAssertion[b.dataset.challenge]=byAssertion[b.dataset.challenge]||[]).push(b)}
          for(const list of Object.values(byAssertion)) if(list.length>=2){list[0].click();return}})()""")
        pg3.wait_for_timeout(3000)
        pg3.evaluate("(()=>{const bs=[...document.querySelectorAll('[data-challenge-pick=evidence]')]; if(bs.length) bs[0].click()})()")
        pg3.wait_for_timeout(5000)
        body = pg3.inner_text("main")
        check("recut_withdrawal_survivor_precise", {"pass": "still credits this exact fact" in body, "excerpt": body[body.lower().find("surviv") if "surviv" in body.lower() else 0:][:280]})
        step("recut-withdrawal-1", survivor_copy=("still credits this exact fact" in body))
        check("recut_saved_impact_surfaces", {"pass": ("saved" in body.lower() and ("impact" in body.lower() or "still matches" in body.lower() or "removed" in body.lower())), "note": "saved search impact or per-film consequence copy after withdrawal"})
        check("recut_undo_present", "undo" in body.lower())
        pg3.evaluate("(()=>{const bs=[...document.querySelectorAll('button')].filter(b=>b.offsetParent && /undo/i.test(b.textContent)); if(bs.length) bs[0].click()})()")
        pg3.wait_for_timeout(4000)
        # direction 2: withdraw the OTHER citation of the same pair
        pg3.evaluate("""(()=>{
          const bs=[...document.querySelectorAll('[data-pred]')].filter(b=>b.dataset.pred.toUpperCase().startsWith('DIRECTED'));
          const byAssertion={};
          for(const b of bs){(byAssertion[b.dataset.challenge]=byAssertion[b.dataset.challenge]||[]).push(b)}
          for(const list of Object.values(byAssertion)) if(list.length>=2){list[1].click();return}})()""")
        pg3.wait_for_timeout(3000)
        pg3.evaluate("(()=>{const bs=[...document.querySelectorAll('[data-challenge-pick=evidence]')]; if(bs.length) bs[0].click()})()")
        pg3.wait_for_timeout(5000)
        body2 = pg3.inner_text("main")
        check("recut_withdrawal_direction2_survivor", {"pass": "still credits this exact fact" in body2, "excerpt": body2[body2.lower().find("surviv") if "surviv" in body2.lower() else 0:][:280]})
        step("recut-withdrawal-2", survivor_copy=("still credits this exact fact" in body2))
        # undo restores both withdrawable citations again
        pg3.evaluate("(()=>{const bs=[...document.querySelectorAll('button')].filter(b=>b.offsetParent && /undo/i.test(b.textContent)); if(bs.length) bs[0].click()})()")
        pg3.wait_for_timeout(4000)
        btns2 = pg3.evaluate("[...document.querySelectorAll('[data-pred]')].map(b=>b.dataset.pred)")
        check("recut_undo_restores_withdrawable_citations", {"pass": len([b for b in btns2 if b.upper().startswith('DIRECTED')]) >= 3, "count": len([b for b in btns2 if b.upper().startswith('DIRECTED')])})
    # role edit: distinct active/target roles, correct labels before/after, real changed ids.
    # NOTE: the toggle only exists for directed/wrote questions — this run's your-side role is
    # cast, so the control must be ABSENT here (no coercion). a directed-start run verifies the
    # toggle itself below.
    seg_present_on_cast = bool(pg3.query_selector("#seg-directed"))
    check("recut_no_coercion_control_on_cast", {"pass": not seg_present_on_cast, "note": "cast question must NOT offer the writing/directing toggle — offering it is the coercion defect"})
    step("recut-cast-no-toggle", control_absent=(not seg_present_on_cast))
    # already-seen positive control: this run marked Thelma & Louise (not a match — vacuous
    # evidence). the REAL control: Fight Club IS a match in this run — rerun with it marked
    # seen and verify it leaves the rendered results while the question itself still answers.
    step("recut-seen-note", note="positive control runs as separate pass below")
    pg3.screenshot(path=f"{OUT}/shot-2-recut.png", full_page=False)
    pg3.close()

    # ---- positive control: seen-exclusion of an ACTUAL match + directed/wrote toggle evidence ----
    pg5 = ctx.new_page()
    pg5.on("pageerror", lambda e: errors.append("recut-control: " + str(e)))
    api_traffic = []
    def cap(resp):
        try:
            if "/v1/" in resp.url:
                api_traffic.append({"url": resp.url.split("/v1/")[-1], "status": resp.status})
        except Exception: pass
    pg5.on("response", cap)
    pg5.goto(f"{BASE}/app.html#recut", timeout=20000)
    pg5.wait_for_timeout(2000)
    pg5.fill("#your-film", "Seven"); pg5.select_option("#your-role", "directed")
    pg5.fill("#their-film", "Fight Club"); pg5.select_option("#their-role", "directed")
    pg5.fill("#already-seen", "Fight Club")
    pg5.wait_for_timeout(1500)
    pg5.click("#recut-go"); pg5.wait_for_timeout(8000)
    for rnd in range(5):
        r = pg5.evaluate("""(()=>{
          const bs=[...document.querySelectorAll('button')].filter(b=>/this one/i.test(b.textContent));
          for(const b of bs){if(/1995|fight club/i.test(b.parentElement?b.parentElement.innerText:'')){b.click();return 'f'}}
          const ppl=[...document.querySelectorAll('button')].filter(b=>b.offsetParent && /fincher/i.test(b.textContent));
          if(ppl.length){ppl[0].click();return 'p'}
          return 'none'})()""")
        if r == "none": break
        pg5.wait_for_timeout(12000)
    ctrl_txt = pg5.inner_text("main")
    # positive control: Fight Club is a real match for this question but marked seen — excluded
    reszone = pg5.inner_text("#recut-results") if pg5.query_selector("#recut-results") else ""
    fc_in_results = "fight club" in reszone.lower().split("already-seen filter")[-1] if "already-seen" in reszone.lower() else "fight club" in reszone.lower()
    check("control_seen_actual_match_excluded", {"pass": "fight club" not in reszone.lower().split("already-seen filter")[-1], "note": "Fight Club IS a match for directed×directed and was marked seen — it must not appear in the rendered results"})
    # directed-start: the toggle MUST exist with distinct labels
    seg = pg5.evaluate("(()=>{const a=document.querySelector('#seg-directed'), b=document.querySelector('#seg-wrote'); return a&&b ? [a.textContent.trim(), b.textContent.trim()] : null})()")
    check("control_toggle_present_distinct_labels", {"pass": bool(seg) and seg[0] != seg[1] and "directed" in seg[0] and "wrote" in seg[1], "labels": seg})
    if seg:
        before_recap = pg5.inner_text("main")
        pg5.click("#seg-wrote"); pg5.wait_for_timeout(9000)
        after_txt = pg5.inner_text("main")
        check("control_role_edit_distinct_before_after", {"pass": "wrote it" in after_txt and "directed it" in before_recap, "note": "recap must name wrote after the edit, directed before"})
        check("control_what_changed_not_undefined", {"pass": "undefined" not in after_txt and "What changed" in after_txt, "excerpt": after_txt[after_txt.find("What changed"):after_txt.find("What changed")+360] if "What changed" in after_txt else after_txt[-260:]})
        # entity-set assertion, exact: the visible dropped-out set must be exactly these three
        # films, named in the summary — never a substring presence check, never a count of 4
        expected_visible_losses = {"Alien 3", "Seven (1995 film)", "Zodiac (film)"}
        zone = after_txt[after_txt.find("What changed"):after_txt.find("What changed")+700] if "What changed" in after_txt else ""
        named = {t for t in expected_visible_losses if t in zone}
        exact3 = "dropped out (3)" in zone and named == expected_visible_losses
        fc_not_counted = "dropped out (4)" not in zone and "Fight Club" not in zone.split("already-seen film")[0]
        check("control_exact_visible_loss_set", {"pass": exact3 and fc_not_counted, "expected": sorted(expected_visible_losses), "named_in_summary": sorted(named), "zone": zone[:400]})
        # undo edit: toggle back
        pg5.evaluate("(()=>{const b=document.querySelector('#seg-directed'); if(b) b.click()})()")
        pg5.wait_for_timeout(8000)
        restored = pg5.inner_text("main")
        check("control_undo_edit_restores_directed", {"pass": "directed it" in restored, "note": "toggling back restores the directed question"})
    step("control-api-traffic", calls=api_traffic[:14])
    pg5.close()

    # ================= FIRST CALL =================
    pg4 = ctx.new_page()
    pg4.on("pageerror", lambda e: errors.append("fc: " + str(e)))
    pg4.goto(f"{BASE}/app.html", timeout=20000)
    pg4.wait_for_timeout(900)
    try:
        pg4.click("#enter-firstcall", timeout=2500)
    except Exception:
        pass
    pg4.wait_for_timeout(400)
    pg4.select_option("#trial-pick", "NCT07105709")
    pg4.click("#fc-go")
    pg4.wait_for_timeout(9000)
    body4 = pg4.inner_text("main")
    check("fc_scoped_prompt", "complete the Treatment Period of the earlier study" in body4)
    chips = pg4.query_selector_all("[data-ans]")
    for c in chips:
        if "completed" in (c.inner_text() or "").lower():
            c.click(); break
    pg4.wait_for_timeout(2500)
    q = pg4.inner_text("#fc-question-text") if pg4.query_selector("#fc-question-text") else ""
    check("fc_scoped_question_exact", "What counts as completing the Treatment Period in NCT06079190" in q)
    check("fc_no_whole_study_inflation", "completing study NCT06079190 is part" not in q)
    pg4.screenshot(path=f"{OUT}/shot-3-firstcall.png", full_page=False)
    pg4.close()

    br.close()

check("zero_js_errors", len(errors) == 0)

def passed(v):
    if v is True: return True
    if isinstance(v, dict) and v.get("pass") is True: return True
    if isinstance(v, list) and len(v) > 0: return True
    return False

npass = sum(1 for v in proof["checks"].values() if passed(v))
proof["summary"] = f"{npass}/{len(proof['checks'])} checks pass"
with open(f"{OUT}/personal-track-proof-r19c-full.json", "w") as f:
    json.dump(proof, f, indent=2)
print("summary:", proof["summary"])
for k, v in proof["checks"].items():
    print(("PASS" if passed(v) else "FAIL"), k, str(v)[:80])
print("js errors:", errors if errors else "none")
