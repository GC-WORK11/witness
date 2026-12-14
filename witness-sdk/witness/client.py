"""WitnessClient — public SDK entry point.

One client, one namespace, one store. Ingest text or structured records with
provenance, query typed collections, save them, correct/retract, measure impact
incl. unseen winners and surviving alternatives, undo."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from selfgraph._serde import L_ENTITY, L_EVIDENCE, encode_entity_props, encode_evidence_props, encode_relation_props
from selfgraph.ids import entity_id, evidence_id, relation_id
from selfgraph.models import Evidence
from selfgraph.stores.hydradb import HydraDBStore

from witness.extraction import ExtractionResult, TypedExtractor

def scoped_relation_id(from_id: str, predicate: str, to_id: str, properties: dict | None = None) -> str:
    """Deterministic relation identity. completion_scope is part of the assertion identity:
    'completion of the First Period in X' and 'completion of the Second Period in X' are
    distinct assertions and must never merge into one edge. The scope enters only the id
    derivation input — the stored predicate type is unchanged."""
    scope = (properties or {}).get('completion_scope')
    if scope:
        import re as _re
        norm = _re.sub(r'\s+', ' ', str(scope).strip().lower())
        return relation_id(from_id, predicate + '#scope:' + norm, to_id)
    return relation_id(from_id, predicate, to_id)


from witness.maintenance import (
    Overlay,
    constraint_candidates,
    correction_keys,
    empty_overlay,
    execute_collection,
    maintenance_impact,
    NATIVE_STATS,
)


def _strip_nulls(p: dict) -> dict:
    return {k: v for k, v in p.items() if v is not None}


class WitnessClient:
    """Graph retrieval and incremental answer repair over SelfGraph/HydraDB.

    Args:
        bolt_uri: HydraDB bolt endpoint.
        token: auth token (read from file or secret manager by the caller).
        namespace: isolated graph namespace; start empty, ingest your own data.
    """

    def __init__(self, bolt_uri: str, token: str, namespace: str, database: str = 'default',
                 baseline_cache: bool = True) -> None:
        self.store = HydraDBStore(bolt_uri, auth=('neo4j', token), database=database)
        self.ns = namespace
        self._baseline_cache: dict[str, dict[str, Any]] = {}
        self._cache_enabled = baseline_cache
        self._cache_max_entries = 256
        self._epoch = 0
        self._active_writes = 0

    def invalidate_baselines(self) -> None:
        """Drop cached saved-query baselines. Called automatically on ingest; call it
        yourself if the graph is written outside this client."""
        self._baseline_cache.clear()

    async def _cache_or_none(self) -> dict[str, dict[str, Any]] | None:
        """Baseline cache or None when caching is disabled. Freshness is exact only for
        mutations mediated by this client instance (ingest invalidates synchronously).
        Writes through any other client or path are not detectable through the store —
        no atomic cross-instance revision exists in the HydraDB dialect — so multi-writer
        deployments must construct with baseline_cache=False or accept documented
        staleness; oracle validation (default on) catches stale-cache mismatches."""
        if not self._cache_enabled:
            return None
        return self._baseline_cache

    async def ingest_text(self, text: str, *, source_id: str, extractor: TypedExtractor,
                          source_version: str = 'sv-1') -> dict[str, Any]:
        """Extract typed entities/relations from text and upsert idempotently with provenance.
        Verifies every extraction quote against the input slice before anything is written:
        a quote that does not match text[start_offset:end_offset] is corrupted provenance and
        fails the whole ingest explicitly."""
        result = extractor.extract(text, source_id=source_id)
        for rel in result.relations:
            if rel.start_offset is not None and rel.end_offset is not None:
                actual = text[rel.start_offset:rel.end_offset]
                if rel.quote is not None and actual != rel.quote:
                    raise ValueError(
                        f'extraction quote mismatch for {rel.subject_key} {rel.predicate} {rel.object_key}: '
                        f'quote {rel.quote!r} != input slice {actual!r} at '
                        f'{rel.start_offset}:{rel.end_offset}; refusing to write corrupted provenance')
        return await self.ingest_extraction(result, source_id=source_id, source_version=source_version)

    async def ingest_extraction(self, result: ExtractionResult, *, source_id: str,
                                source_version: str = 'sv-1') -> dict[str, Any]:
        self._epoch += 1  # fencing: any execute overlapping this ingest must not cache
        self._active_writes += 1
        try:
            return await self._ingest_extraction_inner(result, source_id=source_id, source_version=source_version)
        finally:
            self._active_writes -= 1

    async def _ingest_extraction_inner(self, result, *, source_id, source_version):
        now = datetime.now(timezone.utc)
        rows = []
        for ent in result.entities:
            eid = entity_id(ent.entity_type, ent.key)
            rows.append((eid, _strip_nulls(encode_entity_props(
                ns=self.ns, id=eid, type=ent.entity_type, name=ent.name,
                aliases=list(ent.aliases), external_ids={}, properties=dict(ent.properties),
                source_count=1, created_at=now, updated_at=now))))
        rels = []
        rel_count = 0
        evrows = []
        conflicts = []
        invalid = []
        seen_rids: dict[str, dict] = {}
        for rel in result.relations:
            # structural provenance validation: no write may carry empty quotes or broken offsets.
            bad = []
            if rel.quote is None:
                bad.append('missing quote')
            elif not isinstance(rel.quote, str):
                bad.append('quote is not a string')
            elif rel.quote == '':
                bad.append('empty quote')
            if rel.start_offset is None and rel.end_offset is None:
                bad.append('missing offsets')
            elif (rel.start_offset is None) != (rel.end_offset is None):
                bad.append('half-specified offsets')
            elif not isinstance(rel.start_offset, int) or isinstance(rel.start_offset, bool) or not isinstance(rel.end_offset, int) or isinstance(rel.end_offset, bool):
                bad.append('offsets are not integers')
            elif rel.start_offset < 0 or rel.end_offset < 0:
                bad.append('negative offsets')
            elif rel.end_offset < rel.start_offset:
                bad.append('inverted offsets')
            elif rel.end_offset == rel.start_offset:
                bad.append('zero-length span')
            elif isinstance(rel.quote, str) and rel.end_offset - rel.start_offset != len(rel.quote):
                bad.append('incomplete quote: span length does not match quote length')
            if bad:
                invalid.append(f"{rel.subject_key} {rel.predicate} {rel.object_key}: {', '.join(bad)}")
                continue
            _sid = entity_id(rel.subject_type, rel.subject_key)
            _oid = entity_id(rel.object_type, rel.object_key)
            _rid = scoped_relation_id(_sid, rel.predicate, _oid, dict(rel.properties))
            if _rid in seen_rids and seen_rids[_rid] != dict(rel.properties):
                invalid.append(f'{rel.subject_key} {rel.predicate} {rel.object_key}: conflicting duplicate properties in one extraction')
                continue
            seen_rids[_rid] = dict(rel.properties)
        if invalid:
            raise ValueError('invalid extraction provenance; nothing written: ' + '; '.join(invalid[:10]))
        for rel in result.relations:
            sid = entity_id(rel.subject_type, rel.subject_key)
            oid = entity_id(rel.object_type, rel.object_key)
            rid = scoped_relation_id(sid, rel.predicate, oid, dict(rel.properties))
            new_props = dict(rel.properties)
            existing = await self.store.get_current_edge(self.ns, rid)
            if existing is not None:
                import json as _json
                raw = (existing.get('props') or {}).get('properties_json')
                try:
                    stored = _json.loads(raw) if isinstance(raw, str) else (raw or {})
                except Exception:
                    stored = {}
                if stored != new_props:
                    conflicts.append(rid)
                    continue
                # identical re-assertion: edge row already correct, do not rewrite created_at.
                # evidence rows below are deterministic-id upserts, so additive support
                # from a new source_version still lands.
                rel_count += 1
            else:
                rels.append((rel.predicate, sid, oid, _strip_nulls(encode_relation_props(
                    ns=self.ns, id=rid, revision=1, properties=new_props, event_time=None,
                    created_at=now, is_current=True, source_count=1))))
                rel_count += 1
            ev = Evidence(source_id=source_id, source_version=source_version, chunk_id=None,
                          quote=rel.quote, start_offset=rel.start_offset, end_offset=rel.end_offset)
            evi = evidence_id(rid, source_id, source_version, None, rel.quote, rel.start_offset, rel.end_offset)
            evrows.append((evi, _strip_nulls(encode_evidence_props(ns=self.ns, id=evi, target_id=rid, evidence=ev))))
        if conflicts:
            raise ValueError(
                'relation property conflict on re-ingest (no version replacement in this SDK; '
                'correct through overlays or withdraw and re-assert): ' + ', '.join(conflicts[:10]))
        async with self.store.transaction():
            if rows:
                await self.store.upsert_new_nodes(self.ns, L_ENTITY, rows, extra_label='Entity')
            if rels:
                await self.store.create_edges(self.ns, L_ENTITY, L_ENTITY, rels)
            if evrows:
                await self.store.upsert_new_nodes(self.ns, L_EVIDENCE, evrows)
        self.invalidate_baselines()
        return {
            'entities': len(rows), 'relations': rel_count, 'evidence': len(evrows),
            'source_id': source_id, 'source_version': source_version,
        }

    async def ingest_record(self, record: dict[str, Any], *, source_id: str,
                            entity_type: str, key_field: str, name_field: str) -> dict[str, Any]:
        """Structured record upsert (no extraction needed). Entity metadata only: the supplied
        source_id is echoed back for the caller but no versioned, queryable source or evidence
        rows are written — provenance-bearing ingestion is `ingest_text`/`ingest` with real
        source versions and support quotes."""
        self._epoch += 1
        self._active_writes += 1
        try:
            return await self._ingest_record_inner(record, source_id=source_id, entity_type=entity_type,
                                                   key_field=key_field, name_field=name_field)
        finally:
            self._active_writes -= 1

    async def _ingest_record_inner(self, record, *, source_id, entity_type, key_field, name_field):
        now = datetime.now(timezone.utc)
        key = str(record[key_field])
        eid = entity_id(entity_type, key)
        props = {k: v for k, v in record.items() if k not in (key_field, name_field)}
        row = (eid, _strip_nulls(encode_entity_props(
            ns=self.ns, id=eid, type=entity_type, name=str(record[name_field]),
            aliases=[], external_ids={}, properties=props,
            source_count=1, created_at=now, updated_at=now)))
        async with self.store.transaction():
            await self.store.upsert_new_nodes(self.ns, L_ENTITY, [row], extra_label='Entity')
        self.invalidate_baselines()
        return {'entities': 1, 'entity_id': eid, 'source_id': source_id}

    async def execute(self, collection: dict[str, Any], overlay: Overlay | None = None) -> dict[str, Any]:
        """Typed query -> answers with exact paths/quotes."""
        from witness.maintenance import collection_key
        import copy
        epoch_at_start = self._epoch
        writes_active_at_start = self._active_writes > 0
        result = await execute_collection(self.store, self.ns, collection, overlay or empty_overlay())
        if (overlay is None and not writes_active_at_start and self._active_writes == 0
                and epoch_at_start == self._epoch):
            cache = await self._cache_or_none()
            if cache is not None:
                if len(cache) >= self._cache_max_entries:
                    cache.clear()
                cache[collection_key(collection)] = copy.deepcopy(result)
        return result

    async def impact(self, collections: list[dict[str, Any]], overlay: Overlay) -> dict[str, Any]:
        """Correct/retract -> affected saved queries incl. unseen winners, exclusions,
        surviving alternatives; oracle-verified. Undo is the inverse overlay."""
        epoch_at_start = self._epoch
        writes_active_at_start = self._active_writes > 0
        cache = await self._cache_or_none()
        # staged cache commit: maintenance_impact reads pre-seeded entries but its writes land
        # in this operation-local staging dict. they merge into the shared cache only when
        # non-overlap is proven below — a concurrent operation can never observe mid-impact
        # baselines computed across a mutation boundary.
        staging = dict(cache) if cache is not None else None
        report = await maintenance_impact(self.store, self.ns, collections, overlay,
                                          baseline_cache=staging)
        overlapped = (writes_active_at_start or self._active_writes > 0
                      or self._epoch != epoch_at_start)
        if overlapped:
            # reads may span the mutation boundary: the snapshot semantics are void and the
            # caller must re-run after the ingest settles. independent of cache enablement.
            if cache is not None:
                self.invalidate_baselines()
                report['cache_freshness'] = 'invalidated-by-overlapping-ingest'
            else:
                report['cache_freshness'] = 'cache-disabled'
            report['validity'] = 'invalid-reads-span-mutation-boundary'
        else:
            if cache is not None and staging is not None:
                if len(cache) >= self._cache_max_entries:
                    cache.clear()
                for k, v in staging.items():
                    cache.setdefault(k, v)
            report['cache_freshness'] = ('same-client-writes-only' if cache is not None
                                         else 'cache-disabled')
        return report

    def native_stats(self) -> dict[str, Any]:
        return dict(NATIVE_STATS)
