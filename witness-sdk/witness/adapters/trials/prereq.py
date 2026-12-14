"""Trial-graph extractor: typed cross-study prerequisite edges with exact-quote evidence.

Input text is a canonical rendering of a ClinicalTrials.gov record (see trial_text); offsets
point into that rendering. Extraction states only what the criteria text states.
"""
from __future__ import annotations

import re
import time

from selfgraph.ids import entity_id

COMPLETION_RE = re.compile(
    # the span must not cross an intervening completion verb: 'must have completed the consent
    # form AND MAY HAVE COMPLETED the parent study' binds the parent-study mention to the
    # SECOND, permissive completion — never the first mandatory one.
    r'completed\s+(?:the\s+)?(?:lead-in\s+)?(?:(?!\bcompleted\b)[^.\n*]){0,160}?((?<![0-9A-Za-z])NCT\d{8})(?![0-9A-Za-z])|completion\s+of\s+(?:(?!\bcompletion\b)[^.\n*]){0,160}?((?<![0-9A-Za-z])NCT\d{8})(?![0-9A-Za-z])',
    re.I,
)
PRIOR_RE = re.compile(
    r'(?:previously\s+(?:treated|participated|enrolled|vaccinated)|prior\s+(?:participation|treatment|vaccination))\s+(?:in|with)\s+[^.\n*]{0,160}?((?<![0-9A-Za-z])NCT\d{8})(?![0-9A-Za-z])',
    re.I,
)
PARTICIPATION_RE = re.compile(
    r'(?:must\s+have\s+participated|participated|enrolled)\s+in\s+(?:study\s+|trial\s+)?[^.\n*]{0,160}?((?<![0-9A-Za-z])NCT\d{8})(?![0-9A-Za-z])',
    re.I,
)


def trial_text(study: dict) -> str:
    ps = study.get('protocolSection', {})
    ident = ps.get('identificationModule', {})
    status = ps.get('statusModule', {})
    elig = ps.get('eligibilityModule', {})
    lines = [
        f"Trial {ident.get('nctId', '')}: {ident.get('briefTitle', '')}",
        f"Overall status: {status.get('overallStatus', '')} (verified {status.get('statusVerifiedDate', 'unknown date')})",
        f"Last update posted: {(status.get('lastUpdatePostDateStruct') or {}).get('date', 'unknown')}",
        '',
        elig.get('eligibilityCriteria') or '',
    ]
    return '\n'.join(lines)


