from __future__ import annotations

import hashlib
import os
import json
import re
import time
import unicodedata
import zipfile
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from selfgraph import ParsedDocument
from selfgraph._serde import L_ENTITY, L_EVIDENCE
from selfgraph.ids import entity_id, relation_id
from selfgraph.stores.hydradb import HydraDBStore

from .extractors import FilmCreditExtractor
from .maintenance import Overlay, batched_evidence, compare_results, constraint_candidates, empty_overlay, execute_collection, maintenance_impact, match_all_edges, match_all_nodes
from witness.client import scoped_relation_id

TOKEN_PATH = Path(os.environ.get('WITNESS_HYDRADB_TOKEN_FILE', '/home/ubuntu/witness-chain/hydradb-preflight/auth-token'))
HYDRADB_URI = os.environ.get('WITNESS_HYDRADB_URI', 'bolt://127.0.0.1:17687')
DATABASE = 'default'
NAMESPACE = os.environ.get('WITNESS_GRAPH_NAMESPACE', 'witness-demo-v7')  # v7 is the repaired authoritative catalog; v4 was a stale pre-repair snapshot
RUNS_PATH = Path(os.environ.get('WITNESS_RUNS_PATH', os.path.join(os.environ.get('WITNESS_HYDRA_SCRATCH', '/tmp/hydra-live'), 'api-runs.jsonl')))

def load_snapshot_id(ns):
    # packaged builds ship evidence/release-identity.json with the byte-content snapshot hash
    here = Path(__file__).resolve()
    for cand in (here.parent.parent / 'evidence' / 'release-identity.json',
                 here.parent.parent.parent / 'evidence' / 'release-identity.json'):
        try:
            ri = json.loads(cand.read_text())
            h = ri.get('snapshot_manifest_sha256')
            if h:
                return f'published:{ns}:snapshot-bytes-sha256:{h}'
        except Exception:
            pass
    legacy = os.environ.get('WITNESS_SNAPSHOT_ARTIFACT')
    if legacy:
        try:
            art = json.loads(Path(legacy).read_text())
            return art['snapshot_id']
        except Exception:
            pass
    return f'published:{ns}:unverified-export'

SNAPSHOT_BASE = load_snapshot_id(NAMESPACE)
QUEST_ARCHIVE = Path('/home/ubuntu/witness-chain/data/quest/documents.zip')
ROLE_MAP = {
    'directed': 'DIRECTED', 'directed_by': 'DIRECTED', 'director': 'DIRECTED',
    'wrote': 'WROTE', 'written': 'WROTE', 'written_by': 'WROTE', 'writer': 'WROTE', 'screenplay': 'WROTE',
    'produced': 'PRODUCED', 'produced_by': 'PRODUCED', 'producer': 'PRODUCED',
    'appeared': 'APPEARED_IN', 'appeared_in': 'APPEARED_IN', 'stars': 'APPEARED_IN', 'starred': 'APPEARED_IN',
    'cast': 'APPEARED_IN', 'cast_member': 'APPEARED_IN', 'actor': 'APPEARED_IN', 'starring': 'APPEARED_IN', 'acted': 'APPEARED_IN',
    # generic personal-list criteria: attribute -[SATISFIED_BY]-> item (same seed-centric shape
    # as person -[WROTE]-> film; the attribute is the seed, satisfying items are candidates)
    'satisfied_by': 'SATISFIED_BY', 'satisfies': 'SATISFIED_BY', 'met_by': 'SATISFIED_BY',
}
KIND_MAP = {'film': 'Film', 'movie': 'Film', 'person': 'Person', 'actor': 'Person', 'director': 'Person', 'writer': 'Person', 'item': 'Item', 'attribute': 'Attribute'}

def invisible_format_char(c):
    cp = ord(c)
    # Unicode format/control/surrogate/separator characters are invisible input identity.
    # Reject them before ASCII-only normalization can erase them and falsely promote a
    # different byte string to an exact match. Zs is whitespace except ordinary ASCII space;
    # Zl/Zp are line/paragraph separators; Mn CGJ and blank/filler codepoints below are
    # invisible or blank despite not being Cf/Zs.
    return (unicodedata.category(c) in {'Cf', 'Cc', 'Cs', 'Zl', 'Zp'}
            or (unicodedata.category(c) == 'Zs' and c != ' ')
            or cp == 0x034F
            or cp in {0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800}
            or 0xFE00 <= cp <= 0xFE0F
            or 0xE0000 <= cp <= 0xE0FFF)

def _load_catalog_meta():
    # DOC_INDEX/DOC_TITLES are derived from the packaged passages file itself — never
    # hardcoded — so the served catalog exactly matches the packaged inventory.
    here = Path(__file__).resolve()
    for cand in (here.parent / 'data' / 'catalog-passages.jsonl',
                 here.parent.parent / 'data' / 'catalog-passages.jsonl'):
        if cand.exists():
            idx_map, titles = {}, {}
            with cand.open() as f:
                for line in f:
                    try:
                        row = json.loads(line)
                        i = int(row['idx'])
                        idx_map[f'catalog-quest-{i}'] = i
                        titles[i] = row.get('title')
                    except Exception:
                        pass
            return idx_map, titles
    return {}, {}


DOC_INDEX, DOC_TITLES = _load_catalog_meta()


class QueryRequest(BaseModel):
    schema_version: str = 'ic-006'
    request_id: str | None = None
    namespace: str = 'film'
    mode: str = 'live'
    raw_input: str | None = None
    seeds: list[dict[str, Any]] = Field(default_factory=list)
    clauses: list[dict[str, Any]] = Field(default_factory=list)
    bounds: dict[str, Any] = Field(default_factory=lambda: {'max_results': 32, 'max_hops': 2, 'timeout_ms': 5000})
    snapshot_id: str | None = None
    overlay: dict[str, Any] | None = None
    collection_id: str | None = None


class DiffRequest(BaseModel):
    schema_version: str = 'ic-006'
    request_id: str | None = None
    base: QueryRequest
    changed: QueryRequest
    compose_answer: bool = False
    composer_context: dict[str, Any] | None = None



DOC_TEXT_CACHE = {}

def load_doc_text(idx):
    if idx in DOC_TEXT_CACHE:
        return DOC_TEXT_CACHE[idx]
    # packaged builds ship exact version-matched passages for the supported catalog at
    # api/data/catalog-passages.jsonl (one json object per line: {"idx":..., "title":..., "text":...})
    here = Path(__file__).resolve()
    for cand in (here.parent / 'data' / 'catalog-passages.jsonl',
                 here.parent.parent / 'data' / 'catalog-passages.jsonl'):
        if cand.exists():
            if str(idx) not in getattr(load_doc_text, '_plines', {}):
                plines = {}
                with cand.open() as f:
                    for line in f:
                        try:
                            row = json.loads(line)
                            plines[str(row['idx'])] = row
                        except Exception:
                            pass
                load_doc_text._plines = plines
            row = load_doc_text._plines.get(str(idx))
            if row is not None:
                DOC_TEXT_CACHE[idx] = row['text']
                return row['text']
            return None
    legacy = os.environ.get('WITNESS_QUEST_ARCHIVE')
    if legacy and os.path.exists(legacy):
        obj = None
        with zipfile.ZipFile(legacy) as zf:
            with zf.open('tmp/documents.jsonl') as f:
                for i, line in enumerate(f):
                    if i == idx:
                        obj = json.loads(line)
                        break
                    if i > idx:
                        return None
        if obj is not None:
            DOC_TEXT_CACHE[idx] = obj['text']
            return obj['text']
    return None


CREDENTIAL_RE = r'(?i)(api[_-]?key\s*[:=]|secret[_-]?key\s*[:=]|secret\s*[:=]|password\s*[:=]|bearer\s+[a-z0-9._\-]{20,})'


def apply_scoped_edits(text, edits):
    spans = []
    for j, ed in enumerate(edits):
        try:
            st = int(ed.get('start_offset')); en = int(ed.get('end_offset'))
        except (TypeError, ValueError):
            return None, f'edits[{j}] offsets must be integers'
        rep = ed.get('replacement')
        if not isinstance(rep, str):
            return None, f'edits[{j}] replacement must be a string'
        if not (0 <= st <= en <= len(text)):
            return None, f'edits[{j}] out of range'
        spans.append((st, en, rep))
    spans.sort()
    for a, b in zip(spans, spans[1:]):
        if a[1] > b[0]:
            return None, 'overlapping_edits'
    out = []
    pos = 0
    for st, en, rep in spans:
        out.append(text[pos:st]); out.append(rep); pos = en
    out.append(text[pos:])
    return ''.join(out), None


def error(code: str, message: str, retryable_hint: bool = False):
    return {'code': code, 'message': message, 'retryable_hint': retryable_hint}


def _attribution_title_for(meta, fallback):
    """Attribution title derives from the persisted origin type, never assumed:
    live Wikipedia fetches credit Wikipedia contributors; first-party studio fetches
    credit the studio page itself; anything else falls back to the bare title/id."""
    origin = (meta or {}).get('origin', '')
    title = (meta or {}).get('title') or fallback or ''
    if origin == 'first-party-studio-fetch':
        return title
    if origin == 'live-wikipedia-fetch' or not origin:
        return ('Wikipedia contributors — ' + title) if title else title
    return title


def rights_for(source_id: str, source_version: str | None = None):
    if source_id == 'visitor-supplied' or source_id.startswith('visitor') or str(source_version or '').startswith('overlay:'):
        return {'rights': {
            'license': None, 'license_url': None, 'attribution_title': 'visitor-supplied sandbox text',
            'attribution_url': None, 'attribution_required': False, 'modified': True,
            'modification_note': 'ephemeral visitor input; not licensed corpus evidence',
        }}
    if source_id.startswith('clinicaltrials-gov-'):
        nct = source_id.replace('clinicaltrials-gov-', '').upper()
        return {'rights': {
            'license': None, 'license_url': 'https://clinicaltrials.gov/about-site/terms-conditions',
            'attribution_title': f'ClinicalTrials.gov record {nct}',
            'attribution_url': f'https://clinicaltrials.gov/study/{nct}',
            'attribution_required': True, 'modified': True,
            'modification_note': 'eligibility criteria excerpted verbatim from the live registry record; registry terms govern',
        }}
    idx = DOC_INDEX.get(source_id)
    if idx is not None:
        title = DOC_TITLES.get(idx)
        return {'rights': {
            'license': 'CC BY-SA 4.0',
            'license_url': 'https://creativecommons.org/licenses/by-sa/4.0/',
            'attribution_title': title,
            'attribution_url': ('https://en.wikipedia.org/wiki/' + title.replace(' ', '_')) if title else None,
            'attribution_required': True,
            'modified': True,
            'modification_note': 'excerpted and lightly normalized from the source article',
            'source_url': 'https://github.com/informagi/QUEST',
            'locator': f'tmp/documents.jsonl#{idx}',
        }}
    # live-fetched ingested sources: attribution is verified from the persisted origin record,
    # never the uncertain fallback — the canonical article link is the whole point of ingestion.
    _ing = _load_ingested_sources().get(source_id)
    if _ing is not None:
        _bound = _ing.get('source_version')
        if not (_bound and source_version and source_version == _bound):
            # version mismatch — not the fetched Wikipedia text (e.g. an edited re-ingest or
            # visitor overlay under the same source id). never attribute to Wikipedia.
            return {'rights': {
                'license': None, 'license_url': None,
                'attribution_title': source_id,
                'attribution_url': None,
                'attribution_required': None,
                'modified': None,
                'modification_note': 'source id matches a live-ingested article but the evidence version differs from the fetched text; license terms unverified for this version — no attribution is made',
                'provenance_uncertain': True,
            }}
        return {'rights': {
            'license': _ing.get('license'), 'license_url': _ing.get('license_url'),
            'attribution_title': _attribution_title_for(_ing, source_id),
            'attribution_url': _ing.get('article_url'),
            'attribution_required': True, 'modified': True,
            'modification_note': 'plaintext extract of the live article fetched at ' + str(_ing.get('fetched_at')) + '; formatting and non-text content removed',
        }}
    # unknown or first-party provenance: never fabricate a license. the 20thcenturystudios
    # first-party catalog source and any unrecognized source carry honest bounds only.
    return {'rights': {
        'license': None, 'license_url': None,
        'attribution_title': source_id,
        'attribution_url': None,
        'attribution_required': None,
        'modified': None,
        'modification_note': 'provenance recorded by ingestion but license terms unverified; no license claim is made — check the source before redistribution',
        'provenance_uncertain': True,
    }}


def response_rights(matches):
    out = {}
    for match in matches:
        for path in match['proof_paths']:
            for step in path['steps']:
                for ev in step['support']:
                    sid = ev['source_id']
                    if sid is not None and ev.get('provenance') == 'catalog':
                        out[f"{sid}/{ev['source_version']}"] = rights_for(sid, ev['source_version'])['rights']
    return out


def collect_rights(node, out=None):
    if out is None:
        out = {}
    if isinstance(node, dict):
        if node.get('provenance') == 'catalog' and node.get('source_id') and node.get('source_version'):
            key = f"{node['source_id']}/{node['source_version']}"
            out[key] = rights_for(node['source_id'], node['source_version'])['rights']
        for v in node.values():
            collect_rights(v, out)
    elif isinstance(node, list):
        for v in node:
            collect_rights(v, out)
    return out






def _load_ingested_sources():
    """Map of source_id -> origin metadata for live-fetched ingested sources, if persisted."""
    out = {}
    try:
        import pathlib as _pl
        src_dir = _pl.Path(os.environ.get('WITNESS_HYDRA_SCRATCH', '/tmp/hydra-live')) / 'ingested-sources'
        if src_dir.is_dir():
            for f in src_dir.glob('*.json'):
                try:
                    d = json.loads(f.read_text())
                    if d.get('source_id'):
                        out[d['source_id']] = d
                except Exception:
                    pass
    except Exception:
        pass
    return out


def _retag_live_provenance(payload, ingested=None):
    """IC-006-compatible provenance correction: evidence drawn from live-fetched ingested
    sources is not catalog data. provenance becomes 'visitor-supplied' (the user-ingested
    enum value the client accepts) and the true origin travels in a separate additive
    `origin` object carrying the canonical article link and whole-source offset basis.
    Walks query/diff/credits proof surfaces in place; returns the same object."""
    if ingested is None:
        ingested = _load_ingested_sources()
    if not ingested:
        return payload

    def fix_rows(rows):
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            sid = row.get('source_id')
            meta = ingested.get(sid) if sid else None
            if meta is None:
                continue
            rsv = row.get('source_version')
            if rsv is not None and str(rsv).startswith('overlay:'):
                continue  # overlays are visitor content, never live-fetch provenance
            bound_sv = meta.get('source_version')
            if not (bound_sv and rsv and rsv == bound_sv):
                continue  # positive attribution requires both versions present and equal
            if row.get('provenance') == 'visitor-supplied':
                continue  # already visitor-supplied rows (incl overlays) are never rewritten
            row['provenance'] = 'visitor-supplied'
            row['origin'] = {
                'type': meta.get('origin', 'live-wikipedia-fetch'),
                'article_url': meta.get('article_url'),
                'fetched_at': meta.get('fetched_at'),
                'offset_basis': meta.get('offset_basis', 'whole-source'),
                'license': meta.get('license'),
                'license_url': meta.get('license_url'),
                'attribution_title': _attribution_title_for(meta, sid),
            }

    def walk(obj):
        if isinstance(obj, dict):
            # proof steps carry provenance at top level; support rows too
            if 'provenance' in obj and 'source_id' in obj:
                fix_rows([obj])
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)

    walk(payload)
    return payload


def _steps_of(result):
    # full proof surface of one query response: the UNSLICED matches (matches_full — the display
    # slice would hide every assertion beyond rank 64, producing the null decisive_assertions
    # chain reproduced) plus negative_hits, where exclusion blocker relations live.
    matches = result.get('matches_full') or result.get('matches') or []
    for match in matches:
        for path in match.get('proof_paths', []):
            for step in path.get('steps', []):
                yield step
    nh = result.get('negative_hits') or {}
    if isinstance(nh, dict):
        for rows in nh.values():
            for step in (rows or []):
                if isinstance(step, dict) and step.get('assertion_id'):
                    yield step


def assertion_index(*results):
    idx = {}
    for result in results:
        for step in _steps_of(result):
            if step['assertion_id'] not in idx:
                idx[step['assertion_id']] = {
                    'assertion_id': step['assertion_id'],
                    'subject_id': step.get('subject_id'),
                    'predicate': step.get('predicate'),
                    'object_id': step.get('object_id'),
                    'status': step.get('status', 'current'),
                    'revision': step.get('revision', 1),
                    'invalidated_at': step.get('invalidated_at'),
                    'invalidated_by': step.get('invalidated_by'),
                    'support': step.get('support', []),
                }
    return idx


def enrich_difference(difference, base, changed):
    # side-specific resolution: assertions are indexed per side over the FULL proof surface.
    # lost rows resolve against the base side (that is where their proof lived), added rows
    # against the changed side, retained rows against the changed side with the base-side support
    # attached as original_support whenever the two versions differ — merging base-first would
    # silently present stale pre-edit support as current.
    idx_base = assertion_index(base)
    idx_changed = assertion_index(changed)
    missing = {'assertion_id': None, 'subject_id': None, 'predicate': None, 'object_id': None, 'status': 'current', 'revision': 1, 'invalidated_at': None, 'invalidated_by': None, 'support': []}

    def resolve(a, primary, secondary):
        if not isinstance(a, str):
            return a
        hit = primary.get(a) or secondary.get(a)
        if hit is None:
            row = dict(missing)
            row['assertion_id'] = a
            return row
        return hit

    out = dict(difference)
    side_map = {'added': (idx_changed, idx_base), 'lost': (idx_base, idx_changed), 'retained': (idx_changed, idx_base)}
    for key in ('added', 'lost', 'retained'):
        primary, secondary = side_map[key]
        rows = []
        for row in out.get(key, []):
            row = dict(row)
            resolved = []
            for a in row.get('decisive_assertions', []):
                r = resolve(a, primary, secondary)
                if key == 'retained' and isinstance(a, str):
                    base_hit = idx_base.get(a)
                    if base_hit is not None and r is not base_hit:
                        bs = json.dumps(base_hit.get('support') or [], sort_keys=True)
                        cs = json.dumps(r.get('support') or [], sort_keys=True)
                        if bs != cs:
                            r = dict(r)
                            r['original_support'] = base_hit.get('support') or []
                resolved.append(r)
            row['decisive_assertions'] = resolved
            rows.append(row)
        out[key] = rows
    out['decisive_assertions'] = [resolve(a, idx_changed, idx_base) if isinstance(a, str) else a for a in out.get('decisive_assertions', [])]
    out['unresolved'] = out.get('unresolved', [])
    return out


