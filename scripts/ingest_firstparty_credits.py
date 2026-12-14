"""First-party (studio) credit importer — independent-of-Wikimedia survival evidence.

Sources (pinned by fetch sha256 at ingestion time, printed for the record):
  - https://www.20thcenturystudios.com/movies/fight-club — official studio page
  - https://www.miramax.com/movie/pulp-fiction/ — official studio page
Attribution: minimal excerpts only (the credit sentence), source URL + fetch date recorded;
rights note: studio marketing copy, excerpted minimally with attribution for fact extraction,
the fact itself is not copyrightable.
"""
import os
import asyncio
import hashlib
import json
import re
import urllib.request
from datetime import datetime, timezone

import sys
sys.path.insert(0, '/home/ubuntu/repos/witness')
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph._serde import L_ENTITY, L_EVIDENCE, encode_relation_props, encode_evidence_props
from selfgraph.ids import entity_id, relation_id, evidence_id
from selfgraph._serde import Evidence


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'witness-research/1.0'})
    return urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'replace')


# hand-checked extraction targets: (film_key, person_key, predicate, exact quote as it appears in excerpt)
TARGETS = {
    'fight-club': [
        ('brad-pitt', 'APPEARED_IN', 'co-starring Brad Pitt'),
        ('edward-norton', 'APPEARED_IN', 'Edward Norton'),
        ('david-fincher', 'DIRECTED', 'directed by David Fincher'),
    ],
    'pulp-fiction': [
        ('quentin-tarantino', 'DIRECTED', 'Directed by Quentin Tarantino'),
        ('john-travolta', 'APPEARED_IN', 'John Travolta'),
        ('samuel-l-jackson', 'APPEARED_IN', 'Samuel L Jackson'),
    ],
}


def excerpt_fight_club(html):
    m = re.search(r'<p class="desc">\s*(?:<!-- -->)?(.*?)(?:<!-- -->)?\s*</p>', html, re.S)
    if not m:
        raise SystemExit('fight club desc paragraph not found — page structure changed')
    return re.sub(r'\s+', ' ', m.group(1)).strip()


def excerpt_pulp_fiction(html):
    m = re.search(r'<meta property="og:description"\s+content="([^"]+)"', html)
    if not m:
        raise SystemExit('pulp fiction og:description not found — page structure changed')
    return m.group(1).strip()


async def main():
    token = open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/hydradb-preflight/auth-token').read().strip()
    store = HydraDBStore(os.environ.get('WITNESS_BOLT', 'bolt://127.0.0.1:7687'), auth=('neo4j', token), database='default')
    await store.initialize()
    ns = 'witness-demo-v7'
    now = datetime.now(timezone.utc)
    report = {'fetched': {}, 'ingested': [], 'skipped_existing_support': []}

    pages = {
        'fight-club': ('https://www.20thcenturystudios.com/movies/fight-club', excerpt_fight_club, '20thcenturystudios-fight-club'),
        'pulp-fiction': ('https://www.miramax.com/movie/pulp-fiction/', excerpt_pulp_fiction, 'miramax-pulp-fiction'),
    }
    for film_key, (url, extractor, source_id) in pages.items():
        html = fetch(url)
        report['fetched'][source_id] = {'url': url, 'html_sha256': hashlib.sha256(html.encode()).hexdigest(),
                                        'fetch_date': now.date().isoformat()}
        excerpt = extractor(html)
        report['fetched'][source_id]['excerpt'] = excerpt
        report['fetched'][source_id]['excerpt_sha256'] = hashlib.sha256(excerpt.encode()).hexdigest()
        # content-pinned version: deterministic, identical across refetches of unchanged bytes
        sv_pinned = 'fetch-' + hashlib.sha256(excerpt.encode()).hexdigest()[:16]
        report['fetched'][source_id]['source_version'] = sv_pinned
        film_id = entity_id('Film', film_key)
        for person_key, pred, quote in TARGETS[film_key]:
            pos = excerpt.find(quote)
            if pos < 0:
                print(f'MISSING SPAN {quote!r} in {source_id} excerpt — refusing to fabricate')
                continue
            pid = entity_id('Person', person_key)
            rid = relation_id(pid, pred, film_id)
            ev = Evidence(source_id=source_id, source_version=sv_pinned, chunk_id=None,
                          quote=quote, start_offset=pos, end_offset=pos + len(quote))
            evi = evidence_id(rid, source_id, ev.source_version, None, quote, pos, pos + len(quote))
            # edge row: preserve existing if present (multi-support accumulates on evidence, not edges)
            existing = await store.get_current_edge(ns, rid)
            if existing is None:
                props = encode_relation_props(ns=ns, id=rid, revision=1, properties={'first_party': True},
                                              event_time=None, created_at=now, is_current=True, source_count=2)
                async with store.transaction():
                    await store.create_edges(ns, L_ENTITY, L_ENTITY, [(pred, pid, film_id, props)])
            evrow = (evi, {k: v for k, v in encode_evidence_props(ns=ns, id=evi, target_id=rid, evidence=ev).items() if v is not None})
            async with store.transaction():
                await store.upsert_new_nodes(ns, L_EVIDENCE, [evrow])
            report['ingested'].append({'rid': rid, 'evidence_id': evi, 'source_id': source_id,
                                       'quote': quote, 'span': [pos, pos + len(quote)]})
            print('ingested', pred, person_key, '->', film_key, 'span', pos)
    # persist exact excerpts as version-bound sidecars: the passages endpoint serves these
    # bytes under the pinned version, with url/digest/fetch-stamp/excerpt offset basis.
    import pathlib
    sidecar_dir = pathlib.Path(os.environ.get('FIRSTPARTY_SIDECAR_DIR', 'ingested-sources-seed'))
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    titles = {'20thcenturystudios-fight-club': 'Fight Club — 20th Century Studios',
              'miramax-pulp-fiction': 'Pulp Fiction — Miramax'}
    for film_key, (url, extractor, source_id) in pages.items():
        meta = report['fetched'][source_id]
        excerpt = meta['excerpt']
        payload = json.dumps({
            'source_id': source_id, 'source_version': meta['source_version'],
            'title': titles[source_id], 'text': excerpt,
            'text_sha256': meta['excerpt_sha256'],
            'origin': 'first-party-studio-fetch',
            'article_url': url,
            'fetched_at': now.isoformat(),
            'offset_basis': 'normalized-excerpt',
            'html_sha256': meta['html_sha256'],
            'license': None, 'license_url': None,
        })
        tmpf = sidecar_dir / (source_id + '.json.tmp')
        tmpf.write_text(payload)
        os.replace(tmpf, sidecar_dir / (source_id + '.json'))
    report_out = os.environ.get('FIRSTPARTY_REPORT', '/tmp/firstparty-ingest-report.json')
    json.dump(report, open(report_out, 'w'), indent=1)
    print('report written; ingested:', len(report['ingested']))
    await store.close()

asyncio.run(main())
