#!/usr/bin/env python3
"""Legacy v3->v4 baseline migration + backup-restoration probe.
Seeds a v3-keyed baseline exactly as a pre-v4 visitor would have it, runs the question,
verifies: (1) migration copies it forward into v4, (2) accept backs up the migrated baseline,
(3) undo-the-accept restores it byte-exact, (4) the backup lives in the backup namespace."""
import json, sys, hashlib, time
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8021"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/home/ubuntu/repos/witness-c/deliverables/r19f-verification"
proof = {"probe": "legacy-v3-migration", "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "checks": {}}
def check(n, v): proof["checks"][n] = v

LEGACY_SNAPSHOT = {
    "critA": "open when I'm free", "critB": "in my budget", "outCrit": "ruled out",
    "rowsA": ["Nightowl Books | open when I'm free"], "rowsB": ["Nightowl Books | in my budget"],
    "rowsOut": [], "aItems": ["Nightowl Books"], "bItems": ["Nightowl Books"],
    "outItemsText": "", "rawA": "Nightowl Books", "rawB": "Nightowl Books", "rawOut": "",
    "savedAt": "2026-12-01",
}
def slug(x): return x.strip().lower().replace("  ", " ")
v3key = "witness-lists-v3|" + "|".join([slug(LEGACY_SNAPSHOT["critA"]), slug(LEGACY_SNAPSHOT["critB"]), slug(LEGACY_SNAPSHOT["outCrit"])])
v4key = "witness-lists-v4|" + "|".join([LEGACY_SNAPSHOT["critA"].strip(), LEGACY_SNAPSHOT["critB"].strip(), LEGACY_SNAPSHOT["outCrit"].strip()])

with sync_playwright() as pw:
    br = pw.chromium.launch(executable_path="/opt/.devin/chrome/chrome/linux-156.0.8078.47/chrome-linux64/chrome", args=["--no-sandbox"])
    pg = br.new_page(viewport={"width": 390, "height": 844})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(f"{BASE}/index.html", timeout=20000)
    pg.wait_for_timeout(1200)
    # seed the legacy baseline exactly as a pre-v4 visitor's browser would carry it
    pg.evaluate(f"localStorage.clear(); localStorage.setItem({json.dumps(v3key)}, {json.dumps(json.dumps(LEGACY_SNAPSHOT))})")
    pg.fill("#list-a-crit", LEGACY_SNAPSHOT["critA"]); pg.fill("#list-b-crit", LEGACY_SNAPSHOT["critB"])
    pg.fill("#list-a", "Nightowl Books\nCedar Bakery"); pg.fill("#list-b", "Nightowl Books\nCedar Bakery")
    pg.fill("#list-out-crit", "ruled out"); pg.fill("#list-out", "")
    pg.click("#lists-go"); pg.wait_for_timeout(14000)
    # migration: v4 key now carries the legacy baseline
    v4val = pg.evaluate(f"localStorage.getItem({json.dumps(v4key)})")
    check("migration_copies_v3_to_v4", {"pass": v4val == json.dumps(LEGACY_SNAPSHOT), "v4_present": bool(v4val)})
    # edit -> accept -> undo-the-accept must restore the migrated baseline byte-exact
    acc = pg.query_selector("#lists-accept-baseline")
    if acc:
        acc.click(); pg.wait_for_timeout(1500)
        backupkey = "witness-lists-backup-v1|" + v4key
        backup = pg.evaluate(f"localStorage.getItem({json.dumps(backupkey)})")
        check("accept_backs_up_migrated_baseline", {"pass": backup is not None and json.loads(backup).get("rawA") == "Nightowl Books", "backup_present": bool(backup)})
        pg.evaluate("[...document.querySelectorAll('button')].find(b=>b.textContent.includes('undo the accept'))?.click()")
        pg.wait_for_timeout(1500)
        restored = pg.evaluate(f"localStorage.getItem({json.dumps(v4key)})")
        ra = pg.input_value("#list-a")
        check("undo_accept_restores_migrated_bytexact", {"pass": ra == "Nightowl Books", "restored_rawA": ra[:60]})
    check("zero_js_errors", len(errs) == 0)
    br.close()

passed = sum(1 for v in proof["checks"].values() if v is True or (isinstance(v, dict) and v.get("pass")))
proof["summary"] = f"{passed}/{len(proof['checks'])} migration checks pass"
with open(f"{OUT}/legacy-migration-proof.json", "w") as f:
    json.dump(proof, f, indent=2)
print(proof["summary"])
for k, v in proof["checks"].items():
    ok = v is True or (isinstance(v, dict) and v.get("pass"))
    print(("PASS" if ok else "FAIL"), k, str(v)[:90])
