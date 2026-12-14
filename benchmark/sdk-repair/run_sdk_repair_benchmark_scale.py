#!/usr/bin/env python3
"""Installed-SDK/HydraDB repair benchmark.

Uses only the installed witness-sdk public client for ingest/execute/impact. Direct store
reads are used solely for independent readback verification. No source-tree imports.
"""
import argparse
import asyncio
import copy
import hashlib
import json
import os
import time
from pathlib import Path

from witness.client import WitnessClient
from witness.extraction import ExtractionResult, ExtractedEntity, ExtractedRelation
from witness.maintenance import Overlay, compare_results, fingerprint_result, touched_assertions
from selfgraph._serde import L_ENTITY, L_EVIDENCE

OUT = Path(__file__).resolve().parent / 'out-scale'
NS_DEFAULT = 'sdk-repair-scale-r17successor-20261213-v1'


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def stable_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sdk_provenance():
    # Dynamically bind installed SDK files and originating wheel bytes; no digest hardcoded.
    import base64
    import csv
    import importlib.metadata as imd
    import urllib.parse
    errors = []
    witness_path = Path(__import__('witness').__file__).resolve()
    package_dir = witness_path.parent
    dist = None
    for cand in imd.distributions():
        name = (cand.metadata.get('Name') or '').lower()
        if 'witness' in name and 'sdk' in name:
            dist = cand
            break
    if dist is None:
        errors.append('witness sdk dist-info not found')
        dist_info = None; dist_name = None; version = None; direct_url = None
    else:
        dist_name = dist.metadata.get('Name')
        version = dist.version
        dist_info = Path(str(dist._path)) if hasattr(dist, '_path') else None
        direct_url = None
        try:
            direct_url = json.loads((dist_info / 'direct_url.json').read_text())
        except Exception as e:
            errors.append(f'direct_url.json unreadable: {type(e).__name__}')
    wheel_path = None; wheel_sha256 = None
    if direct_url and str(direct_url.get('url', '')).startswith('file://'):
        wheel_path = urllib.parse.unquote(urllib.parse.urlparse(direct_url['url']).path)
        if Path(wheel_path).exists():
            wheel_sha256 = sha256_file(Path(wheel_path))
        else:
            errors.append(f'originating wheel missing: {wheel_path}')
    else:
        errors.append('direct_url.json does not identify a file:// wheel')
    files = []
    for p in sorted(package_dir.rglob('*')):
        if p.is_file() and '__pycache__' not in p.parts:
            rel = str(p.relative_to(package_dir))
            files.append({'path': rel, 'sha256': sha256_file(p), 'bytes': p.stat().st_size})
    tree_material = ''.join(f"{x['path']}:{x['sha256']}\n" for x in files).encode()
    record_errors = []; record_checked = 0
    if dist_info and (dist_info / 'RECORD').exists():
        def rec_hash(data):
            return 'sha256=' + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()
        with open(dist_info / 'RECORD', newline='') as f:
            for row in csv.reader(f):
                if len(row) < 2 or not row[1] or row[0].endswith('.pyc'):
                    continue
                rel = row[0]
                if not rel.startswith('witness/'):
                    continue
                target = package_dir.parent / rel
                record_checked += 1
                if not target.exists():
                    record_errors.append(f'missing {rel}')
                elif rec_hash(target.read_bytes()) != row[1]:
                    record_errors.append(f'hash mismatch {rel}')
    else:
        errors.append('dist-info RECORD missing')
    if record_errors:
        errors.extend(record_errors[:10])
    native = package_dir / 'libwitness_native.so'
    return {
        'status': 'PASS' if not errors else 'FAIL', 'errors': errors,
        'distribution': {'name': dist_name, 'version': version, 'dist_info': str(dist_info) if dist_info else None},
        'package_dir': str(package_dir), 'runtime_witness_file': str(witness_path),
        'wheel': {'direct_url': direct_url, 'path': wheel_path, 'sha256': wheel_sha256},
        'installed_file_count': len(files), 'installed_package_tree_sha256': sha256_bytes(tree_material),
        'installed_files': files,
        'record_validation': {'checked': record_checked, 'errors': record_errors},
        'native_binary': {'path': str(native), 'sha256': sha256_file(native) if native.exists() else None},
    }


