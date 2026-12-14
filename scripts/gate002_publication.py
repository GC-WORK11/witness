"""Gate 002 publication/rollback preflight. Not product implementation."""
import asyncio
import hashlib
import json
import os
import re
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from gate002_capacity import CapacityExtractor, names_in  # noqa: E402
from selfgraph import HydraDBStore, SelfGraph  # noqa: E402

TOKEN = Path.home().joinpath('witness-chain/hydradb-preflight/auth-token').read_text().strip()
ARCHIVE = Path.home().joinpath('witness-chain/data/quest/documents.zip')
OUTDIR = Path.home().joinpath('witness-chain/gate-002/publication')


def connect(namespace):
    store = HydraDBStore('bolt://127.0.0.1:17687', auth=('neo4j', TOKEN), database='default')
    return SelfGraph(store=store, extractor=CapacityExtractor('credit'), namespace=namespace)


def sha_rows(rows):
    canonical = sorted((json.dumps(row, sort_keys=True, separators=(",", ":")) for row in rows))
    return hashlib.sha256("\n".join(canonical).encode()).hexdigest()


def validate_snapshot(rows):
    if not rows or rows[0].get('kind') != 'snapshot':
        return {'valid': False, 'reason': 'missing snapshot header'}
    if rows[-1].get('kind') != 'end':
        return {'valid': False, 'reason': 'missing end row'}
    nodes = sum(1 for r in rows if r.get('kind') == 'node')
    edges = sum(1 for r in rows if r.get('kind') == 'edge')
    end = rows[-1]
    return {'valid': end.get('nodes') == nodes and end.get('edges') == edges, 'nodes': nodes, 'edges': edges, 'sha256': sha_rows(rows)}


def atomic_write(path, obj):
    tmp = str(path) + '.tmp'
    Path(tmp).write_text(json.dumps(obj, indent=2, sort_keys=True))
    os.replace(tmp, path)


def current_logical_edges(rows):
    out = {}
    for row in rows:
        if row.get('kind') != 'edge' or row.get('type') in {'HAS_VERSION', 'HAS_CHUNK'}:
            continue
        key = (row.get('from_id'), row.get('type'), row.get('to_id'))
        if row.get('props', {}).get('is_current'):
            out[key] = row.get('props', {}).get('id')
    return out


def canonical_assertions(rows, scope):
    current_source_versions = {
        row.get('props', {}).get('id')
        for row in rows
        if row.get('kind') == 'node' and row.get('label') == 'SourceVersion' and not row.get('props', {}).get('replaced_at')
    }
    evidence_by_target = {}
    for row in rows:
        if row.get('kind') == 'node' and row.get('label') == 'Evidence':
            props = row.get('props', {})
            if props.get('source_version') in current_source_versions:
                evidence_by_target.setdefault(props.get('target_id'), []).append(props)
    out = []
    for row in rows:
        if row.get('kind') != 'edge' or row.get('type') in {'HAS_VERSION', 'HAS_CHUNK'}:
            continue
        props = row.get('props', {})
        if not props.get('is_current'):
            continue
        evidences = evidence_by_target.get(props.get('id')) or [None]
        for ev in evidences:
            out.append({
                'subject_id': row.get('from_id'),
                'predicate': row.get('type'),
                'object': row.get('to_id'),
                'scope': scope,
                'polarity': 'positive',
                'source_id': ev.get('source_id') if ev else None,
                'source_version': ev.get('source_version') if ev else None,
                'start_offset': ev.get('start_offset') if ev else None,
                'end_offset': ev.get('end_offset') if ev else None,
                'excerpt': ev.get('quote') if ev else None,
                'status': 'current',
            })
    return sorted(out, key=lambda r: json.dumps(r, sort_keys=True))


