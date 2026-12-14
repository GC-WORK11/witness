"""Gate 002 capacity preflight. Not product implementation."""
import argparse
import asyncio
import hashlib
import json
import re
import statistics
import time
import zipfile
from pathlib import Path

from selfgraph import Extraction, HydraDBStore, SelfGraph
from selfgraph.ids import entity_id

TOKEN = Path.home().joinpath('witness-chain/hydradb-preflight/auth-token').read_text().strip()
ARCHIVE = Path.home().joinpath('witness-chain/data/quest/documents.zip')

STOP_NAME = {
    'The', 'A', 'An', 'In', 'It', 'He', 'She', 'His', 'Her', 'Its', 'This', 'That', 'American', 'British',
    'English', 'Film', 'Films', 'United', 'Universal', 'Pictures', 'Production', 'Directed', 'Written', 'Starring',
    'Catalan', 'French', 'German', 'Italian', 'Spanish', 'Japanese', 'Indian', 'Canadian', 'Australian'
}
PERSON_RE = re.compile(r"\b[A-Z][\w'’.-]*(?:\s+(?:de|del|van|von|da|di|la|le|bin|ibn|[A-Z][\w'’.-]*)){0,3}")
MENTION_RE = re.compile(r"\b[A-Z][\w'’.-]*(?:\s+[A-Z][\w'’.-]*){0,3}")
CREDIT_END = r'(?=\s*,?\s*(?:and\s+)?(?:co-)?(?:written|screenplay|story|produced|starring|edited|directed)\b|[.\n;]|$)'
CREDIT_PATTERNS = [
    ('DIRECTED', re.compile(r'(?is)\b(?:co-)?directed\b[^.\n;]{0,90}?\bby\s+([^.\n;]{2,140}?)' + CREDIT_END)),
    ('WROTE', re.compile(r'(?is)\b(?:co-)?(?:written|screenplay|story)\b[^.\n;]{0,90}?\bby\s+([^.\n;]{2,140}?)' + CREDIT_END)),
    ('PRODUCED', re.compile(r'(?is)\b(?:co-)?produced\b[^.\n;]{0,90}?\bby\s+([^.\n;]{2,140}?)' + CREDIT_END)),
    ('APPEARED_IN', re.compile(r'(?is)\bstarring\s+([^.\n;]{2,140}?)' + CREDIT_END)),
]
CAST_RE = re.compile(r'(?m)^\s*\*\s*([^:\n*]{2,70}?)\s+as\s+')


def clean_name(name):
    name = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]+)\]\]', r'\1', name)
    name = name.replace("''", '').strip(' \t\r\n,.;:()[]')
    name = re.sub(r'^(?:and|with|the)\s+', '', name, flags=re.I)
    name = re.sub(r'\s+', ' ', name)
    return name.strip()


def ok_name(name):
    if not name or name in STOP_NAME or len(name) < 2 or len(name.split()) > 6:
        return False
    if not re.search(r'[A-Za-zÀ-ÿ]', name):
        return False
    return True


def names_in(segment):
    found = []
    for match in PERSON_RE.finditer(segment):
        name = clean_name(match.group(0))
        if ok_name(name) and name not in found:
            found.append((name, match.start(), match.end()))
    return found


def infer_doc_type(title, text):
    head = text[:1200].lower()
    if 'film' in head or '(film)' in title.lower():
        return 'Film'
    if 'novel' in head or 'book' in head:
        return 'Book'
    if 'species' in head or 'genus' in head:
        return 'Organism'
    return 'Topic'