def _run_text(cmd, timeout=10):
    import subprocess
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def backend_provenance(bolt, container='hydradb-verify', expected_store='/home/ubuntu/hydradb-local/store'):
    # Docker analogue of packaged runtime proof: process parentage, mapped binary hash,
    # correct bind-mounted store path, and PID-owned listener socket.
    import re
    errors = []
    out = {'status': 'FAIL', 'errors': errors, 'bolt': bolt, 'container': container}
    try:
        port = int(str(bolt).rsplit(':', 1)[1])
    except Exception:
        port = None
    rc, txt, err = _run_text(f'docker inspect {container}')
    if rc != 0:
        errors.append('docker inspect failed: ' + err.strip()[:160]); return out
    try:
        insp = json.loads(txt)[0]
    except Exception as e:
        errors.append(f'docker inspect parse failed: {type(e).__name__}'); return out
    state_pid = insp.get('State', {}).get('Pid')
    image_id = insp.get('Image'); container_id = insp.get('Id')
    mounts = [{'source': m.get('Source'), 'destination': m.get('Destination'), 'rw': m.get('RW')} for m in insp.get('Mounts') or []]
    out['container_identity'] = {'id_sha256_prefix': (container_id or '')[:16], 'image': (insp.get('Config') or {}).get('Image'), 'image_id': image_id, 'state_pid': state_pid}
    host = {}
    try:
        host['pid'] = int(state_pid)
        host['comm'] = Path(f"/proc/{state_pid}/comm").read_text().strip()
        stat = Path(f"/proc/{state_pid}/stat").read_text().split()
        ppid = int(stat[3]); host['ppid'] = ppid
        host['parent_comm'] = Path(f"/proc/{ppid}/comm").read_text().strip()
        parent_cmd = Path(f"/proc/{ppid}/cmdline").read_bytes().replace(b'\0', b' ').decode(errors='replace')
        host['parent_cmdline_shape'] = 'containerd-shim-runc-v2 ... -id ' + (container_id or '')[:12] + '...'
        if host['comm'] != 'graph-node': errors.append(f"host pid {state_pid} comm {host['comm']} != graph-node")
        if 'containerd-shim' not in host['parent_comm'] and 'containerd-shim' not in parent_cmd:
            errors.append(f"host pid {state_pid} parent {ppid} is not containerd-shim")
        if container_id and container_id[:12] not in parent_cmd and container_id not in parent_cmd:
            errors.append('containerd-shim cmdline does not reference the inspected container id')
    except Exception as e:
        errors.append(f'host graph-node process evidence failed: {type(e).__name__}')
    out['host_graph_node_process'] = host
    proxy = {'port': port}
    if port:
        rc, psout, _ = _run_text("ps -eo pid,ppid,args | grep '[d]ocker-proxy'")
        found = None
        for line in psout.splitlines():
            if f'-host-port {port}' in line:
                parts = line.strip().split(None, 2)
                if len(parts) >= 3:
                    found = {'pid': int(parts[0]), 'ppid': int(parts[1]), 'args_shape': 'docker-proxy -proto tcp -host-ip 127.0.0.1 -host-port ' + str(port) + ' ...'}
                    break
        if found:
            proxy.update(found)
            try:
                proxy['parent_comm'] = Path(f"/proc/{found['ppid']}/comm").read_text().strip()
                if proxy['parent_comm'] != 'dockerd': errors.append(f"docker-proxy pid {found['pid']} parent {found['ppid']} is {proxy['parent_comm']}, not dockerd")
            except Exception as e:
                errors.append(f'docker-proxy parent evidence failed: {type(e).__name__}')
        else:
            errors.append(f'no docker-proxy publishes host bolt port {port}')
    else:
        errors.append(f'cannot parse bolt port from {bolt!r}')
    out['host_docker_proxy'] = proxy
    shell = 'echo COMM; cat /proc/1/comm; echo CMDLINE; cat /proc/1/cmdline | tr "\\0" " "; echo; echo MAPS; grep /usr/local/bin/graph-node /proc/1/maps | head -4; echo BINSHA; sha256sum /usr/local/bin/graph-node; echo ENV; tr "\\0" "\\n" < /proc/1/environ | grep -E "^(LOCAL_PATH|GRAPH_BOLT_NODE_ADDRESSES)="; echo TCP; cat /proc/net/tcp; echo FD; for f in /proc/1/fd/*; do target=$(readlink "$f" 2>/dev/null || true); case "$target" in socket:*) echo "$target";; esac; done; echo STORETEST; test -d /data/graph/data/namespaces/default && echo yes || echo no'
    rc, inside, err = _run_text('docker exec ' + container + " sh -c '" + shell + "'", timeout=15)
    if rc != 0:
        errors.append('docker exec provenance failed: ' + err.strip()[:160]); return out
    sections = {}; cur = None
    for line in inside.splitlines():
        if line.strip() in {'COMM','CMDLINE','MAPS','BINSHA','ENV','TCP','FD','STORETEST'}:
            cur = line.strip(); sections[cur] = []
        elif cur:
            sections[cur].append(line)
    cont = {}
    cont['pid1_comm'] = sections.get('COMM', [''])[0].strip()
    cont['pid1_cmdline'] = sections.get('CMDLINE', [''])[0].strip()
    maps_lines = sections.get('MAPS', [])
    cont['graph_node_in_pid1_maps'] = bool(maps_lines)
    cont['mapped_binary_path'] = '/usr/local/bin/graph-node' if maps_lines else None
    cont['mapped_binary_line_count'] = len(maps_lines)
    binsha = sections.get('BINSHA', [''])[0].split()[0] if sections.get('BINSHA') and sections['BINSHA'][0].split() else None
    cont['graph_node_sha256'] = binsha
    envpairs = dict(x.split('=', 1) for x in sections.get('ENV', []) if '=' in x)
    cont['local_path'] = envpairs.get('LOCAL_PATH')
    cont['graph_bolt_node_addresses'] = envpairs.get('GRAPH_BOLT_NODE_ADDRESSES')
    cont['store_namespace_default_present'] = sections.get('STORETEST', ['no'])[0].strip() == 'yes'
    sockets = set()
    for line in sections.get('FD', []):
        m = re.search(r'socket:\[(\d+)\]', line)
        if m: sockets.add(m.group(1))
    listeners = []
    for line in sections.get('TCP', []):
        parts = line.split()
        if len(parts) > 9 and parts[3] == '0A':
            try:
                lport = int(parts[1].rsplit(':', 1)[1], 16); inode = parts[9]
                listeners.append({'port': lport, 'inode': inode, 'owned_by_pid1_fd': inode in sockets})
            except Exception:
                pass
    cont['listening_tcp'] = sorted(listeners, key=lambda x: x['port'])
    if cont['pid1_comm'] != 'graph-node': errors.append(f"container pid1 comm {cont['pid1_comm']} != graph-node")
    if '/usr/local/bin/graph-node' not in cont['pid1_cmdline']: errors.append('container pid1 cmdline is not /usr/local/bin/graph-node')
    if not cont['graph_node_in_pid1_maps']: errors.append('/usr/local/bin/graph-node absent from /proc/1/maps')
    if not binsha: errors.append('graph-node binary sha256 unavailable')
    if cont['local_path'] != '/data': errors.append(f"container LOCAL_PATH {cont['local_path']} != /data")
    bolt_listener = next((x for x in listeners if x['port'] == port), None)
    if not bolt_listener or not bolt_listener['owned_by_pid1_fd']: errors.append(f'container pid1 does not own bolt listener port {port}')
    out['container_graph_node_process'] = cont
    data_mount = next((m for m in mounts if m['destination'] == '/data'), None)
    store = {'expected_host_store': expected_store, 'data_mount': data_mount, 'mounts': mounts}
    if not data_mount:
        errors.append('no Docker bind mount for /data')
    else:
        store['host_store_exists'] = Path(data_mount['source']).exists()
        store['host_store_realpath'] = str(Path(data_mount['source']).resolve())
        store['expected_realpath'] = str(Path(expected_store).resolve())
        store['namespace_default_present'] = (Path(data_mount['source']) / 'graph' / 'data' / 'namespaces' / 'default').is_dir()
        if not data_mount.get('rw'): errors.append('/data mount is not rw')
        if store['host_store_realpath'] != store['expected_realpath']: errors.append(f"/data host source {store['host_store_realpath']} != expected {store['expected_realpath']}")
        if not store['namespace_default_present']: errors.append('host store lacks graph/data/namespaces/default')
    out['store_binding'] = store
    out['status'] = 'PASS' if not errors else 'FAIL'
    return out