def compare_canonical(current, clean):
    from collections import Counter
    def key(row):
        return json.dumps(row, sort_keys=True, separators=(',', ':'))
    cur, cl = Counter(map(key, current)), Counter(map(key, clean))
    missing = list((cl - cur).elements())
    extra = list((cur - cl).elements())
    multiplicity = sum((cur & cl).values()) != len(cur) or sum((cur & cl).values()) != len(cl)
    return {'equal': not missing and not extra and not multiplicity, 'missing_from_current_count': len(missing), 'extra_in_current_count': len(extra), 'multiplicity_mismatch': multiplicity, 'missing_from_current': missing[:20], 'extra_in_current': extra[:20], 'current_count': len(current), 'clean_count': len(clean)}


def write_jsonl(path, rows):
    with open(path, 'w') as f:
        for row in rows:
            f.write(json.dumps(row, sort_keys=True) + '\n')


async def export_validated(graph):
    rows = await graph.export_snapshot()
    meta = validate_snapshot(rows)
    if not meta['valid']:
        raise RuntimeError('exported snapshot failed validation: ' + str(meta))
    return rows, meta


async def import_candidate(rows, namespace):
    async with connect(namespace) as graph:
        started = time.perf_counter()
        written = await graph.import_snapshot(rows)
        seconds = time.perf_counter() - started
        copy_rows, copy_meta = await export_validated(graph)
        return {'namespace': namespace, 'written': written, 'seconds': seconds, 'copy_meta': copy_meta, 'rows': copy_rows}


async def probe_directed(namespace):
    async with connect(namespace) as graph:
        result = await graph.run_cypher(
            "MATCH (p)-[d:RELATES]->(f) WHERE p.ns=$ns AND f.ns=$ns AND d.ns=$ns AND d.etype='DIRECTED' AND d.is_current = true RETURN p.name AS person,f.name AS film,d.is_current AS current",
            {'ns': namespace}, max_rows=100,
        )
        return result.rows


async def evidence_probe(namespace):
    async with connect(namespace) as graph:
        rows = await graph.export_snapshot()
    evidence = [r['props'] for r in rows if r.get('kind') == 'node' and r.get('label') == 'Evidence' and r.get('props', {}).get('quote')]
    return {'quoted_evidence_rows': len(evidence), 'first': evidence[0] if evidence else None}


async def expect_invalid(rows, namespace, label):
    async with connect(namespace) as graph:
        try:
            await graph.import_snapshot(rows)
            outcome = {'label': label, 'error': None}
        except Exception as exc:
            outcome = {'label': label, 'error_type': type(exc).__name__, 'error': str(exc)}
        leftover = await graph.export_snapshot()
        outcome['post_export_rows'] = len(leftover)
        outcome['post_node_rows'] = sum(1 for r in leftover if r.get('kind') == 'node')
        outcome['post_edge_rows'] = sum(1 for r in leftover if r.get('kind') == 'edge')
        return outcome


