"""Ingest ClinicalTrials.gov records into the trial namespace as typed prerequisite graphs."""
import asyncio, json, sys, urllib.request
sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.firstcall.extractor import TrialPrereqExtractor, trial_text
from selfgraph import SelfGraph
from selfgraph.stores.hydradb import HydraDBStore

import os
TOKEN = open(os.environ.get('WITNESS_FC_TOKEN_FILE', os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/hydradb-preflight/auth-token')).read().strip()
URI = os.environ.get('WITNESS_FC_URI', 'bolt://127.0.0.1:17687')
NS = sys.argv[1] if len(sys.argv) > 1 else 'witness-firstcall-v1'
NCTS = ['NCT07234032', 'NCT07179380', 'NCT06079190', 'NCT06939647', 'NCT07105709']


def fetch(nct):
    url = f'https://clinicaltrials.gov/api/v2/studies/{nct}?fields=protocolSection'
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read())


async def main():
    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    g = SelfGraph(store=store, extractor=TrialPrereqExtractor(), namespace=NS)
    await g.initialize()
    for nct in NCTS:
        study = fetch(nct)
        text = trial_text(study)
        ident = study['protocolSection']['identificationModule']
        sid = f'clinicaltrials-gov-{nct.lower()}'
        r = await g.insert.text(text, source_id=sid, metadata={
            'extractor_source_id': sid, 'title': ident.get('briefTitle', nct), 'nct_id': nct,
            'registry': 'ClinicalTrials.gov', 'retrieved': '2026-12-13',
        })
        print(nct, len(r.entities), len(r.relations), [w.code for w in r.warnings])
    await g.close()

asyncio.run(main())