def evidence_tuple(ev):
    return (
        ev.get('evidence_id'), ev.get('source_id'), ev.get('source_version'), ev.get('chunk_id'),
        ev.get('quote'), ev.get('start_offset'), ev.get('end_offset'), ev.get('provenance'),
    )


def proof_step_tuple(step):
    return (
        step.get('assertion_id'), step.get('subject_id'), step.get('predicate'), step.get('object_id'),
        step.get('revision'), step.get('status'), tuple(sorted(evidence_tuple(x) for x in step.get('support') or [])),
    )


def canonical_proof_rows(matches):
    rows = {}
    for m in matches or []:
        paths = []
        for path in m.get('proof_paths') or []:
            paths.append(tuple(sorted(proof_step_tuple(step) for step in path.get('steps') or [])))
        rows[m['entity_id']] = tuple(sorted(paths))
    return rows


def canonical_proof_sha(rows):
    return hashlib.sha256(stable_json(rows).encode()).hexdigest()


def proof_counts(rows):
    entities = len(rows); paths = steps = support_rows = 0
    evidence_ids = set(); assertion_ids = set()
    for entity_paths in rows.values():
        paths += len(entity_paths)
        for path in entity_paths:
            steps += len(path)
            for step in path:
                assertion_ids.add(step[0])
                support = step[6]
                support_rows += len(support)
                evidence_ids.update(x[0] for x in support)
    return {'entities': entities, 'paths': paths, 'assertion_steps': steps,
            'unique_assertions': len(assertion_ids), 'support_rows': support_rows,
            'unique_evidence_rows': len(evidence_ids)}