def saved_collections():
    qt = entity_id('Person', 'Quentin Tarantino')
    bp = entity_id('Person', 'Brad Pitt')
    mv = entity_id('Person', 'Mervyn LeRoy')
    po = entity_id('Person', 'Paul Osborn')
    pm = entity_id('Person', 'Penny Marshall')
    md = entity_id('Person', 'Madonna')
    nobody = entity_id('Person', 'Not A Real Person')
    return [
        {'collection_id': 'recut-tarantino-pitt-directed', 'title': 'Tarantino directed + Pitt appears', 'constraints': [
            {'clause_id': 'seed_a', 'seed_id': qt, 'predicate': 'DIRECTED', 'operator': 'and', 'group': 'paired'},
            {'clause_id': 'seed_b', 'seed_id': bp, 'predicate': 'APPEARED_IN', 'operator': 'and', 'group': 'paired'},
        ]},
        {'collection_id': 'recut-tarantino-pitt-wrote', 'title': 'Tarantino wrote + Pitt appears', 'constraints': [
            {'clause_id': 'seed_a', 'seed_id': qt, 'predicate': 'WROTE', 'operator': 'and', 'group': 'paired'},
            {'clause_id': 'seed_b', 'seed_id': bp, 'predicate': 'APPEARED_IN', 'operator': 'and', 'group': 'paired'},
        ]},
        {'collection_id': 'madame-directed-written', 'title': 'Mervyn LeRoy directed + Paul Osborn wrote', 'constraints': [
            {'clause_id': 'directed', 'seed_id': mv, 'predicate': 'DIRECTED', 'operator': 'and', 'group': 'main'},
            {'clause_id': 'written', 'seed_id': po, 'predicate': 'WROTE', 'operator': 'and', 'group': 'main'},
        ]},
        {'collection_id': 'league-directed-not-madonna', 'title': 'Penny Marshall directed, not Madonna directed', 'constraints': [
            {'clause_id': 'directed', 'seed_id': pm, 'predicate': 'DIRECTED', 'operator': 'and', 'group': 'main'},
            {'clause_id': 'not-directed', 'seed_id': md, 'predicate': 'DIRECTED', 'operator': 'not', 'group': 'main'},
        ]},
        {'collection_id': 'previously-empty', 'title': 'Previously empty visitor credit monitor', 'constraints': [
            {'clause_id': 'directed', 'seed_id': nobody, 'predicate': 'DIRECTED', 'operator': 'and', 'group': 'main'},
        ]},
    ]


COMPLETION_RE = re.compile(
    r'completed\s+(?:the\s+)?(?:lead-in\s+)?[^.\n*]{0,160}?((?<![0-9A-Za-z])NCT\d{8})(?![0-9A-Za-z])|completion\s+of\s+[^.\n*]{0,160}?((?<![0-9A-Za-z])NCT\d{8})(?![0-9A-Za-z])',
    re.I,
)

def _completion_scope_from_quote(quote: str):
    # per-support scope derivation: when multiple scoped completion assertions merge into one
    # graph edge (relation identity is the bare triple), each evidence row's quote is still the
    # verbatim assertion — the scope must be derived from the quote itself, never from merged
    # edge properties. mirrors the extractor's span logic exactly.
    import re as _re
    if not quote:
        return None
    m = COMPLETION_RE.search(quote)
    if not m:
        return None
    span = _re.sub(r'NCT\d{8}\s*\)?\s*$', '', m.group(0)).strip()
    span = _re.sub(r'^completed\s+', '', span, flags=_re.I)
    span = _re.sub(r'^completion\s+of\s+', '', span, flags=_re.I)
    span = _re.sub(r'\s*\(NCT\s*=?\s*$', '', span, flags=_re.I)
    span = _re.sub(r'\s*\(\s*$', '', span).strip()
    span = _re.sub(r'\s+in\s+(?:the\s+)?(?:parent|earlier|prior|index)\s+(?:study|trial)\s*$', '', span, flags=_re.I)
    scope = span.strip(' .') or None
    if scope and _re.fullmatch(r'(?:the\s+)?(?:parent|earlier|prior|index)\s+(?:study|trial)|the\s+study|the\s+trial', scope, flags=_re.I):
        scope = None
    return scope

def resolve_entity(store, ns, label: str, kind: str | None):
    etype = KIND_MAP.get((kind or 'person').lower(), 'Person')
    return entity_id(etype, label)


async def request_collection(store, ns, req: QueryRequest, overlay=None, fc_store=None):
    if req.collection_id:
        for coll in saved_collections():
            if coll['collection_id'] == req.collection_id:
                return coll, []
        raise HTTPException(404, 'unknown collection_id')
    ambiguity = []
    constraints = []
    seed_by_label = {x.get('label'): x for x in req.seeds}
    for i, clause in enumerate(req.clauses):
        label = clause.get('seed') or clause.get('seed_id') or clause.get('label')
        kind = clause.get('kind') or (seed_by_label.get(label) or {}).get('kind')
        seed_id = clause.get('seed_id') or resolve_entity(store, ns, label, kind)
        ent = await store.get_node(ns, L_ENTITY, seed_id)
        if ent is None and fc_store is not None:
            try:
                # scratch-resident seeds: user-ingested entities exist only on the scratch
                # store; they must resolve exactly like catalog entities for queries to join.
                ent = await fc_store.get_node(ns, L_ENTITY, seed_id)
            except Exception:
                pass
        if ent is None and overlay is not None and clause.get('seed_id'):
            # sandbox overlay-resident entities never exist in the catalog store by design
            # (salted keys, never persisted); their existence is established by the overlay itself.
            in_overlay = any(
                f.get('from_id') == seed_id or f.get('to_id') == seed_id
                for f in overlay.added_facts
            )
            if in_overlay:
                ent = {'id': seed_id, 'overlay_resident': True}
        if ent is None:
            ambiguity.append({
                'clause_id': clause.get('clause_id', f'c{i+1}'),
                'kind': 'missing_fact',
                'question': f'No catalog entity exactly matches {label}.',
                'choices': [],
                'allows_uncertain': True,
            })
            continue
        role = clause.get('role') or clause.get('predicate')
        pred = ROLE_MAP.get(str(role).lower(), str(role).upper() if role else None)
        if pred not in {'DIRECTED', 'WROTE', 'PRODUCED', 'APPEARED_IN', 'SATISFIED_BY'}:
            ambiguity.append({
                'clause_id': clause.get('clause_id', f'c{i+1}'),
                'kind': 'relation',
                'question': f'Unsupported relationship {role}.',
                'choices': [{'choice_id': r, 'label': r, 'entity_id': None, 'disambiguating_facts': [], 'consequence': {'set_role': r}} for r in sorted(ROLE_MAP)],
                'allows_uncertain': True,
            })
            continue
        constraints.append({
            'clause_id': clause.get('clause_id', f'c{i+1}'),
            'seed_id': seed_id,
            'predicate': pred,
            'operator': clause.get('operator', 'and'),
            'group': clause.get('group', 'main'),
        })
    return {'collection_id': req.collection_id or 'request', 'constraints': constraints}, ambiguity


def overlay_error(message):
    return error('overlay_invalid', message, False)


async def build_overlay(obj: dict[str, Any] | None, store=None, ns=None):
    if obj is not None and not isinstance(obj, dict):
        return empty_overlay(), [overlay_error('overlay must be an object')]
    if not obj:
        return empty_overlay(), []
    overlay = Overlay(overlay_id=obj.get('overlay_id') or f'overlay-{uuid4().hex[:12]}')
    # a replacement whose text extracts zero edges still mutates the hypothetical graph
    # (the original source rows are replaced) — overlay_applied must reflect the request's
    # operations, never the extraction yield.
    overlay.had_operations = bool(obj.get('withdraw_assertions') or obj.get('withdraw_evidence') or obj.get('withdraw_sources') or obj.get('added_facts') or obj.get('replace_sources'))
    errors = []
    for rid in obj.get('withdraw_assertions', []):
        overlay.withdrawn_assertions.add(rid)
    for eid in obj.get('withdraw_evidence', []):
        overlay.withdrawn_evidence.add(eid)
    for sid in obj.get('withdraw_sources', []):
        overlay.withdrawn_sources.add(sid)
    for fact in obj.get('added_facts', []):
        overlay.added_facts.append(fact)
    extractor = FilmCreditExtractor()
    allowed_keys = {'overlay_id', 'withdraw_assertions', 'withdraw_evidence', 'withdraw_sources', 'added_facts', 'replace_sources'}
    for bad in sorted(set(obj) - allowed_keys):
        errors.append(overlay_error(f'unsupported overlay key: {bad}'))
    if errors:
        return overlay, errors
    for i, item in enumerate(obj.get('replace_sources', [])):
        sid = item.get('source_id')
        text = item.get('normalized_text', '')
        edits = item.get('edits')
        if edits is not None:
            # scoped server-side challenge: server loads canonical text, verifies exact pin, applies span edits
            idx = DOC_INDEX.get(sid)
            if idx is None:
                errors.append(overlay_error(f'replace_sources[{i}] unknown_source'))
                continue
            canon = load_doc_text(idx)
            if canon is None:
                errors.append(overlay_error(f'replace_sources[{i}] source text unavailable'))
                continue
            pe = item.get('pinned_evidence') or {}
            ps, pe_, pq = pe.get('start_offset'), pe.get('end_offset'), pe.get('quote')
            if not item.get('pinned_source_version'):
                errors.append(overlay_error(f'replace_sources[{i}] missing pinned_source_version: scoped challenges require the exact current source version'))
                continue
            if not pe.get('evidence_id'):
                errors.append(overlay_error(f'replace_sources[{i}] missing pinned_evidence.evidence_id: scoped challenges require the exact displayed evidence identity'))
                continue
            if not (isinstance(ps, int) and isinstance(pe_, int) and isinstance(pq, str) and 0 <= ps < pe_ <= len(canon) and canon[ps:pe_] == pq):
                errors.append(overlay_error(f'replace_sources[{i}] evidence_mismatch: pinned evidence does not verify exactly against the canonical source'))
                continue
            if store is not None and pe.get('evidence_id'):
                try:
                    found = await store.match_nodes(ns or NAMESPACE, L_EVIDENCE, equals={'source_id': sid, 'start_offset': ps, 'end_offset': pe_}, limit=5)
                except Exception:
                    found = []
                found = [f for f in found if f.get('id') == pe['evidence_id'] and f.get('quote') == pq]
                if not found:
                    errors.append(overlay_error(f'replace_sources[{i}] evidence_mismatch: pinned evidence id is not in the catalog'))
                    continue
                cat_sv = found[0].get('source_version')
                if cat_sv and item['pinned_source_version'] != cat_sv:
                    errors.append({'code': 'stale_source_version', 'message': f'pinned version differs from current catalog version {cat_sv}', 'retryable_hint': True})
                    continue
            redacted = any(re.search(CREDENTIAL_RE, str(ed.get('replacement', ''))) for ed in edits)
            if redacted:
                errors.append(overlay_error(f'replace_sources[{i}] edit replacement failed the redaction screen'))
                continue
            corrected, cerr = apply_scoped_edits(canon, edits)
            if corrected is None:
                errors.append(overlay_error(f'replace_sources[{i}] {cerr}'))
                continue
            item = dict(item, normalized_text=corrected)
            text = corrected
        if not sid or not isinstance(text, str):
            errors.append(overlay_error(f'replace_sources[{i}] needs source_id and normalized_text'))
            continue
        cap = 200000 if edits is not None else 20000
        if len(text) > cap:
            errors.append(overlay_error('replacement text exceeds the overlay size bound'))
            continue
        if edits is None and re.search(CREDENTIAL_RE, text):
            errors.append(overlay_error('replacement text failed the redaction screen'))
            continue
        overlay.withdrawn_sources.add(sid)
        # the replacement is a NEW VERSION of the same source document: it must bind to the
        # same film entity. the cataloged title (not the source id) is the extraction target;
        # an explicit caller title may override it, the bare source id never binds correctly.
        doc_title = item.get('title') or DOC_TITLES.get(DOC_INDEX.get(sid)) or None
        if doc_title is None:
            errors.append(overlay_error(f'replace_sources[{i}] source has no resolvable catalog title'))
            continue
        # content-bound version identity: the same overlay_id with different normalized text
        # is a DIFFERENT version of the source — version equality must imply byte equality.
        overlay_version = 'overlay:' + overlay.overlay_id + ':' + sid + ':' + hashlib.blake2b(text.encode('utf-8'), digest_size=8).hexdigest()
        extracted = await extractor.extract(ParsedDocument(text=text, media_type='text/plain', metadata={
            'title': doc_title, 'extractor_source_id': sid,
        }))
        for rel in extracted.relations:
            data = rel.model_dump(mode='json')
            evidence = []
            for j, ev in enumerate(data.get('evidence', [])):
                evidence.append({
                    'evidence_id': 'overlay:' + hashlib.blake2b(json.dumps([overlay.overlay_id, sid, i, j, data['from_entity'], data['type'], data['to_entity'], ev], sort_keys=True).encode(), digest_size=10).hexdigest(),
                    'source_id': sid,
                    'source_version': overlay_version,
                    'chunk_id': ev.get('chunk_id'),
                    'quote': ev.get('quote'),
                    'start_offset': ev.get('start_offset'),
                    'end_offset': ev.get('end_offset'),
                    'provenance': 'visitor-supplied',
                })
            if not evidence:
                evidence.append({'evidence_id': f'overlay:{overlay.overlay_id}:{sid}:{i}:source', 'source_id': sid, 'source_version': overlay_version, 'chunk_id': None, 'quote': None, 'start_offset': None, 'end_offset': None, 'provenance': 'visitor-supplied'})
            overlay.added_facts.append({
                'id': scoped_relation_id(data['from_entity'], data['type'], data['to_entity'], data.get('properties') or {}),
                'from_id': data['from_entity'], 'type': data['type'], 'to_id': data['to_entity'],
                'evidence': evidence,
            })
    return overlay, errors


