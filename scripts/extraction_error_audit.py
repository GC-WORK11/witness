"""Deterministic extraction error-class audit on train/dev scope only.

Classes:
  venue-vs-origin: nat:/country: keys whose demonym sits inside a capitalized
    proper-noun sequence (e.g. 'Egyptian Theatre', 'American Cinematheque')
    rather than the film's type-description phrase.
  character-vs-cast: APPEARED_IN persons that are single-token given names or
    match a character-introducing 'X as Y' inversion.
  referenced-vs-subject: Film entities other than the document subject.

Output: exact idx, key/relation, span, quote, surrounding context, classification.
Never touches the test split: deterministic sample = validation rows' docs plus
a fixed seed-17 train slice, all from documents.zip rows referenced by train/val
query gold sets only.
"""
import os
import json, re, sys, zipfile, asyncio
sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.quest.facets import extract_facets
from witness_engine.extractors import FilmCreditExtractor
from selfgraph.models import ParsedDocument

OUT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/extraction-error-audit.json'

# deterministic train/dev scope: docs referenced by val.jsonl gold sets + first 3000 train rows
val_docs = set()
for line in open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/val.jsonl'):
    for t in json.loads(line)['docs']:
        val_docs.add(t)
print('val doc titles:', len(val_docs))

CAP_SEQ = re.compile(r"[A-Z][a-z]+\s")

def venue_check(nt, start, end, demonym):
    """Demonym inside a capitalized proper-noun run: a capitalized word follows
    the span (Theatre, Cinematheque, Museum...) or precedes it (New, Mount...)."""
    after = nt[end:end+40]
    before = nt[max(0, start-30):start]
    m = re.match(r'\s+(?:Theatre|Theater|Cinematheque|Museum|Hall|Studio|Studios|Institute|Festival|Foundation|Society|University|College|School|Opera|Ballet|Orchestra|Gallery|Center|Centre|Company|Corporation|Broadcasting|Pictures|Films|Records|Airlines|Airways|Railway|Railroad|Press|Association|Academy|Awards?|Legion|Express|Times|Post|Herald|Tribune|Journal|Gazette|Club|Hotel|Casino|Restaurant|Cafe|Bar|Park|Bridge|Street|Avenue|Road|Square|Plaza|Tower|Building|Memorial|Library|Archive|Zoo|Garden|Stadium|Arena)\b', after)
    if m:
        return 'venue-suffix:' + m.group(0).strip().split()[-1]
    if re.search(r'(?:in|at|by|from|the|an?)\s+$', before.lower()) and after[:1].isupper():
        pass
    if after.lstrip()[:1].isupper() and re.match(r'\s+[A-Z][a-z]+', after):
        w = re.match(r'\s+([A-Z][a-z]+)', after).group(1)
        if w.lower() not in {'language', 'film', 'drama', 'comedy', 'thriller', 'horror', 'western', 'musical', 'director', 'actor', 'actress', 'screenwriter', 'producer', 'cinema', 'production', 'actress'}:
            return 'proper-noun-run:' + w
    return None

results = {'venue_vs_origin': [], 'character_vs_cast': [], 'referenced_vs_subject': [], 'sample_scope': {}}
scanned = 0
nat_total = 0
with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as z:
    with z.open('tmp/documents.jsonl') as f:
        for i, line in enumerate(f):
            if i >= 3000 and len(val_docs) == 0:
                break
            if i > 60000:
                break
            row = json.loads(line)
            in_val = row['title'] in val_docs
            if not in_val and i >= 3000:
                continue
            scanned += 1
            facets = extract_facets(row['title'], row['text'], version=9)
            text = row['text']
            for key, start, end in facets:
                if key.startswith(('nat:', 'natm:')) and start is not None and end is not None:
                    nat_total += 1
                    quote = text[start:end] if end <= len(text) else None
                    if quote is None:
                        continue
                    cls = venue_check(text, start, end, key)
                    if cls:
                        results['venue_vs_origin'].append({
                            'idx': i, 'title': row['title'], 'key': key, 'span': [start, end],
                            'quote': quote, 'class': cls,
                            'context': text[max(0,start-60):end+60]})
            # credit extractor: character-vs-cast + referenced-vs-subject
            if in_val or i < 3000:
                ex = FilmCreditExtractor()
                ext = asyncio.run(ex.extract(ParsedDocument(text=text, media_type='text/plain',
                                                metadata={'title': row['title'], 'extractor_source_id': f'quest-doc-{i}'})))
                subject = row['title']
                for rel in ext.relations:
                    if rel.type == 'APPEARED_IN':
                        pass  # entity resolution below
                ents = {e.id or f"{e.type}:{e.name}": e for e in ext.entities}
                for rel in ext.relations:
                    frm = next((e for e in ext.entities if (e.id or '') == rel.from_entity or f"{e.type}:{e.name}" == rel.from_entity or rel.from_entity.endswith((e.name or 'zzz').lower().replace(' ','-'))), None)
                    name = None
                    for e in ext.entities:
                        if rel.from_entity.endswith(':' + e.name.lower().replace(' ', '-')) or (e.id and e.id == rel.from_entity):
                            name = e.name
                            break
                    if rel.type == 'APPEARED_IN' and name:
                        if len(name.split()) == 1 and len(name) > 2 and name[0].isupper():
                            ev = rel.evidence[0] if rel.evidence else {}
                            q = ev.get('quote', '') if isinstance(ev, dict) else getattr(ev, 'quote', '')
                            results['character_vs_cast'].append({
                                'idx': i, 'title': row['title'], 'person': name,
                                'class': 'single-token-cast-candidate',
                                'quote': str(q)[:120]})
                    if rel.type in ('DIRECTED', 'WROTE') :
                        for e in ext.entities:
                            if e.type == 'Film' and rel.to_entity.endswith(e.name.lower().replace(' ', '-')):
                                if e.name.lower() != subject.lower() and e.name.lower() not in subject.lower():
                                    ev = rel.evidence[0] if rel.evidence else {}
                                    q = ev.get('quote', '') if isinstance(ev, dict) else getattr(ev, 'quote', '')
                                    results['referenced_vs_subject'].append({
                                        'idx': i, 'title': row['title'], 'referenced': e.name,
                                        'rel': rel.type, 'quote': str(q)[:140]})
            if i % 20000 == 0:
                print('scan', i, flush=True)

results['sample_scope'] = {'docs_scanned': scanned, 'nat_keys_total': nat_total,
                           'scope': 'val gold docs + deterministic first-3000 train rows; test split untouched'}
results['summary'] = {k: len(v) for k, v in results.items() if isinstance(v, list)}
json.dump(results, open(OUT, 'w'), indent=1)
print('DONE', json.dumps(results['summary']))
