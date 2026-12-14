"""Two-saved-questions update-vs-undo proof: the Witness differentiator.
Q1 and Q2 both depend on catalog-quest-3580 (Fight Club) differently:
  Q1: Fincher directed -> fight club (also studio-supported)
  Q2: Jared Leto cast -> fight club (single-source catalog-quest-3580)
Update (withdraw+replace source) must show Q1 surviving with changed proof and Q2 losing
its only support; undo restores both exactly. This is what a spreadsheet intersection
cannot do: provenance-aware impact across independent saved questions."""
import json, urllib.request
def post(path, body, timeout=60):
    req = urllib.request.Request('http://127.0.0.1:8021' + path, data=json.dumps(body).encode(), headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read())

def query(pid, role, overlay=None):
    q = {"seeds":[{"seed_id":pid,"label":pid,"kind":"person"}],
         "clauses":[{"seed_id":pid,"kind":"person","role":role,"operator":"and"}],
         "mode":"sandbox" if overlay else "live"}
    if overlay: q["overlay"] = overlay
    return post('/v1/query', q)

def canon(resp):
    return sorted((m.get('entity_id'), tuple(sorted((s.get('assertion_id'), tuple(sorted((x or {}).get('evidence_id') for x in (s.get('support') or [])))) for pp in m.get('proof_paths',[]) for s in pp.get('steps',[])))) for m in resp.get('matches',[]))

text_v2 = "Fight Club is a 1999 film directed by David Fincher, written by Jim Uhls, starring Brad Pitt."
ov = {"overlay_id":"twoq", "replace_sources":[{"source_id":"catalog-quest-3580","normalized_text":text_v2}]}
Q1 = ("person:david-fincher","directed"); Q2 = ("person:jared-leto","cast")
out = {}
base1, base2 = query(*Q1), query(*Q2)
out['q1_before'] = {'status': base1.get('status'), 'n': len(base1.get('matches',[]))}
out['q2_before'] = {'status': base2.get('status'), 'n': len(base2.get('matches',[]))}
c1, c2 = canon(base1), canon(base2)
upd1, upd2 = query(*Q1, overlay=ov), query(*Q2, overlay=ov)
q1_fc = next((m for m in upd1.get('matches',[]) if m['entity_id']=='film:fight-club'), None)
q2_fc = next((m for m in upd2.get('matches',[]) if m['entity_id']=='film:fight-club'), None)
out['q1_after_update'] = {'status': upd1.get('status'), 'fc_present': bool(q1_fc),
  'proof_changed': canon(upd1) != c1,
  'carries_overlay_version': any('overlay:twoq' in str((x or {}).get('source_version')) for pp in (q1_fc or {}).get('proof_paths',[]) for s in pp['steps'] for x in (s.get('support') or []))}
out['q2_after_update'] = {'status': upd2.get('status'), 'errors': upd2.get('errors'), 'complete': (upd2.get('coverage') or {}).get('complete'), 'fc_present': bool(q2_fc)}
und1, und2 = query(*Q1), query(*Q2)
out['q1_undo_exact'] = canon(und1) == c1
out['q2_undo_exact'] = canon(und2) == c2
ok = (out['q1_before']['status']=='ok' and out['q2_before']['status']=='ok'
      and out['q1_after_update']['fc_present'] and out['q1_after_update']['proof_changed'] and out['q1_after_update']['carries_overlay_version']
      and not out['q2_after_update']['fc_present'] and not out['q2_after_update']['errors'] and out['q2_after_update']['complete']
      and out['q1_undo_exact'] and out['q2_undo_exact'])
out['verdict'] = 'PASS' if ok else 'FAIL'
print(json.dumps(out, indent=1))