async def main():
    OUTDIR.mkdir(parents=True, exist_ok=True)
    run_id = str(int(time.time()))
    credit = json.loads(Path.home().joinpath('witness-chain/gate-002/capacity-v3-credit-96.json').read_text())
    chosen = sorted((r for r in credit['rows'] if r['relations'] > 0), key=lambda r: (-r['relations'], r['line_index']))[:8]
    indices = [r['line_index'] for r in chosen]
    wanted = set(indices)
    docs = {}
    with zipfile.ZipFile(ARCHIVE) as z:
        with z.open('tmp/documents.jsonl') as f:
            for i, line in enumerate(f):
                if i in wanted:
                    docs[i] = json.loads(line)
                    if len(docs) == len(wanted):
                        break
    out = {'run_id': run_id, 'selected': [{'line_index': r['line_index'], 'title': r['title'], 'relations': r['relations']} for r in chosen], 'steps': []}
    stage_ns = f'gate002pubstage{run_id}'
    g1_ns = f'gate002pubg1-{run_id}'
    g2_ns = f'gate002pubg2-{run_id}'
    invalid_trunc_ns = f'gate002badtrunc{run_id}'
    invalid_edge_ns = f'gate002badedge{run_id}'
    rebuild_ns = f'gate002rebuild{run_id}'

    ingest_started = time.perf_counter()
    async with connect(stage_ns) as graph:
        for idx in indices:
            sid = f'gate002-pub-{idx}'
            await graph.insert.text(docs[idx]['text'], source_id=sid, metadata={'extractor_source_id': sid, 'title': docs[idx]['title'], 'line_index': idx})
        g1_rows, g1_meta = await export_validated(graph)
        g1_probe = await probe_directed(stage_ns)
    out['steps'].append({'step': 'ingest real film sample and export g1', 'seconds': time.perf_counter() - ingest_started, 'g1_meta': g1_meta, 'directed_probe_rows': g1_probe})

    g1_import = await import_candidate(g1_rows, g1_ns)
    g1_import.pop('rows')
    out['steps'].append({'step': 'clean import publish candidate g1', **g1_import, 'directed_probe_rows': await probe_directed(g1_ns), 'evidence_probe': await evidence_probe(g1_ns)})

    target = docs[indices[0]]
    target_sid = f'gate002-pub-{indices[0]}'
    match = re.search(r'(?is)\b(?:co-)?directed\b[^.\n;]{0,90}?\bby\s+([^.\n;]{2,140})', target['text'][:5000])
    mutation = {'mutated': False}
    mutated_text = target['text']
    if match:
        segment = match.group(1)
        people = names_in(segment)
        if people:
            person = people[0][0]
            mutated_text = target['text'].replace(person, 'Mira Vale', 1)
            mutation = {'mutated': True, 'original_person': person, 'replacement_person': 'Mira Vale', 'target_title': target['title'], 'match_quote': match.group(0)[:240]}
            async with connect(stage_ns) as graph:
                await graph.insert.text(mutated_text, source_id=target_sid, replace_source=True, metadata={'extractor_source_id': target_sid, 'title': target['title'], 'line_index': indices[0], 'mutation': 'gate002 hypothetical correction'})
                g2_rows, g2_meta = await export_validated(graph)
    else:
        async with connect(stage_ns) as graph:
            g2_rows, g2_meta = await export_validated(graph)
    edge_g1 = current_logical_edges(g1_rows)
    edge_g2 = current_logical_edges(g2_rows)
    out['steps'].append({'step': 'replace one real source with labeled hypothetical correction and export g2', 'mutation': mutation, 'g2_meta': g2_meta, 'current_edge_diff': {'retired_or_removed': sorted(map(list, set(edge_g1) - set(edge_g2)))[:20], 'added': sorted(map(list, set(edge_g2) - set(edge_g1)))[:20], 'g1_current_edges': len(edge_g1), 'g2_current_edges': len(edge_g2)}})

    rebuild_started = time.perf_counter()
    async with connect(rebuild_ns) as graph:
        for idx in indices:
            sid = f'gate002-pub-{idx}'
            text = mutated_text if idx == indices[0] else docs[idx]['text']
            await graph.insert.text(text, source_id=sid, metadata={'extractor_source_id': sid, 'title': docs[idx]['title'], 'line_index': idx})
        rebuild_rows, rebuild_meta = await export_validated(graph)
    stage_canonical = canonical_assertions(g2_rows, 'witness-gate002-film-fixture')
    rebuild_canonical = canonical_assertions(rebuild_rows, 'witness-gate002-film-fixture')
    oracle = compare_canonical(stage_canonical, rebuild_canonical)
    out['steps'].append({'step': 'true clean rebuild over surviving source text and repair-oracle comparison', 'namespace': rebuild_ns, 'seconds': time.perf_counter() - rebuild_started, 'rebuild_meta': rebuild_meta, 'oracle': oracle, 'directed_probe_rows': await probe_directed(rebuild_ns)})

    g2_import = await import_candidate(g2_rows, g2_ns)
    g2_import.pop('rows')
    out['steps'].append({'step': 'snapshot-copy publish candidate g2', **g2_import, 'directed_probe_rows': await probe_directed(g2_ns), 'evidence_probe': await evidence_probe(g2_ns)})

    truncated = g2_rows[:-1]
    out['steps'].append({'step': 'reject truncated snapshot before publication', **await expect_invalid(truncated, invalid_trunc_ns, 'missing end row')})
    corrupted = [dict(r) for r in g2_rows]
    for i, row in enumerate(corrupted):
        if row.get('kind') == 'edge':
            corrupted[i] = dict(row)
            corrupted[i]['to_id'] = 'missing:endpoint'
            break
    out['steps'].append({'step': 'reject corrupt endpoint snapshot before publication', **await expect_invalid(corrupted, invalid_edge_ns, 'corrupt first edge endpoint')})

    pointer = OUTDIR / f'generation-pointer-{run_id}.json'
    atomic_write(pointer, {'current_generation': 'g1', 'namespace': g1_ns, 'sha256': g1_meta['sha256'], 'verified': True, 'updated_at': time.time()})
    pointer_after_g1 = json.loads(pointer.read_text())
    atomic_write(pointer, {'current_generation': 'g2', 'namespace': g2_ns, 'sha256': g2_meta['sha256'], 'verified': True, 'updated_at': time.time(), 'previous': pointer_after_g1})
    pointer_after_g2 = json.loads(pointer.read_text())
    atomic_write(pointer, {'current_generation': 'g1', 'namespace': g1_ns, 'sha256': g1_meta['sha256'], 'verified': True, 'updated_at': time.time(), 'rollback_from': pointer_after_g2})
    rollback_pointer = json.loads(pointer.read_text())
    out['steps'].append({'step': 'application generation pointer publish and rollback', 'pointer_file': str(pointer), 'after_g1': pointer_after_g1, 'after_g2': pointer_after_g2, 'rollback_pointer': rollback_pointer, 'rollback_probe_rows': await probe_directed(g1_ns)})

    out['design'] = {
        'rule': 'HydraDB/SelfGraph import is not used as the live publication transaction. Build and verify an isolated candidate namespace, validate snapshot end counts and application probes, then atomically update an application-level generation pointer. A failed candidate never receives traffic. Rollback repoints to a retained verified generation.',
        'residual_risk': 'If the application pointer and service routing are not atomic or retained generations are dropped early, rollback is unsafe. This preflight validates the mechanics, not a production control plane.',
    }
    artifact_dir = OUTDIR / f'fixture-{run_id}'
    artifact_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(artifact_dir / 'snapshot-g1.jsonl', g1_rows)
    write_jsonl(artifact_dir / 'snapshot-g2.jsonl', g2_rows)
    write_jsonl(artifact_dir / 'snapshot-clean-rebuild.jsonl', rebuild_rows)
    write_jsonl(artifact_dir / 'canonical-g2-current.jsonl', stage_canonical)
    write_jsonl(artifact_dir / 'canonical-clean-rebuild-current.jsonl', rebuild_canonical)
    manifest = {
        'schema_version': 'gate002-fixture-manifest-v1',
        'run_id': run_id,
        'scope': 'witness-gate002-film-fixture',
        'public_non_test_source': 'QUEST documents.zip sha256 e9f14fdf9398a0270468c0b8761c0a56a05ccde639c685c2c39e2a3e5ffb910f; line-indexed public corpus text only; no test questions or gold labels',
        'selected': out['selected'],
        'mutation': mutation,
        'extractor': 'deterministic gate002 capacity credit extractor; heuristic, not production extraction quality',
        'namespaces': {'stage': stage_ns, 'g1_snapshot_copy': g1_ns, 'g2_snapshot_copy': g2_ns, 'clean_rebuild': rebuild_ns},
        'repair_oracle': oracle,
        'known_limits': ['credit parsing is deterministic and incomplete', 'some cast lists may concatenate or omit names', 'fixture proves update/repair mechanics, not benchmark accuracy'],
    }
    (artifact_dir / 'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True))
    out['artifact_dir'] = str(artifact_dir)
    out['artifact_manifest'] = manifest

    path = OUTDIR / f'publication-{run_id}.json'
    path.write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps({'out': str(path), 'artifact_dir': str(artifact_dir), 'steps': len(out['steps']), 'mutation': mutation, 'g1': g1_meta, 'g2': g2_meta, 'oracle_equal': oracle['equal']}, indent=2))

if __name__ == '__main__':
    asyncio.run(main())