class PipeFactExtractor:
    """Tiny domain-independent deterministic adapter for pipe-delimited benchmark facts."""

    def extract(self, text: str, *, source_id: str) -> ExtractionResult:
        entities = {}
        relations = []
        for line in text.splitlines():
            if not line.startswith('fact|'):
                continue
            parts = line.split('|')
            if len(parts) != 9:
                raise ValueError(f'bad fact line in {source_id}: {line!r}')
            _, st, sk, sn, pred, ot, ok, on, sentence = parts
            start = text.index(sentence)
            end = start + len(sentence)
            entities[(st, sk)] = ExtractedEntity(st, sk, sn)
            entities[(ot, ok)] = ExtractedEntity(ot, ok, on)
            relations.append(ExtractedRelation(
                subject_key=sk, subject_type=st, predicate=pred,
                object_key=ok, object_type=ot,
                quote=sentence, start_offset=start, end_offset=end,
                properties={'benchmark_fact': True},
            ))
        return ExtractionResult(tuple(entities.values()), tuple(relations))


def make_docs():
    """Deterministic scaled synthetic corpus: 50 sources, 532 evidence rows, 512 unique assertions."""
    docs = {}
    for batch in range(50):
        lines = []
        for j in range(4):
            i = batch * 4 + j
            pi = i % 8
            item = f'item-{i:03d}'
            person = f'p{pi:02d}'
            lines.append(f'fact|person|{person}|Person {person}|AUTHORED|item|{item}|Item {i:03d}|{person} authored {item} in fact-row {i}.')
            if i % 2 == 0:
                lines.append(f'fact|person|{person}|Person {person}|REVIEWED|item|{item}|Item {i:03d}|{person} reviewed {item} in fact-row {i}.')
            ci = (i + 1) % 8
            cperson = f'p{ci:02d}'
            lines.append(f'fact|person|{cperson}|Person {cperson}|CURATED|item|{item}|Item {i:03d}|{cperson} curated {item} in fact-row {i}.')
            if i % 17 == 0:
                fi = (i + 2) % 8
                fperson = f'p{fi:02d}'
                lines.append(f'fact|person|{fperson}|Person {fperson}|FLAGGED|item|{item}|Item {i:03d}|{fperson} flagged {item} in fact-row {i}.')
        docs[f'scale-doc-{batch:02d}'] = '\n'.join(lines)
    # Independent evidence support for the first twenty pXX/authored/item facts.
    # These are deliberately distributed across distinct sources so withdrawal can
    # change proof without changing membership until the final evidence row is removed.
    for i in range(20):
        pi = i % 8
        item = f'item-{i:03d}'
        person = f'p{pi:02d}'
        extra = f'fact|person|{person}|Person {person}|AUTHORED|item|{item}|Item {i:03d}|Independent evidence row for {person} authored {item}.'
        sid = f'scale-doc-{i:02d}'
        docs[sid] = docs[sid] + '\n' + extra
    return docs


DOCS = make_docs()

def collection_specs():
    specs = []
    for pi in range(8):
        person = f'person:p{pi:02d}'
        specs.append({'collection_id': f'p{pi:02d}-authored-reviewed-unflagged', 'constraints': [
            {'clause_id': 'authored', 'seed_id': person, 'predicate': 'AUTHORED', 'operator': 'and', 'group': 'main'},
            {'clause_id': 'reviewed', 'seed_id': person, 'predicate': 'REVIEWED', 'operator': 'and', 'group': 'main'},
            {'clause_id': 'not-mallory-flagged', 'seed_id': 'person:mallory', 'predicate': 'FLAGGED', 'operator': 'not', 'group': 'main'},
        ]})
        specs.append({'collection_id': f'p{pi:02d}-curated-control', 'constraints': [
            {'clause_id': 'curated', 'seed_id': person, 'predicate': 'CURATED', 'operator': 'and', 'group': 'main'},
        ]})
    for pi in range(4):
        person = f'person:p{pi:02d}'
        specs.append({'collection_id': f'p{pi:02d}-authored-proof-sensitive', 'constraints': [
            {'clause_id': 'authored', 'seed_id': person, 'predicate': 'AUTHORED', 'operator': 'and', 'group': 'main'},
        ]})
    for pi in range(4):
        person = f'person:new{pi:02d}'
        specs.append({'collection_id': f'new{pi:02d}-authored-empty-winner', 'constraints': [
            {'clause_id': 'authored', 'seed_id': person, 'predicate': 'AUTHORED', 'operator': 'and', 'group': 'main'},
        ]})
    return specs

def proof_compliance(result):
    errors = []
    for m in result['matches']:
        if m.get('unresolved') or m.get('conflicts'):
            errors.append((result['collection_id'], m['entity_id'], 'unresolved/conflict present'))
        if not m.get('coverage', {}).get('complete'):
            errors.append((result['collection_id'], m['entity_id'], 'incomplete coverage'))
        if not m.get('proof_paths'):
            errors.append((result['collection_id'], m['entity_id'], 'missing proof path'))
        for path in m.get('proof_paths') or []:
            for step in path.get('steps') or []:
                support = step.get('support') or []
                if not step.get('assertion_id'):
                    errors.append((result['collection_id'], m['entity_id'], 'missing assertion id'))
                if not support:
                    errors.append((result['collection_id'], m['entity_id'], 'empty support'))
                for ev in support:
                    for field in ('evidence_id', 'source_id', 'source_version', 'quote', 'start_offset', 'end_offset'):
                        if ev.get(field) is None:
                            errors.append((result['collection_id'], m['entity_id'], f'missing evidence {field}'))
                    if isinstance(ev.get('start_offset'), int) and isinstance(ev.get('end_offset'), int) and ev['end_offset'] <= ev['start_offset']:
                        errors.append((result['collection_id'], m['entity_id'], 'invalid evidence offsets'))
    return errors


