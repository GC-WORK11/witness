"""Expand the First Call catalog with real TREC CT 2022 relevant trials across diverse topics."""
import os
import asyncio, json, sys, urllib.request, time
sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.firstcall.extractor import TrialPrereqExtractor, trial_text
from selfgraph import SelfGraph
from selfgraph.stores.hydradb import HydraDBStore

TOKEN = open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/hydradb-preflight/auth-token').read().strip()
NS = 'witness-firstcall-v1'

def pick_trials(cap=48):
    """Diverse relevant trials: highest-relevance labels across many distinct topics."""
    per_topic = {}
    for line in open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/trecct/qrels2022.txt'):
        parts = line.split()
        if len(parts) < 4:
            continue
        topic, _, nct, rel = parts[0], parts[1], parts[2], int(parts[3])
        if rel < 1:
            continue
        per_topic.setdefault(topic, [])
        if rel == 2 or len(per_topic[topic]) < 3:
            per_topic[topic].append((rel, nct))
    picks = []
    for topic in sorted(per_topic, key=int):
        rows = sorted(per_topic[topic], key=lambda x: -x[0])
        for rel, nct in rows[:2]:
            picks.append(nct)
    seen = set()
    out = []
    existing = {'NCT07234032', 'NCT07179380', 'NCT06079190', 'NCT06939647', 'NCT07105709'}
    for n in picks:
        if n not in seen and n not in existing:
            seen.add(n)
            out.append(n)
        if len(out) >= cap:
            break
    return out

def fetch(nct):
    url = f'https://clinicaltrials.gov/api/v2/studies/{nct}?fields=protocolSection'
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read())

async def main():
    ncts = pick_trials()
    print('trials picked:', len(ncts), flush=True)
    store = HydraDBStore('bolt://127.0.0.1:17687', auth=('neo4j', TOKEN), database='default')
    g = SelfGraph(store=store, extractor=TrialPrereqExtractor(), namespace=NS)
    await g.initialize()
    done = fail = 0
    for nct in ncts:
        try:
            study = fetch(nct)
            text = trial_text(study)
            ident = study['protocolSection']['identificationModule']
            sid = f'clinicaltrials-gov-{nct.lower()}'
            r = await g.insert.text(text, source_id=sid, metadata={
                'extractor_source_id': sid, 'title': ident.get('briefTitle', nct), 'nct_id': nct,
                'registry': 'ClinicalTrials.gov', 'retrieved': '2026-12-13',
            })
            done += 1
            if done % 10 == 0:
                print('ingested', done, flush=True)
        except Exception as e:
            fail += 1
            print('FAIL', nct, str(e)[:120], flush=True)
        time.sleep(0.3)
    await g.close()
    print(f'FC-EXPANSION-DONE ingested={done} failed={fail}', flush=True)

asyncio.run(main())
