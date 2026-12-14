"""First Call trial-graph extraction: typed cross-study prerequisite edges from ClinicalTrials.gov records.

Honest scope: extracts only what the eligibility text states. A REQUIRES_COMPLETION_OF edge means the
eligibility criteria name completion of another study as an inclusion requirement; it is not an
eligibility verdict for any person.
"""
from __future__ import annotations

import re

NCT_RE = re.compile(r'\b(NCT\d{8})\b')
COMPLETION_RE = re.compile(
    r'(completed\s+(?:the\s+)?(?:lead-in\s+)?[^.\n*]{0,160}?(NCT\d{8}))|(completion\s+of\s+[^.\n*]{0,160}?(NCT\d{8}))',
    re.I,
)
PRIOR_RE = re.compile(
    r'(?:previously\s+(?:treated|participated)|prior\s+(?:participation|treatment))\s+(?:in|with)\s+[^.\n*]{0,160}?(NCT\d{8})',
    re.I,
)


def norm_nct(s: str) -> str:
    return s.strip().upper()


def extract_trial_record(study: dict) -> dict:
    """Extract entities/relations/evidence from one ClinicalTrials.gov v2 study record."""
    ps = study.get('protocolSection', {})
    ident = ps.get('identificationModule', {})
    status = ps.get('statusModule', {})
    elig = ps.get('eligibilityModule', {})
    cond = ps.get('conditionsModule', {})
    nct = norm_nct(ident.get('nctId', ''))
    criteria = elig.get('eligibilityCriteria') or ''
    out = {
        'nct_id': nct,
        'title': ident.get('briefTitle', ''),
        'status': status.get('overallStatus', ''),
        'status_verified': status.get('statusVerifiedDate', ''),
        'last_update': (status.get('lastUpdatePostDateStruct') or {}).get('date', ''),
        'start_date': (status.get('startDateStruct') or {}).get('date', ''),
        'conditions': cond.get('conditions', []),
        'criteria_text': criteria,
        'prerequisites': [],
    }
    for m in COMPLETION_RE.finditer(criteria):
        other = m.group(2) or m.group(4)
        if other and norm_nct(other) != nct:
            start = max(0, m.start() - 0)
            line_start = criteria.rfind('\n', 0, m.start()) + 1
            line_end = criteria.find('\n', m.end())
            if line_end < 0:
                line_end = len(criteria)
            out['prerequisites'].append({
                'other_nct': norm_nct(other), 'kind': 'requires_completion',
                'quote': criteria[line_start:line_end].strip().lstrip('* '),
                'start_offset': line_start, 'end_offset': line_end,
            })
    for m in PRIOR_RE.finditer(criteria):
        other = norm_nct(m.group(1))
        if other != nct and not any(p['other_nct'] == other for p in out['prerequisites']):
            line_start = criteria.rfind('\n', 0, m.start()) + 1
            line_end = criteria.find('\n', m.end())
            if line_end < 0:
                line_end = len(criteria)
            out['prerequisites'].append({
                'other_nct': other, 'kind': 'prior_participation',
                'quote': criteria[line_start:line_end].strip().lstrip('* '),
                'start_offset': line_start, 'end_offset': line_end,
            })
    return out