def complete_proof_fingerprint(result):
    rows = {}
    for m in result['matches']:
        proof = []
        for path in m['proof_paths']:
            for step in path['steps']:
                support = tuple(sorted(
                    (x.get('evidence_id'), x.get('source_id'), x.get('source_version'), x.get('chunk_id'),
                     x.get('quote'), x.get('start_offset'), x.get('end_offset'), x.get('provenance'))
                    for x in step.get('support') or []
                ))
                proof.append((step['assertion_id'], support))
        rows[m['entity_id']] = tuple(sorted(proof))
    return rows


def fingerprint_diff(before, after):
    a = complete_proof_fingerprint(before)
    b = complete_proof_fingerprint(after)
    added = sorted(set(b) - set(a))
    lost = sorted(set(a) - set(b))
    retained = sorted(set(a) & set(b))
    proof_changed = sorted(e for e in retained if a[e] != b[e])
    stable = sorted(e for e in retained if a[e] == b[e])
    return {'added': added, 'lost': lost, 'retained': retained, 'proof_changed': proof_changed, 'stable': stable,
            'before_fingerprint': a, 'after_fingerprint': b}


def summarize_selective_diff(diff):
    return {
        'added': sorted(x['entity_id'] for x in diff['added']),
        'lost': sorted(x['entity_id'] for x in diff['lost']),
        'retained': sorted(x['entity_id'] for x in diff['retained']),
        'proof_changed': sorted(diff['proof_changed']),
        'stable': sorted(diff['stable']),
    }


def diff_matches(selective, manual):
    return summarize_selective_diff(selective) == {k: manual[k] for k in ('added', 'lost', 'retained', 'proof_changed', 'stable')}


async def scan_all_nodes(store, ns, label, page_size=1000):
    rows = []
    skip = 0
    while True:
        page = await store.match_nodes(ns, label, skip=skip, limit=page_size)
        rows.extend(page)
        if len(page) < page_size:
            return rows
        skip += len(page)


async def scan_all_edges(store, ns, page_size=1000):
    rows = []
    skip = 0
    while True:
        page = await store.match_edges(ns, from_label=L_ENTITY, to_label=L_ENTITY, skip=skip, limit=page_size, current_only=True)
        rows.extend(page)
        if len(page) < page_size:
            return rows
        skip += len(page)


async def readback_verify(client, elapsed_write_SECONDS):
    started = time.perf_counter()
    nodes = await scan_all_nodes(client.store, client.ns, L_ENTITY)
    evidence = await scan_all_nodes(client.store, client.ns, L_EVIDENCE)
    edges = await scan_all_edges(client.store, client.ns)
    errors = []
    expected_entities = set()
    expected_relations = set()
    expected_evidence_count = 0
    extractor = PipeFactExtractor()
    source_facts = {}
    for sid, text in DOCS.items():
        got = extractor.extract(text, source_id=sid)
        source_facts[sid] = got
        expected_entities.update((x.entity_type, x.key) for x in got.entities)
        expected_relations.update((r.subject_type, r.subject_key, r.predicate, r.object_type, r.object_key) for r in got.relations)
        expected_evidence_count += len(got.relations)
    if len(nodes) != len(expected_entities):
        errors.append({'kind': 'entity_count', 'got': len(nodes), 'want': len(expected_entities)})
    node_keys = {(n.get('type'), (n.get('id') or '').split(':', 1)[1]) for n in nodes if n.get('id') and ':' in n.get('id')}
    if node_keys != expected_entities:
        errors.append({'kind': 'entity_key_mismatch', 'missing': sorted(expected_entities - node_keys), 'extra': sorted(node_keys - expected_entities)})
    if len(edges) != len(expected_relations):
        errors.append({'kind': 'edge_count', 'got': len(edges), 'want': len(expected_relations)})
    if len(evidence) != expected_evidence_count:
        errors.append({'kind': 'evidence_count', 'got': len(evidence), 'want': expected_evidence_count})
    edge_ids = {e['props']['id'] for e in edges}
    for ev in evidence:
        sid = ev.get('source_id')
        if sid not in DOCS:
            errors.append({'kind': 'unknown_source', 'evidence_id': ev.get('id')})
            continue
        text = DOCS[sid]
        st, en = ev.get('start_offset'), ev.get('end_offset')
        if not isinstance(st, int) or not isinstance(en, int) or text[st:en] != ev.get('quote'):
            errors.append({'kind': 'evidence_quote_slice_mismatch', 'evidence_id': ev.get('id')})
        if ev.get('target_id') not in edge_ids:
            errors.append({'kind': 'evidence_target_missing', 'evidence_id': ev.get('id'), 'target_id': ev.get('target_id')})
    return {
        'seconds': round(time.perf_counter() - started, 3),
        'entities': len(nodes), 'edges': len(edges), 'evidence_rows': len(evidence),
        'expected_entities': len(expected_entities), 'expected_edges': len(expected_relations), 'expected_evidence_rows': expected_evidence_count,
        'errors': errors, 'ok': not errors,
    }


