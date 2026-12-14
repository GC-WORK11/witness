"""Post-rebuild verification of the quest-full-v2 credit graph: measures overcapture
by sampling DIRECTED/APPEARED_IN edges and checking that each edge's evidence quote
is role-entailing (mentions the person within a role-consistent span). The v1 namespace
measured 50.6% overcapture on an 800-doc offline audit; v2 must be materially better.

Usage: verify_credit_v2.py <namespace> [sample_n]
"""
import os
import asyncio, json, random, re, sys

sys.path.insert(0, '/home/ubuntu/repos/witness')
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph._serde import L_ENTITY, L_EVIDENCE

URI = 'bolt://127.0.0.1:27687'
TOKEN = open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/node2-token').read().strip()
NS = sys.argv[1] if len(sys.argv) > 1 else 'quest-full-v2'
SAMPLE = int(sys.argv[2]) if len(sys.argv) > 2 else 200

ROLE_WORDS = {
    'DIRECTED': re.compile(r'\bdirect(?:ed|or|ors|ing|s)?\b', re.I),
    'APPEARED_IN': re.compile(r'\b(?:star(?:s|red|ring)?|cast|appear(?:s|ed|ing)?|act(?:s|ed|ing)?|play(?:s|ed|ing)?|portray(?:s|ed|ing)?|featur(?:es|ed|ing))\b', re.I),
}


async def main():
    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    await store.initialize()
    # sample edge ids: match_nodes is heavy; use match_edges unanchored with skip/limit pagination
    random.seed(11)
    report = {'namespace': NS, 'sample': SAMPLE, 'predicates': {}}
    for pred in ('DIRECTED', 'APPEARED_IN'):
        rows = await store.match_edges(NS, from_label=L_ENTITY, to_label=L_ENTITY, type=pred,
                                       current_only=True, limit=SAMPLE * 2, order_by='id')
        if not rows:
            report['predicates'][pred] = {'error': 'no edges found'}
            continue
        sample = random.sample(rows, min(SAMPLE, len(rows)))
        ok = no_ev = bad = 0
        bad_examples = []
        for r in sample:
            ev_rows = await store.match_edges(NS, from_label=L_EVIDENCE, to_label=None, type=None,
                                              from_id=None, current_only=False, limit=0) if False else []
            # evidence lookup: evidence nodes target the edge sid — query nodes by target_id
            try:
                evs = await store.match_nodes(NS, L_EVIDENCE, equals={'target_id': r['id']}, limit=5)
            except Exception:
                evs = []
            if not evs:
                no_ev += 1
                continue
            quote = (evs[0].get('quote') or '')
            person = r.get('from_id', '').split(':', 1)[-1].replace('-', ' ')
            rx = ROLE_WORDS.get(pred)
            if rx and rx.search(quote) and person.split()[0] in quote.lower():
                ok += 1
            else:
                bad += 1
                if len(bad_examples) < 5:
                    bad_examples.append({'edge': r['id'][:80], 'quote': quote[:100]})
        total = ok + bad
        report['predicates'][pred] = {
            'sampled': len(sample), 'role_entailing': ok, 'not_entailing': bad,
            'no_evidence': no_ev,
            'overcapture_rate': round(bad / total, 4) if total else None,
            'bad_examples': bad_examples}
    print(json.dumps(report, indent=1))
    json.dump(report, open(fos.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/credit-v2-verify-{NS}.json', 'w'))


asyncio.run(main())
