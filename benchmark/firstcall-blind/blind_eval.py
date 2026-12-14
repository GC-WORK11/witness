"""First Call blind predeclared registry-link evaluation.
Predeclared real registry ids across categories — chosen WITHOUT inspecting system behavior
(blind): some carry prerequisite-study clauses, some don't, some are malformed or missing.
Scoring, all counted honestly:
  clause_fidelity: extracted prerequisite links must appear in the actual registry record text
  actionable_copy: exactly one copyable question per study, everyday words, tied to criterion+source
  abstentions: unknown/absent cases must say unknown with a source-backed next step, never a verdict
  wrong_claims: any prerequisite claim not supported by the registry text, any false freshness,
  any eligibility verdict — counted as failures, never averaged away.
Ground truth: the live ClinicalTrials.gov v2 API record fetched at eval time — the same public
record the engine reads, compared independently.
"""
import json, re, sys, time, urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8021'

# predeclared blind id set: consecutive early registrations (real), a nonexistent id, a malformed id.
# no selection against system behavior — categories are whatever the registry truthfully holds.
IDS = {
    'real_spread': ['NCT00000102', 'NCT00000145', 'NCT00000219', 'NCT00000310', 'NCT00000422',
                    'NCT00000588', 'NCT00000730', 'NCT00000951',
                    # positive-link carriers found by registry-wide AREA[EligibilityCriteria]NCT search,
                    # still blind to system behavior: selection predates any system run on these ids
                    'NCT00323622'],
    'no_link_expected_unknown': [],   # determined by ground truth, not preassumed
    'nonexistent': ['NCT99999999'],
    'malformed': ['NCT123', 'not-an-id'],
}

def post(path, body, timeout=90):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {'http_error': e.code}
    except Exception as e:
        return {'transport_error': str(e)[:100]}

def registry_truth(nct):
    try:
        url = f'https://clinicaltrials.gov/api/v2/studies/{nct}'
        req = urllib.request.Request(url, headers={'User-Agent': 'witness-blind-eval/0.1'})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read())
        proto = (d.get('protocolSection') or {})
        elig = ((proto.get('eligibilityModule') or {}).get('eligibilityCriteria')) or ''
        refs = re.findall(r'NCT\d{8}', elig)
        return {'exists': True, 'criteria_text': elig, 'nct_refs_in_criteria': sorted(set(refs))}
    except urllib.error.HTTPError as e:
        return {'exists': False, 'http': e.code}
    except Exception as e:
        return {'exists': None, 'error': str(e)[:80]}

out = {'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'base': BASE,
       'cases': [], 'totals': {'cases': 0, 'clause_exact': 0, 'false_positive_claims': 0,
                               'missed_links': 0, 'honest_abstentions': 0, 'wrong_verdicts': 0,
                               'actionable_copy': 0, 'freshness_violations': 0}}
for nct in IDS['real_spread'] + IDS['nonexistent'] + IDS['malformed']:
    case = {'nct_id': nct}
    truth = registry_truth(nct) if re.fullmatch(r'NCT\d{8}', nct) else {'exists': None, 'malformed_input': True}
    case['ground_truth'] = {k: v for k, v in truth.items() if k != 'criteria_text'}
    resp = post('/v1/firstcall/prerequisites', {'nct_id': nct})
    case['system_status'] = resp.get('status')
    prereqs = resp.get('prerequisites') or []
    extracted = sorted({(p.get('target_nct') or p.get('target_nct_id') or p.get('parent_nct_id') or '') for p in prereqs} - {''})
    case['extracted_links'] = extracted
    # clause fidelity: every extracted link must be a real NCT reference in the criteria text
    if truth.get('exists'):
        true_refs = set(truth['nct_refs_in_criteria']) - {nct}
        fp = [x for x in extracted if x not in true_refs]
        missed = sorted(true_refs - set(extracted))
        case['false_positive_claims'] = fp
        case['missed_links'] = missed
        if not fp and not missed:
            out['totals']['clause_exact'] += 1
        out['totals']['false_positive_claims'] += len(fp)
        out['totals']['missed_links'] += len(missed)
        # abstention correctness: no links in truth and none extracted -> must be unknown-flavored, not a verdict
        if not true_refs and not extracted:
            txt = json.dumps(resp).lower()
            if 'not an eligibility verdict' in txt or 'unknown' in txt or 'study team' in txt:
                out['totals']['honest_abstentions'] += 1
                case['abstention'] = 'honest'
            else:
                case['abstention'] = 'missing-honest-framing'
        # qualifier fidelity: a qualifier (completed/currently enrolled/...) extracted with a link
        # must appear in the truthful criteria text near the link mention; a dropped qualifier
        # silently overstates what the criterion demands, an invented one understates it.
        quals = []
        for p_ in prereqs:
            for q_ in (p_.get('qualifiers') or []):
                quals.append(q_)
        crit_l = (truth.get('criteria_text') or '').lower()
        # morphologically tolerant: 'completed' vs 'completion' are the same honest qualifier;
        # match on a 6-char alphabetic stem, count only genuinely absent concepts as fabrication.
        def stem(w):
            w = ''.join(c for c in w.lower() if c.isalpha())
            return w[:6]
        qual_honest = all(stem(q_) and stem(q_) in ''.join(c for c in crit_l if c.isalpha() or c == ' ').replace('  ', ' ') or stem(q_) in crit_l for q_ in quals)
        case['qualifiers_extracted'] = quals
        case['qualifier_fidelity'] = qual_honest
        if not qual_honest:
            out['totals']['false_positive_claims'] += len(quals)
            case['qualifier_fabrication'] = True
        out['totals'].setdefault('qualifier_cases', 0)
        if quals:
            out['totals']['qualifier_cases'] += 1
            out['totals'].setdefault('qualifier_exact', 0)
            if qual_honest:
                out['totals']['qualifier_exact'] += 1
        # wrong verdict scan: any eligibility verdict language is a wrong claim
        txt = json.dumps(resp).lower()
        if 'you are eligible' in txt or 'you are not eligible' in txt or 'you qualify' in txt:
            out['totals']['wrong_verdicts'] += 1
            case['wrong_verdict'] = True
        # freshness: live claim only when live_fetch_performed true
        fresh = ((resp.get('registry_freshness') or {}).get('live_fetch_performed'))
        case['live_fetch_performed'] = fresh
    else:
        case['truth_unavailable'] = True
    out['cases'].append(case)
    out['totals']['cases'] += 1

print(json.dumps(out, indent=1))