def fact_overlay(overlay_id, fact_id, from_id, pred, to_id, quote):
    return Overlay(overlay_id=overlay_id, added_facts=[{
        'id': fact_id, 'from_id': from_id, 'type': pred, 'to_id': to_id,
        'evidence': [{
            'evidence_id': fact_id + ':evidence', 'source_id': 'benchmark-correction', 'source_version': 'manual:1',
            'chunk_id': None, 'quote': quote, 'start_offset': 0, 'end_offset': len(quote), 'provenance': 'benchmark-correction',
        }],
    }])


def batch_authored_overlay(overlay_id, person_id, first_item, count):
    facts = []
    for n in range(count):
        item_num = first_item + n
        fact_id = f'{overlay_id}:fact-{n}'
        quote = f'{person_id} authored batch item {item_num}.'
        facts.append({
            'id': fact_id, 'from_id': person_id, 'type': 'AUTHORED', 'to_id': f'item:batch-{item_num:03d}',
            'evidence': [{
                'evidence_id': fact_id + ':evidence', 'source_id': 'benchmark-batch-correction', 'source_version': 'manual:1',
                'chunk_id': None, 'quote': quote, 'start_offset': 0, 'end_offset': len(quote), 'provenance': 'benchmark-correction',
            }],
        })
    return Overlay(overlay_id=overlay_id, added_facts=facts)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--namespace', default=NS_DEFAULT)
    ap.add_argument('--bolt', default='bolt://127.0.0.1:7687')
    ap.add_argument('--token-file', default='/home/ubuntu/hydradb-local/auth-token.user')
    ap.add_argument('--out', default=str(OUT / 'sdk-repair-benchmark-report.json'))
    ap.add_argument('--container', default='hydradb-verify')
    ap.add_argument('--expected-store', default='/home/ubuntu/hydradb-local/store')
    args = ap.parse_args()
    token = open(args.token_file).read().strip()
    client = WitnessClient(args.bolt, token, args.namespace)
    extractor = PipeFactExtractor()
    report = {
        'schema_version': 'sdk-repair-benchmark-scale-v1',
        'namespace': args.namespace,
        'sdk_path': __import__('witness').__file__,
        'sdk_provenance': None,
        'backend_provenance': None,
        'docs_sha256': {k: hashlib.sha256(v.encode()).hexdigest() for k, v in DOCS.items()},
        'write_ingest': {}, 'readback': {}, 'baseline': {}, 'scenarios': [], 'negative_results': [],
    }
    report['sdk_provenance'] = sdk_provenance()
    report['backend_provenance'] = backend_provenance(args.bolt, args.container, args.expected_store)
    if report['sdk_provenance']['status'] != 'PASS':
        raise SystemExit('SDK provenance binding failed: ' + json.dumps(report['sdk_provenance']['errors'][:5]))
    if report['backend_provenance']['status'] != 'PASS':
        raise SystemExit('backend provenance binding failed: ' + json.dumps(report['backend_provenance']['errors'][:5]))

    # Real SDK writes, measured separately from readback/evaluation.
    for sid, text in DOCS.items():
        t = time.perf_counter()
        res = await client.ingest_text(text, source_id=sid, extractor=extractor, source_version='sv-1')
        report['write_ingest'][sid] = {'seconds': round(time.perf_counter() - t, 3), 'result': res,
                                       'text_sha256': hashlib.sha256(text.encode()).hexdigest()}
    report['write_ingest']['total_seconds'] = round(sum(x['seconds'] for k, x in report['write_ingest'].items() if isinstance(x, dict)), 3)

    report['readback'] = await readback_verify(client, report['write_ingest']['total_seconds'])
    if not report['readback']['ok']:
        raise SystemExit('readback verification failed: ' + json.dumps(report['readback']['errors'][:3]))

    collections = collection_specs()
    # Baseline execution through SDK; this also seeds the SDK's same-client baseline cache.
    t = time.perf_counter()
    baselines = {}
    baseline_times = {}
    proof_errors = []
    for c in collections:
        t1 = time.perf_counter()
        baselines[c['collection_id']] = await client.execute(c)
        baseline_times[c['collection_id']] = round(time.perf_counter() - t1, 3)
        proof_errors.extend(proof_compliance(baselines[c['collection_id']]))
    report['baseline'] = {
        'total_execute_seconds': round(time.perf_counter() - t, 3),
        'per_collection_seconds': baseline_times,
        'status': {cid: r['status'] for cid, r in baselines.items()},
        'membership': {cid: sorted(fingerprint_result(r)) for cid, r in baselines.items()},
        'proof_errors': proof_errors,
    }
    if proof_errors:
        raise SystemExit('baseline proof completeness failure')

    # Evidence IDs for proof repair scenarios, taken from SDK-visible proof rows.
    alpha_alpha_support = []
    for m in baselines['p00-authored-proof-sensitive']['matches']:
        if m['entity_id'] == 'item:item-000':
            for path in m['proof_paths']:
                for step in path['steps']:
                    if step['predicate'] == 'AUTHORED':
                        alpha_alpha_support.extend(x['evidence_id'] for x in step['support'])
    alpha_alpha_support = sorted(set(alpha_alpha_support))
    if len(alpha_alpha_support) != 2:
        raise SystemExit(f'expected exactly two independent item-000 evidence rows, got {alpha_alpha_support}')

    scenarios = [
        ('negative-exclusion-add', fact_overlay('negative-exclusion-add', 'overlay:mallory-flag-item000', 'person:mallory', 'FLAGGED', 'item:item-000', 'Mallory flagged item-000.')),
        ('single-evidence-withdrawal', Overlay(overlay_id='single-evidence-withdrawal', withdrawn_evidence={alpha_alpha_support[0]})),
        ('all-evidence-withdrawal', Overlay(overlay_id='all-evidence-withdrawal', withdrawn_evidence=set(alpha_alpha_support))),
        ('unseen-winner-add', fact_overlay('unseen-winner-add', 'overlay:new00-authored-item', 'person:new00', 'AUTHORED', 'item:new-item-000', 'new00 authored a new item.')),
        ('batch-winner-add', batch_authored_overlay('batch-winner-add', 'person:new01', 100, 5)),
        ('unrelated-tag-add', fact_overlay('unrelated-tag-add', 'overlay:zz-tagged-item', 'person:zz', 'TAGGED', 'item:zz-item', 'zz tagged an unrelated item.')),
    ]

    for name, overlay in scenarios:
        # Selective SDK impact, measured with internal oracle validation disabled so the timing
        # is the selective path rather than silently including the full validation pass.
        os.environ['WITNESS_ORACLE_VALIDATION'] = '0'
        native0 = client.native_stats()
        t = time.perf_counter()
        selective = await client.impact(collections, overlay)
        selective_seconds = time.perf_counter() - t
        native1 = client.native_stats()

        # Separate full after-state rerun through the public execute path.
        t = time.perf_counter()
        after_full = {}
        per_after = {}
        for c in collections:
            t1 = time.perf_counter()
            after_full[c['collection_id']] = await client.execute(c, overlay)
            per_after[c['collection_id']] = round(time.perf_counter() - t1, 3)
        full_seconds = time.perf_counter() - t

        manual = {cid: fingerprint_diff(baselines[cid], after_full[cid]) for cid in baselines}
        errors = []
        affected_ids = sorted(x['collection_id'] for x in selective['affected'])
        skipped_ids = sorted(selective['skipped_collections'])
        if sorted(affected_ids + skipped_ids) != sorted(baselines):
            errors.append('affected/skipped does not partition collections')
        sel_by_id = {x['collection_id']: x for x in selective['affected']}
        proof_binding = {'affected': {}, 'skipped': {}, 'counts': {
            'affected_compared': 0, 'affected_exact': 0, 'surviving_path_mismatches': 0,
            'skipped_compared': 0, 'skipped_exact': 0, 'skipped_changed': 0,
        }}

        # Strict skipped-unchanged binding: compare complete canonical assertion+evidence
        # proof rows, not merely added/lost/proof_changed ID lists.
        for cid in skipped_ids:
            man = manual[cid]
            before_rows = canonical_proof_rows(baselines[cid]['matches'])
            after_rows = canonical_proof_rows(after_full[cid]['matches'])
            exact = before_rows == after_rows
            proof_binding['counts']['skipped_compared'] += 1
            proof_binding['counts']['skipped_exact'] += int(exact)
            proof_binding['counts']['skipped_changed'] += int(not exact)
            proof_binding['skipped'][cid] = {
                'unchanged_exact': exact,
                'before_sha256': canonical_proof_sha(before_rows),
                'after_sha256': canonical_proof_sha(after_rows),
                'before_counts': proof_counts(before_rows),
                'after_counts': proof_counts(after_rows),
            }
            if not exact:
                errors.append(f'skipped collection complete proof changed: {cid}')
            elif man['added'] or man['lost'] or man['proof_changed']:
                errors.append(f'skipped collection membership diff changed despite exact proof: {cid}')

        # Actual selective surviving_paths binding: compare every returned surviving path
        # against the independent full after-state assertion+evidence tuples. This is the
        # primary comparison; ID-list diff equality is retained only as a secondary check.
        for cid, row in sel_by_id.items():
            proof_binding['counts']['affected_compared'] += 1
            if 'surviving_paths' not in row:
                errors.append(f'selective result lacks surviving_paths: {cid}')
                proof_binding['counts']['surviving_path_mismatches'] += 1
                continue
            selective_rows = canonical_proof_rows(row['surviving_paths'])
            full_rows = canonical_proof_rows(after_full[cid]['matches'])
            exact = selective_rows == full_rows
            proof_binding['counts']['affected_exact'] += int(exact)
            proof_binding['counts']['surviving_path_mismatches'] += int(not exact)
            proof_binding['affected'][cid] = {
                'selective_surviving_equals_full_after_exact': exact,
                'selective_sha256': canonical_proof_sha(selective_rows),
                'full_after_sha256': canonical_proof_sha(full_rows),
                'selective_counts': proof_counts(selective_rows),
                'full_after_counts': proof_counts(full_rows),
            }
            if not exact:
                errors.append(f'selective surviving_paths != full after assertion+evidence tuples: {cid}')
            if not diff_matches(row['difference'], manual[cid]):
                errors.append(f'selective diff mismatch (secondary ID-list check): {cid}')

        # Non-tautological stable consistency: classify stable entities independently from
        # canonical complete proof equality, then compare that classification with manual.
        for cid in baselines:
            before_rows = canonical_proof_rows(baselines[cid]['matches'])
            after_rows = canonical_proof_rows(after_full[cid]['matches'])
            expected_stable = sorted(e for e in sorted(set(before_rows) & set(after_rows)) if before_rows[e] == after_rows[e])
            if sorted(manual[cid]['stable']) != expected_stable:
                errors.append(f'stable classification inconsistent with canonical complete proofs: {cid}')
        proof_errors_after = []
        for r in after_full.values():
            proof_errors_after.extend(proof_compliance(r))
        if proof_errors_after:
            errors.append(f'after-state proof completeness failure count={len(proof_errors_after)} first={proof_errors_after[0]}')

        os.environ['WITNESS_ORACLE_VALIDATION'] = '1'
        oracle_t = time.perf_counter()
        oracle = await client.impact(collections, overlay)
        oracle_seconds = time.perf_counter() - oracle_t
        oracle_clean = bool(oracle['rerun_all_equivalent']) and not oracle['rerun_all_mismatches']
        if not oracle_clean:
            errors.append('SDK oracle validation mismatch')

        report['scenarios'].append({
            'name': name,
            'overlay': {
                'withdrawn_assertions': sorted(overlay.withdrawn_assertions),
                'withdrawn_evidence': sorted(overlay.withdrawn_evidence),
                'withdrawn_sources': sorted(overlay.withdrawn_sources),
                'added_fact_ids': [x['id'] for x in overlay.added_facts],
            },
            'selective': {
                'seconds': round(selective_seconds, 3),
                'affected': affected_ids,
                'skipped': skipped_ids,
                'work_saved': selective['work_saved'],
                'baseline_cache': selective['baseline_cache'],
                'oracle_validation': selective['oracle_validation'],
                'differences': {x['collection_id']: summarize_selective_diff(x['difference']) for x in selective['affected']},
                'stale_errors_if_not_maintained': {x['collection_id']: x['stale_errors_if_not_maintained'] for x in selective['affected']},
                'proof_repair_without_loss': {x['collection_id']: x['proof_repair_without_loss'] for x in selective['affected']},
            },
            'full_rerun': {
                'seconds': round(full_seconds, 3),
                'per_collection_seconds': per_after,
                'manual_diffs': {cid: {k: manual[cid][k] for k in ('added', 'lost', 'retained', 'proof_changed', 'stable')} for cid in manual},
            },
            'comparison': {
                'selective_equals_full_complete_proof': not errors,
                'errors': errors,
                'sdk_oracle_validation_clean': oracle_clean,
                'surviving_paths_binding': proof_binding,
                'oracle_validation_seconds_independent_call': round(oracle_seconds, 3),
                'native_stats_delta': {k: native1.get(k, 0) - native0.get(k, 0) for k in set(native1) | set(native0) if isinstance(native1.get(k, 0), int) and isinstance(native0.get(k, 0), int)},
            },
        })
        print(name, json.dumps(report['scenarios'][-1]['comparison'], sort_keys=True), flush=True)

    report['summary'] = {
        'all_scenarios_exact': all(x['comparison']['selective_equals_full_complete_proof'] and x['comparison']['sdk_oracle_validation_clean'] for x in report['scenarios']),
        'negative_case_covered': any(x['name'] == 'negative-exclusion-add' for x in report['scenarios']),
        'proof_repair_covered': any(x['name'] == 'single-evidence-withdrawal' for x in report['scenarios']),
        'proof_loss_covered': any(x['name'] == 'all-evidence-withdrawal' for x in report['scenarios']),
        'unseen_winner_covered': any(x['name'] == 'unseen-winner-add' for x in report['scenarios']),
        'timing_caveat': 'small SDK/HydraDB harness diagnostic only; not a product performance claim and not comparable to cached QUEST in-memory harness',
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps({'out': str(out), 'summary': report['summary']}, indent=2))

asyncio.run(main())