class TrialPrereqExtractor:
    tier = 'witness-trial-prereq-v2'

    def __init__(self):
        self.last_extract_seconds = 0.0

    async def extract(self, document):
        started = time.perf_counter()
        text = document.text
        nct = document.metadata.get('nct_id', '')
        title = document.metadata.get('title', nct)
        source = document.metadata.get('extractor_source_id', 'manual')
        trial_eid = entity_id('Trial', nct)
        entities = {trial_eid: {'type': 'Trial', 'name': nct, 'properties': {'display_title': title}}}
        relations = []
        seen = set()

        def add(other, rtype, line_start, line_end, qualifier=None, completion_scope=None):
            oeid = entity_id('Trial', other)
            # the completion scope is part of the assertion identity: 'completion of the First
            # Period in X' and 'completion of the Second Period in X' are distinct assertions
            # and must never merge into whichever was extracted first.
            key = (trial_eid, rtype, oeid, completion_scope)
            entities.setdefault(oeid, {'type': 'Trial', 'name': other})
            quote = text[line_start:line_end].strip().lstrip('* ').strip()
            strip_delta = text[line_start:line_end].find(quote)
            qstart = line_start + max(0, strip_delta)
            ev = {'source_id': source, 'quote': quote,
                  'start_offset': qstart, 'end_offset': qstart + len(quote)}
            # the exact verb phrase the criteria used — vaccinated/treated/enrolled/completed
            # are NOT interchangeable with generic participation; downstream wording depends on it.
            # evidence rows are schema-constrained, so qualifiers live on the relation properties.
            if key in seen:
                # same relation asserted by a DISTINCT additional line: keep each distinct quote
                # as independent support; only byte-identical repeats dedupe.
                for rel in relations:
                    if (rel['from_entity'] == trial_eid and rel['type'] == rtype and rel['to_entity'] == oeid
                            and (rel['properties'].get('completion_scope') or None) == (completion_scope or None)):
                        if all(e.get('quote') != quote for e in rel['evidence']):
                            rel['evidence'].append(ev)
                        if qualifier and qualifier not in rel['properties']['qualifiers']:
                            rel['properties']['qualifiers'].append(qualifier)
                            rel['properties']['qualifiers'].sort()
                        return
                return
            seen.add(key)
            props = {'qualifiers': [qualifier] if qualifier else []}
            if completion_scope:
                # the exact object of completion verbatim — 'the Treatment Period' is NOT the
                # whole study; collapsing them overstates the requirement.
                props['completion_scope'] = completion_scope
            rel_row = {
                'from_entity': trial_eid, 'type': rtype, 'to_entity': oeid,
                'properties': props,
                'evidence': [ev],
            }
            if completion_scope:
                # selfgraph falls back to endpoint-only relation identity when no id is
                # supplied, which would collapse 'completion of the First Period' and
                # 'completion of the Second Period' into one assertion. emit the scoped
                # identity explicitly; the stored type stays unchanged.
                from selfgraph.ids import relation_id as _rid
                norm_scope = re.sub(r'\s+', ' ', str(completion_scope).strip().lower())
                rel_row['id'] = _rid(trial_eid, rtype + '#scope:' + norm_scope, oeid)
            relations.append(rel_row)

        lower = text.lower()
        exclusion_at = lower.find('exclusion criteria')

        inclusion_at = lower.find('inclusion criteria')

        MANDATORY = re.compile(
            r'\bmust\b|\brequir\w+|\bmandatory\b|\bnecessary\b|\bneed(?:s|ed)?\s+to\b'
            r'|\bonly\s+(?:if|after|when)\b|\beligib\w+\s+(?:only\s+)?(?:if|after|when)\b', re.I)
        # reversal framing of the same clause: the completion/participation is negated, excluded,
        # waived, optionalized or made alternative — none of these can ever be a requirement.
        REVERSAL = re.compile(
            r'\bexclud\w+|\bwaiv\w+|\bnot\s+(?:required|needed|necessary|mandatory|eligible)\b'
            r'|\bcannot\s+(?:enroll|participate|be\s+enrolled)\b|\bmay\s+not\s+(?:enroll|participate)\b'
            r'|\bnot\s+eligib\w+|\bineligib\w+|\boptional\w*|\balternativ\w*|\bor\s+(?:an\s+|any\s+)?equivalent\b'
            r'|\bequivalent\s+external\s+stud|\beither\b|\bno\s+longer\s+required\b|\bunnecessary\b', re.I)
        # third-party narrative framing: the sentence reports what happened rather than stating
        # a criterion — historical/reporting clauses are never prerequisites.
        REPORT = re.compile(
            r'\breported\b|\binvestigators\s+(?:reported|observed|documented)\b'
            r'|\bobserved\s+that\b|\bdocumented\s+that\b|\b\d+\s+participants\s+(?:completed|were|had)\b', re.I)

        def eligible_assertion(start, end):
            """Extract only when the sentence affirmatively states a mandatory/inclusion
            criterion. Anything else abstains: reversals, waivers, alternatives, narrative
            reports, and bare mentions with no requirement framing."""
            line_start = lower.rfind('\n', 0, start) + 1
            line_end0 = lower.find('\n', end)
            if line_end0 < 0:
                line_end0 = len(lower)
            full_line = lower[line_start:line_end0]
            # leading negation directly before the match window
            window = lower[max(0, start - 90):start]
            if re.search(r'(not\s+$|never\s+$|no\s+$|must\s+not\s+$|(?:not|never)\s+[^.\n]{0,40}$)', window):
                return False
            line_prefix = full_line[:len(full_line) - len(full_line.lstrip('* \t'))]
            stripped = full_line[len(line_prefix):]
            if stripped.startswith(('not ', 'never ', 'no ')):
                return False
            in_exclusion = exclusion_at >= 0 and start > exclusion_at
            if in_exclusion:
                return False
            # local grammatical link: the mandatory modal must govern the completion or
            # participation clause itself, not merely coexist on the same line. 'Participants
            # must be 18 or older. Some completed the parent study' has 'must' in a DIFFERENT
            # sentence; 'who completed X must provide records' has 'must' governing 'provide',
            # not the completion. required/requiring language inside the same sentence counts,
            # as does direct modal coupling 'must have/has completed|participated'.
            seg_start = max(0, start - line_start)
            pre = full_line[:seg_start]
            sent_start = pre.rfind('. ') + 2 if '. ' in pre else 0
            post = full_line[seg_start:]
            sent_end_rel = post.find('. ')
            sentence = full_line[sent_start:(seg_start + sent_end_rel + 1 if sent_end_rel >= 0 else len(full_line))]

            # all gating is sentence-local: reversal, waiver, alternatives, exceptions and
            # narrative reports elsewhere on the line never touch this sentence, and within
            # the sentence the mandatory modal must GOVERN the completion clause itself.
            if REVERSAL.search(sentence):
                return False
            if REPORT.search(sentence):
                return False
            # exception / alternative carve-outs: 'unless approved', 'or provide a referral',
            # 'either ... or' never state an unconditional requirement.
            if re.search(r'\bunless\b|\beither\b', sentence):
                return False
            # any 'or' alternative AFTER the completion mention inside the same clause makes
            # the requirement optional — 'must have completed X or provide a referral'.
            after = sentence[seg_start - sent_start:]
            if re.search(r'\bor\s+(?:have|has|a\b|an\b|any\b|the\b|\w+ly\b|[a-z]+)', after):
                # bare 'or' followed by any word introducing a continuation alternative —
                # abstain unless the 'or' is inside the trial reference itself.
                return False

            # permissive governance: when the completion mention itself is governed by a
            # permissive modal it is never a requirement — 'must have completed the consent
            # form AND MAY HAVE COMPLETED the parent study' mandates the form, not the study.
            mention_pos = seg_start - sent_start
            before_mention = sentence[:mention_pos]
            # the match start sits at the completion verb/noun itself, so the permissive
            # modal is whatever immediately precedes it.
            if re.search(r'\b(?:may|might|could|can)\s+(?:have|has)\s+$|\b(?:may|might)\s+$', before_mention):
                return False
            if re.search(r'\b(?:optionally|voluntarily)\s+$', before_mention):
                return False

            # affirmative: the completion itself is the governed object of the modal.
            # 'Participants must have completed the parent study' — modal directly couples.
            coupled = re.search(
                r'\bmust\s+(?:have|has)\s+(?:been\s+)?(?:completed?|participated|enrolled|vaccinated|treated)\b', sentence)
            if coupled:
                # the modal only governs THIS mention when no further modal verb intervenes
                # between the coupled modal and the mention — an intervening 'may/might/can'
                # re-scopes the completion out of the mandate.
                between = sentence[coupled.end():mention_pos] if coupled.end() < mention_pos else ''
                if re.search(r'\b(?:may|might|could|can)\b', between):
                    coupled = None
            # 'Completion of the X is required' / 'completing X is mandatory' — completion
            # as the grammatical subject of the requirement.
            subject_required = re.search(
                r'\b(?:completion|participation)\s+of\s+[^.]{0,80}?\b(?:is|are|remains)\s+(?:required|mandatory)\b', sentence)
            # 'are required to have completed' — required governs completion, not another act.
            required_completion = re.search(
                r'\brequir\w+\s+(?:to\s+)?(?:have\s+|has\s+)?(?:completed?|participated|enrolled)\b', sentence)
            if coupled or subject_required or required_completion:
                return True

            in_inclusion = inclusion_at >= 0 and start > inclusion_at and not in_exclusion
            if in_inclusion:
                # inclusion-section fallback ONLY for bare affirmative bullets that STATE the
                # completion itself as the criterion — never for sentences whose mandatory
                # verb governs a different act ('must bring their records') and never when a
                # requirement verb is present but decoupled.
                if re.search(r'\bmust\b|\brequir\w+\b', sentence):
                    # modal present but not governing completion — ambiguous, abstain.
                    return False
                if re.search(r'\bcompleted?\b|\bparticipated\b', sentence):
                    return True
                # noun-form bullet: '* Completion of the Treatment Period in the parent study'
                # states the criterion as a bare noun phrase — affirmative inside the section.
                stripped_sent = sentence.lstrip('* \t')
                if re.match(r'(?:completion|participation)\s+of\b', stripped_sent):
                    return True
            return False

        def _abstain(start, end):
            return not eligible_assertion(start, end)
        negated_or_excluded = _abstain

        def sentence_bounds(ms, me):
            """exact quote offsets must be sentence/clause-specific: two scoped completion
            clauses on ONE line are distinct assertions and must never share one whole-line
            quote — withdrawing citation 2 must never remove support for citation 1."""
            ls = text.rfind('\n', 0, ms) + 1
            le = text.find('\n', me)
            if le < 0:
                le = len(text)
            dot = text.rfind('. ', ls, ms)
            if dot >= ls:
                ls = dot + 2
            nxt = text.find('. ', me, le)
            if nxt >= 0:
                le = nxt + 1
            return ls, le

        for m in COMPLETION_RE.finditer(text):
            other = m.group(1) or m.group(2)
            if other and other != nct:
                if negated_or_excluded(m.start(), m.end()):
                    continue
                ls, le = sentence_bounds(m.start(), m.end())
                qual = 'completed' if 'complet' in m.group(0).lower() else None
                # scope of completion, verbatim: the span between the completion verb and the
                # NCT reference, minus linkage phrases that belong to the reference itself.
                span = re.sub(r'NCT\d{8}\s*\)?\s*$', '', m.group(0)).strip()
                span = re.sub(r'^completed\s+', '', span, flags=re.I)
                span = re.sub(r'^completion\s+of\s+', '', span, flags=re.I)
                span = re.sub(r'\s*\(NCT\s*=?\s*$', '', span, flags=re.I)
                span = re.sub(r'\s*\(\s*$', '', span).strip()
                span = re.sub(r'\s+in\s+(?:the\s+)?(?:parent|earlier|prior|index)\s+(?:study|trial)\s*$', '', span, flags=re.I)
                scope = span.strip(' .') or None
                # a scope that IS a reference to the earlier study itself means whole-study
                # completion, not a separately-scoped object: 'completed the parent study' must
                # never paraphrase into 'completion of the parent study in the earlier study'.
                if scope and re.fullmatch(r'(?:the\s+)?(?:parent|earlier|prior|index)\s+(?:study|trial)|the\s+study|the\s+trial', scope, flags=re.I):
                    scope = None
                add(other, 'REQUIRES_COMPLETION_OF', ls, le, qualifier=qual, completion_scope=scope)
        for m in PRIOR_RE.finditer(text):
            other = m.group(1)
            if other != nct:
                if negated_or_excluded(m.start(), m.end()):
                    continue
                ls, le = sentence_bounds(m.start(), m.end())
                verb_m = re.search(r'(previously\s+(?:treated|participated|enrolled|vaccinated)|prior\s+(?:participation|treatment|vaccination)|must\s+have\s+participated|participated|enrolled|vaccinated|treated)', m.group(0), re.I)
                qual = re.sub(r'\s+', ' ', verb_m.group(0).lower()) if verb_m else None
                add(other, 'REQUIRES_PRIOR_PARTICIPATION_IN', ls, le, qualifier=qual)
        for m in PARTICIPATION_RE.finditer(text):
            other = m.group(1)
            if other != nct:
                if negated_or_excluded(m.start(), m.end()):
                    continue
                ls, le = sentence_bounds(m.start(), m.end())
                verb_m = re.search(r'(previously\s+(?:treated|participated|enrolled|vaccinated)|prior\s+(?:participation|treatment|vaccination)|must\s+have\s+participated|participated|enrolled|vaccinated|treated)', m.group(0), re.I)
                qual = re.sub(r'\s+', ' ', verb_m.group(0).lower()) if verb_m else None
                add(other, 'REQUIRES_PRIOR_PARTICIPATION_IN', ls, le, qualifier=qual)

        self.last_extract_seconds = time.perf_counter() - started
        from selfgraph import Extraction
        return Extraction(entities=list(entities.values()), relations=relations)
