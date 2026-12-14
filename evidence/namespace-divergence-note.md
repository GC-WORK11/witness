# Namespace divergence incident note (2026-12-13 15:25 IST)

The demo service (8011) ran with the api.py default namespace witness-demo-v4 — a stale
pre-repair catalog snapshot — while authoritative data lives in witness-demo-v7. Measured
impact: Brad Pitt appeared_in 3 matches (v4) vs 8 (v7); bare-label 'Titanic' resolution empty
(v4) vs correct 3-way ambiguous (v7). The package deployment was never affected (always v7).
C's harness results predating 15:25 IST were against v4 and are being revalidated.
Root cause: environment-dependent default drifted behind the data migration. Fix: default
is now v7 in the engine itself (commit), and the divergence is disclosed here per the honesty
record. Earlier undercounting was a serving defect, never a data defect.
