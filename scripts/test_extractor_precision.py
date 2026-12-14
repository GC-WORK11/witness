import os
import asyncio, json, sys, zipfile
sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.extractors import FilmCreditExtractor
from selfgraph.models import ParsedDocument

IDX = [191, 562, 1906, 2223, 2479, 2574, 3580]

EXPECTED = {
    562: {
        'DIRECTED': {'Mervyn LeRoy'},
        'WROTE': {'Paul Osborn', 'Paul H. Rameau', 'Aldous Huxley'},
        'PRODUCED': {'Sidney Franklin'},
        'APPEARED_IN': {'Greer Garson', 'Walter Pidgeon'},
    },
    2223: {
        'DIRECTED': {'Penny Marshall'},
    },
    2479: {
        'DIRECTED': {'Quentin Tarantino'},
        'WROTE': {'Quentin Tarantino'},
    },
    1906: {
        'WROTE': {'Quentin Tarantino'},
    },
}

FORBIDDEN = {
    2223: {'DIRECTED': {'Tom Hanks', 'Madonna', 'Geena Davis', 'Bill Pullman', 'Lori Petty', 'Jon Lovitz', 'David Strathairn', 'Garry Marshall'}},
    562: {'DIRECTED': {'Greer Garson', 'Walter Pidgeon'}, 'WROTE': {'Paul H', 'Paul'}},
}


def load():
    docs = {}
    with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as z:
        with z.open('tmp/documents.jsonl') as f:
            for i, l in enumerate(f):
                if i in IDX:
                    docs[i] = json.loads(l)
                if len(docs) == len(IDX):
                    break
    return docs


async def main():
    docs = load()
    failures = []
    report = {}
    for idx in IDX:
        o = docs[idx]
        ex = FilmCreditExtractor()
        ext = await ex.extract(ParsedDocument(text=o['text'], media_type='text/plain', metadata={'title': o['title'], 'extractor_source_id': f'test-{idx}'}))
        got = {}
        quotes = {}
        from selfgraph.ids import entity_id
        bytype = {}
        for r in ext.relations:
            peid = r.from_entity
            name = next((e.name for e in ext.entities if entity_id(e.type, e.name) == peid), peid)
            bytype.setdefault(r.type, set()).add(name)
            q = r.evidence[0]
            quotes.setdefault((r.type, name), q)
            if q.quote != o['text'][q.start_offset:q.end_offset]:
                failures.append(f"{idx} {name} {r.type}: quote/offset mismatch")
        report[idx] = {k: sorted(v) for k, v in bytype.items()}
        for rtype, names in EXPECTED.get(idx, {}).items():
            missing = names - bytype.get(rtype, set())
            if missing:
                failures.append(f"{idx} {o['title']} {rtype}: missing {sorted(missing)} (got {sorted(bytype.get(rtype,set()))})")
        for rtype, names in FORBIDDEN.get(idx, {}).items():
            bad = names & bytype.get(rtype, set())
            if bad:
                failures.append(f"{idx} {o['title']} {rtype}: forbidden {sorted(bad)}")
    print(json.dumps(report, indent=1)[:4000])
    print('quote samples:')
    for k, q in list(quotes.items())[:6]:
        print(' ', k, repr(q.quote[:90]))
    if failures:
        print('FAILURES:')
        for f in failures:
            print(' -', f)
        return 1
    print('PASS: extractor precision regression')
    return 0

sys.exit(asyncio.run(main()))
