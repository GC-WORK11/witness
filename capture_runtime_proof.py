#!/usr/bin/env python3
"""Runtime proof for a running packaged Witness instance (corrected version).

Proves, failing unless ALL hold:
  1. exactly the two PIDs recorded in the sidecar's node-pids file are alive
  2. both are bundled ld-linux processes whose cmdline references THIS package's
     hydra/lib/ld-linux + hydra/graph-node
  3. both are children of the python process listening on the API port
  4. the packaged graph-node binary appears in each process's /proc/PID/maps and
     its on-disk sha256 matches the pinned release hash (when release identity present)
  5. each process's environ LOCAL_PATH points at the expected scratch store
     (catalog copy for node one, fc scratch for node two)
  6. each process owns listening sockets at its bolt base port, +1000 and +2000,
     and the two base ports differ by exactly 100
  7. the API health endpoint reports the witness-demo-v7 snapshot

Credentials are never read or emitted. Usage: python3 capture_runtime_proof.py [api_port] [scratch_dir]
"""
import json, os, sys, hashlib, subprocess, re

def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout

PKG = os.path.dirname(os.path.abspath(__file__))
PORT = sys.argv[1] if len(sys.argv) > 1 else '8021'
SCRATCH = sys.argv[2] if len(sys.argv) > 2 else os.environ.get('WITNESS_HYDRA_SCRATCH', '/tmp/hydra-live')
proof = {'failures': [], 'scratch': SCRATCH, 'api_port': int(PORT)}
fail = proof['failures'].append

# 1. node-pids
pidfile = os.path.join(SCRATCH, 'node-pids')
pids = []
if os.path.exists(pidfile):
    pids = [int(l.strip()) for l in open(pidfile) if l.strip().isdigit()]
proof['node_pids'] = pids
if len(pids) != 2:
    fail(f'node-pids must record exactly 2 pids, found {len(pids)}')

# API listener process
ss_out = sh("ss -tlnp 2>/dev/null")
api_lines = [l for l in ss_out.splitlines() if f':{PORT} ' in l and 'LISTEN' in l]
api_pid = None
m = re.search(r'pid=(\d+)', api_lines[0]) if api_lines else None
if m:
    api_pid = int(m.group(1))
proof['api_listener_pid'] = api_pid
if not api_pid:
    fail(f'no python listener found on port {PORT}')

# pinned binary hash
pinned = None
ri = os.path.join(PKG, 'evidence', 'release-identity.json')
if os.path.exists(ri):
    try:
        pinned = json.load(open(ri)).get('graph_node_sha256')
    except Exception:
        pinned = None
if not pinned:
    fail('release-identity.json missing or lacks graph_node_sha256 — cannot prove binary identity')
proof['pinned_graph_node_sha256'] = pinned