class CapacityExtractor:
    def __init__(self, profile):
        self.profile = profile
        self.tier = 'gate002-capacity-' + profile
        self.last_extract_seconds = 0.0

    async def extract(self, document):
        extract_started = time.perf_counter()
        if self.profile == 'empty':
            self.last_extract_seconds = time.perf_counter() - extract_started
            return Extraction(entities=[], relations=[])
        text = document.text
        title = document.metadata.get('title', 'Untitled')
        source = document.metadata.get('extractor_source_id', 'manual')
        dtype = infer_doc_type(title, text)
        doc_eid = entity_id(dtype, title)
        entities = {doc_eid: {'type': dtype, 'name': title}}
        relations = []
        seen_rel = set()

        def add_rel(person, rtype, quote, start, end):
            peid = entity_id('Person', person)
            key = (peid, rtype, doc_eid)
            if key in seen_rel:
                return
            seen_rel.add(key)
            entities.setdefault(peid, {'type': 'Person', 'name': person})
            relations.append({
                'from_entity': peid,
                'type': rtype,
                'to_entity': doc_eid,
                'evidence': [{'source_id': source, 'quote': quote, 'start_offset': start, 'end_offset': end}],
            })

        if dtype == 'Film':
            for rtype, pattern in CREDIT_PATTERNS:
                for match in pattern.finditer(text[:5000]):
                    segment = match.group(1)
                    base = match.start(1)
                    for person, rel_start, rel_end in names_in(segment):
                        qstart = base + rel_start
                        qend = base + rel_end
                        add_rel(person, rtype, text[qstart:qend], qstart, qend)
            for match in CAST_RE.finditer(text[:12000]):
                person = clean_name(match.group(1))
                if ok_name(person):
                    add_rel(person, 'APPEARED_IN', match.group(1), match.start(1), match.end(1))

        if self.profile == 'stress':
            count = 0
            for match in MENTION_RE.finditer(text[:2500]):
                mention = clean_name(match.group(0))
                if not ok_name(mention) or mention == title:
                    continue
                meid = entity_id('Mention', mention)
                if meid == doc_eid or meid in entities:
                    continue
                entities[meid] = {'type': 'Mention', 'name': mention}
                relations.append({
                    'from_entity': doc_eid,
                    'type': 'MENTIONS',
                    'to_entity': meid,
                    'evidence': [{'source_id': source, 'quote': match.group(0), 'start_offset': match.start(), 'end_offset': match.end()}],
                })
                count += 1
                if count >= 8:
                    break

        self.last_extract_seconds = time.perf_counter() - extract_started
        return Extraction(entities=list(entities.values()), relations=relations)


def scan_metadata():
    rows = []
    with zipfile.ZipFile(ARCHIVE) as z:
        with z.open('tmp/documents.jsonl') as f:
            for index, line in enumerate(f):
                obj = json.loads(line)
                rows.append({'line_index': index, 'title': obj['title'], 'chars': len(obj['text'])})
    return rows


def choose_sample(rows, n):
    bylen = sorted(rows, key=lambda r: (r['chars'], r['line_index']))
    chosen = {}
    for i in range(n):
        q = (i + 0.5) / n
        pos = min(len(bylen) - 1, int(q * len(bylen)))
        row = bylen[pos]
        chosen[row['line_index']] = {**row, 'sample_rank': i, 'length_quantile': q}
    return [chosen[k] for k in sorted(chosen)]


def load_selected(indices):
    wanted = set(indices)
    out = {}
    with zipfile.ZipFile(ARCHIVE) as z:
        with z.open('tmp/documents.jsonl') as f:
            for index, line in enumerate(f):
                if index in wanted:
                    obj = json.loads(line)
                    out[index] = obj
                    if len(out) == len(wanted):
                        break
    return out


def quantile(values, q):
    if not values:
        return None
    vals = sorted(values)
    return vals[min(len(vals) - 1, int(q * len(vals)))]


