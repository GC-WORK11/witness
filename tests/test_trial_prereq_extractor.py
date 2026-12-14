"""Offline regression tests for the trial prerequisite extractor. No network, no store."""
import asyncio
import sys

sys.path.insert(0, '/home/ubuntu/repos/witness/witness-sdk')
from witness.adapters.trials.prereq import TrialPrereqExtractor


class Doc:
    def __init__(self, text, nct):
        self.text = text
        self.metadata = {'nct_id': nct, 'title': nct, 'extractor_source_id': 'test'}


def render(criteria, nct='NCT99999999'):
    return (f"Trial {nct}: test\nOverall status: Recruiting (verified 2026-01)\n"
            f"Last update posted: 2026-01-01\n\n{criteria}")


def run(text, nct='NCT99999999'):
    ext = TrialPrereqExtractor()
    return asyncio.run(ext.extract(Doc(text, nct)))


def targets(result):
    return {(r.type, r.to_entity) for r in result.relations}


def check(name, cond):
    print(('PASS' if cond else 'FAIL'), name)
    return cond


ok = True

# 1. completion phrasing
r = run(render("Inclusion Criteria:\n\n* Completion of the Treatment Period in the parent study (NCT06079190).\n"))
ok &= check('completion', ('REQUIRES_COMPLETION_OF', 'trial:nct06079190') in targets(r))

# 2. must-have-participated phrasing
r = run(render("Inclusion Criteria:\n\n* Must have participated in Study NCT01721161 and received at least 1 dose.\n"))
ok &= check('must-have-participated', ('REQUIRES_PRIOR_PARTICIPATION_IN', 'trial:nct01721161') in targets(r))

# 3. negated bullet is not extracted
r = run(render("Inclusion Criteria:\n\n* Must have participated in Study NCT01721161.\n\nExclusion Criteria:\n\n* Not previously enrolled in Study NCT05555555\n"))
ts = targets(r)
ok &= check('negation-guard', len(ts) == 1 and ('REQUIRES_PRIOR_PARTICIPATION_IN', 'trial:nct05555555') not in ts)

# 4. exclusion-section reference never extracted
r = run(render("Inclusion Criteria:\n\n* Age 18 or older\n\nExclusion Criteria:\n\n* Participated in study NCT00000001 within 30 days\n"))
ok &= check('exclusion-section skip', len(targets(r)) == 0)

# 5. previously vaccinated with parenthetical reference
r = run(render("Inclusion Criteria:\n\n* Subjects who were previously vaccinated with the investigational vaccine in the 104887 study (NCT00386698).\n"))
ok &= check('previously-vaccinated', ('REQUIRES_PRIOR_PARTICIPATION_IN', 'trial:nct00386698') in targets(r))

# 6. no cross reference means empty
r = run(render("Inclusion Criteria:\n\n* diagnosed with CAH\n* normal ECG\n"))
ok &= check('honest-empty', len(targets(r)) == 0)

# 7. exact span slicing round-trips for every evidence item
text = render("Inclusion Criteria:\n\n* Must have participated in Study NCT01721161 and received at least 1 dose.\n")
r = run(text)
slice_ok = all(text[ev.start_offset:ev.end_offset] == ev.quote for rel in r.relations for ev in (rel.evidence or []))
ok &= check('exact-spans', slice_ok and len(r.relations) > 0)

# 8. self-reference never extracted
r = run(render("Inclusion Criteria:\n\n* Completion of study NCT99999999 part A.\n"))
ok &= check('no-self-reference', len(targets(r)) == 0)

print('EXTRACTOR TESTS', 'PASS' if ok else 'FAIL')
sys.exit(0 if ok else 1)