nodes = []
bolt_bases = {}
for idx, pid in enumerate(pids):
    entry = {'pid': pid}
    try:
        entry['comm'] = open(f'/proc/{pid}/comm').read().strip()
        if not entry['comm'].startswith('ld-linux'):
            fail(f'pid {pid} comm is {entry["comm"]}, expected ld-linux')
        cmdline = open(f'/proc/{pid}/cmdline').read().replace('\0', ' ')
        entry['cmdline_shape'] = 'ld-linux --library-path <pkg>/hydra/lib <pkg>/hydra/graph-node'
        pkg_ld = os.path.join(PKG, 'hydra', 'lib', 'ld-linux')
        if 'hydra/lib/ld-linux' not in cmdline or 'hydra/graph-node' not in cmdline:
            fail(f'pid {pid} cmdline does not reference packaged hydra bundle')
        if PKG not in cmdline:
            fail(f'pid {pid} cmdline does not reference THIS package extraction ({PKG})')
        # parentage
        stat = open(f'/proc/{pid}/stat').read().split()
        ppid = int(stat[3])
        entry['ppid'] = ppid
        if api_pid and ppid != api_pid:
            fail(f'pid {pid} parent {ppid} is not the API listener pid {api_pid}')
        # maps must reference the packaged graph-node binary
        maps = open(f'/proc/{pid}/maps').read()
        gn_path = os.path.join(PKG, 'hydra', 'graph-node')
        real_gn = os.path.realpath(gn_path)
        mapped = gn_path in maps or real_gn in maps
        entry['graph_node_in_maps'] = mapped
        if not mapped:
            fail(f'packaged graph-node not in /proc/{pid}/maps')
        if os.path.exists(real_gn):
            h = hashlib.sha256(open(real_gn, 'rb').read()).hexdigest()
            entry['graph_node_sha256'] = h
            if pinned and h != pinned:
                fail(f'graph-node hash {h[:16]} != pinned {pinned[:16]}')
        else:
            fail(f'packaged graph-node binary missing at {real_gn}')
        # environ store paths
        env = open(f'/proc/{pid}/environ').read().split('\0')
        lp = next((e.split('=', 1)[1] for e in env if e.startswith('LOCAL_PATH=')), None)
        bolt = next((e.split('=', 1)[1] for e in env if e.startswith('GRAPH_BOLT_ADDR=')), None)
        entry['local_path'] = lp
        entry['bolt_addr'] = bolt
        expected = os.path.join(SCRATCH, 'store') if idx == 0 else os.path.join(SCRATCH, 'fc', 'store')
        # symlink-safe comparison: the scratch path itself may be a symlink (mktemp isolation),
        # so compare canonical real paths, never literal strings.
        if lp is None or os.path.realpath(lp) != os.path.realpath(expected):
            fail(f'pid {pid} LOCAL_PATH {lp} != expected {expected}')
        if bolt:
            bolt_bases[pid] = int(bolt.rsplit(':', 1)[1])
        else:
            fail(f'pid {pid} has no GRAPH_BOLT_ADDR in environ')
        if not lp:
            fail(f'pid {pid} has no LOCAL_PATH in environ')
    except FileNotFoundError:
        fail(f'pid {pid} not alive')
        entry['dead'] = True
    # listening sockets owned by this pid
    owned = [int(m2.group(1)) for m2 in re.finditer(r'127\.0\.0\.1:(\d+)\s', ss_out) if f'pid={pid}' in ss_out]
    pid_lines = [l for l in ss_out.splitlines() if f'pid={pid}' in l and 'LISTEN' in l]
    ports = sorted(int(re.search(r'127\.0\.0\.1:(\d+)', l).group(1)) for l in pid_lines)
    entry['listening_ports'] = ports
    if pid in bolt_bases:
        base = bolt_bases[pid]
        expected_ports = {base, base + 1000, base + 2000}
        if not expected_ports.issubset(set(ports)):
            fail(f'pid {pid} missing expected listeners {sorted(expected_ports - set(ports))}')
    nodes.append(entry)
proof['nodes'] = nodes

if len(set(pids)) != 2:
    fail(f'node pids not two distinct processes: {pids}')
stores = [n.get('local_path') for n in nodes if n.get('local_path')]
if len(set(stores)) != 2:
    fail(f'node stores not two distinct paths: {stores}')
if len(bolt_bases) == 2:
    bases = sorted(bolt_bases.values())
    proof['bolt_base_ports'] = bases
    if bases[1] - bases[0] != 100:
        fail(f'bolt base ports differ by {bases[1]-bases[0]}, expected exactly 100')
    if len(set(bases)) != 2:
        fail('bolt base ports not distinct')
else:
    fail(f'expected bolt base evidence for both nodes, got {len(bolt_bases)}')

# health round-trip
try:
    import urllib.request
    with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/v1/health', timeout=15) as r:
        health = json.loads(r.read())
    proof['health'] = health
    if health.get('snapshot_id') != 'witness-demo-v7':
        fail(f'unexpected snapshot_id {health.get("snapshot_id")}')
    if health.get('status') != 'ok':
        fail(f'health status is {health.get("status")}, expected ok')
    if health.get('engine') != 'hydradb-selfgraph':
        fail(f'health engine is {health.get("engine")}, expected hydradb-selfgraph')
except Exception as e:
    fail(f'health check failed: {e}')