async def ingest(args):
    meta_rows = scan_metadata()
    sample_meta = choose_sample(meta_rows, args.documents)
    docs = load_selected([r['line_index'] for r in sample_meta])
    byindex = {r['line_index']: r for r in sample_meta}
    namespace = args.namespace
    store = HydraDBStore('bolt://127.0.0.1:17687', auth=('neo4j', TOKEN), database='default')
    results = []
    errors = []
    started = time.perf_counter()
    extractor = CapacityExtractor(args.profile)
    async with SelfGraph(store=store, extractor=extractor, namespace=namespace) as graph:
        for row in sample_meta:
            idx = row['line_index']
            obj = docs[idx]
            sid = f'gate002-{args.profile}-{idx}'
            t0 = time.perf_counter()
            try:
                result = await graph.insert.text(
                    obj['text'],
                    source_id=sid,
                    metadata={'extractor_source_id': sid, 'title': obj['title'], 'line_index': idx},
                )
                dt = time.perf_counter() - t0
                extract_seconds = extractor.last_extract_seconds
                results.append({
                    'line_index': idx,
                    'title': obj['title'],
                    'chars': len(obj['text']),
                    'length_quantile': row['length_quantile'],
                    'seconds': dt,
                    'extract_seconds': extract_seconds,
                    'write_seconds': max(0.0, dt - extract_seconds),
                    'retries_observed': 0,
                    'entities': len(result.entities),
                    'relations': len(result.relations),
                    'warnings': [w.model_dump(mode='json') for w in result.warnings],
                    'source_version': str(result.source_version),
                })
            except Exception as exc:
                dt = time.perf_counter() - t0
                errors.append({'line_index': idx, 'title': obj['title'], 'chars': len(obj['text']), 'seconds': dt, 'error_type': type(exc).__name__, 'error': str(exc)})
        total = time.perf_counter() - started
        snap_t = time.perf_counter()
        snapshot = await graph.export_snapshot()
        snap_seconds = time.perf_counter() - snap_t

    counts = {'nodes': 0, 'edges': 0, 'node_labels': {}, 'edge_types': {}, 'evidence_offsets_ok': 0, 'relation_evidence_offsets_ok': 0, 'evidence_rows': 0, 'chunk_chars': []}
    for row in snapshot:
        if row.get('kind') == 'node':
            counts['nodes'] += 1
            label = row.get('label')
            counts['node_labels'][label] = counts['node_labels'].get(label, 0) + 1
            if label == 'Chunk':
                counts['chunk_chars'].append(len(row.get('props', {}).get('text', '')))
            if label == 'Evidence':
                counts['evidence_rows'] += 1
                props = row.get('props', {})
                if isinstance(props.get('quote'), str) and isinstance(props.get('start_offset'), int) and isinstance(props.get('end_offset'), int) and props['end_offset'] > props['start_offset']:
                    counts['evidence_offsets_ok'] += 1
                    if str(props.get('target_id', '')).startswith('relation:'):
                        counts['relation_evidence_offsets_ok'] += 1
        elif row.get('kind') == 'edge':
            counts['edges'] += 1
            typ = row.get('type')
            counts['edge_types'][typ] = counts['edge_types'].get(typ, 0) + 1

    source_text_by_sid = {f'gate002-{args.profile}-{idx}': obj['text'] for idx, obj in docs.items()}
    recovery_attempts = 0
    recovery_exact = 0
    for row in snapshot:
        if row.get('kind') != 'node' or row.get('label') != 'Evidence':
            continue
        props = row.get('props', {})
        if not str(props.get('target_id', '')).startswith('relation:'):
            continue
        text = source_text_by_sid.get(props.get('source_id'))
        quote = props.get('quote')
        start = props.get('start_offset')
        end = props.get('end_offset')
        if text is None or not isinstance(quote, str) or not isinstance(start, int) or not isinstance(end, int):
            continue
        recovery_attempts += 1
        if text[start:end] == quote:
            recovery_exact += 1
    counts['evidence_recovery_attempts'] = recovery_attempts
    counts['evidence_recovery_exact'] = recovery_exact
    counts['evidence_recovery_rate'] = recovery_exact / recovery_attempts if recovery_attempts else None

    lat = [r['seconds'] for r in results]
    chars = [r['chars'] for r in results]
    extract_lat = [r['extract_seconds'] for r in results]
    write_lat = [r['write_seconds'] for r in results]
    rels = [r['relations'] for r in results]
    ents = [r['entities'] for r in results]
    completed = len(results)
    digest = hashlib.sha256(json.dumps(results, sort_keys=True).encode()).hexdigest()
    out = {
        'profile': args.profile,
        'namespace': namespace,
        'archive_sha256': 'e9f14fdf9398a0270468c0b8761c0a56a05ccde639c685c2c39e2a3e5ffb910f',
        'selection': {'method': '96 approximately uniform character-length quantile ranks over all public QUEST corpus rows; no test questions, labels, gold rows, or benchmark metadata used', 'requested': args.documents, 'selected': len(sample_meta)},
        'corpus_chars': {'min': min(r['chars'] for r in meta_rows), 'p50': quantile([r['chars'] for r in meta_rows], .5), 'mean': sum(r['chars'] for r in meta_rows) / len(meta_rows), 'p90': quantile([r['chars'] for r in meta_rows], .9), 'p95': quantile([r['chars'] for r in meta_rows], .95), 'p99': quantile([r['chars'] for r in meta_rows], .99), 'max': max(r['chars'] for r in meta_rows)},
        'sample_chars': {'min': min(chars) if chars else None, 'p50': quantile(chars, .5), 'mean': sum(chars) / len(chars) if chars else None, 'p90': quantile(chars, .9), 'p95': quantile(chars, .95), 'p99': quantile(chars, .99), 'max': max(chars) if chars else None},
        'completed': completed,
        'errors': errors,
        'total_seconds': total,
        'docs_per_second': completed / total if total else None,
        'seconds_per_doc': {'p50': quantile(lat, .5), 'mean': sum(lat) / len(lat) if lat else None, 'p90': quantile(lat, .9), 'p95': quantile(lat, .95), 'p99': quantile(lat, .99), 'max': max(lat) if lat else None},
        'extract_seconds_per_doc': {'p50': quantile(extract_lat, .5), 'mean': sum(extract_lat) / len(extract_lat) if extract_lat else None, 'p90': quantile(extract_lat, .9), 'p95': quantile(extract_lat, .95), 'p99': quantile(extract_lat, .99), 'max': max(extract_lat) if extract_lat else None},
        'write_seconds_per_doc': {'p50': quantile(write_lat, .5), 'mean': sum(write_lat) / len(write_lat) if write_lat else None, 'p90': quantile(write_lat, .9), 'p95': quantile(write_lat, .95), 'p99': quantile(write_lat, .99), 'max': max(write_lat) if write_lat else None},
        'write_retries_observed': sum(r['retries_observed'] for r in results),
        'entities_per_doc': {'p50': quantile(ents, .5), 'mean': sum(ents) / len(ents) if ents else None, 'p95': quantile(ents, .95), 'max': max(ents) if ents else None},
        'relations_per_doc': {'p50': quantile(rels, .5), 'mean': sum(rels) / len(rels) if rels else None, 'p95': quantile(rels, .95), 'max': max(rels) if rels else None},
        'snapshot': {'seconds': snap_seconds, **counts, 'chunk_chars': {'count': len(counts['chunk_chars']), 'p50': quantile(counts['chunk_chars'], .5), 'mean': sum(counts['chunk_chars']) / len(counts['chunk_chars']) if counts['chunk_chars'] else None, 'p95': quantile(counts['chunk_chars'], .95), 'max': max(counts['chunk_chars']) if counts['chunk_chars'] else None}},
        'forecast_full_corpus_seconds_mean_rate': 325505 / (completed / total) if completed and total else None,
        'result_rows_sha256': digest,
        'rows': results,
        'sample_meta': sample_meta,
    }
    Path(args.out).write_text(json.dumps(out, indent=2))
    print(json.dumps({k: out[k] for k in ['profile','completed','total_seconds','docs_per_second','seconds_per_doc','relations_per_doc','forecast_full_corpus_seconds_mean_rate','result_rows_sha256']}, indent=2))
    if errors:
        print('errors', len(errors))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--profile', choices=['empty','credit','stress'], required=True)
    ap.add_argument('--namespace', required=True)
    ap.add_argument('--documents', type=int, default=96)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    asyncio.run(ingest(args))

if __name__ == '__main__':
    main()
