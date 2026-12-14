#!/usr/bin/env python3
"""Verify the hydra portable replay receipt against the frozen artifacts in-tree.

Binds the published alpha075-depth1000 hybrid+graph intervention to its actual
HydraDB-execution receipt: the receipt's declared input hash must equal the
graph-off frozen artifact and its output hash must equal the graph-on frozen
artifact, with exactness counts as claimed. Exits non-zero on any divergence.
"""
import json, os, sys, hashlib as _hl

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RECEIPT = os.path.join(ROOT, 'evidence/hydra-replay/hydra-portable-replay-manifest.json')
FROZEN = os.path.join(ROOT, 'benchmark/evidence/hotpotqa-frozen-rankings-v1')

GRAPH_OFF_SHA = 'ee9d828769de8afad48bbf21fef158ddb047b203179d5d89c06269ed489f6524'
GRAPH_ON_SHA = '7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36'

def main():
    errors = []
    import hashlib as _h0
    _rh = _h0.sha256(open(RECEIPT,'rb').read()).hexdigest() if os.path.exists(RECEIPT) else 'missing'
    RECEIPT_PIN = '466b4b913452eb1cce40996239ccf13e9bbcfd37a0af643cc5832c05856f68f9'
    if _rh != RECEIPT_PIN:
        errors.append(f'receipt file sha256 {_rh} != pinned {RECEIPT_PIN} — refusing to verify against unpinned bytes')
    try:
        rec = json.load(open(RECEIPT))
    except Exception as e:
        print(json.dumps({'pass': False, 'errors': [f'receipt unreadable: {e}']}))
        return 1
    inp = (rec.get('input') or {}).get('sha256')
    if inp != GRAPH_OFF_SHA:
        errors.append(f"receipt input {inp} != frozen graph-off {GRAPH_OFF_SHA}")
    out = ((rec.get('full') or {}).get('sha256') or {}).get('rankconsistent_rankings', '')
    if out != GRAPH_ON_SHA:
        errors.append(f"receipt output {out} != frozen graph-on {GRAPH_ON_SHA} (full 64-hex comparison)")
    full = rec.get('full') or {}
    for key, want in [('same_rankings', 5447), ('same_evidence', 5447), ('same_status', 5447), ('mismatches', 0)]:
        if full.get(key) != want:
            errors.append(f"receipt full.{key} = {full.get(key)}, want {want}")
    # frozen artifacts must exist in compressed custody AND decompress to exactly
    # the digests embedded in their filenames (via the frozen_blob helper)
    # pin the four distributed compressed blob byte hashes BEFORE any cache use:
    # a truncated/corrupt .zst must fail even when a correct warm cache exists.
    ZST_PINS = {'alpha075-depth1000-graph-off-final-top100': '90a67ea3826fe517cbfb19987851173a63320fc0f678669c5b84edc478cb23cb', 'alpha075-depth1000-graph-on-final-top100': '21baa0509a4fe23053f4094b9f5cc019403b8d64137df9e1e6755b92cc824178', 'alpha075-depth1000-true-control-pool': '8487b4de08176526ef2c67e56fd0f8205e2c104cc7bc592b748dc4212eb14118', 'dense-cohere-embed-english-v3-dev-top100': 'ebf21ee71ab647e57dbef564914412f25fe81cefbb9f572eb832fd09e2ceb4df'}
    for fn in sorted(os.listdir(FROZEN)) if os.path.isdir(FROZEN) else []:
        if not fn.endswith('.zst'): continue
        for stem, want in ZST_PINS.items():
            if fn.startswith(stem):
                got = _hl.sha256(open(os.path.join(FROZEN, fn),'rb').read()).hexdigest()
                if got != want:
                    errors.append(f'compressed blob {fn[:48]} sha {got[:16]} != pinned distributed bytes {want[:16]}')
    present_stems = {stem for fn in (os.listdir(FROZEN) if os.path.isdir(FROZEN) else []) for stem in ZST_PINS if fn.startswith(stem) and fn.endswith('.zst')}
    if present_stems != set(ZST_PINS):
        errors.append(f'missing compressed blobs for stems {sorted(set(ZST_PINS)-present_stems)}')
    sys.path.insert(0, FROZEN)
    try:
        import frozen_blob
        for sha in (GRAPH_OFF_SHA, GRAPH_ON_SHA):
            hits = [f for f in os.listdir(FROZEN) if sha in f and f.endswith('.zst')] if os.path.isdir(FROZEN) else []
            if not hits:
                errors.append(f'no frozen artifact carrying sha {sha[:16]} in {FROZEN}')
                continue
            plain_name = hits[0][:-4] if hits[0].endswith('.zst') else hits[0]
            rel = os.path.relpath(os.path.join(FROZEN, plain_name), ROOT)
            out_p = frozen_blob.materialize(ROOT, rel, expect=sha)
            got = _hl.sha256(open(out_p,'rb').read()).hexdigest()
            if got != sha:
                errors.append(f'decompressed {hits[0][:40]} sha {got[:16]} != filename digest {sha[:16]}')
    except Exception as e:
        errors.append(f'frozen_blob materialization failed: {e}')
    # per-query parity + evidence artifact custody
    def _sha(p):
        h=_hl.sha256()
        with open(p,'rb') as f:
            for b in iter(lambda:f.read(1<<22),b''):h.update(b)
        return h.hexdigest()
    base=os.path.join(ROOT,'evidence/hydra-replay')
    for fn,want in [('hydra-alpha075d1k-full-parity.jsonl','a8a4af405a9f5ab4cc1223fc1e376f447577471cfb499aec865833fc2850a171'),('hydra-alpha075d1k-full-evidence.jsonl','e9b8108995c834b72067323bbe625de1c835ae6309a50452107c919bc234e7df'),('hydra-alpha075d1k-manifest.json','31f2a0cdeadcec1ea58e2cea98b905ef9c317f488fb162a3ee9151eed1555de4')]:
        fp=os.path.join(base,fn)
        if not os.path.exists(fp):
            errors.append(f'missing {fn}'); continue
        got=_sha(fp)
        if got!=want: errors.append(f'{fn} sha {got[:16]} != pinned {want[:16]}')
    # parity rows: unique ids, zero mismatches of any kind
    pp=os.path.join(base,'hydra-alpha075d1k-full-parity.jsonl')
    if os.path.exists(pp):
        ids=set();bad=0;n=0
        for line in open(pp):
            n+=1;r=json.loads(line)
            ids.add(r.get('query_id') or r.get('qid'))
            if not (r.get('ranking_equal') is True and r.get('evidence_equal') is True and r.get('status_equal') is True): bad+=1
            if r.get('hydra_targets')!=r.get('proxy_targets'): bad+=1
            if r.get('hydra_status')!=r.get('proxy_status'): bad+=1
        if len(ids)!=5447: errors.append(f'parity unique ids {len(ids)} != 5447')
        if n!=5447: errors.append(f'parity row count {n} != 5447')
        if any(not i for i in ids): errors.append('parity rows carry empty query ids')
        if bad: errors.append(f'parity rows carry {bad} nonliteral-True or mismatched fields')
    res = {'pass': not errors, 'errors': errors, 'receipt_sha256_note': 'receipt file itself is sha256 466b4b913452eb1cce40996239ccf13e9bbcfd37a0af643cc5832c05856f68f9 per evidence/hydra-replay/INDEX.md'}
    print(json.dumps(res, indent=1))
    return 0 if not errors else 1

if __name__ == '__main__':
    sys.exit(main())