# write-read proof: the fc scratch store must actually accept and serve writes.
# exercises the same bolt port the prerequisites ingestion path uses.
try:
    fc_base = max(bolt_bases.values()) if bolt_bases else None
    if fc_base is None:
        fail('no fc bolt base available for write-read proof')
    else:
        import glob as _g
        token_candidates = sorted(_g.glob(os.path.join(SCRATCH, 'fc', 'auth-token')))
        if not token_candidates:
            fail('fc auth token file missing — cannot attempt write-read proof')
        else:
            # write-read proof through the engine's own production write path: a clinical
            # study ingest writes to the fc store and the registry read-back proves the write
            # service end-to-end. raw bolt/selfgraph probes test dialects the engine never uses.
            import urllib.request as _uw
            def _post(path, body, timeout=60):
                rq = _uw.Request(f'http://127.0.0.1:{PORT}' + path, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
                try:
                    with _uw.urlopen(rq, timeout=timeout) as r:
                        return json.loads(r.read())
                except Exception as ex:
                    return {'transport_error': str(ex)[:100]}
            # diff exact-SHA assertion: the API's diff responses must bind the regenerated
            # packaged store byte identity EXACTLY — not just the health namespace. any drift
            # (stale evidence copy, wrong store, r22 remnant) is a hard failure.
            try:
                ident_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'evidence', 'release-identity.json')
                with open(ident_path) as _f:
                    _ident = json.load(_f)
                manifest_sha = _ident.get('snapshot_manifest_sha256') or ''
                if not manifest_sha:
                    fail('release-identity.json carries no snapshot_manifest_sha256 — cannot bind diff identity')
                else:
                    q = {'clauses':[{'seed_id':'person:david-fincher','predicate':'DIRECTED'}]}
                    diffresp = _post('/v1/query/diff', {'base': q, 'changed': q}, timeout=60)
                    got = str(diffresp.get('previous_snapshot') or (diffresp.get('difference') or {}).get('previous_snapshot') or '')
                    # full equality, never substring: the reference must be exactly
                    # 'published:witness-demo-v7:snapshot-bytes-sha256:' + the packaged manifest sha.
                    expected_full = f'published:witness-demo-v7:snapshot-bytes-sha256:{manifest_sha}'
                    # both root and evidence copies of the identity must carry the same manifest sha —
                    # a stale evidence copy silently overriding the root is how the r22 regression happened.
                    root_ident_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'release-identity.json')
                    # both identity files must exist, be byte-identical, and carry a valid full
                    # 64-hex sha — a missing or divergent copy is a failure, never silently passed.
                    if not os.path.exists(root_ident_path):
                        fail(f'root release-identity.json missing at {root_ident_path}')
                    with open(root_ident_path, 'rb') as _rb1, open(ident_path, 'rb') as _rb2:
                        if _rb1.read() != _rb2.read():
                            fail('root and evidence release-identity.json are not byte-identical')
                    with open(root_ident_path) as _f2:
                        root_sha = (json.load(_f2).get('snapshot_manifest_sha256') or '')
                    import re as _re0
                    if root_sha != manifest_sha or not _re0.fullmatch(r'[0-9a-f]{64}', manifest_sha):
                        fail(f'identity sha invalid or divergent: root={root_sha[:40]} evidence={manifest_sha[:40]}')
                    # independent recompute: digest the actual hydra store bytes with the bundled
                    # snapshot_identity implementation and require exact agreement with both the
                    # packaged pin and the live API reference.
                    import subprocess as _sp
                    store_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hydra', 'store')
                    recomputed = ''
                    si = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'snapshot_identity.py')
                    if os.path.exists(si) and os.path.isdir(store_dir):
                        try:
                            out = _sp.run([sys.executable, si, 'hydra/store', '--no-per-file'], capture_output=True, text=True, timeout=300, cwd=os.path.dirname(os.path.abspath(__file__)))
                            import re as _re2
                            m = _re2.search(r'"manifest_sha256"\s*:\s*"([0-9a-f]{64})"', out.stdout or '')
                            recomputed = m.group(1) if m else ''
                        except Exception:
                            recomputed = ''
                    # recomputation is REQUIRED, not optional: a missing helper, unreadable store
                    # or failed subprocess means the identity cannot be independently verified.
                    if not os.path.exists(si):
                        fail(f'snapshot_identity.py missing at {si} — independent recompute impossible')
                    if not os.path.isdir(store_dir):
                        fail(f'live store dir missing at {store_dir} — independent recompute impossible')
                    if not recomputed:
                        fail('snapshot_identity recompute produced no manifest sha — independent verification failed')
                    # recompute must come from the pkg hydra/store master copy the evidence pins,
                    # and agree exactly with both the pin and the live API reference.
                    exact_ok = (got == expected_full) and (recomputed == manifest_sha)
                    if not exact_ok:
                        fail(f'diff snapshot identity mismatch: api={got[:100]} expected={expected_full[:100]} recomputed={recomputed[:40] or "unavailable"}')
                    # nonempty successful base/changed: a diff over two errored or empty sides
                    # proves nothing about snapshot binding.
                    for side in ('base', 'changed'):
                        sd = diffresp.get(side) or {}
                        if sd.get('status') != 'ok':
                            fail(f'diff {side} side not ok: status={sd.get("status")} — snapshot binding unproven')
                        if not (sd.get('matches') or sd.get('matches_full')):
                            fail(f'diff {side} side returned no matches — snapshot binding probe is vacuous')
                    if not (diffresp.get('base') or {}).get('matches'):
                        fail('diff base returned no matches — snapshot identity probe is vacuous')
                    proof['diff_snapshot_exact'] = {'api': got, 'expected': expected_full, 'recomputed': recomputed, 'exact': exact_ok}
            except SystemExit:
                raise
            except Exception as ex:
                fail(f'diff exact-snapshot assertion errored: {ex}')
            cold_id = 'NCT00000145'   # distinct from the browser harness warm id (NCT00000102)
            first = _post('/v1/firstcall/prerequisites', {'nct_id': cold_id}, timeout=120)
            st1 = first.get('status') if isinstance(first, dict) else None
            fresh1 = (first.get('registry_freshness') or {}) if isinstance(first, dict) else {}
            if st1 not in ('ok', 'empty', 'ingested'):
                fail(f'fc cold-write proof: first call for cold id {cold_id} returned status {st1} instead of a fresh ingest ({str(first)[:120]})')
            elif fresh1.get('live_fetch_performed') is not True and st1 != 'ingested':
                fail(f'fc cold-write proof: cold id {cold_id} did not perform a live registry fetch — cannot prove a true cold write (freshness={str(fresh1)[:100]})')
            else:
                title1 = first.get('study_title')
                # strict: the readback comparison must bind non-empty identity — both ids, the
                # title, and a non-empty stored source-version/content digest. two empty dicts
                # comparing equal proves nothing (empty rights/provenance is legal for trials
                # with no detected prerequisite clause), so absence is a failure, never a pass.
                prov1 = first.get('rights_by_source') or first.get('provenance') or {}
                ver1 = json.dumps(prov1, sort_keys=True)
                digest1 = first.get('source_version') or first.get('content_digest') or (first.get('registry_freshness') or {}).get('source_version')
                if not title1 or not str(title1).strip():
                    fail(f'fc cold-write proof: first call for {cold_id} returned no study title — cannot bind identity')
                second = _post('/v1/firstcall/prerequisites', {'nct_id': cold_id}, timeout=60)
                st2 = second.get('status') if isinstance(second, dict) else None
                title2 = second.get('study_title')
                prov2 = second.get('rights_by_source') or second.get('provenance') or {}
                ver2 = json.dumps(prov2, sort_keys=True)
                digest2 = second.get('source_version') or second.get('content_digest') or (second.get('registry_freshness') or {}).get('source_version')
                fresh2 = (second.get('registry_freshness') or {}) if isinstance(second, dict) else {}
                # both actual IDs required, no fallback: a missing id key is a mismatch,
                # never a tacit pass, and the first response identity is bound exactly as the second.
                id_match = (first.get('nct_id') == cold_id) and (second.get('nct_id') == cold_id)
                readback_exact = (title1 == title2) and (ver1 == ver2) and id_match and st2 in ('ok', 'empty', 'known')
                if not digest1 or not digest2:
                    fail(f'fc cold-write proof: missing stored source-version/content digest (first={bool(digest1)} second={bool(digest2)}) — empty provenance cannot certify a readback')
                elif digest1 != digest2:
                    fail(f'fc cold-write proof: source-version/content digest changed between write and readback ({str(digest1)[:40]} vs {str(digest2)[:40]})')
                elif not readback_exact:
                    fail(f'fc cold-write readback not exact: title {title1!r} vs {title2!r}, version match={ver1 == ver2}, id_match={id_match}, status2={st2}')
                else:
                    if fresh1.get('live_fetch_performed') is not True:
                        fail(f"fc cold-write proof: first live_fetch_performed is not strictly true ({fresh1.get('live_fetch_performed')!r})")
                    if fresh2.get('live_fetch_performed') is not False:
                        fail(f"fc cold-write proof: second live_fetch_performed is not strictly false ({fresh2.get('live_fetch_performed')!r}) — a re-fetch on readback means the write did not persist")
                    cached_now = True
                    proof['fc_write_read'] = {
                        'verdict': 'pass',
                        'semantics': 'true cold absent -> live-fetched ingest -> exact readback, same id/title/version',
                        'cold_id': cold_id,
                        'first_status': st1, 'first_live_fetch': fresh1.get('live_fetch_performed'),
                        'second_status': st2, 'second_live_fetch': fresh2.get('live_fetch_performed'),
                        'second_served_from_write': cached_now,
                        'title': title1,
                        # both actual stored content-bound version values, not just the equality verdict
                        'first_source_version': digest1,
                        'second_source_version': digest2,
                        'source_versions_equal': digest1 == digest2,
                        'distinct_from_harness_warm_id': True,
                    }
except Exception as e:
    fail(f'fc write-read proof error: {str(e)[:140]}')

proof['status'] = 'FAIL' if proof['failures'] else 'PASS'
out = os.path.join(PKG, 'runtime-proof.json')
json.dump(proof, open(out, 'w'), indent=1)
print(f"runtime proof: {proof['status']} -> {out}")
if proof['failures']:
    print('failures:'); [print(' -', f) for f in proof['failures']]
sys.exit(1 if proof['failures'] else 0)
