"""Offline answer-composer contract tests. No network, no Anthropic key."""
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from witness_engine import answer_composer as ac


def check(name, cond):
    print(('PASS' if cond else 'FAIL'), name)
    return bool(cond)


class DiffReq:
    def __init__(self):
        self.composer_context = {'seen_ids': [], 'input_film_ids': []}
        self.base = type('Q', (), {'clauses': [{'seed': 'Quentin Tarantino', 'role': 'directed', 'seed_id': 'person:quentin-tarantino', 'kind': 'person'}]})()
        self.changed = type('Q', (), {'clauses': [{'seed': 'Quentin Tarantino', 'role': 'wrote', 'seed_id': 'person:quentin-tarantino', 'kind': 'person'}]})()


def fc_resp():
    return {
        'nct_id': 'NCT07105709', 'status': 'ok',
        'prerequisites': [{
            'target_nct': 'NCT06079190', 'predicate': 'REQUIRES_COMPLETION_OF',
            'support_status': 'supported', 'completion_scope': 'the Treatment Period',
            'verbatim_clause': 'Completion of the Treatment Period in the parent study (NCT06079190).',
            'support': [{}],
        }],
    }


async def main():
    ok = True
    old_key = os.environ.pop('ANTHROPIC_API_KEY', None)
    try:
        fc = await ac.compose_firstcall(fc_resp())
        ok &= check('missing-key-falls-back', fc['status'] == 'fallback' and fc['model'] is None)
        ok &= check('fallback-script-states', sorted(fc['answer_scripts']) == ['completed', 'never', 'started', 'unsure'])

        req = DiffReq()
        base = {'status': 'ok', 'coverage': {'complete': True}, 'matches': [{'entity_id': 'film:inglourious-basterds', 'display_meta': {'title': 'Inglourious Basterds'}, 'proof_paths': []}]}
        changed = {'status': 'ok', 'coverage': {'complete': True}, 'matches': []}
        recut = await ac.compose_recut_diff(req, base, changed, {'added': [], 'lost': [], 'retained': []})
        ok &= check('recut-missing-key-falls-back', recut['status'] == 'fallback' and 'Inglourious Basterds' in recut['base_text'])

        os.environ['ANTHROPIC_API_KEY'] = 'offline-test-key'
        ac._CACHE.clear()
        calls = []
        def fake_post(prompt, max_tokens, timeout_s=4.0):
            calls.append((prompt, max_tokens))
            return json.dumps({
                'text': 'The verified registry link supports one cautious first question; only the study team can interpret it.',
                'opening_question': 'Did the person joining complete the Treatment Period of the earlier study?',
                'answer_scripts': {k: 'I am calling about NCT07105709. The exact registry words are: "Completion of the Treatment Period in the parent study (NCT06079190)." What does this mean and how is it confirmed?' for k in ('never', 'started', 'completed', 'unsure')},
            })
        old_post = ac._post_message
        ac._post_message = fake_post
        try:
            gen = await ac.compose_firstcall(fc_resp())
            ok &= check('generated-output-adopted', gen['status'] == 'generated' and gen['model'] == 'claude-haiku-5-5')
            ok &= check('generated-script-used', gen['answer_scripts']['completed'].startswith('I am calling'))
            ok &= check('low-cost-single-call-shape', len(calls) == 1 and calls[0][1] == 1400)

            def bad_post(prompt, max_tokens, timeout_s=4.0):
                return json.dumps({
                    'text': 'The person is eligible.',
                    'opening_question': 'Are they eligible?',
                    'answer_scripts': {k: 'NCT99999999 means they cannot join' for k in ('never', 'started', 'completed', 'unsure')},
                })
            ac._CACHE.clear()
            ac._post_message = bad_post
            unsafe = await ac.compose_firstcall(fc_resp())
            ok &= check('unsafe-generated-output-rejected', unsafe['status'] == 'fallback' and unsafe['fallback_reason'] == 'composer output failed server-side safety validation')

            def recut_post(prompt, max_tokens, timeout_s=4.0):
                return json.dumps({
                    'base_text': 'Inglourious Basterds is the verified shared discovery, and the receipts below are the proof.',
                    'changed_text': 'Inglourious Basterds remains part of the changed answer, with exact receipts below.',
                })
            ac._CACHE.clear()
            ac._post_message = recut_post
            rg = await ac.compose_recut_diff(req, base, changed, {'added': [], 'lost': [], 'retained': []})
            ok &= check('recut-generated-output-adopted', rg['status'] == 'generated' and rg['model'] == 'claude-haiku-5-5')

            def generic_recut_post(prompt, max_tokens, timeout_s=4.0):
                return json.dumps({'base_text': 'A great film is ready for you.', 'changed_text': 'The updated answer is ready.'})
            ac._CACHE.clear()
            ac._post_message = generic_recut_post
            rr = await ac.compose_recut_diff(req, base, changed, {'added': [], 'lost': [], 'retained': []})
            ok &= check('generic-recut-output-rejected', rr['status'] == 'fallback' and rr['fallback_reason'] == 'composer output failed server-side safety validation')
        finally:
            ac._post_message = old_post

        ok &= check('exact-model-pin', ac.MODEL_ID == 'claude-haiku-5-5')
    finally:
        if old_key is not None:
            os.environ['ANTHROPIC_API_KEY'] = old_key
        else:
            os.environ.pop('ANTHROPIC_API_KEY', None)
    print('ANSWER COMPOSER TESTS', 'PASS' if ok else 'FAIL')
    return ok


if __name__ == '__main__':
    sys.exit(0 if asyncio.run(main()) else 1)