def result_response(req: QueryRequest, result, ambiguity, overlay: Overlay, started, errors=None):
    total_ms = round((time.perf_counter() - started) * 1000, 3)
    timeout = int((req.bounds or {}).get('timeout_ms') or 5000)
    status = 'failed' if errors else ('clarify' if ambiguity else result['status'])
    if total_ms > timeout and not errors:
        status = 'partial'
    cand = sum((g or {}).get('candidate_count', 0) for g in (result.get('group_debug') or {}).values())
    # ic-003 coverage contract, honest semantics: the universe is the candidate pool the
    # engine actually retrieved and weighed (never len(DOC_INDEX) — the catalog size says
    # nothing about one query's search). per-clause counts are the pre-intersection pools;
    # candidate_count is the shared survivors count; exclusions and scratch failures are
    # explicit, never folded into a silently-complete total.
    clause_counts = {}
    for g in (result.get('group_debug') or {}).values():
        clause_counts.update((g or {}).get('clause_candidate_counts') or {})
    unverified = [] if total_ms <= timeout else ['engine work deadline expired']
    complete = total_ms <= timeout
    if result.get('scratch_incomplete'):
        complete = False
        unverified = unverified + ['scratch store unreadable: user-ingested evidence and exclusions possibly missing']
    universe = sum(clause_counts.values()) or cand
    coverage = {'examined': universe, 'total': universe, 'candidates_examined': universe, 'matches_examined': len(result['matches']),
                'clause_candidate_counts': clause_counts,
                'shared_candidates': cand, 'exclusions_applied': len(result.get('negative_hits') or {}),
                'units': 'clause-candidate-instances', 'complete': complete, 'unverified_conditions': unverified}
    run = {
        'run_id': 'run-' + uuid4().hex,
        'system_id': 'witness-hydradb-structured-v0',
        'data_fingerprint': NAMESPACE,
        'model_fingerprint': 'none-structured-deterministic',
        # privacy: raw input text, predicate content and entity ids of personal/sandbox data are
        # never persisted to disk — digests preserve diagnostic comparability without storing
        # name-bearing identifiers. disclosed in the UI copy next to local-save language.
        'query_plan': {'schema_version': 'ic-006',
                       'raw_input_sha256': hashlib.sha256((req.raw_input or '').encode()).hexdigest()[:16] if req.raw_input else None,
                       'raw_input_chars': len(req.raw_input or ''),
                       'clause_count': len(result.get('constraints') or []), 'mode': req.mode},
        'predictions': ['sha256:' + hashlib.sha256(m['entity_id'].encode()).hexdigest()[:16] for m in result['matches']],
        'warnings': [], 'errors': errors or [], 'retries': 0,
        'timing': {'total_ms': total_ms, 'parse_ms': None, 'retrieval_ms': result.get('timing_ms'), 'graph_ms': result.get('timing_ms'), 'reader_ms': None},
        'resource_ledger': {'incremental_spend_usd': 0, 'neural_inference': False},
        'created_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }
    try:
        RUNS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with RUNS_PATH.open('a') as f:
            f.write(json.dumps(run) + '\n')
    except Exception:
        pass  # run logging is diagnostic only; a readonly or missing path never fails a query
    return {
        'schema_version': 'ic-006',
        'request_id': req.request_id or run['run_id'],
        'status': status,
        'snapshot_id': req.snapshot_id or NAMESPACE,
        'plan': {'collection_id': result['collection_id'], 'constraints': result.get('constraints', [])},
        'matches': result['matches'][: max(0, int((req.bounds or {}).get('max_results') or 32))],
        'match_count_total': len(result['matches']),
        'negative_hits': {k: v for k, v in (result.get('negative_hits') or {}).items()},
        'cross_store': result.get('cross_store'),
        'scratch_incomplete': bool(result.get('scratch_incomplete')),
        'display_note': 'matches sliced to display bound; match_count_total is the full result-set size',
        'ambiguity': ambiguity,
        'warnings': [],
        'errors': errors or [],
        'timing': run['timing'],
        'coverage': coverage,
        'rights_by_source': response_rights(result['matches']),
        # overlay_applied derives from actual operations, never the caller-chosen id —
        # the literal id 'empty' is an internal sentinel and must not neutralize real edits.
        'overlay_applied': bool(overlay and (getattr(overlay, 'user_ops_present', None) if getattr(overlay, 'user_ops_present', None) is not None else (getattr(overlay, 'had_operations', False) or overlay.withdrawn_assertions or overlay.withdrawn_evidence or overlay.withdrawn_sources or overlay.added_facts))),
        'overlay_id': overlay.overlay_id if overlay else None,
        'engine_ops': result.get('engine_ops'),
        'run_id': run['run_id'],
    }


async def query_impl(store, req: QueryRequest, fc_store=None):
    started = time.perf_counter()
    if req.mode == 'sandbox' and not req.overlay:
        errors = [overlay_error('sandbox mode requires overlay')]
        coll, ambiguity = {'collection_id': req.collection_id or 'request', 'constraints': []}, []
        result = {'collection_id': coll['collection_id'], 'status': 'empty', 'matches': [], 'dependencies': [], 'timing_ms': 0}
        return result_response(req, result, ambiguity, empty_overlay(), started, errors)
    overlay, overlay_errors = await build_overlay(req.overlay if req.mode == 'sandbox' else None, store=store)
    if overlay_errors:
        result = {'collection_id': req.collection_id or 'request', 'status': 'empty', 'matches': [], 'dependencies': [], 'timing_ms': 0}
        return result_response(req, result, [], overlay, started, overlay_errors)
    collection, ambiguity = await request_collection(store, NAMESPACE, req, overlay=overlay, fc_store=fc_store)
    if ambiguity:
        result = {'collection_id': collection['collection_id'], 'status': 'empty', 'matches': [], 'dependencies': [], 'timing_ms': 0, 'constraints': collection['constraints']}
        return result_response(req, result, ambiguity, overlay, started)
    from witness.maintenance import NATIVE_STATS as _NS
    ops_before = dict(_NS)
    # cross-store correctness: scratch facts are harvested into the overlay BEFORE the single
    # constraint evaluation, so a split positive (constraint A evidenced in catalog, constraint B
    # in scratch, same item) intersects correctly — unioning two independent result sets can never
    # produce it. exclusions, withdrawals and proof shapes then obey one semantics. a scratch
    # read failure degrades coverage honestly instead of silently answering from catalog alone.
    scratch_incomplete = False
    # user-op snapshot BEFORE harvest: scratch harvesting appends corpus facts into
    # overlay.added_facts, so reading added_facts afterwards cannot distinguish a real
    # user edit from corpus unification. overlay_applied must reflect the request only.
    overlay.user_ops_present = bool(overlay and (getattr(overlay, 'had_operations', False) or overlay.withdrawn_assertions or overlay.withdrawn_evidence or overlay.withdrawn_sources or overlay.added_facts))
    ustore = fc_store
    if ustore is not None:
        try:
            harvested = 0
            harvest_mark = len(overlay.added_facts)  # rollback point: a partial harvest must never persist
            # in-place merge rollback ledger: (fact_obj, evidence_copy_or_None). appending scratch
            # evidence to a PRE-EXISTING overlay fact mutates it outside added_facts[mark:], so
            # del added_facts[mark:] alone cannot undo it — the original list must be restored.
            merge_restore = []
            by_id = {f.get('id'): f for f in overlay.added_facts}
            seen_fact_ids = set(by_id)
            for cons in collection['constraints']:
                pred = cons.get('predicate')
                sid = cons.get('seed_id')
                if not pred or not sid:
                    continue
                rows = await match_all_edges(
                    ustore, NAMESPACE, from_label=L_ENTITY, to_label=L_ENTITY,
                    type=pred, from_id=sid, current_only=True)
                if not rows:
                    continue
                evmap = await batched_evidence(ustore, NAMESPACE, [r['props']['id'] for r in rows], overlay)
                for row in rows:
                    rid = row['props']['id']
                    if rid in seen_fact_ids:
                        # same assertion present in both overlay and scratch: merge the scratch
                        # evidence rows in rather than dropping them — support must not silently
                        # shrink because one store already knew the relation.
                        existing = by_id.get(rid)
                        if existing is not None:
                            if 'evidence' in existing:
                                merge_restore.append((existing, list(existing['evidence'])))
                            else:
                                merge_restore.append((existing, None))
                            evmap2 = await batched_evidence(ustore, NAMESPACE, [rid], overlay)
                            have = {e.get('evidence_id') for e in (existing.get('evidence') or [])}
                            for ev in evmap2.get(rid, []):
                                eid = ev.get('evidence_id') or ev.get('id')
                                if eid and eid not in have and ev.get('quote'):
                                    existing.setdefault('evidence', []).append({
                                        'evidence_id': eid, 'source_id': ev.get('source_id'),
                                        'source_version': ev.get('source_version'), 'chunk_id': ev.get('chunk_id'),
                                        'quote': ev.get('quote'), 'start_offset': ev.get('start_offset'),
                                        'end_offset': ev.get('end_offset'), 'provenance': ev.get('provenance', 'user-ingested')})
                                    existing['_scratch_evidence_merged'] = True
                                    harvested += 1
                        continue
                    evs = []
                    for ev in evmap.get(rid, []):
                        evs.append({
                            'evidence_id': ev.get('evidence_id') or ev.get('id'),
                            'source_id': ev.get('source_id'), 'source_version': ev.get('source_version'),
                            'chunk_id': ev.get('chunk_id'),
                            'quote': ev.get('quote'), 'start_offset': ev.get('start_offset'), 'end_offset': ev.get('end_offset'),
                            'provenance': ev.get('provenance', 'user-ingested'),
                        })
                    evs = [e for e in evs if e.get('evidence_id') and e.get('source_id') and e.get('quote')]
                    if not evs:
                        continue
                    overlay.added_facts.append({
                        'id': rid, 'from_id': row['props'].get('from_id') or sid, 'type': pred,
                        'to_id': row['to_id'], 'evidence': evs, 'scratch_harvested': True,
                    })
                    seen_fact_ids.add(rid)
                    harvested += 1
            result = await execute_collection(store, NAMESPACE, collection, overlay)
            import hashlib as _hx
            def _scratch_ref_rows(f):
                if f.get('scratch_harvested'):
                    return f.get('evidence') or []
                if f.get('_scratch_evidence_merged'):
                    # only the scratch-contributed rows: provenance user-ingested rows that came
                    # from the scratch store merge, never the caller-supplied citation bytes.
                    return [e for e in (f.get('evidence') or []) if e.get('provenance') == 'user-ingested']
                return []
            _refs = sorted(
                f.get('id', '') + '|' + ','.join(sorted(
                    (ev.get('evidence_id') or '') + '@' + (ev.get('source_id') or '') + ':' + (ev.get('source_version') or '')
                    for ev in _scratch_ref_rows(f)))
                for f in overlay.added_facts if f.get('scratch_harvested') or f.get('_scratch_evidence_merged'))
            result['cross_store'] = {'scratch_facts_harvested': harvested,
                                     'scratch_participated': bool(harvested or _refs),
                                     'scratch_input_digest': _hx.blake2b(json.dumps(_refs).encode(), digest_size=12).hexdigest() if _refs else None,
                                     'scratch_input_note': 'unverified effective-input reference binding scratch assertion ids, evidence ids and source versions actually harvested — process-scoped, never a physical store digest' if _refs else None,
                                     'semantics': 'unified-evidence single evaluation'}
        except Exception as exc:
            # rollback any partial harvest first: answering with HALF the scratch facts is worse
            # than answering with none, because the incomplete set looks like a complete one.
            # both mutation channels revert: facts appended during harvest AND evidence rows
            # merged in-place into pre-existing overlay facts.
            del overlay.added_facts[harvest_mark:]
            for fact_obj, ev_copy in merge_restore:
                if ev_copy is None:
                    fact_obj.pop('evidence', None)
                else:
                    fact_obj['evidence'] = ev_copy
            # never silent: the answer proceeds from catalog alone but coverage is incomplete
            # and the exclusion set is possibly underapplied — the caller must see that.
            scratch_incomplete = True
            result = await execute_collection(store, NAMESPACE, collection, overlay)
            result['cross_store'] = {'scratch_facts_harvested': 0, 'scratch_participated': False,
                                     'scratch_error': str(exc)[:140],
                                     'semantics': 'catalog-only: scratch unreadable, exclusions possibly underapplied'}
    else:
        result = await execute_collection(store, NAMESPACE, collection, overlay)
    result['scratch_incomplete'] = scratch_incomplete
    # scratch-entity display resolution: a match whose facts live only in the scratch store has no
    # catalog entity row, so the SDK leaves display/display_meta null — resolve the name from the
    # scratch store honestly rather than breaking downstream rendering on null dereference.
    if fc_store is not None:
        for m in result.get('matches') or []:
            if m.get('display') is None:
                try:
                    ent = await fc_store.get_node(NAMESPACE, L_ENTITY, m['entity_id'])
                    if ent is not None and ent.get('name'):
                        m['display'] = ent['name']
                        if isinstance(m.get('display_meta'), dict):
                            m['display_meta']['title'] = ent['name']
                except Exception:
                    pass
    ops_after = dict(_NS)
    result['constraints'] = collection['constraints']
    # request-scoped native-op attribution: the delta across exactly this execution,
    # not inference from global counters. concurrent requests can interleave, so this
    # is an upper bound under concurrency and exact when serialized — disclosed honestly.
    result['engine_ops'] = {
        'native_intersections': ops_after.get('native_intersections', 0) - ops_before.get('native_intersections', 0),
        'native_differences': ops_after.get('native_differences', 0) - ops_before.get('native_differences', 0),
        'native_active': bool(ops_after.get('native_active')),
        'attribution': 'per-request delta across this execution; upper bound under concurrency',
        'sdk_module': 'witness.maintenance',
    }
    resp = result_response(req, result, ambiguity, overlay, started)
    # full unsliced result set retained for internal diff/impact comparison — the public
    # 'matches' field is display-sliced; this carries the complete engine output.
    resp['matches_full'] = result['matches']
    return resp


FILM_TITLE_INDEX_UNUSED: dict[str, Any] = {'ready': False, 'map': {}}


async def film_title_index(store):
    if FILM_TITLE_INDEX_UNUSED['ready']:
        return FILM_TITLE_INDEX_UNUSED['map']
    out: dict[str, list] = {}
    cursor = None
    for _ in range(400):
        kw = {'equals': {'type': 'Film'}, 'order_by': 'id', 'limit': 2000}
        if cursor:
            kw['id_gt'] = cursor
        try:
            rows = await store.match_nodes(NAMESPACE, L_ENTITY, **kw)
        except Exception:
            break
        if not rows:
            break
        for r in rows:
            name = r.get('name') or ''
            base = re.sub(r'\s*\((?:\d{4}\s+)?film\)\s*$', '', name, flags=re.I)
            norm = re.sub(r'[^a-z0-9]+', ' ', base.lower()).strip()
            if norm:
                out.setdefault(norm, []).append((r['id'], name))
        cursor = rows[-1]['id']
        if len(rows) < 2000:
            break
    FILM_TITLE_INDEX_UNUSED['map'] = out
    FILM_TITLE_INDEX_UNUSED['ready'] = True
    return out


TITLE_INDEX: dict[str, Any] = {'ready': False, 'map': {}}


def load_title_index():
    # dead dev-tree path removed; resolution uses the live graph-derived film_title_index
    return {}




async def _trial_is_ingested(store, fc_ns: str, nct: str) -> bool:
    """True only when this trial's own registry record was actually fetched and ingested.
    A bare Trial entity is NOT proof: cross-references in other records create stub entities
    for mentioned NCT ids, and a stub must never read as 'known'."""
    svs = await store.match_nodes(fc_ns, 'SourceVersion', equals={'source_id': f'clinicaltrials-gov-{nct.lower()}'}, limit=3)
    return len(svs) > 0

async def _ingest_trial(store, fc_ns: str, nct: str) -> dict:
    """Fetch one ClinicalTrials.gov record live, extract, ingest. Honest failure shapes;
    never fabricates. Shared by the registry endpoint and lazy prerequisites ingestion."""
    from selfgraph.ids import entity_id
    from selfgraph._serde import L_ENTITY as _LE
    import json as _json
    trial_eid = entity_id('Trial', nct)
    if await _trial_is_ingested(store, fc_ns, nct):
        return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'known',
                'ingested': False, 'note': 'record already in the process-scoped writable graph; no re-fetch performed. scratch contents do not survive engine restart — records re-fetch live on next touch'}
    url = f'https://clinicaltrials.gov/api/v2/studies/{nct}?fields=protocolSection'
    import urllib.request as _ur
    try:
        req = _ur.Request(url, headers={'User-Agent': 'witness-firstcall-research/0.1'})
        with _ur.urlopen(req, timeout=15) as r:
            payload = r.read(2_000_000)
        study = _json.loads(payload)
    except Exception as e:
        import urllib.error as _ue
        if isinstance(e, _ue.HTTPError) and e.code == 404:
            return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'not_found',
                    'ingested': False,
                    'errors': [{'code': 'registry_not_found', 'message': 'registry has no record for this id', 'retryable_hint': False}],
                    'note': 'no record ingested; id absent from the live registry'}
        if isinstance(e, _ue.HTTPError) and e.code == 400:
            # registry-side format validation rejects the id itself: distinct from both
            # 'not found' (valid id, no record) and 'unavailable' (fetch failed). neither
            # a retry nor a cached substitute can satisfy a malformed id.
            return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'invalid_id',
                    'ingested': False,
                    'errors': [{'code': 'registry_invalid_id', 'message': 'registry rejects this id as malformed (HTTP 400)', 'retryable_hint': False}],
                    'note': 'no record ingested; the id itself is invalid per the live registry'}
        return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'unavailable',
                'ingested': False,
                'errors': [{'code': 'registry_unreachable', 'message': f'live registry fetch failed: {type(e).__name__}', 'retryable_hint': True}],
                'note': 'no record ingested; no cached or fabricated substitute exists for unknown ids'}
    if not isinstance(study, dict) or 'protocolSection' not in study:
        return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'unparseable_response',
                'ingested': False,
                'errors': [{'code': 'registry_unparseable', 'message': 'registry responded without a protocol section; cannot distinguish absent record from changed schema', 'retryable_hint': True}],
                'note': 'no record ingested; an unexpected response shape cannot prove absence'}
    from witness_engine.firstcall.extractor import TrialPrereqExtractor, trial_text
    from selfgraph import SelfGraph
    import time as _time
    text = trial_text(study)
    ident = study['protocolSection'].get('identificationModule', {})
    sid = f'clinicaltrials-gov-{nct.lower()}'
    retrieved = _time.strftime('%Y-%m-%d')
    # registry version distinction: versionHolder is the registry content version date,
    # lastUpdatePostDate the last update posted by the sponsor — neither is our fetch date.
    derived = study.get('derivedSection', {}) or {}
    version_holder = (derived.get('miscInfoModule', {}) or {}).get('versionHolder')
    status_mod = study['protocolSection'].get('statusModule', {}) or {}
    last_update = status_mod.get('lastUpdatePostDateStruct', {}).get('date') or status_mod.get('lastUpdatePostDate')
    g = SelfGraph(store=store, extractor=TrialPrereqExtractor(), namespace=fc_ns)
    try:
        await g.insert.text(text, source_id=sid, metadata={
            'extractor_source_id': sid, 'title': ident.get('briefTitle', nct), 'nct_id': nct,
            'registry': 'ClinicalTrials.gov', 'retrieved': retrieved,
            'registry_version_holder': version_holder, 'registry_last_update_posted': last_update,
        })
    except Exception as e:
        return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'ingest_failed',
                'ingested': False,
                'errors': [{'code': 'ingest_error', 'message': str(e)[:160], 'retryable_hint': True}]}
    return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'ingested',
            'ingested': True, 'source_id': sid, 'title': ident.get('briefTitle', nct),
            'retrieved': retrieved, 'registry_version_holder': version_holder,
            'registry_last_update_posted': last_update,
            'registry_terms': 'https://clinicaltrials.gov/about-site/terms-conditions',
            'registry_url': f'https://clinicaltrials.gov/study/{nct}',
            'attribution': 'ClinicalTrials.gov'}


