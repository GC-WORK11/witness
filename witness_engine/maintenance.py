"""Compatibility shim: the canonical implementation lives in the witness package (witness-sdk).
This module re-exports it so existing imports keep working; no parallel logic."""
from witness.maintenance import (  # noqa: F401
    Constraint,
    MaintenanceError,
    NATIVE_STATS,
    Overlay,
    batched_evidence,
    compare_results,
    constraint_candidates,
    correction_keys,
    empty_overlay,
    evidence_for,
    execute_collection,
    fingerprint_result,
    maintenance_impact,
    match_all_edges,
    match_all_nodes,
    touched_assertions,
)
