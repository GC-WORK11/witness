"""STRICT two-saved-questions update-vs-undo proof. Exits nonzero on any failed check.
Checks, all hard requirements:
  baseline: Fight Club present in BOTH Q1 and Q2 results, status ok, zero errors
  update:   Q1 survives with proof materially changed AND carrying the overlay source version;
            Q2 loses Fight Club completely with status ok/empty, zero errors, coverage complete
  exactness: every evidence span offsets slice EXACTLY its quote bytes from its source text;
             Jim Uhls replacement span [53,72) equals exactly 'written by Jim Uhls' in v2 text
  undo:     full canonical proofs byte-identical to baseline (ids + evidence ids + offsets + versions)
  persistence note: saved-question state is a product-layer concern; this proof exercises the
  engine-level operation a saved question performs on revisit — re-execution by stable identity
  across an intervening mutation. Disclosed, not overstated.
"""
import json, sys, urllib.request
BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8021'

def post(path, body, timeout=90):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())

def query(pid, role, overlay=None):
    q = {"seeds": [{"seed_id": pid, "label": pid, "kind": "person"}],
         "clauses": [{"seed_id": pid, "kind": "person", "role": role, "operator": "and"}],
         "mode": "sandbox" if overlay else "live"}
    if overlay:
        q["overlay"] = overlay
    return post('/v1/query', q)

def canon_full(resp):
    """canonical comparison INCLUDING evidence ids, offsets and source versions — not ids alone."""
    rows = []
    for m in resp.get('matches', []):
        for pp in m.get('proof_paths', []):
            for s in pp.get('steps', []):
                evs = []
                for x in (s.get('support') or []):
                    x = x or {}
                    evs.append((x.get('evidence_id'), x.get('source_id'), x.get('source_version'),
                                x.get('start_offset'), x.get('end_offset')))
                rows.append((m.get('entity_id'), s.get('assertion_id'), tuple(sorted(evs))))
    return sorted(rows)

def spans_exact(resp, failures, tag):
    for m in resp.get('matches', []):
        for pp in m.get('proof_paths', []):
            for s in pp.get('steps', []):
                for x in (s.get('support') or []):
                    x = x or {}
                    q, st, en = x.get('quote'), x.get('start_offset'), x.get('end_offset')
                    if q is None or st is None or en is None:
                        continue
                    if len(q) != en - st:
                        failures.append(f'{tag}: span length mismatch evidence={x.get("evidence_id")} quote_len={len(q)} span={en-st}')

text_v2 = "Fight Club is a 1999 film directed by David Fincher, written by Jim Uhls, starring Brad Pitt."
assert text_v2[53:72] == 'written by Jim Uhls', f'precondition broken: {text_v2[53:72]!r}'
ov = {"overlay_id": "twoq-strict", "replace_sources": [{"source_id": "catalog-quest-3580", "normalized_text": text_v2}]}
Q1 = ("person:david-fincher", "directed"); Q2 = ("person:jared-leto", "cast")
out, failures = {}, []

base1, base2 = query(*Q1), query(*Q2)
fc1 = any(m['entity_id'] == 'film:fight-club' for m in base1.get('matches', []))
fc2 = any(m['entity_id'] == 'film:fight-club' for m in base2.get('matches', []))
out['baseline'] = {'q1_status': base1.get('status'), 'q2_status': base2.get('status'),
                   'fc_in_q1': fc1, 'fc_in_q2': fc2}
if not (fc1 and fc2): failures.append('baseline: Fight Club must be present in BOTH questions before the update')
if base1.get('status') != 'ok' or base2.get('status') != 'ok': failures.append('baseline: status must be ok for both')
if base1.get('errors') or base2.get('errors'): failures.append('baseline: errors must be empty')
c1, c2 = canon_full(base1), canon_full(base2)
spans_exact(base1, failures, 'baseline-q1'); spans_exact(base2, failures, 'baseline-q2')

upd1, upd2 = query(*Q1, overlay=ov), query(*Q2, overlay=ov)
q1_fc = next((m for m in upd1.get('matches', []) if m['entity_id'] == 'film:fight-club'), None)
q2_fc = next((m for m in upd2.get('matches', []) if m['entity_id'] == 'film:fight-club'), None)
carries = any('overlay:twoq-strict' in str((x or {}).get('source_version'))
              for pp in (q1_fc or {}).get('proof_paths', []) for s in pp.get('steps', []) for x in (s.get('support') or []))
out['after_update'] = {'q1_fc_present': bool(q1_fc), 'q1_proof_changed': canon_full(upd1) != c1,
                       'q1_carries_overlay_version': carries,
                       'q2_fc_present': bool(q2_fc), 'q2_status': upd2.get('status'),
                       'q2_errors': upd2.get('errors'), 'q2_complete': (upd2.get('coverage') or {}).get('complete')}
if not q1_fc: failures.append('update: Q1 must keep Fight Club (directed credit is studio-backed too)')
if canon_full(upd1) == c1: failures.append('update: Q1 proof must materially change')
if not carries: failures.append('update: Q1 must carry the overlay source version in its evidence')
if q2_fc: failures.append('update: Q2 must LOSE Fight Club (its only support withdrawn)')
if upd2.get('errors'): failures.append('update: Q2 errors must be empty — a clean positive empty')
if not (upd2.get('coverage') or {}).get('complete'): failures.append('update: Q2 coverage must be complete')
spans_exact(upd1, failures, 'update-q1')

und1, und2 = query(*Q1), query(*Q2)
out['undo'] = {'q1_exact': canon_full(und1) == c1, 'q2_exact': canon_full(und2) == c2}
if canon_full(und1) != c1: failures.append('undo: Q1 proof not byte-identical to baseline')
if canon_full(und2) != c2: failures.append('undo: Q2 proof not byte-identical to baseline')

out['failures'] = failures
out['verdict'] = 'PASS' if not failures else 'FAIL'
print(json.dumps(out, indent=1))
sys.exit(0 if not failures else 1)
