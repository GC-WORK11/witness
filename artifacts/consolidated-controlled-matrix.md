# Consolidated controlled evidence matrix — HotpotQA dev full cohort, frozen custody

FINAL full-cohort measurement. 5,447 dev queries, strict harness scorer, byte-identical frozen depth-1000 candidate pools (sha eb2cd322…) across all depth-1000 arms, test split sealed throughout, no qrels in generation. CE = BAAI/bge-reranker-v2-m3 fp16 batch 32 maxlen 512. Significance = paired bootstrap 2000, per-query. Custody sha256 of every generation output in ctrlunion-full-report.json / consolidated-final-numbers.json.

## First-stage matrix (measured)

| arm | ndcg@10 | recall@10 |
|---|---|---|
| dense-only vector RAG | 0.7233 | 0.7297 |
| graphoff hybrid (no intervention) | 0.7507 | 0.7581 |
| graphon augment_v5 | 0.7578 | 0.7774 |
| lexonly-PPR a0.75 (canonical CPU-only) | 0.7659 | 0.7765 |
| **union-PPR a0.75** | **0.7686** | **0.7798** |

First-stage significance: union vs dense +0.0453 ndcg SIG; union vs graphon +0.0107 ndcg SIG (recall +0.0024 ns); union vs lexonly +0.0026/+0.0033 SIG (small real embedding-seed effect); lexonly vs dense +0.0427/+0.0468 SIG SIG.

## Cascade matrix (CE reranked, measured identically)

| arm | ndcg@10 | recall@10 |
|---|---|---|
| dense+CE | 0.8227 | 0.8168 |
| graphoff+CE | 0.8353 | 0.8334 |
| lexonly-PPR+CE | 0.8430 | 0.8437 |
| union-PPR+CE | 0.8453 | 0.8474 |
| **graphon augment_v5+CE** | **0.8480** | **0.8516** |

Cascade significance: union+CE vs graphoff+CE +0.0100/+0.0140 SIG SIG. **union+CE vs graphon+CE −0.0028 CI[−0.0052,−0.0003] SIG LOSS / recall −0.0041 SIG LOSS.** lexonly+CE vs graphon+CE −0.0051/−0.0079 SIG LOSS.

## THE CASCADE INVERSION — the honest headline finding

First-stage and cascade rankings INVERT. PPR reweighting beats augment_v5 first-stage (+0.0107 SIG) but loses to it post-cascade (−0.0028 SIG). Mechanistic interpretation, stated as inference not measurement: CE reranking and PPR reweighting partially duplicate each other — both globally reorder the same candidate pool — so PPR's first-stage advantage is absorbed by CE. augment_v5 does something CE structurally cannot: it inserts NEW coverage-completing documents into the pool (up to 2 coverage-bridge substitutions at slots 9-10). CE can only reorder what it is given; it cannot recover recall the pool lacks. Pool composition (recall) is the binding constraint under cascade, not ranking quality — and augment_v5 attacks pool composition while PPR attacks ranking.

## Answer to the headline question

Does the fused union system beat EVERY measured arm? **First-stage: yes, significantly, at full cohort. Post-cascade: no — graphon+CE remains the strongest measured cascade, and the loss is significant on both metrics.** Both outcomes are published here with identical prominence.

## Ablations (controlled depth-1000)

- Seed type: embedding seeds small-but-real at cohort power (+0.0026/+0.0033 SIG), inert-looking at pilot power — correction published, original preserved.
- Damping 0.3/0.5/0.7: total spread 0.0018 ndcg — not overtuned.
- Alpha 0.75 > 0.9 (+0.0048 SIG) > 0.5 (+0.1456 SIG) — operating point confirmed, dev-exploratory.
- Fusion tax: 682/5447 queries strictly lose to dense-only on ndcg first-stage (12.5%), quantified per-query.
- Complementarity: 560 queries perfect only with lexonly-PPR vs 234 dense-only (2.4x unique-solve ratio); oracle routing headroom only +1.7 points.
- Win taxonomy: entity-intersection multi-constraint queries win big; enumeration/comparison/yes-no queries lose — routable in principle, not routed by design.

## Custody sha256 (generation outputs)

- ctrlunion-full-sweep-a0.75.jsonl: 64abb3b9b948e4e22780941336615cb0432b5e370fd089510bde4688bbad9f69
- ctrlunion-full-ce.jsonl: 8e21958230201fbf65d82b8d1963dff0b7cca422874758bd78a192aae0f31e13
- lexonlyfull-sweep-a0.75.jsonl: ce4c34b749ae578311f6173852ebb45a07b30fb0576a6cd40de59e59e0a2d14f
- lexonlyfull-ce.jsonl: 9836463371701fc3397e4627cdb688e1146881afa66e7186254b8d9ca640b1a0

Consistency controls: both cohort runs restricted to pilot qids reproduce pilot measurements exactly (deterministic pipeline).

## Post-script: seed-type triangle complete (pilot-500 controlled)

emb-only 0.7374/0.7570, lexonly 0.7594/0.7740, union 0.7606/0.7730, dense-only 0.7104/0.7310 — lexical dominates, embedding-only still beats dense, union adds nothing at pilot power and +0.0026 SIG at cohort power. Full analysis in ablation-seedtype-triangle.md.
