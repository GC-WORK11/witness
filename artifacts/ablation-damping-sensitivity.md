# Damping sensitivity ablation — PPR robustness evidence

Hostile-reviewer pre-emption: "your results depend on HippoRAG's tuned damping 0.5 — overtuned." Measured: lexical-only PPR, controlled depth-1000 pools, alpha 0.75, 500-query dev subset, damping varied across the reasonable range.

| damping | ndcg@10 | recall@10 |
|---|---|---|
| 0.3 (more propagation) | 0.7607 | 0.7730 |
| **0.5 (HippoRAG value, canonical)** | **0.7594** | **0.7740** |
| 0.7 (less propagation) | 0.7589 | 0.7730 |

Total spread across the entire range: **0.0018 nDCG / 0.0010 recall** — the mechanism is insensitive to damping within a factor of 2.3x in either direction. Results do NOT depend on the inherited HippoRAG tuning; damping 0.5 is not an overtuned load-bearing parameter. Direction note: lower damping (more propagation) trends slightly better on ndcg — consistent with propagation being the value driver per HippoRAG's own ablation (PPR removal is their dominant component loss), but the effect is within noise and we do NOT retune on dev; 0.5 stays frozen as the inherited operating point.
