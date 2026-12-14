# Capture provenance — read before citing any capture here

ALL captures in this directory are rendered against a local verification mirror:
**Neo4j Community Edition** (docker witness-neo4j, bolt 127.0.0.1:17687) running the
witness-engine mirror with declared adaptations (see commands-log.md).

They are **UI/UX and interaction-verification evidence only**. They are NOT HydraDB
verification. Neo4j behavior must never be represented as HydraDB behavior.

Runtime-identity-critical verification (the same harness flows, same assertions) runs
against the authoritative HydraDB backend used for release verification (witness-demo-v7):
`python3 v2-demorun.py --base http://<authoritative-host>:8011` — the harness is portable
and backend-agnostic by design; its results artifact records backend_health per run.

Exception: witness-quickstart SDK verification (qs-verify.py) ran against the same Neo4j
container — labeled there as neo4j-community, never as HydraDB.