def create_app():
    app = FastAPI(title='Witness engine preflight', version='0.1.0')
    app.add_middleware(CORSMiddleware, allow_origins=['*'], allow_methods=['*'], allow_headers=['*'])
    state = {'store': None}

    @app.on_event('startup')
    async def startup():
        store = HydraDBStore(HYDRADB_URI, auth=('neo4j', TOKEN_PATH.read_text().strip()), database=DATABASE)
        await store.initialize()
        state['store'] = store
        # seed first-party pinned excerpt sidecars into the scratch ingested-sources dir:
        # studio evidence rows in the catalog are bound to content-digest versions, and the
        # passages endpoint serves these exact bytes under them. never overwrite live ingests.
        try:
            import pathlib as _pl2, shutil as _sh
            scratch_dir0 = os.environ.get('WITNESS_HYDRA_SCRATCH', '/tmp/hydra-live')
            dst = _pl2.Path(scratch_dir0) / 'ingested-sources'
            here0 = Path(__file__).resolve()
            for cand in (here0.parent / 'data' / 'ingested-sources-seed',
                         here0.parent.parent / 'data' / 'ingested-sources-seed'):
                if cand.is_dir():
                    dst.mkdir(parents=True, exist_ok=True)
                    for f in cand.glob('*.json'):
                        target = dst / f.name
                        # upgrade correctness: seed sidecars are content-pinned — a stale copy
                        # from a prior release must never survive an upgrade. copy when absent
                        # OR byte-divergent; identical bytes are left untouched (no rewrite churn).
                        if not target.exists() or target.read_bytes() != f.read_bytes():
                            _sh.copyfile(f, target)
                    break
        except Exception:
            pass
        # optional dedicated read-write store for firstcall visitor ingestion — required in
        # serverless deployments where the catalog store is a restored (read-only) snapshot.
        fc_uri = os.environ.get('WITNESS_FC_HYDRADB_URI')
        if fc_uri:
            fc_token = Path(os.environ.get('WITNESS_FC_HYDRADB_TOKEN_FILE', str(TOKEN_PATH))).read_text().strip()
            fc_store = HydraDBStore(fc_uri, auth=('neo4j', fc_token), database=DATABASE)
            await fc_store.initialize()
            state['fc_store'] = fc_store

    @app.on_event('shutdown')
    async def shutdown():
        if state['store'] is not None:
            await state['store'].close()

    @app.get('/v1/health')
    async def health():
        return {'status': 'ok', 'schema_version': 'ic-006', 'snapshot_id': NAMESPACE, 'engine': 'hydradb-selfgraph'}

    NAME = r"([A-Z][\w'’&-]*(?:\s+(?:de|del|van|von|da|di|la|le|of|the|[A-Z][\w'’&-]*)){0,5})"
    TITLE = r"((?:[A-Z][\w'’:&-]*)(?:\s+(?:[A-Z0-9][\w'’:&-]*|of|the|a|an|and|in|on|for|to|de|la|von)){0,6})"
    SANDBOX_RULES = [
        # (pattern, predicate, person group, film group)
        (re.compile(NAME + r"\s+directed\s+" + TITLE), 'DIRECTED', 1, 2),
        (re.compile(NAME + r"\s+(?:wrote|writes)\s+" + TITLE), 'WROTE', 1, 2),
        (re.compile(NAME + r"\s+(?:starred in|stars in|appears in|appeared in)\s+" + TITLE), 'APPEARED_IN', 1, 2),
        (re.compile(TITLE + r"\s+(?:was |is |,?\s*)directed by\s+" + NAME), 'DIRECTED', 2, 1),
        (re.compile(TITLE + r"\s+is a(?:\s+\d{4})?\s+(?:film|movie)\s+directed by\s+" + NAME), 'DIRECTED', 2, 1),
        (re.compile(TITLE + r"\s+is a(?:\s+\d{4})?\s+(?:film|movie)\s+written by\s+" + NAME), 'WROTE', 2, 1),
        (re.compile(TITLE + r"\s+is a(?:\s+\d{4})?\s+(?:film|movie)\s+starring\s+" + NAME), 'APPEARED_IN', 2, 1),
        (re.compile(TITLE + r"\s+(?:was |is |,?\s*)written by\s+" + NAME), 'WROTE', 2, 1),
        (re.compile(TITLE + r"\s+(?:starring|stars)\s+" + NAME), 'APPEARED_IN', 2, 1),
    ]

    def slug(x):
        # transliterate accents then strip to ascii: unicode names key stably (Hüller -> huller)
        import unicodedata
        x = unicodedata.normalize('NFKD', x).encode('ascii', 'ignore').decode()
        return re.sub(r'-+', '-', re.sub(r'[^a-z0-9]+', '-', x.lower())).strip('-')[:60]

    # spurious-token rejection: pattern extraction can capture capitalized verbs/scene words as
    # 'persons' (e.g. 'Appearing stars in it' yields person 'Appearing') or pronouns as titles.
    # Reject any candidate whose tokens are entirely drawn from these, and any single-token
    # candidate that is itself one. Real names containing these as parts of multiword names
    # with capitalized non-blocklisted tokens still pass.
    SPURIOUS_TOKENS = {
        'appearing', 'appear', 'appears', 'stars', 'star', 'starred', 'starring', 'directed',
        'directs', 'written', 'wrote', 'writes', 'film', 'movie', 'it', 'he', 'she', 'they',
        'this', 'that', 'cast', 'features', 'featuring', 'plays', 'played', 'acting', 'actor',
        'actors', 'actress', 'is', 'are', 'was', 'were', 'in', 'on', 'yes', 'indeed',
    }

    def plausible_name(name):
        tokens = [t.lower().strip("'’-") for t in name.split() if t.strip("'’-")]
        if not tokens:
            return False
        return any(t not in SPURIOUS_TOKENS for t in tokens)

    @app.post('/v1/sandbox/ingest')
    async def sandbox_ingest(body: dict[str, Any]):
        """Visitor-text extraction into never-persisted sandbox facts. Entity keys are salted
        with the source label, so a pasted 'Fight Club' can never join the catalog Fight Club:
        sandbox evaluation runs over exactly the pasted sources, isolated by construction."""
        started = time.perf_counter()
        text = (body or {}).get('text') or ''
        # identity before truncation: the label/input_id caps exist for readable key length, but
        # truncating BEFORE tokenization merges distinct oversize strings (80-char+x vs 80-char+y
        # collide). the hash input is always the FULL original string; only the readable prefix
        # is truncated, so distinct oversize inputs always yield distinct salted keys.
        label = ((body or {}).get('label') or 'source')
        input_id = ((body or {}).get('input_id') or '')
        # pipe-shaped criteria rows are structured input, not prose: a one-line exclusion like
        # "Cafe Luna | ruled out" is well-formed at any length and must never be rejected for
        # brevity — silent rejection would leave ruled-out items in answers. prose still needs 20+.
        nonempty = [ln for ln in text.splitlines() if ln.strip()]
        pipe_shaped = bool(nonempty) and sum(1 for ln in nonempty if '|' in ln) / len(nonempty) >= 0.5
        if len(text) < 20 and not pipe_shaped:
            return error('text_too_short', 'sandbox extraction needs at least 20 characters of real text (pipe-shaped criteria rows are accepted at any length)', retryable_hint=False)
        if len(text) > 200000:
            return error('text_too_long', 'sandbox ingestion is bounded to 200k characters per source', retryable_hint=False)
        # workspace identity vs source identity: the label salt scopes entity keys so pasted facts
        # never join catalog entities but DO join across inputs of one workspace. The source id is
        # immutable per distinct input (explicit input_id, else content hash) so the same claim in
        # two different inputs yields two independent supports, while a byte-identical re-paste is
        # the same source and stays idempotent. Offsets are Python string (code point) offsets into
        # the exact posted text.
        # full-input identity for workspace/source tokens: bare slug() truncates at 60 chars and
        # strips case/punctuation/accents, which can merge DISTINCT labels or input_ids into one
        # workspace or one source. keep the readable form only when it round-trips exactly,
        # otherwise mix a short hash of the original string — same rule as slugx for item keys.
        def _tok(v, fallback):
            if v and all(c in 'abcdefghijklmnopqrstuvwxyz0123456789' for c in v) and len(v) <= 60:
                return slug(v) or fallback
            if not v:
                return fallback
            h = hashlib.sha256(v.encode('utf-8')).hexdigest()[:8]
            return (slug(v) or 'x') + '-' + h
        salt = _tok(label, 'source')
        content_sha = hashlib.sha256(text.encode('utf-8')).hexdigest()
        src_token = _tok(input_id, 'c' + content_sha[:16]) if input_id else 'c' + content_sha[:16]
        source_id = f'sandbox:{salt}:{src_token}'
        facts = []
        seen = set()
        def slugx(x):
            # collision-safe sandbox identity: the readable slug is kept ONLY when it round-trips
            # the original exactly — untruncated lowercase ascii alnum. any truncation, accent
            # folding, punctuation stripping or case folding mixes in a short hash of the original
            # string, so visually/textually distinct visitor entities can never silently merge.
            if x and all(c in 'abcdefghijklmnopqrstuvwxyz0123456789' for c in x) and len(x) <= 60:
                return slug(x)
            base_s = slug(x)
            h = hashlib.sha256(x.encode('utf-8')).hexdigest()[:8]
            return (base_s or 'x') + '-' + h
        # generic personal-list rows: "Item name | attribute | attribute" per line. when the
        # input is majority pipe-shaped it is criteria data, not prose — extraction emits
        # attribute-oriented facts (attribute -[SATISFIED_BY]-> item) so conjunction queries
        # answer "which items satisfy ALL these criteria". arbitrary names/attributes, user
        # labels; kinds are 'Item' and 'Attribute' under the workspace salt.
        nonempty_lines = [l for l in text.splitlines() if l.strip()]
        pipe_lines = [l for l in nonempty_lines if l.count('|') >= 1]
        is_criteria_input = len(nonempty_lines) >= 1 and len(pipe_lines) == len(nonempty_lines) and len(pipe_lines) >= 1
        if is_criteria_input:
            seen_rows = set()
            cursor = 0
            for line in nonempty_lines:
                # exact per-line offsets: the cursor walks the original text, so a row that is a
                # substring of an earlier row never borrows the wrong span; the quote is the
                # original pasted row byte-for-byte; one-character names are real data.
                base = text.find(line, cursor)
                cursor = base + len(line)
                parts = [x.strip() for x in line.split('|')]
                name = parts[0]
                attrs = [a for a in parts[1:] if a]
                if len(name) < 1 or not attrs:
                    continue
                row_key = (slugx(name), tuple(sorted(slugx(a) for a in attrs)))
                if row_key in seen_rows:
                    continue  # duplicate rows are one source row, never double support
                seen_rows.add(row_key)
                ikey = f'sb-{salt}-{slugx(name)}'
                iid = entity_id('Item', ikey)
                for a in attrs:
                    aoff = text.find(a, base, cursor)
                    akey = f'sb-{salt}-attr-{slugx(a)}'
                    aid = entity_id('Attribute', akey)
                    rid = relation_id(aid, 'SATISFIED_BY', iid)
                    evid = 'ev-' + hashlib.sha256(f'{rid}|{source_id}|{content_sha[:16]}|{aoff}'.encode()).hexdigest()[:24]
                    if (rid, evid) in seen:
                        continue
                    seen.add((rid, evid))
                    facts.append({
                        'id': rid, 'from_id': aid, 'type': 'SATISFIED_BY', 'to_id': iid,
                        'evidence': [{
                            'evidence_id': evid, 'source_id': source_id, 'source_version': 'visitor-' + content_sha[:10],
                            'quote': line, 'start_offset': base, 'end_offset': base + len(line),
                            'provenance': 'visitor-supplied',
                        }],
                    })
            merged = {}
            for f in facts:
                merged.setdefault(f['id'], {'id': f['id'], 'from_id': f['from_id'], 'type': f['type'],
                                            'to_id': f['to_id'], 'evidence': []})
                merged[f['id']]['evidence'].extend(f['evidence'])
            return {
                'schema_version': 'ic-006',
                'label': label,
                'facts': list(merged.values()),
                'extraction': {
                    'engine': 'deterministic-sandbox-criteria-rows-v1',
                    'seconds': round(time.perf_counter() - started, 4),
                    'persisted': False,
                    'source_id': source_id,
                    'workspace': salt,
                    'input_content_sha256': content_sha,
                    'input_shape': 'pipe-rows: Item | attribute | attribute per line',
                    'fact_orientation': 'attribute SATISFIED_BY item — query attributes as seeds with role satisfied_by',
                    'isolation': 'entity keys salted per workspace label; sandbox facts never enter the catalog store',
                },
            }
        # conjunction continuation: 'X stars A and B' / 'X directed by A, B and C' — the rule
        # patterns capture only the first name. additional conjuncted persons are real credits
        # of the same film and must not be silently dropped (the two-name cast gap reproduced
        # on the own-data lane). each extra person gets their own fact row whose quote spans
        # the verbatim conjunct phrase through the end of THEIR name — never a shared blob.
        CONJ_RE = re.compile(r"(?:\s*,\s*|\s+and\s+)" + NAME)
        TITLE_FORWARD = tuple(i for i, (pat, pred, pg, fg) in enumerate(SANDBOX_RULES) if fg == 1)
        for rule_idx, (pattern, predicate, pg, fg) in enumerate(SANDBOX_RULES):
            for m in pattern.finditer(text):
                persons = [(m.group(pg).strip(' ,.;:'), m.start(), m.end())]
                if fg == 1:
                    # object-position person: scan continuation conjuncts right after the match
                    cursor = m.end()
                    conjuncts = []
                    while True:
                        cm = CONJ_RE.match(text, cursor)
                        if not cm:
                            break
                        cand = cm.group(1).strip(' ,.;:')
                        # a 'conjunct' that is itself a clause starter (capitalized verb-ish
                        # token followed by lowercase) is not a person — stop the scan.
                        if len(cand) < 2:
                            break
                        conjuncts.append((cand, m.start(), cm.end()))
                        cursor = cm.end()
                        # bare 'and' chains end at the sentence; commas can chain further
                        if cursor >= len(text) or text[cursor] in '.;\n':
                            break
                    # shared-surname credit order, sandbox lane: 'Marlon and Shawn Wayans'
                    # means Marlon Wayans — recover the full identity from the sibling
                    # conjunct, extending the quote span through the disambiguating surname;
                    # a lone token that cannot resolve this way is withheld, never asserted
                    # as a person and never merged into an invented concatenated identity.
                    if conjuncts:
                        first_name = persons[0][0]
                        if len(first_name.split()) == 1:
                            # bare-surname reference guard: if any multi-token capitalized name
                            # elsewhere in this text ENDS with the lone token, the token is a
                            # surname reference to that person ('O'Bannon' when 'Dan O'Bannon'
                            # is present) — the conjunct sibling is a DIFFERENT person, so
                            # recovery would invent an identity; withhold instead.
                            roster_surnames = set()
                            for rm in re.finditer(r"[A-Z][\w'’&-]+(?:\s+[A-Z][\w'’&-]+)+", text):
                                roster_surnames.add(rm.group(0).split()[-1])
                            sib = conjuncts[0][0].split()
                            if len(sib) >= 2 and first_name not in roster_surnames:
                                recovered = first_name + ' ' + sib[-1]
                                # the evidence span extends to the end of the sibling conjunct
                                # so the quote itself carries the disambiguation.
                                persons[0] = (recovered, persons[0][1], conjuncts[0][2])
                            else:
                                persons[0] = (None, persons[0][1], persons[0][2])
                        persons.extend(conjuncts)
                    elif len(persons[0][0].split()) == 1:
                        # single-token lead with no sibling context — withhold.
                        persons[0] = (None, persons[0][1], persons[0][2])
                film = m.group(fg).strip(' ,.;:')
                for person, qstart, qend in persons:
                    if person is None:
                        continue
                    if len(person) < 2 or len(film) < 2 or person.lower() == film.lower():
                        continue
                    if not plausible_name(person) or not plausible_name(film):
                        continue
                    pkey = f'sb-{salt}-{slugx(person)}'
                    fkey = f'sb-{salt}-{slugx(film)}-film'
                    pid = entity_id('Person', pkey)
                    fid = entity_id('Film', fkey)
                    rid = relation_id(pid, predicate, fid)
                    evid = 'ev-' + hashlib.sha256(f'{rid}|{source_id}|{content_sha[:16]}|{qstart}|{qend}'.encode()).hexdigest()[:24]
                    if (rid, evid) in seen:
                        continue
                    seen.add((rid, evid))
                    quote = text[qstart:qend]
                    facts.append({
                        'id': rid, 'from_id': pid, 'type': predicate, 'to_id': fid,
                        'evidence': [{
                            'evidence_id': evid, 'source_id': source_id, 'source_version': 'visitor-' + content_sha[:10],
                            'quote': quote, 'start_offset': qstart, 'end_offset': qend,
                            'provenance': 'visitor-supplied',
                        }],
                    })
        # group evidence of repeated claims (same rid at different offsets) into one fact entry
        merged = {}
        for f in facts:
            merged.setdefault(f['id'], {'id': f['id'], 'from_id': f['from_id'], 'type': f['type'],
                                        'to_id': f['to_id'], 'evidence': []})
            merged[f['id']]['evidence'].extend(f['evidence'])
        facts = list(merged.values())
        return {
            'schema_version': 'ic-006',
            'label': label,
            'facts': facts,
            'extraction': {
                'engine': 'deterministic-sandbox-credit-patterns-v2',
                'seconds': round(time.perf_counter() - started, 4),
                'persisted': False,
                'source_id': source_id,
                'workspace': salt,
                'input_content_sha256': content_sha,
                'isolation': 'entity keys salted per workspace label; sandbox facts never enter the catalog store',
            },
        }

    @app.post('/v1/query')
    async def post_query(req: QueryRequest):
        return _retag_live_provenance(await query_impl(state['store'], req, fc_store=state.get('fc_store')))

    @app.post('/v1/query/diff')
    async def post_diff(req: DiffRequest):
        base = await query_impl(state['store'], req.base, fc_store=state.get('fc_store'))
        changed = await query_impl(state['store'], req.changed, fc_store=state.get('fc_store'))
        # full-set comparison independent of the display slice: negative_hits classify
        # excluded-vs-lost causes; decisive assertions come from what the overlay actually
        # touched, not every step of changed entities.
        # decisive = what the overlays ACTUALLY touched, but ONLY the operations that differ
        # between the two sides — an edit present identically in base AND changed cannot be the
        # causal explanation of their delta. covers every edit type: withdrawn assertions,
        # assertions whose support rows cite asymmetrically-withdrawn evidence or sources,
        # added-fact assertion ids. pinned_evidence carries no assertion_id and bare
        # replace_sources (source_id + text only) pin nothing — neither fabricates causality.
        def _side_ops(side):
            ov = (side.overlay or {}) if side else {}
            return {
                'wa': set(ov.get('withdraw_assertions') or []),
                'we': set(ov.get('withdraw_evidence') or []),
                'ws': set(ov.get('withdraw_sources') or []),
                'af': {f.get('id') for f in (ov.get('added_facts') or []) if isinstance(f, dict) and f.get('id')},
                'rs': {json.dumps(rs, sort_keys=True) for rs in (ov.get('replace_sources') or [])},
            }
        decisive = None
        if (req.changed and req.changed.overlay) or (req.base and getattr(req.base, 'overlay', None)):
            bops, cops = _side_ops(req.base), _side_ops(req.changed)
            asym_wa = (bops['wa'] ^ cops['wa'])
            asym_we = (bops['we'] ^ cops['we'])
            asym_ws = (bops['ws'] ^ cops['ws'])
            asym_af = (bops['af'] ^ cops['af'])
            decisive = set(asym_wa) | set(asym_af)
            if asym_we or asym_ws:
                for res in (base, changed):
                    for m in (res.get('matches_full') or res.get('matches') or []):
                        for path in (m.get('proof_paths') or []):
                            for step in (path.get('steps') or []):
                                for ev in (step.get('support') or []):
                                    if ev.get('evidence_id') in asym_we or ev.get('source_id') in asym_ws:
                                        decisive.add(step.get('assertion_id'))
            decisive = {d for d in decisive if d}
        difference = compare_results(
            {'matches': base.get('matches_full') or base['matches'], 'negative_hits': base.get('negative_hits')},
            {'matches': changed.get('matches_full') or changed['matches'], 'negative_hits': changed.get('negative_hits')},
            decisive=decisive or None,
        ) if base['status'] in {'ok', 'empty'} and changed['status'] in {'ok', 'empty'} else None
        added = len((difference or {}).get('added', []))
        lost = len((difference or {}).get('lost', []))
        retained = len((difference or {}).get('retained', []))
        if difference is not None:
            difference = enrich_difference(difference, base, changed)
            # completeness propagates: a diff computed over degraded inputs is itself degraded.
            # status alone (ok/empty) never carries this — coverage does, and the diff must too.
            b_complete = bool((base.get('coverage') or {}).get('complete'))
            c_complete = bool((changed.get('coverage') or {}).get('complete'))
            difference['complete'] = b_complete and c_complete
            if not difference['complete']:
                difference['unverified_conditions'] = sorted(set(
                    ((base.get('coverage') or {}).get('unverified_conditions') or [])
                    + ((changed.get('coverage') or {}).get('unverified_conditions') or [])))
                difference['incomplete_note'] = 'one side of this comparison ran with incomplete evidence — the delta is not verified-complete'
        difference_complete = (difference or {}).get('complete') if difference is not None else None
        # per-side sandbox identity: the reference derives from the ACTUAL overlay operations
        # applied on each side (including base), covering every edit type — withdraw_assertions,
        # withdraw_evidence, withdraw_sources, replace_sources (full content), added_facts.
        # the caller-chosen overlay_id never enters the digest; two different operation sets can
        # never collide, and an untouched side stays the published base.
        import hashlib as _hb
        def _overlay_digest(ov):
            return _hb.blake2b(json.dumps({
                'withdraw_assertions': sorted(ov.get('withdraw_assertions') or []),
                'withdraw_evidence': sorted(ov.get('withdraw_evidence') or []),
                'withdraw_sources': sorted(ov.get('withdraw_sources') or []),
                'replace_sources': sorted(json.dumps(rs, sort_keys=True) for rs in (ov.get('replace_sources') or [])),
                'added_facts': sorted(json.dumps(f, sort_keys=True, default=str) for f in (ov.get('added_facts') or [])),
            }, sort_keys=True).encode(), digest_size=10).hexdigest()
        def _side_snap(side_obj, side_req):
            if side_obj.get('overlay_applied') and side_req and side_req.overlay:
                return f"sandbox:{NAMESPACE}:{SNAPSHOT_BASE.rsplit(':',1)[-1]}:overlay-content:{_overlay_digest(side_req.overlay)}:unverified-label"
            return SNAPSHOT_BASE
        snap_base = _side_snap(base, req.base if hasattr(req, 'base') else None)
        snap_cur = _side_snap(changed, req.changed)
        if difference is not None:
            difference['previous_snapshot'] = snap_base
            difference['current_snapshot'] = snap_cur
            # scratch-contribution disclosure: either side evaluated over harvested scratch
            # facts means the published physical-store digest does NOT cover the full corpus —
            # say so explicitly rather than letting the physical hash imply total coverage.
            for side_name, side_obj in (('base', base), ('changed', changed)):
                cs = side_obj.get('cross_store') or {}
                if cs.get('scratch_participated'):
                    key = 'previous_snapshot' if side_name == 'base' else 'current_snapshot'
                    difference[key + '_corpus_note'] = (
                        'this side evaluated over catalog PLUS scratch-harvested facts; the snapshot reference covers the physical catalog store bytes only — scratch contributions are process-scoped and unverified in any store digest')
                    difference[key + '_effective_input'] = 'effective-input:' + str(cs.get('scratch_input_digest')) + ':unverified'
            # physical catalog pin is explicit and separate from any effective-input reference
            difference['physical_catalog_snapshot'] = SNAPSHOT_BASE
            if snap_base == SNAPSHOT_BASE and (base.get('cross_store') or {}).get('scratch_participated'):
                pass  # note attached above; base reference text stays the physical-store pin
        response = {
            'schema_version': 'ic-006', 'request_id': req.request_id or ('diff-' + uuid4().hex),
            'base': base, 'changed': changed, 'difference': difference,
            'previous_snapshot': snap_base, 'current_snapshot': snap_cur,
            'snapshot_note': ('export hash unverified: no generation export exists yet; identity shape conforms to IC-004 but the unverified-export marker is literal' if 'unverified-export' in snap_base else f'snapshot identity is the content digest over the physical store export (sorted file paths + bytes, no per-file metadata); sandbox references bind the overlay content digest and are explicitly unverified labels — the mutated store bytes are never re-hashed'),
            'change_summary': f'{added} entered, {lost} left, {retained} retained.',
            'overlay_applied': changed.get('overlay_applied', False),
            'scratch_incomplete': bool(base.get('scratch_incomplete') or changed.get('scratch_incomplete')),
        }
        if req.compose_answer:
            try:
                from .answer_composer import compose_recut_diff
                response['answer_composer'] = await compose_recut_diff(req, base, changed, difference)
            except Exception as e:
                # composition is an optional wording layer; deterministic receipts must never fail because of it
                response['answer_composer'] = {
                    'surface': 'recut', 'model': None, 'status': 'fallback', 'composer': 'deterministic',
                    'fallback_reason': 'composer internal error: ' + type(e).__name__,
                }
        return _retag_live_provenance(response)

    @app.get('/v1/collections')
    async def get_collections():
        return {'schema_version': 'ic-006', 'snapshot_id': NAMESPACE, 'collections': [{k: v for k, v in c.items() if k != 'constraints'} for c in saved_collections()]}

    @app.get('/v1/collections/{collection_id}')
    async def get_collection(collection_id: str):
        for coll in saved_collections():
            if coll['collection_id'] == collection_id:
                return {'schema_version': 'ic-006', 'snapshot_id': NAMESPACE, 'collection': coll}
        raise HTTPException(404, 'unknown collection_id')

    @app.post('/v1/catalog/resolve')
    async def catalog_resolve(body: dict[str, Any]):
        raw_q = body.get('q')
        if raw_q is not None and not isinstance(raw_q, str):
            raise HTTPException(422, 'q must be a string')
        kind = body.get('kind')
        if kind is not None and not isinstance(kind, str):
            raise HTTPException(422, 'kind must be a string')
        raw_text = raw_q or ''
        if any(ord(c) < 32 or invisible_format_char(c) for c in raw_text):
            # control/format characters change input identity invisibly — rejecting them is
            # the honest behavior, silent canonicalization is not.
            return {'schema_version': 'ic-006', 'q': raw_text, 'matches': [], 'status': 'invalid',
                    'error': 'input contains invisible control, Unicode format, or non-ASCII whitespace characters — rejected rather than silently normalized'}
        # only ordinary ASCII spaces are insignificant padding here. Python str.strip()
        # would also strip non-ASCII Unicode whitespace before the rejection above, silently
        # erasing exactly the confusable identity characters this endpoint must disclose/reject.
        q = raw_text.strip(' ')
        if not q:
            return {'schema_version': 'ic-006', 'q': q, 'matches': [], 'status': 'empty'}
        store = state['store']
        candidates = [q]
        if not q.endswith(')'):
            candidates += [q + ' (film)', q + ' (novel)', q + ' (book)']
        seen = {}
        for cand in candidates:
            try:
                rows = await store.match_nodes(NAMESPACE, L_ENTITY, equals={'name': cand}, limit=8)
            except Exception:
                rows = []
            for r in rows:
                if kind and r.get('type') != kind:
                    continue
                seen[r['id']] = r
        slug = re.sub(r'[^a-z0-9]+', '-', q.lower()).strip('-')
        for typ in (['Person', 'Film'] if not kind else [kind]):
            ent = await store.get_node(NAMESPACE, L_ENTITY, f"{typ.lower()}:{slug}")
            if ent is not None and ent['id'] not in seen:
                seen[ent['id']] = ent
        if not seen and (not kind or kind == 'Film'):
            tidx = await film_title_index(store)
            norm = re.sub(r'[^a-z0-9]+', ' ', q.lower()).strip()
            for eid, _t in tidx.get(norm, [])[:8]:
                ent = await store.get_node(NAMESPACE, L_ENTITY, eid)
                if ent is not None and ent['id'] not in seen:
                    seen[ent['id']] = ent
        norm = re.sub(r'[^a-z0-9]+', ' ', q.lower()).strip()
        # the normalized query must carry real signal: an empty/1-2 char norm substring-matches
        # the whole catalog, surfacing unrelated films for unicode-nonsense input — that is not
        # an honest "nothing matched". the not-found path exists and is the correct answer there.
        if len(seen) < 2 and len(norm) >= 3 and (not kind or kind == 'Film'):
            tidx = await film_title_index(store)
            hits = []
            for key, entries in tidx.items():
                if norm in key:
                    hits.extend(entries)
                if len(hits) >= 40:
                    break
            for eid, _t in hits[:24]:
                ent = await store.get_node(NAMESPACE, L_ENTITY, eid)
                if ent is not None and ent['id'] not in seen:
                    seen[ent['id']] = ent
        # user-ingested films live on the scratch store in the same namespace (the catalog
        # snapshot itself is immutable); merge them so resolve sees everything queryable.
        ustore = state.get('fc_store')
        if ustore is not None:
            try:
                for cand in candidates:
                    rows = await ustore.match_nodes(NAMESPACE, L_ENTITY, equals={'name': cand}, limit=8)
                    for r in rows:
                        if kind and r.get('type') != kind:
                            continue
                        if r['id'] not in seen:
                            r = dict(r)
                            r['user_ingested'] = True
                            seen[r['id']] = r
                for typ in (['Person', 'Film'] if not kind else [kind]):
                    ent = await ustore.get_node(NAMESPACE, L_ENTITY, f"{typ.lower()}:{slug}")
                    if ent is not None and ent['id'] not in seen:
                        ent = dict(ent)
                        ent['user_ingested'] = True
                        seen[ent['id']] = ent
            except Exception:
                pass  # scratch unreadable never degrades catalog resolution
        # exact-title priority: only a raw candidate-name equality is exact. Case/punctuation/
        # parenthetical normalization may produce a labeled normalized_exact suggestion, but
        # normalization never grants auto-seed authority; fuzzy-only suggestions must be visibly
        # marked so no client can silently auto-seed them.
        qnorm = re.sub(r'[^a-z0-9]+', ' ', q.lower()).strip()
        def match_class(r):
            raw_name = (r.get('name') or '').strip()
            if raw_name == q:
                return 'exact'
            if raw_name.lower() == q.lower():
                return 'case_exact'
            n = re.sub(r'[^a-z0-9]+', ' ', raw_name.lower()).strip()
            # strip trailing year+type qualifiers: "titanic 1997 film" -> "titanic"
            n_base = re.sub(r'\s+\d{4}(\s+(film|novel|book))?$', '', n).strip()
            n_base = re.sub(r'\s+(film|novel|book)$', '', n_base).strip()
            if n == qnorm or n_base == qnorm:
                return 'normalized_exact'
            if n.startswith(qnorm):
                return 'prefix'
            return 'fuzzy'
        rank = {'exact': 0, 'case_exact': 1, 'normalized_exact': 2, 'prefix': 3, 'fuzzy': 4}
        matches = [
            {'entity_id': r['id'], 'type': r.get('type'), 'name': r.get('name'),
             'match_class': match_class(r),
             'disambiguating_facts': {'type': r.get('type')},
             **({'provenance': 'user-ingested'} if r.get('user_ingested') else {})}
            for r in sorted(seen.values(), key=lambda x: (rank[match_class(x)], x['id']))
        ][:12]
        # auto-seeding discipline: only a raw exact-class singleton may ever be treated as the
        # unambiguous answer; normalized/prefix/fuzzy result sets always carry the explicit choice list.
        exact_matches = [m for m in matches if m['match_class'] in ('exact', 'case_exact', 'normalized_exact')]
        # exact-title priority: exactly one exact-class hit IS the answer regardless of how much
        # prefix/fuzzy noise coexists — 'Alien' after lookup resolves even though 'Alien 3' still
        # prefix-matches. two or more exact-class rows are true editions (remakes sharing a title)
        # and demand an explicit choice. fuzzy/prefix-only sets never auto-seed.
        auto_seedable = len(exact_matches) == 1
        status = 'ok' if len(exact_matches) == 1 else ('ambiguous' if matches else 'empty')
        if len(exact_matches) == 1:
            # the exact answer is the only match worth returning: consumers must never have to
            # disambiguate prefix noise off a resolved exact hit, and a matches list of one is
            # the contract the clients implement.
            matches = exact_matches
        return {'schema_version': 'ic-006', 'q': q, 'matches': matches, 'status': status,
                'auto_seedable': auto_seedable,
                'resolution_note': 'raw exact, case-folded exact, and qualifier-stripped alias singletons are auto-seedable; multiple canonical hits (true editions) require an explicit choice, and prefix/fuzzy-only suggestions never auto-seed',
                # a non-exact result set must NEVER dead-end: every suggestion is an explicit
                # choice (even a singleton prefix/fuzzy hit) AND the original lookup stays
                # available as a bounded option. sequels/remakes are exact only when the
                # normalized title IS the query; normalization itself never auto-seeds, and nothing fuzzy ever auto-seeds.
                'ambiguity': ([] if len(exact_matches) == 1 else [{
                    'kind': 'entity_choice', 'question': f'Which {q}?',
                    'choices': (
                        [{'choice_id': m['entity_id'], 'label': m['name'], 'entity_id': m['entity_id'],
                          'disambiguating_facts': [m['type'] or ''], 'consequence': {'set_seed': m['entity_id']}} for m in matches]
                        # the original lookup exists only while the title is genuinely unknown:
                        # once any exact-class row exists the film is already here and re-fetching
                        # would loop forever on the same known answer.
                        + ([] if exact_matches else [{'choice_id': '__original_lookup__',
                            'label': f'Look up "{q}" itself (fetch the original, not a suggestion)',
                            'entity_id': None,
                            'disambiguating_facts': ['original lookup', 'bounded live fetch'],
                            'consequence': {'ingest_unseen_title': q}}])
                    ),
                    'allows_uncertain': False,
                }])}

    @app.post('/v1/catalog/ingest-unseen')
    async def catalog_ingest_unseen(body: dict[str, Any]):
        """On-demand ingestion of a real Wikipedia film article for titles outside the seeded
        catalog. Writes go to the scratch store only: the curated catalog snapshot is immutable
        and user-ingested content is isolated from it physically. Bounded live fetch, fixed
        extractor, provenance metadata, honest failure shapes. A failed lookup never proves absence."""
        raw_title = body.get('title')
        if raw_title is not None and not isinstance(raw_title, str):
            raise HTTPException(422, 'title must be a string')
        raw_title = raw_title or ''
        if any(ord(c) < 32 or invisible_format_char(c) for c in raw_title):
            return {'status': 'invalid', 'title': raw_title,
                    'error': 'input contains invisible control, Unicode format, or non-ASCII whitespace characters — rejected rather than silently normalized'}
        title = raw_title.strip(' ')
        if not title or len(title) < 2 or len(title) > 120:
            return {'status': 'invalid', 'error': 'a film title is required (2-120 chars)'}
        ustore = state.get('fc_store')
        if ustore is None:
            return {'status': 'unavailable', 'title': title,
                    'error': 'this deployment has no read-write store for on-demand ingestion'}
        cat = state['store']
        import datetime as _dt3
        slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')
        for check_store in (cat, ustore):
            for cand_eid in (f'film:{slug}', f'film:{slug}-film'):
                ent = await check_store.get_node(NAMESPACE, L_ENTITY, cand_eid)
                if ent is not None:
                    has_credits = False
                    for rt in ('DIRECTED', 'WROTE', 'APPEARED_IN'):
                        cr = await check_store.match_edges(NAMESPACE, from_label=L_ENTITY, to_label=L_ENTITY, type=rt, to_id=cand_eid, current_only=True, limit=1)
                        if cr:
                            has_credits = True
                            break
                    if has_credits:
                        return {'status': 'known', 'film_entity_id': cand_eid,
                                'provenance': 'catalog' if check_store is cat else 'user-ingested'}
        import urllib.request as _u3, urllib.parse as _up3
        text, final_title = None, None
        fetch_failed = False
        saw_missing = False
        saw_thin = False

        def wiki_page(cand):
            api = ('https://en.wikipedia.org/w/api.php?action=query&prop=extracts|pageprops&explaintext=1'
                   '&redirects=1&format=json&titles=' + _up3.quote(cand))
            req = _u3.Request(api, headers={'User-Agent': 'witness-demo/0.1 (verifiable-search research)'})
            with _u3.urlopen(req, timeout=15) as r:
                data = json.loads(r.read())
            pages = (data.get('query') or {}).get('pages') or {}
            return next(iter(pages.values()), {})

        def usable_film_page(page, cand):
            if 'missing' in page or not page.get('extract'):
                return None, 'missing'
            resolved_title = page.get('title') or cand
            props = page.get('pageprops') or {}
            # disambiguation, franchise, and series pages are not film entities even when their
            # prose happens to contain credits for several real films.
            if ('disambiguation' in props
                    or re.search(r'\((?:disambiguation|franchise|film series|series)\)$', resolved_title, re.I)):
                return None, 'thin'
            extract = page['extract']
            if len(extract) < 1500 or 'may refer to' in extract[:200]:
                # a present but thin/disambiguation page is NOT absence evidence:
                # it says nothing about whether a usable film article exists.
                return None, 'thin'
            if not re.search(r'\b(?:film|movie)\b', extract[:250].lower()):
                # character/franchise/concept pages often mention films and directors later in
                # the article; a film article identifies itself as a film in its opening sentence.
                return None, 'thin'
            if 'directed' not in extract[:3000].lower():
                return None, 'thin'
            return (extract[:60000], resolved_title), None

        def try_candidate(cand):
            nonlocal fetch_failed, saw_missing, saw_thin
            try:
                usable, why = usable_film_page(wiki_page(cand), cand)
            except Exception:
                fetch_failed = True
                return None
            if usable:
                return usable
            if why == 'missing':
                saw_missing = True
            else:
                saw_thin = True
            return None

        direct_candidates = ((title + ' (film)') if not title.endswith(')') else title, title, title + ' (film)')
        for cand in dict.fromkeys(direct_candidates):
            got = try_candidate(cand)
            if got:
                text, final_title = got
                break

        edition_candidates = []
        if text is None:
            try:
                search_api = ('https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=20'
                              '&srsearch=' + _up3.quote(title + ' film'))
                req = _u3.Request(search_api, headers={'User-Agent': 'witness-demo/0.1 (verifiable-search research)'})
                with _u3.urlopen(req, timeout=15) as r:
                    search_data = json.loads(r.read())
                exact_edition = re.compile(r'^' + re.escape(title) + r'\s*\(\d{4}[^)]*film\)$', re.I)
                for row in ((search_data.get('query') or {}).get('search') or []):
                    rt = (row.get('title') or '').strip()
                    if exact_edition.match(rt) and rt.lower() not in {x[0].lower() for x in edition_candidates}:
                        snippet = re.sub(r'<[^>]+>', '', row.get('snippet') or '').strip()
                        edition_candidates.append((rt, snippet[:140]))
                    if len(edition_candidates) >= 6:
                        break
            except Exception:
                fetch_failed = True

        if text is None and len(edition_candidates) > 1:
            return {'status': 'ambiguous', 'title': title,
                    'error': 'multiple exact film editions exist under this title — choose one explicitly; the engine does not guess',
                    'choices': [
                        {'choice_id': 'livefilm-' + str(i), 'label': cand_title, 'entity_id': None,
                         'disambiguating_facts': ['public-record film edition'] + ([snippet] if snippet else []),
                         'consequence': {'ingest_unseen_title': cand_title}}
                        for i, (cand_title, snippet) in enumerate(edition_candidates)
                    ]}
        if text is None and len(edition_candidates) == 1:
            got = try_candidate(edition_candidates[0][0])
            if got:
                text, final_title = got

        if text is None:
            # partial failure: if ANY fetch attempt failed, nothing definitive is known —
            # a timeout on one alias must not convert another alias's absence into a negative.
            if fetch_failed:
                return {'status': 'unavailable', 'title': title,
                        'error': 'the public record could not be fully reached — nothing is known either way; this is a failed lookup, not a negative'}
            if saw_missing and not saw_thin:
                return {'status': 'not_found', 'title': title,
                        'error': 'the public record answered and no usable film article exists under this title — a checked negative about the lookup, not about the world'}
            return {'status': 'thin_extraction', 'title': title,
                    'error': 'the public record answered but the pages under this title are too thin or not film articles — no usable source text; not a negative about the film existing'}
        sid = 'wikipedia-' + re.sub(r'[^a-z0-9]+', '-', final_title.lower()).strip('-')
        from selfgraph import SelfGraph as _SG2
        g = _SG2(store=ustore, extractor=FilmCreditExtractor(), namespace=NAMESPACE)
        await g.initialize()
        rslt = await g.insert.text(text, source_id=sid, metadata={
            'extractor_source_id': sid, 'title': final_title,
            'source': 'en.wikipedia.org', 'retrieved': 'live-fetch',
            'fetched_at': _dt3.datetime.now(_dt3.timezone.utc).strftime('%Y-%m-%d'),
        })
        if not len(rslt.relations):
            # rollback honesty: the insert already wrote the bare film entity row; a zero-credit
            # husk must not linger as an auto-seedable exact match. remove what this attempt wrote
            # so resolve reports the honest thin_extraction state instead of an empty film.
            try:
                fslug0 = re.sub(r'[^a-z0-9]+', '-', final_title.lower()).strip('-')
                for cand_eid in (f'film:{fslug0}', f'film:{fslug0}-film'):
                    ent0 = await ustore.get_node(NAMESPACE, L_ENTITY, cand_eid)
                    if ent0 is not None:
                        await ustore.delete_node(NAMESPACE, L_ENTITY, cand_eid)
            except Exception:
                pass
            return {'status': 'thin_extraction', 'title': final_title,
                    'error': 'the article fetched and ingested, but no credits could be extracted from its text — reported honestly rather than as a usable film; the empty entity row was removed'}
        fslug = re.sub(r'[^a-z0-9]+', '-', final_title.lower()).strip('-')
        feid = None
        for cand_eid in (f'film:{fslug}', f'film:{fslug}-film', f'film:{slug}', f'film:{slug}-film'):
            ent = await ustore.get_node(NAMESPACE, L_ENTITY, cand_eid)
            if ent is not None:
                feid = cand_eid
                break
        # persist the exact fetched plaintext + origin metadata: passages, offsets and
        # attribution must be servable against the SAME bytes extraction ran on, bound to
        # the actual SelfGraph source_version the extraction wrote under. atomic write:
        # a crashed or partial sidecar must never be served as version-faithful text.
        try:
            import pathlib as _pl, hashlib as _hl
            actual_sv = getattr(rslt, 'source_version', None) or (rslt.get('source_version') if isinstance(rslt, dict) else None)
            if not actual_sv:
                # the insert API does not always echo the version — resolve it from the scratch
                # store itself: the version actually bound to this source's evidence rows.
                try:
                    evrows = await ustore.match_nodes(NAMESPACE, L_EVIDENCE, equals={'source_id': sid}, limit=5)
                    svs = {e.get('source_version') for e in evrows if e.get('source_version')}
                    if len(svs) == 1:
                        actual_sv = svs.pop()
                except Exception:
                    pass
            scratch_dir = os.environ.get('WITNESS_HYDRA_SCRATCH', '/tmp/hydra-live')
            src_dir = _pl.Path(scratch_dir) / 'ingested-sources'
            src_dir.mkdir(parents=True, exist_ok=True)
            payload = json.dumps({
                'source_id': sid, 'source_version': actual_sv, 'title': final_title, 'text': text,
                'text_sha256': _hl.sha256(text.encode('utf8')).hexdigest(),
                'origin': 'live-wikipedia-fetch',
                'article_url': 'https://en.wikipedia.org/wiki/' + final_title.replace(' ', '_'),
                'fetched_at': _dt3.datetime.now(_dt3.timezone.utc).isoformat(),
                'offset_basis': 'whole-source',
                'license': 'CC BY-SA 4.0', 'license_url': 'https://en.wikipedia.org/wiki/Wikipedia:Text_of_the_Creative_Commons_Attribution-ShareAlike_4.0_International_License',
            })
            tmpf = src_dir / (sid + '.json.tmp')
            tmpf.write_text(payload)
            os.replace(tmpf, src_dir / (sid + '.json'))
        except Exception:
            pass  # sidecar persistence is additive; extraction provenance already holds the quotes
        return {'status': 'ingested', 'title': final_title, 'film_entity_id': feid, 'source_id': sid,
                'provenance': 'live-wikipedia-fetch', 'store': 'scratch',
                'persistence_note': 'user-ingested content lives on the ephemeral scratch store; re-ingesting the same title reproduces it after a cold start'}

    @app.post('/v1/catalog/credits')
    async def catalog_credits(body: dict[str, Any]):
        """Reverse credit lookup: people credited on a film, with predicates and relation ids.
        Live-mode replacement for any fixture-derived credit map: every row is graph-read."""
        store = state['store']
        raw_entity_id = body.get('entity_id')
        if raw_entity_id is not None and not isinstance(raw_entity_id, str):
            raise HTTPException(422, 'entity_id must be a string')
        if any(ord(c) < 32 or invisible_format_char(c) for c in (raw_entity_id or '')):
            return {'schema_version': 'ic-006', 'status': 'invalid', 'credits': [],
                    'error': 'input contains invisible control, Unicode format, or non-ASCII whitespace characters — rejected rather than silently normalized'}
        film_id = (raw_entity_id or '').strip(' ')
        if not film_id:
            raw_q = body.get('q')
            if raw_q is not None and not isinstance(raw_q, str):
                raise HTTPException(422, 'q must be a string')
            if any(ord(c) < 32 or invisible_format_char(c) for c in (raw_q or '')):
                return {'schema_version': 'ic-006', 'status': 'invalid', 'credits': [],
                        'error': 'input contains invisible control, Unicode format, or non-ASCII whitespace characters — rejected rather than silently normalized'}
            q = (raw_q or '').strip(' ')
            if not q:
                return {'schema_version': 'ic-006', 'status': 'empty', 'credits': [],
                        'error': 'entity_id or q required'}
            slug = re.sub(r'[^a-z0-9]+', '-', q.lower()).strip('-')
            film_id = f'film:{slug}'
            ent = await store.get_node(NAMESPACE, L_ENTITY, film_id)
            ustore_q = state.get('fc_store')
            if ent is None and ustore_q is not None:
                ent = await ustore_q.get_node(NAMESPACE, L_ENTITY, film_id)
            if ent is None:
                rows = await store.match_nodes(NAMESPACE, L_ENTITY, equals={'name': q}, limit=5)
                if ustore_q is not None:
                    try:
                        rows = rows + await ustore_q.match_nodes(NAMESPACE, L_ENTITY, equals={'name': q}, limit=5)
                    except Exception:
                        pass
                films = [r for r in rows if r.get('type') == 'Film']
                if not films:
                    return {'schema_version': 'ic-006', 'status': 'empty', 'credits': [],
                            'q': q, 'error': f'no catalog film exactly matches {q}'}
                film_id = films[0]['id']
        ent = await store.get_node(NAMESPACE, L_ENTITY, film_id)
        ustore0 = state.get('fc_store')
        if ent is None and ustore0 is not None:
            ent = await ustore0.get_node(NAMESPACE, L_ENTITY, film_id)
        if ent is None:
            return {'schema_version': 'ic-006', 'status': 'empty', 'credits': [],
                    'entity_id': film_id, 'error': f'unknown film entity {film_id}'}
        credits = []
        ustore = state.get('fc_store')
        scratch_err = None
        # provenance is tracked per edge row: catalog rows are tagged 'catalog', user-ingested
        # scratch rows 'scratch'. edge scans paginate to completion (match_all_edges) — a fixed
        # 200-row window would silently truncate credits on dense films without disclosure.
        for pred in ('DIRECTED', 'WROTE', 'PRODUCED', 'APPEARED_IN'):
            cat_rows = await match_all_edges(store, NAMESPACE, from_label=L_ENTITY, to_label=L_ENTITY, type=pred,
                                             to_id=film_id, current_only=True)
            rows = [(r, 'catalog') for r in cat_rows]
            if ustore is not None:
                try:
                    scr_rows = await match_all_edges(ustore, NAMESPACE, from_label=L_ENTITY, to_label=L_ENTITY, type=pred,
                                                     to_id=film_id, current_only=True)
                    rows = rows + [(r, 'scratch') for r in scr_rows]
                except Exception as e:
                    scratch_err = f'{type(e).__name__}: {e}'
            for r, prov in rows:
                person = await store.get_node(NAMESPACE, L_ENTITY, r['from_id'])
                if person is None and ustore is not None:
                    person = await ustore.get_node(NAMESPACE, L_ENTITY, r['from_id'])
                role = {'DIRECTED': 'directed', 'WROTE': 'wrote', 'PRODUCED': 'produced',
                        'APPEARED_IN': 'cast'}[pred]
                existing = next((c for c in credits if c['entity_id'] == r['from_id']), None)
                if existing:
                    if role not in existing['roles']:
                        existing['roles'].append(role)
                    existing['relation_ids'][role] = (r.get('props') or {}).get('id') or r.get('id')
                    continue
                credits.append({
                    'entity_id': r['from_id'],
                    'name': (person or {}).get('name') or r['from_id'],
                    'roles': [role],
                    'relation_ids': {role: (r.get('props') or {}).get('id') or r.get('id')},
                    'provenance': prov,
                })
            for c in credits:
                c.setdefault('relation_ids', {})
        # multi-source support visibility: independent-source counts per relation make the
        # survival story inspectable through the UI (e.g. fincher->fight-club carries both the
        # wikimedia-derived catalog support and the 20thcenturystudios first-party support).
        for c in credits:
            c['support'] = {}
            for role, rid in (c.get('relation_ids') or {}).items():
                try:
                    evs = await match_all_nodes(store, NAMESPACE, L_EVIDENCE, equals={'target_id': rid})
                except Exception:
                    evs = []
                if ustore is not None:
                    try:
                        evs = evs + await match_all_nodes(ustore, NAMESPACE, L_EVIDENCE, equals={'target_id': rid})
                    except Exception:
                        pass
                # span-aware dedup: rows duplicated across catalog/scratch sync copies or
                # re-ingestions of the same span are ONE support item. independence counts
                # distinct sources among deduped rows only.
                def _erow(e):
                    pr = e.get('props') or {}
                    return {
                        'source_id': pr.get('source_id') or e.get('source_id') or '',
                        'source_version': pr.get('source_version') or e.get('source_version'),
                        'start_offset': pr.get('start_offset') if pr.get('start_offset') is not None else e.get('start_offset'),
                        'end_offset': pr.get('end_offset') if pr.get('end_offset') is not None else e.get('end_offset'),
                        'quote': pr.get('quote') or e.get('quote'),
                    }
                # canonical document identity: the same byte span of the same underlying text
                # is ONE support item no matter how many source aliases carry it (a duplicate
                # ingest of the same document is not independent corroboration). rows sharing
                # span+quote across source ids merge into one canonical group whose versions
                # and aliases are preserved. genuinely independent support differs in span or
                # quote and stays distinct.
                groups = {}
                for e in evs:
                    r = _erow(e)
                    if r['start_offset'] is not None and r['end_offset'] is not None:
                        canon = ('span', r['start_offset'], r['end_offset'], r['quote'] or '')
                    else:
                        canon = ('quote', r['quote'] or '', r['source_id'])
                    if canon in groups:
                        g = groups[canon]
                        if r['source_id'] not in g['aliases']:
                            g['aliases'].append(r['source_id'])
                        if r['source_version'] and r['source_version'] not in g['versions']:
                            g['versions'].append(r['source_version'])
                        continue
                    groups[canon] = {
                        'source_id': r['source_id'], 'source_version': r['source_version'],
                        'start_offset': r['start_offset'], 'end_offset': r['end_offset'],
                        'quote': r['quote'], 'aliases': [r['source_id']],
                        'versions': [r['source_version']] if r['source_version'] else [],
                    }
                deduped = list(groups.values())
                # canonical documents via alias-overlap union: two rows are the same document
                # when their source-alias sets overlap (a duplicate ingest shares spans with
                # its origin document). independent_sources counts those documents.
                parent = list(range(len(deduped)))
                def find(x):
                    while parent[x] != x:
                        parent[x] = parent[parent[x]]; x = parent[x]
                    return x
                for i in range(len(deduped)):
                    for j in range(i + 1, len(deduped)):
                        if set(deduped[i]['aliases']) & set(deduped[j]['aliases']):
                            pi, pj = find(i), find(j)
                            if pi != pj:
                                parent[pi] = pj
                docs = {}
                for i, row in enumerate(deduped):
                    docs.setdefault(find(i), []).append(row)
                srcs = sorted({a for row in deduped for a in row['aliases']} - {''})
                c['support'][role] = {'evidence_count': len(deduped), 'independent_sources': len(docs),
                                      'source_ids': srcs, 'rows': [
                                          {k: v for k, v in row.items() if k != 'quote'} for row in deduped]}
        # provenance correction for scratch-sourced rows: when the support evidence binds to a
        # live-ingested source version, the credit is visitor-supplied with the true origin —
        # never bare 'scratch' with no attribution chain.
        _ing_map = _load_ingested_sources()
        for c in credits:
            if c.get('provenance') != 'scratch':
                continue
            bound = None
            for role, sup in (c.get('support') or {}).items():
                for r in (sup.get('rows') or []):
                    meta = _ing_map.get(r.get('source_id') or '')
                    if meta and r.get('source_version') and r.get('source_version') == meta.get('source_version'):
                        bound = meta
                        break
                if bound: break
            if bound is not None:
                c['provenance'] = 'visitor-supplied'
                c['origin'] = {
                    'type': bound.get('origin', 'live-wikipedia-fetch'),
                    'article_url': bound.get('article_url'),
                    'fetched_at': bound.get('fetched_at'),
                    'offset_basis': bound.get('offset_basis', 'whole-source'),
                    'license': bound.get('license'),
                    'license_url': bound.get('license_url'),
                    'attribution_title': _attribution_title_for(bound, ''),
                }
        credits.sort(key=lambda c: (c['roles'][0] != 'directed', c['entity_id']))
        resp = {'schema_version': 'ic-006', 'status': 'ok', 'film': {'entity_id': film_id, 'name': ent.get('name')},
                'credits': credits, 'snapshot_id': NAMESPACE}
        if scratch_err is not None:
            # honest degradation: scratch credits could not be scanned — the response is
            # catalog-only and says so rather than silently dropping user-ingested rows.
            resp['scratch_incomplete'] = scratch_err
        return _retag_live_provenance(resp)

    @app.post('/v1/firstcall/prerequisites')
    async def firstcall_prerequisites(body: dict[str, Any]):
        raw_nct = body.get('nct_id')
        if raw_nct is not None and not isinstance(raw_nct, str):
            return {'status': 'failed', 'errors': [{'code': 'bad_request', 'message': 'nct_id must be a string — nothing was checked', 'retryable_hint': False}]}
        if any(ord(c) < 32 or invisible_format_char(c) for c in (raw_nct or '')):
            return {'status': 'failed', 'errors': [{'code': 'invalid_input', 'message': 'input contains invisible control, Unicode format, or non-ASCII whitespace characters — rejected rather than silently normalized', 'retryable_hint': False}]}
        raw_stripped = (raw_nct or '').strip(' ')
        nct = raw_stripped.upper()
        canonicalization_note = None
        if raw_stripped and raw_stripped != nct:
            canonicalization_note = f'input {raw_stripped!r} canonicalized to {nct!r} — disclosed, not silent'
        if not nct:
            return {'status': 'failed', 'errors': [{'code': 'bad_request', 'message': 'nct_id required', 'retryable_hint': False}]}
        if not re.fullmatch(r'NCT\d{8}', nct):
            # a malformed identifier is not a study: answering empty here would fabricate
            # a checked-negative about a thing that cannot exist in the registry.
            return {'status': 'failed', 'errors': [{'code': 'invalid_input', 'message': f'{nct!r} is not a valid registry identifier (expected NCT followed by 8 digits) — nothing was checked', 'retryable_hint': False}]}
        from witness_engine.maintenance import Overlay, evidence_for, empty_overlay
        from selfgraph.ids import entity_id
        from selfgraph._serde import L_ENTITY
        fc_ns = 'witness-firstcall-v1'
        store = state.get('fc_store') or state['store']
        overlay = empty_overlay()
        errors = []
        raw_overlay = body.get('overlay')
        if raw_overlay:
            if not isinstance(raw_overlay, dict):
                return {'status': 'failed', 'errors': [overlay_error('overlay must be an object')]}
            overlay = Overlay(overlay_id=raw_overlay.get('overlay_id') or f'overlay-{uuid4().hex[:12]}')
            overlay.had_operations = bool(raw_overlay.get('withdraw_assertions') or raw_overlay.get('withdraw_evidence') or raw_overlay.get('withdraw_sources') or raw_overlay.get('replace_sources'))
            fc_allowed = {'overlay_id', 'withdraw_assertions', 'withdraw_evidence', 'withdraw_sources', 'replace_sources'}
            for bad in sorted(set(raw_overlay) - fc_allowed):
                errors.append(overlay_error(f'unsupported overlay key: {bad}'))
            for field_name, target_set in (('withdraw_assertions', overlay.withdrawn_assertions),
                                           ('withdraw_evidence', overlay.withdrawn_evidence),
                                           ('withdraw_sources', overlay.withdrawn_sources)):
                values = raw_overlay.get(field_name) or []
                if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                    errors.append(overlay_error(f'{field_name} must be a list of strings'))
                    continue
                target_set.update(values)
            if errors:
                return {'status': 'failed', 'errors': errors}
            # replace_sources: isolated changed-source re-extraction with versioned quotes (sandbox only)
            from witness_engine.firstcall.extractor import TrialPrereqExtractor
            expected_sid = f'clinicaltrials-gov-{nct.lower()}'
            for i, item in enumerate(raw_overlay.get('replace_sources') or []):
                rsid = item.get('source_id')
                rtext = item.get('normalized_text')
                if rsid != expected_sid:
                    errors.append(overlay_error(f'replace_sources[{i}] target mismatch: replacement must concern the queried record source {expected_sid}'))
                    continue
                if not isinstance(rtext, str) or not rtext.strip():
                    errors.append(overlay_error(f'replace_sources[{i}] needs normalized_text'))
                    continue
                if len(rtext) > 100000:
                    errors.append(overlay_error('replacement text exceeds the overlay size bound'))
                    continue
                if re.search(CREDENTIAL_RE, rtext):
                    errors.append(overlay_error('replacement text failed the redaction screen'))
                    continue
                overlay.withdrawn_sources.add(rsid)
                if not hasattr(overlay, 'replaced_sources'):
                    overlay.replaced_sources = set()
                overlay.replaced_sources.add(rsid)
                extractor = TrialPrereqExtractor()
                ext = await extractor.extract(ParsedDocument(text=rtext, media_type='text/plain', metadata={
                    'nct_id': nct, 'title': nct, 'extractor_source_id': rsid}))
                fc_overlay_version = 'overlay:' + overlay.overlay_id + ':' + rsid + ':' + hashlib.blake2b(rtext.encode('utf-8'), digest_size=8).hexdigest()
                for rel in ext.relations:
                    data = rel if isinstance(rel, dict) else rel.model_dump(mode='json')
                    evlist = []
                    for j, ev in enumerate(data.get('evidence', [])):
                        evlist.append({
                            'evidence_id': 'overlay:' + hashlib.blake2b(json.dumps([overlay.overlay_id, rsid, i, j, data['from_entity'], data['type'], data['to_entity'], ev.get('quote'), ev.get('start_offset'), ev.get('end_offset')], sort_keys=True).encode(), digest_size=10).hexdigest(),
                            'source_id': rsid,
                            'source_version': fc_overlay_version,
                            'chunk_id': None,
                            'quote': ev.get('quote'),
                            'start_offset': ev.get('start_offset'),
                            'end_offset': ev.get('end_offset'),
                            'provenance': 'visitor-supplied',
                        })
                    relprops = data.get('properties') or {}
                    overlay.added_facts.append({
                        'id': scoped_relation_id(data['from_entity'], data['type'], data['to_entity'], relprops),
                        'from_id': data['from_entity'], 'type': data['type'], 'to_id': data['to_entity'],
                        'evidence': evlist,
                        # extractor relation properties (qualifiers, completion_scope) must survive
                        # the overlay path exactly as they do the ingest path — a replace_sources
                        # re-extraction of 'Completion of the Treatment Period ...' that loses the
                        # scope would regress the question copy to whole-study wording.
                        'properties': dict(relprops),
                    })
            if errors:
                return {'status': 'failed', 'errors': errors}
        trial_eid = entity_id('Trial', nct)
        ingested = await _trial_is_ingested(store, fc_ns, nct)
        existing = await store.get_node(fc_ns, L_ENTITY, trial_eid) if ingested else None
        freshness = None
        if existing is not None:
            freshness = {
                'registry_status': 'known',
                'live_fetch_performed': False,
                'ingested_at': existing.get('created_at'),
                'display_rule': 'this record was already in the graph; it was not just retrieved from the live registry. the writable scratch store is process-scoped: it does not survive an engine restart, and any record re-fetches live from the registry on its next touch after one',
            }
        if existing is None and re.fullmatch(r'NCT\d{8}', nct):
            # lazy on-demand ingestion: a catalog or unseen id ingests live on first touch.
            # honest failure shapes (not_found/unavailable) come back as-is, never fabricated.
            outcome = await _ingest_trial(store, fc_ns, nct)
            if outcome['status'] != 'ingested' and outcome['status'] != 'known':
                return outcome
            if outcome['status'] == 'ingested':
                from datetime import datetime, timezone
                freshness = {
                    'registry_status': 'ingested',
                    'live_fetch_performed': True,
                    'fetched_at': datetime.now(timezone.utc).isoformat(),
                    'display_rule': 'this record was fetched live from ClinicalTrials.gov at the time shown',
                }
            else:
                existing = await store.get_node(fc_ns, L_ENTITY, trial_eid)
                freshness = {
                    'registry_status': 'known',
                    'live_fetch_performed': False,
                    'ingested_at': (existing or {}).get('created_at'),
                    'display_rule': 'this record was already in the graph; it was not just retrieved from the live registry. the writable scratch store is process-scoped: it does not survive an engine restart, and any record re-fetches live from the registry on its next touch after one',
                }
        rows = []
        for rtype in ('REQUIRES_COMPLETION_OF', 'REQUIRES_PRIOR_PARTICIPATION_IN'):
            rows += await match_all_edges(store, fc_ns, from_label=L_ENTITY, to_label=L_ENTITY, type=rtype, from_id=trial_eid, current_only=True)
        rows = [r for r in rows if r['props']['id'] not in overlay.withdrawn_assertions]
        for fact in overlay.added_facts:
            if fact.get('from_id') == trial_eid and fact['type'] in ('REQUIRES_COMPLETION_OF', 'REQUIRES_PRIOR_PARTICIPATION_IN') and fact['id'] not in overlay.withdrawn_assertions:
                rows.append({'props': {'id': fact['id'], 'properties_json': json.dumps(fact.get('properties') or {})}, 'type': fact['type'], 'to_id': fact['to_id'], '_overlay_fact': fact})
        prereqs = []
        rights = {}
        replaced = getattr(overlay, 'replaced_sources', set())
        kept_rows = []
        for row in rows:
            if row.get('_overlay_fact') or not replaced:
                kept_rows.append(row)
                continue
            # every support row must be checked: a relation backed by a live source beyond
            # an arbitrary limit must survive replacement of its other sources
            raw_ev = await match_all_nodes(store, fc_ns, L_EVIDENCE, equals={'target_id': row['props']['id']})
            raw_sources = {e.get('source_id') for e in raw_ev}
            if raw_sources and raw_sources <= replaced:
                continue  # superseded: source replacement re-derives truth; old-version assertion dropped
            kept_rows.append(row)
        rows = kept_rows
        for row in rows:
            if row.get('_overlay_fact'):
                ev = [e for e in (row['_overlay_fact'].get('evidence') or [])
                      if e.get('evidence_id') not in overlay.withdrawn_evidence]
            else:
                ev = await evidence_for(store, fc_ns, row['props']['id'], overlay)
            target = row['to_id'].split(':', 1)[-1].upper()
            support = []
            for e in ev:
                support.append({
                    'evidence_id': e['evidence_id'], 'source_id': e['source_id'], 'source_version': e['source_version'],
                    'quote': e['quote'], 'start_offset': e['start_offset'], 'end_offset': e['end_offset'],
                    'chunk_id': e.get('chunk_id'),
                    'offset_basis': 'chunk' if e.get('chunk_id') else 'whole-source',
                    'provenance': e.get('provenance', 'catalog'),
                })
                key = f"{e['source_id']}/{e['source_version']}"
                if e.get('provenance') == 'visitor-supplied':
                    rights[key] = {
                        'license': None, 'license_url': None, 'attribution_title': 'visitor-supplied sandbox text',
                        'attribution_url': None, 'attribution_required': False, 'modified': True,
                        'modification_note': 'ephemeral visitor input; not registry data',
                    }
                else:
                    rights[key] = {
                        'license': None, 'license_url': 'https://clinicaltrials.gov/about-site/terms-conditions',
                        'attribution_title': 'ClinicalTrials.gov', 'attribution_url': f"https://clinicaltrials.gov/study/{nct}",
                        'attribution_required': True, 'modified': True,
                        'modification_note': 'eligibility criteria excerpted verbatim; record rendered to plain text — no license claimed; registry terms (international copyright, possible third-party content) govern',
                        'terms_url': 'https://clinicaltrials.gov/about-site/terms-conditions',
                        'source_url': f"https://clinicaltrials.gov/study/{nct}", 'locator': 'eligibilityCriteria',
                    }
            # qualifier verbs from the criteria text (vaccinated/treated/enrolled/completed) —
            # the phone question must use the exact wording the record used, never a generic collapse.
            import json as _js4
            try:
                relprops = _js4.loads((row.get('props') or {}).get('properties_json') or '{}')
            except Exception:
                relprops = {}
            qualifiers = relprops.get('qualifiers') or []
            # scope identity bound per support row, derived from each citation's own quote AFTER
            # withdrawal filtering: distinct scoped assertions ('First Period' vs 'Second Period')
            # merge into one graph edge because relation identity is the bare triple, so merged
            # edge properties cannot speak for individual citations — the quote can.
            if row['type'] == 'REQUIRES_COMPLETION_OF':
                for s in support:
                    s['completion_scope'] = _completion_scope_from_quote(s.get('quote') or '')
            scopes = sorted({s.get('completion_scope') for s in support if s.get('completion_scope')}) if row['type'] == 'REQUIRES_COMPLETION_OF' else []
            completion_scope = relprops.get('completion_scope') if len(scopes) <= 1 else None
            if scopes:
                completion_scope = scopes[0] if len(scopes) == 1 else completion_scope
            multi_scope = len(scopes) > 1
            supported = bool(support)
            prereqs.append({
                'assertion_id': row['props']['id'], 'predicate': row['type'], 'target_nct': target,
                'status': 'current', 'support': support,
                # asserted-vs-absent distinction: an edge whose every citation was withdrawn is
                # still an asserted relation (the extraction DID find it) but carries no current
                # support — API consumers must not render it as a live requirement. explicit
                # support_status, never implied by an empty list alone.
                'support_status': 'supported' if supported else 'asserted-no-current-support',
                'qualifiers': qualifiers,
                'completion_scope': completion_scope,
                'verbatim_clause': (support[0]['quote'] if support else None),
                # scope-honest labels: completion of a treatment period/phase/part is NOT completion
                # of the whole study. when the exact object is unknown, defer rather than overstate.
                # an unsupported assertion is labeled for what it is, not as a live requirement.
                'kind_label': (
                    'asserted but currently unsupported — citations withdrawn or superseded' if not supported else
                    (('requires completion of multiple distinctly scoped objects in the earlier study — read each citation, scopes differ'
                      if multi_scope else
                      (f'requires completion of {completion_scope} in the earlier study' if completion_scope else 'requires completion described in the exact registry words (scope not separately extracted)'))
                     if row['type'] == 'REQUIRES_COMPLETION_OF'
                     else (f'requires prior participation in the earlier study ({qualifiers[0]})' if qualifiers else 'requires prior participation in the earlier study'))),
            })
        # study identity the phone screen must show: the official title plus the dated source.
        # title comes from the trial entity properties written at ingest; the retrieval date
        # from the source version metadata — both graph-read, never client memory.
        study_title = None
        retrieved_date = None
        try:
            ent_node = await store.get_node(fc_ns, L_ENTITY, trial_eid)
            if ent_node:
                import json as _js2
                try:
                    tprops = _js2.loads(ent_node.get('properties_json') or '{}')
                except Exception:
                    tprops = {}
                study_title = tprops.get('display_title')
        except Exception:
            pass
        current_sv_id = None
        try:
            svs = await match_all_nodes(store, fc_ns, 'SourceVersion', equals={'source_id': f'clinicaltrials-gov-{nct.lower()}'})
            # bind date/title to the CURRENT source version, not an arbitrary one of several
            svs = sorted(svs, key=lambda s: s.get('created_at') or '', reverse=True)
            if svs:
                # content-addressed version identity: sv ids derive from a digest of the exact
                # fetched registry content, so this is a stored non-empty content binding.
                current_sv_id = svs[0].get('id')
            for sv in svs[:1]:
                import json as _js3
                try:
                    meta = _js3.loads(sv.get('metadata_json') or '{}')
                except Exception:
                    meta = {}
                retrieved_date = retrieved_date or meta.get('retrieved')
                study_title = study_title or meta.get('title')
        except Exception:
            pass
        resp = {
            'schema_version': 'ic-006', 'nct_id': nct, 'status': 'ok' if prereqs else 'empty',
            'prerequisites': prereqs, 'rights_by_source': rights,
            'note': 'states only what the eligibility criteria text states; not an eligibility verdict for any person',
        }
        if canonicalization_note:
            resp['canonicalization_disclosed'] = canonicalization_note
        if study_title:
            resp['study_title'] = study_title
        if retrieved_date:
            resp['source_retrieved'] = retrieved_date
        if current_sv_id:
            resp['source_version'] = current_sv_id
        resp['source_url'] = f'https://clinicaltrials.gov/study/{nct}'
        if freshness is not None:
            resp['registry_freshness'] = freshness
        if getattr(overlay, 'had_operations', False) or overlay.withdrawn_assertions or overlay.withdrawn_evidence or overlay.withdrawn_sources or overlay.added_facts:
            # scoped reference: the pinned current study source version plus a digest of the
            # exact overlay content — every operation type INCLUDING the full replacement
            # source text (two zero-yielding but different replacement texts can never collide).
            # the caller-chosen overlay_id never enters the digest.
            _rov = {}
            try:
                _rov = raw_overlay or {}
            except Exception:
                _rov = {}
            overlay_digest = hashlib.blake2b(json.dumps({
                'added_facts': sorted(str(f.get('id')) for f in overlay.added_facts),
                'added_evidence': sorted(str(e.get('evidence_id')) for f in overlay.added_facts for e in (f.get('evidence') or [])),
                'added_versions': sorted(str(e.get('source_version')) for f in overlay.added_facts for e in (f.get('evidence') or [])),
                'withdrawn_assertions': sorted(overlay.withdrawn_assertions),
                'withdrawn_evidence': sorted(overlay.withdrawn_evidence),
                'withdrawn_sources': sorted(overlay.withdrawn_sources),
                'replace_sources': sorted(json.dumps(rs, sort_keys=True) for rs in (_rov.get('replace_sources') or [])),
            }, sort_keys=True).encode(), digest_size=10).hexdigest()
            resp['evaluated_under'] = {
                'overlay_applied': True,
                'reference': f"sandbox:{fc_ns}:{current_sv_id or 'unverified-study-version'}:overlay:{overlay_digest}",
                'snapshot': None,
                'snapshot_verified': False,
                'note': 'reference binds the pinned current study source version and the exact overlay content digest; no store byte identity is verified for the trial namespace',
            }
        try:
            from .answer_composer import compose_firstcall
            resp['answer_composer'] = await compose_firstcall(resp)
        except Exception as e:
            # composition is an optional wording layer; deterministic receipts must never fail because of it
            resp['answer_composer'] = {
                'surface': 'firstcall', 'model': None, 'status': 'fallback', 'composer': 'deterministic',
                'fallback_reason': 'composer internal error: ' + type(e).__name__,
            }
        return resp

    @app.get('/v1/firstcall/registry/{nctid}')
    async def firstcall_registry_fetch(nctid: str):
        """On-demand ingestion of an unknown public ClinicalTrials.gov ID: bounded live fetch
        of the official v2 record, SelfGraph extraction, ingest into witness-firstcall-v1.
        Returns the ingestion outcome; never fabricates on failure."""
        if any(ord(c) < 32 or invisible_format_char(c) for c in nctid):
            return {'status': 'failed', 'errors': [{'code': 'invalid_input', 'message': 'input contains invisible control, Unicode format, or non-ASCII whitespace characters — rejected rather than silently normalized', 'retryable_hint': False}]}
        nct = nctid.strip(' ').upper()
        if not re.fullmatch(r'NCT\d{8}', nct):
            return {'status': 'failed', 'errors': [{'code': 'bad_request', 'message': 'not a valid NCT id shape', 'retryable_hint': False}]}
        from selfgraph.ids import entity_id
        from selfgraph._serde import L_ENTITY
        fc_ns = 'witness-firstcall-v1'
        store = state.get('fc_store') or state['store']
        trial_eid = entity_id('Trial', nct)
        # bare entity presence is not ingestion: cross-reference extraction creates stub
        # entities for mentioned NCTs. Only a SourceVersion proves a real retrieval happened.
        if await _trial_is_ingested(store, fc_ns, nct):
            existing = await store.get_node(fc_ns, L_ENTITY, trial_eid)
            ingested_at = (existing or {}).get('created_at')
            return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'known',
                    'ingested': False, 'note': 'record already in the process-scoped writable graph; no re-fetch performed. scratch contents do not survive engine restart — records re-fetch live on next touch',
                    'registry_freshness': {
                        'registry_status': 'known',
                        'live_fetch_performed': False,
                        'ingested_at': ingested_at,
                        'display_rule': 'this record was already in the graph; it was NOT just retrieved — show the original ingest date, never a just-fetched claim',
                    }}
        url = f'https://clinicaltrials.gov/api/v2/studies/{nct}?fields=protocolSection'
        import urllib.request as _ur
        try:
            req = _ur.Request(url, headers={'User-Agent': 'witness-firstcall-research/0.1'})
            with _ur.urlopen(req, timeout=15) as r:
                payload = r.read(2_000_000)
            study = json.loads(payload)
        except Exception as e:
            import urllib.error as _ue
            if isinstance(e, _ue.HTTPError) and e.code == 404:
                return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'not_found',
                        'ingested': False,
                        'errors': [{'code': 'registry_not_found', 'message': 'registry has no record for this id', 'retryable_hint': False}],
                        'note': 'no record ingested; id absent from the live registry'}
            if isinstance(e, _ue.HTTPError) and e.code == 400:
                # registry-side format validation rejects the id itself: distinct from both
                # 'not found' (valid id, no record) and 'unavailable' (fetch failed).
                return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'invalid_id',
                        'ingested': False,
                        'errors': [{'code': 'registry_invalid_id', 'message': 'registry rejects this id as malformed (HTTP 400)', 'retryable_hint': False}],
                        'note': 'no record ingested; the id itself is invalid per the live registry'}
            return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'unavailable',
                    'ingested': False,
                    'errors': [{'code': 'registry_unreachable', 'message': f'live registry fetch failed: {type(e).__name__}', 'retryable_hint': True}],
                    'note': 'no record ingested; no cached or fabricated substitute exists for unknown ids'}
        if not isinstance(study, dict) or 'protocolSection' not in study:
            # an unparseable registry response is NOT evidence of absence: honest distinct class
            return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'unparseable_response',
                    'ingested': False,
                    'errors': [{'code': 'registry_unparseable', 'message': 'registry responded without a protocol section; cannot distinguish absent record from changed schema', 'retryable_hint': True}],
                    'note': 'no record ingested; an unexpected response shape cannot prove absence'}
        from witness_engine.firstcall.extractor import TrialPrereqExtractor, trial_text
        from selfgraph import SelfGraph
        text = trial_text(study)
        ident = study['protocolSection'].get('identificationModule', {})
        sid = f'clinicaltrials-gov-{nct.lower()}'
        retrieved = time.strftime('%Y-%m-%d')
        g = SelfGraph(store=store, extractor=TrialPrereqExtractor(), namespace=fc_ns)
        try:
            r = await g.insert.text(text, source_id=sid, metadata={
                'extractor_source_id': sid, 'title': ident.get('briefTitle', nct), 'nct_id': nct,
                'registry': 'ClinicalTrials.gov', 'retrieved': retrieved,
            })
        except Exception as e:
            return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'ingest_failed',
                    'ingested': False,
                    'errors': [{'code': 'ingest_error', 'message': str(e)[:160], 'retryable_hint': True}]}
        return {'schema_version': 'ic-006', 'nct_id': nct, 'status': 'ingested',
                'ingested': True, 'source_id': sid, 'title': ident.get('briefTitle', nct),
                'retrieved': retrieved, 'registry_url': f'https://clinicaltrials.gov/study/{nct}',
                'registry_freshness': {
                    'registry_status': 'ingested',
                    'live_fetch_performed': True,
                    'fetched_at': retrieved,
                    'display_rule': 'this record was genuinely just retrieved live from the registry — a just-fetched claim is accurate for this response only',
                },
                'note': 'live registry record extracted and ingested; query prerequisites for exact support'}

    @app.post('/v1/maintenance/impact')
    async def post_impact(body: dict[str, Any]):
        raw_ids = body.get('collection_ids')
        if raw_ids is not None:
            if not isinstance(raw_ids, list) or not all(isinstance(x, str) for x in raw_ids):
                raise HTTPException(422, 'collection_ids must be a list of strings')
        # explicit empty list means exactly none — absence (null) means all saved.
        requested = [c['collection_id'] for c in saved_collections()] if raw_ids is None else raw_ids
        coll = [c for c in saved_collections() if c['collection_id'] in requested]
        if not coll:
            raise HTTPException(404, 'no known collection_id')
        overlay, errors = await build_overlay(body.get('overlay'), store=state['store'])
        if errors:
            return {'schema_version': 'ic-006', 'status': 'failed', 'errors': errors}
        # effective-corpus alignment: /query evaluates constraints over catalog + harvested
        # scratch facts in one unified pass. impact prediction AND the oracle must score the
        # same corpus — an impact computed over catalog-only while queries see scratch facts
        # validates a fiction (false skipped collections, false rerun_all_equivalent).
        fc = state.get('fc_store')
        harvest_err = None
        if fc is not None:
            try:
                seen_fact_ids = {f.get('id') for f in overlay.added_facts}
                by_id_impact = {f.get('id'): f for f in overlay.added_facts}
                for coll_item in coll:
                    for cons in (coll_item.get('constraints') or []):
                        pred, sid = cons.get('predicate'), cons.get('seed_id')
                        if not pred or not sid:
                            continue
                        rows = await match_all_edges(
                            fc, NAMESPACE, from_label=L_ENTITY, to_label=L_ENTITY,
                            type=pred, from_id=sid, current_only=True)
                        if not rows:
                            continue
                        evmap = await batched_evidence(fc, NAMESPACE, [r['props']['id'] for r in rows], empty_overlay())
                        for row in rows:
                            rid = row['props']['id']
                            colliding_user_fact = by_id_impact.get(rid) if rid in seen_fact_ids else None
                            if rid in seen_fact_ids and colliding_user_fact is None:
                                continue
                            evs = [{
                                'evidence_id': ev.get('evidence_id') or ev.get('id'),
                                'source_id': ev.get('source_id'), 'source_version': ev.get('source_version'),
                                'chunk_id': ev.get('chunk_id'),
                                'quote': ev.get('quote'), 'start_offset': ev.get('start_offset'),
                                'end_offset': ev.get('end_offset'), 'provenance': ev.get('provenance', 'user-ingested'),
                            } for ev in evmap.get(rid, [])]
                            evs = [e for e in evs if e.get('evidence_id') and e.get('source_id') and e.get('quote')]
                            if not evs:
                                continue
                            if colliding_user_fact is not None:
                                # scratch assertion collides with a user-supplied addition: the
                                # changed corpus needs the UNION of evidence, but the baseline must
                                # carry ONLY the scratch evidence — the user's contribution is the
                                # change itself. scratch evidence ids are recorded so the baseline
                                # split below can reconstruct exactly what pre-existed.
                                existing_ids = {e.get('evidence_id') for e in (colliding_user_fact.get('evidence') or [])}
                                merged_new = [e for e in evs if e.get('evidence_id') not in existing_ids]
                                colliding_user_fact.setdefault('evidence', []).extend(merged_new)
                                colliding_user_fact['_scratch_evidence'] = evs
                                colliding_user_fact['_scratch_present'] = True
                                continue
                            overlay.added_facts.append({
                                'id': rid, 'from_id': row['props'].get('from_id') or sid, 'type': pred,
                                'to_id': row['to_id'], 'evidence': evs, 'scratch_harvested': True,
                            })
                            seen_fact_ids.add(rid)
            except Exception as exc:
                harvest_err = exc
        if harvest_err is not None:
            # explicit failure, never a silently degraded validation: a partial or absent
            # scratch read means the impact corpus is not the query corpus and any
            # rerun_all_equivalent=True would be unproven.
            return {'schema_version': 'ic-006', 'status': 'failed',
                    'errors': [{'code': 'scratch_unreadable',
                                'message': f'scratch store read failed ({str(harvest_err)[:140]}); refusing to validate impact over a corpus smaller than the one queries see',
                                'retryable_hint': True}]}
        # baseline carries the same harvested scratch facts WITHOUT the withdrawals — the
        # corpus is identical on both sides and the delta is exactly the requested operations.
        from witness.maintenance import Overlay as _Ov
        base_overlay = _Ov(overlay_id=(overlay.overlay_id or 'overlay') + '-base')
        base_overlay.added_facts = [dict(f) for f in overlay.added_facts if f.get('scratch_harvested')]
        for f in overlay.added_facts:
            if f.get('_scratch_present') and f.get('_scratch_evidence'):
                bf = dict(f)
                bf['evidence'] = [dict(e) for e in f['_scratch_evidence']]
                bf['scratch_harvested'] = True
                base_overlay.added_facts.append(bf)
        out = await maintenance_impact(state['store'], NAMESPACE, coll, overlay, base_overlay=base_overlay)
        return {'schema_version': 'ic-006', 'status': 'ok', 'snapshot_id': NAMESPACE,
                'rights_by_source': collect_rights(out), **out}

    # current-version index over catalog evidence, built lazily once per boot: a passage
    # request is bound to the versions the catalog actually carries NOW — an echoed stale or
    # fabricated version is a partial failure, never silently served text.
    version_index: dict[str, set] = {}
    version_index_built = False

    async def current_versions() -> dict[str, set]:
        nonlocal version_index_built
        if version_index_built:
            return version_index
        # evidence rows are flat dicts (row['id'], row['source_id'], ...). a scan failure is
        # NOT silently empty: the index stays unbuilt and version validation then fails closed
        # (partial, never serving unverified text).
        nodes = await match_all_nodes(state['store'], NAMESPACE, L_EVIDENCE)
        for n in nodes:
            sid, sv = n.get('source_id'), n.get('source_version')
            if sid and sv:
                version_index.setdefault(sid, set()).add(sv)
        version_index_built = True
        return version_index

    @app.get('/v1/sources/{source_id}/versions/{source_version}/passage')
    async def get_passage(source_id: str, source_version: str, start: int = Query(0), end: int = Query(120)):
        idx = DOC_INDEX.get(source_id)
        if idx is None:
            # live-fetched ingested sources carry their exact fetched plaintext in the scratch
            # sidecar: passages are served against the same bytes extraction ran on, with
            # whole-source offsets and the canonical article link — never catalog text.
            ing = _load_ingested_sources().get(source_id)
            if ing is not None and ing.get('text'):
                # version fidelity is verified, never echoed: the persisted text is bound to the
                # exact SelfGraph source_version extraction wrote under. a wrong or missing version
                # is a partial failure with null passage — serving the bytes anyway would fabricate
                # version fidelity (chain-reproduced defect: AREDS version echoed film text).
                bound_sv = ing.get('source_version')
                import hashlib as _hl2
                if _hl2.sha256(ing['text'].encode('utf8')).hexdigest() != ing.get('text_sha256'):
                    return {'schema_version': 'ic-006', 'status': 'partial', 'source_id': source_id, 'source_version': source_version, 'passage': None,
                            'errors': [error('content_digest_mismatch', 'the persisted source text fails its own recorded digest — nothing is served', False)]}
                if not bound_sv or source_version != bound_sv:
                    return {'schema_version': 'ic-006', 'status': 'partial', 'source_id': source_id, 'source_version': source_version, 'passage': None,
                            'current_versions': [bound_sv] if bound_sv else [],
                            'errors': [error('version_unavailable', 'the requested version is not the version this source text is bound to — the passage is not served against it', False)]}
                itext = ing['text']
                if start < 0 or end < start or start > len(itext):
                    return {'schema_version': 'ic-006', 'status': 'failed', 'source_id': source_id, 'source_version': source_version, 'passage': None,
                            'errors': [error('offsets_invalid', f'requested span [{start},{end}) is outside the source text of length {len(itext)}', False)]}
                return {
                    'schema_version': 'ic-006', 'status': 'ok', 'source_id': source_id, 'source_version': source_version,
                    'title': ing.get('title'), 'corpus': ('first-party-studio-fetch' if ing.get('origin') == 'first-party-studio-fetch' else 'user-ingested-live-fetch'), 'start': start, 'end': min(end, len(itext)),
                    'passage': itext[start:end], 'raw_locator': f'ingested-sources/{source_id}',
                    'offset_basis': ing.get('offset_basis', 'whole-source'),
                    'retrieved_at': ing.get('fetched_at'), 'effective_at': None,
                    'origin': {'type': ing.get('origin', 'live-wikipedia-fetch'), 'article_url': ing.get('article_url'),
                               'fetched_at': ing.get('fetched_at'), 'offset_basis': ing.get('offset_basis', 'whole-source')},
                    'rights_by_source': {f'{source_id}/{source_version}': {
                        'license': ing.get('license'), 'license_url': ing.get('license_url'),
                        'attribution_title': _attribution_title_for(ing, source_id),
                        'attribution_url': ing.get('article_url'), 'attribution_required': True, 'modified': True,
                        'modification_note': 'plaintext extract of the live article; formatting and non-text content removed'}},
                }
            return {'schema_version': 'ic-006', 'status': 'partial', 'source_id': source_id, 'source_version': source_version, 'passage': None, 'errors': [error('source_unavailable', 'original source text is unavailable for this source', False)], **rights_for(source_id)}
        try:
            versions = await current_versions()
            index_ok = version_index_built
        except Exception:
            versions, index_ok = {}, False
        known = versions.get(source_id) or set()
        if not index_ok:
            return {'schema_version': 'ic-006', 'status': 'partial', 'source_id': source_id, 'source_version': source_version,
                    'passage': None,
                    'errors': [error('version_unverifiable', 'the current-version index could not be built — version fidelity cannot be verified, so no passage is served', False)], **rights_for(source_id)}
        if source_version not in known:
            # the catalog carries this source but NOT under the requested version: echoing text
            # against it would fabricate version fidelity. partial, honest, no passage.
            return {'schema_version': 'ic-006', 'status': 'partial', 'source_id': source_id, 'source_version': source_version,
                    'passage': None, 'current_versions': sorted(known),
                    'errors': [error('version_unavailable', 'the requested version is not a current catalog version of this source — the passage is not served against it', False)], **rights_for(source_id)}
        text = load_doc_text(idx)
        if not text:
            return {'schema_version': 'ic-006', 'status': 'partial', 'source_id': source_id, 'source_version': source_version, 'passage': None, 'errors': [error('source_unavailable', 'the original source row is not packaged in this deployment — no passage exists to serve', False)], **rights_for(source_id)}
        if start < 0 or end < start or start > len(text):
            return {'schema_version': 'ic-006', 'status': 'failed', 'source_id': source_id, 'source_version': source_version, 'passage': None,
                    'errors': [error('offsets_invalid', f'requested span [{start},{end}) is outside the source text of length {len(text)}', False)], **rights_for(source_id)}
        return {
            'schema_version': 'ic-006', 'status': 'ok', 'source_id': source_id, 'source_version': source_version,
            'title': DOC_TITLES.get(idx), 'corpus': 'QUEST-documents', 'start': start, 'end': min(end, len(text)),
            'passage': text[start:end], 'raw_locator': f'packaged-catalog-passages#{idx}',
            'retrieved_at': None, 'effective_at': None, **rights_for(source_id),
        }

    @app.get('/v1/runs/{run_id}')
    async def get_run(run_id: str):
        if not RUNS_PATH.exists():
            raise HTTPException(404, 'unknown run_id')
        with RUNS_PATH.open() as f:
            for line in f:
                row = json.loads(line)
                if row['run_id'] == run_id:
                    return row
        raise HTTPException(404, 'unknown run_id')

    return app


app = create_app()
