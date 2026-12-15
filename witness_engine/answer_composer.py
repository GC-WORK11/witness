"""Server-side answer composition for consumer surfaces.

The deterministic witness engine remains the source of truth. Claude only words an
answer from the exact result/receipt payload already produced by that engine; every
failure mode falls back to deterministic wording and never changes retrieval facts.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

MODEL_ID = 'claude-haiku-5-5'
ANTHROPIC_MESSAGES_URL = 'https://api.anthropic.com/v1/messages'
ANTHROPIC_VERSION = '2023-06-01'
_CACHE: dict[str, dict[str, Any]] = {}


def _title(match: dict[str, Any]) -> str:
    meta = match.get('display_meta') or {}
    disp = match.get('display') or {}
    title = meta.get('title') or disp.get('title')
    if title:
        return str(title)
    eid = str(match.get('entity_id') or 'unnamed')
    return eid.replace('film:', '').replace('-', ' ')


def _roles_and_seeds(req) -> list[dict[str, Any]]:
    rows = []
    for clause in (getattr(req, 'clauses', None) or []):
        rows.append({
            'person': clause.get('seed') or clause.get('label'),
            'seed_id': clause.get('seed_id'),
            'kind': clause.get('kind'),
            'role': clause.get('role'),
        })
    return rows


def _visible_matches(result: dict[str, Any], context: dict[str, Any] | None) -> list[dict[str, Any]]:
    ctx = context or {}
    seen = set(ctx.get('seen_ids') or [])
    inputs = set(ctx.get('input_film_ids') or [])
    rows = []
    for m in result.get('matches') or []:
        eid = m.get('entity_id')
        if eid in seen:
            continue
        proof_paths = m.get('proof_paths') or []
        assertions = []
        quotes = []
        for pp in proof_paths:
            for step in pp.get('steps') or []:
                if step.get('assertion_id'):
                    assertions.append(step.get('assertion_id'))
                if step.get('excerpt') and len(quotes) < 2:
                    excerpt = str(step.get('excerpt'))
                    quotes.append(excerpt[:220] + ('…' if len(excerpt) > 220 else ''))
        rows.append({
            'entity_id': eid,
            'title': _title(m),
            'is_input_film': eid in inputs,
            'proof_assertions': len(set(assertions)),
            'evidence_excerpts': quotes,
        })
    return rows


def _diff_counts(difference: dict[str, Any] | None) -> dict[str, int]:
    d = difference or {}
    return {
        'entered': len(d.get('added') or []),
        'left': len(d.get('lost') or []),
        'retained': len(d.get('retained') or []),
    }


def _recut_fallback(req, base: dict[str, Any], changed: dict[str, Any], difference: dict[str, Any] | None) -> dict[str, Any]:
    context = getattr(req, 'composer_context', None) or {}
    base_matches = _visible_matches(base, context)
    discoveries = [m['title'] for m in base_matches if not m['is_input_film']]
    inputs = [m['title'] for m in base_matches if m['is_input_film']]
    if discoveries:
        shown = ', '.join(discoveries[:4])
        suffix = '' if len(discoveries) <= 4 else f', and {len(discoveries) - 4} more'
        base_text = (f'The verified shared-discovery answer is {shown}{suffix}. '
                     'Every title below carries its exact credit receipts; this is a bounded catalog answer, not a claim about every film in the world.')
    elif inputs:
        base_text = (f'The only verified matches are already among the films supplied: {", ".join(inputs[:4])}. '
                     'No new shared discovery survived the exact credit constraints in this catalog.')
    else:
        base_text = ('No film in this catalog fits both credits under the current constraints. '
                     'That is an exhaustive result for this bounded evidence catalog, not a claim about every film in the world.')
    counts = _diff_counts(difference)
    changed_matches = _visible_matches(changed, context)
    changed_titles = [m['title'] for m in changed_matches if not m['is_input_film']][:4]
    changed_text = (f"After the one-word credit change, {counts['entered']} entered, {counts['left']} left, and {counts['retained']} retained. "
                    + (f"The visible discovery answer is now {', '.join(changed_titles)}. " if changed_titles else 'No visible discovery remains. ')
                    + 'The exact before/after receipts below are the proof; wording never overrides them.')
    return {'base_text': base_text, 'changed_text': changed_text}


def _firstcall_fallback(resp: dict[str, Any]) -> dict[str, Any]:
    nct = resp.get('nct_id') or 'the study'
    prereqs = resp.get('prerequisites') or []
    if not prereqs:
        text = (f'No verified prerequisite link is currently supported for {nct}. '
                'That is an unknown about this graph and extraction, not evidence that no requirement exists; the registry record remains authoritative.')
        return {
            'text': text,
            'opening_question': f'Does {nct} require taking part in or completing an earlier study, and where should I check exactly what is required?',
            'answer_scripts': {},
        }
    p = prereqs[0]
    target = p.get('target_nct') or 'the earlier study'
    pred = p.get('predicate') or ''
    quote = p.get('verbatim_clause') or ''
    scope = p.get('completion_scope')
    if pred == 'REQUIRES_COMPLETION_OF':
        requirement = f'completing {scope} of study {target}' if scope else f'a completion requirement tied to study {target}'
        opening = f'Did the person joining complete {scope or "the required portion"} of the earlier study — exactly as the registry words describe?'
    elif pred == 'REQUIRES_PRIOR_PARTICIPATION_IN':
        requirement = f'taking part in study {target}'
        opening = 'Did the person joining take part in the earlier study — exactly as the registry words describe?'
    else:
        requirement = f'a prior-study condition involving study {target}'
        opening = 'The registry text ties this study to an earlier one. Read the exact clause and ask the study team what it means.'
    scripts = {}
    state_words = {
        'never': 'does not appear to meet it, as far as we know',
        'started': 'started but did not finish the earlier-study requirement',
        'completed': 'appears to meet it exactly as the registry words describe',
        'unsure': 'may meet it, but we are not sure',
    }
    for key, words in state_words.items():
        scripts[key] = (f"I'm calling about study {nct}. Its registry record says {requirement} is part of the entry criteria"
                        + (f' — the exact words are: "{quote}"' if quote else '')
                        + f'. The person hoping to join {words}. Can you tell me what that means for whether they can join, and how this is confirmed?')
    return {
        'text': (f'{nct} has a verified prior-study link to {target}. The first call should ask the follow-on study team exactly what the quoted registry clause means and how it is confirmed; this is not an eligibility verdict.'),
        'opening_question': opening,
        'answer_scripts': scripts,
    }


def _cache_key(surface: str, facts: dict[str, Any]) -> str:
    raw = json.dumps({'surface': surface, 'facts': facts, 'model': MODEL_ID}, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _extract_text(payload: dict[str, Any]) -> str:
    parts = []
    for block in payload.get('content') or []:
        if isinstance(block, dict) and block.get('type') == 'text' and block.get('text'):
            parts.append(str(block['text']))
    return '\n'.join(parts).strip()


def _parse_jsonish(text: str) -> dict[str, Any] | None:
    t = (text or '').strip()
    if t.startswith('```'):
        t = re.sub(r'^```(?:json)?\s*|\s*```$', '', t, flags=re.S).strip()  # type: ignore[name-defined]
    try:
        val = json.loads(t)
        return val if isinstance(val, dict) else None
    except Exception:
        return None


def _post_message(prompt: str, max_tokens: int, timeout_s: float = 4.0) -> str:
    key = os.environ.get('ANTHROPIC_API_KEY')
    if not key:
        raise RuntimeError('missing_api_key')
    body = json.dumps({
        'model': MODEL_ID,
        'max_tokens': max_tokens,
        # Haiku 5.5 rejects sampling parameters; adaptive thinking is the default.
        # Low effort keeps this wording layer cheap/fast while JSON facts remain deterministic.
        'output_config': {'effort': 'low'},
        'messages': [{'role': 'user', 'content': prompt}],
    }).encode('utf-8')
    req = urllib.request.Request(ANTHROPIC_MESSAGES_URL, data=body, method='POST', headers={
        'content-type': 'application/json',
        'x-api-key': key,
        'anthropic-version': ANTHROPIC_VERSION,
    })
    with urllib.request.urlopen(req, timeout=timeout_s) as r:
        payload = json.loads(r.read(1_000_000))
    return _extract_text(payload)


async def _compose(surface: str, facts: dict[str, Any], instruction: str, fallback: dict[str, Any], max_tokens: int) -> dict[str, Any]:
    base = {
        'surface': surface,
        'model': None,
        'status': 'fallback',
        'composer': 'deterministic',
        'source_of_truth': 'deterministic witness retrieval and receipts; composition may reword but never override them',
        **fallback,
    }
    if not os.environ.get('ANTHROPIC_API_KEY'):
        base['fallback_reason'] = 'ANTHROPIC_API_KEY is not configured'
        return base
    key = _cache_key(surface, facts)
    if key in _CACHE:
        return dict(_CACHE[key])
    prompt = (
        instruction
        + '\n\nUse ONLY this deterministic witness result JSON. Do not use outside knowledge. '
        + 'Return strict JSON only, with no markdown fences.\n'
        + json.dumps(facts, sort_keys=True, default=str)
    )
    try:
        text = await asyncio.to_thread(_post_message, prompt, max_tokens)
        parsed = _parse_jsonish(text)
        if not parsed:
            raise ValueError('composer returned non-json')
        out = {
            'surface': surface,
            'model': MODEL_ID,
            'status': 'generated',
            'composer': 'anthropic',
            'source_of_truth': 'deterministic witness retrieval and receipts; composition may reword but never override them',
        }
        # only expected string/object fields are adopted; missing or malformed fields fall back individually
        for k, v in fallback.items():
            out[k] = parsed.get(k) if isinstance(parsed.get(k), type(v)) and parsed.get(k) not in ('', [], {}) else v
        if len(_CACHE) > 64:
            _CACHE.clear()
        _CACHE[key] = dict(out)
        return out
    except Exception as e:
        base['fallback_reason'] = 'composer unavailable: ' + type(e).__name__
        return base


def _recut_generated_safe(out: dict[str, Any], base: dict[str, Any], changed: dict[str, Any], context: dict[str, Any]) -> bool:
    for key, result in (('base_text', base), ('changed_text', changed)):
        text = out.get(key)
        if not isinstance(text, str) or not 20 <= len(text) <= 700:
            return False
        if '```' in text or '<' in text or '>' in text or '\n-' in text:
            return False
        titles = [m['title'] for m in _visible_matches(result, context)]
        # when the engine produced visible matches, a composed answer that names none of them
        # is either generic filler or talking about something outside the verified result.
        if titles and not any(t in text for t in titles):
            return False
    return True


async def compose_recut_diff(req, base: dict[str, Any], changed: dict[str, Any], difference: dict[str, Any] | None) -> dict[str, Any]:
    context = getattr(req, 'composer_context', None) or {}
    facts = {
        'surface': 'recut',
        'base_query': _roles_and_seeds(req.base),
        'changed_query': _roles_and_seeds(req.changed),
        'visible_filter': {
            'already_seen_entity_ids_excluded': context.get('seen_ids') or [],
            'input_film_entity_ids': context.get('input_film_ids') or [],
        },
        'base': {
            'status': base.get('status'),
            'coverage': base.get('coverage'),
            'visible_match_count': len(_visible_matches(base, context)),
            'visible_matches_after_exact_filters': _visible_matches(base, context)[:12],
        },
        'changed': {
            'status': changed.get('status'),
            'coverage': changed.get('coverage'),
            'visible_match_count': len(_visible_matches(changed, context)),
            'visible_matches_after_exact_filters': _visible_matches(changed, context)[:12],
        },
        'difference_counts': _diff_counts(difference),
        'difference_complete': (difference or {}).get('complete'),
    }
    instruction = (
        'Compose concise plain-language answer text for Recut, a movie-picking interface backed by exact evidence receipts. '
        'Return JSON keys base_text and changed_text. Each value must be 1-3 sentences, plain text, no markdown, no bullets. '
        'Name only titles present in the supplied visible match rows. Never invent films, people, credits, dates, or reasons. '
        'If there are no visible discovery matches, say so honestly. Always scope the answer to the bounded catalog/evidence shown; '
        'never claim absence in the whole world. Mention that exact receipts below are the proof.'
    )
    fallback = _recut_fallback(req, base, changed, difference)
    composed = await _compose('recut', facts, instruction, fallback, 700)
    if composed.get('status') == 'generated' and not _recut_generated_safe(composed, base, changed, context):
        return {
            'surface': 'recut',
            'model': None,
            'status': 'fallback',
            'composer': 'deterministic',
            'fallback_reason': 'composer output failed server-side safety validation',
            'source_of_truth': 'deterministic witness retrieval and receipts; composition may reword but never override them',
            **fallback,
        }
    return composed


def _flatten_text(v: Any) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return '\n'.join(_flatten_text(x) for x in v.values())
    if isinstance(v, list):
        return '\n'.join(_flatten_text(x) for x in v)
    return ''


def _firstcall_generated_safe(out: dict[str, Any], resp: dict[str, Any]) -> bool:
    if not isinstance(out.get('text'), str) or not 20 <= len(out['text']) <= 700:
        return False
    if not isinstance(out.get('opening_question'), str) or not 10 <= len(out['opening_question']) <= 350:
        return False
    allowed_ids = {str(resp.get('nct_id') or '').upper()}
    allowed_ids.update(str(p.get('target_nct') or '').upper() for p in (resp.get('prerequisites') or []))
    allowed_ids.discard('')
    corpus = _flatten_text({k: out.get(k) for k in ('text', 'opening_question', 'answer_scripts')})
    mentioned = {m.upper() for m in re.findall(r'\bNCT\d{8}\b', corpus, flags=re.I)}
    if mentioned - allowed_ids:
        return False
    verdict_patterns = [
        r'\b(?:you|the person|patient|they)\s+(?:are|is|will be)\s+eligible\b',
        r'\b(?:not|never)\s+eligible\b',
        r'\bqualifies\s+for\b', r'\bdoes\s+not\s+qualify\b',
        r'\bcannot\s+join\b', r'\bmust\s+not\s+join\b',
    ]
    if any(re.search(pat, corpus, flags=re.I) for pat in verdict_patterns):
        return False
    scripts = out.get('answer_scripts') or {}
    if resp.get('prerequisites'):
        if sorted(scripts) != ['completed', 'never', 'started', 'unsure']:
            return False
        clause = (resp['prerequisites'][0].get('verbatim_clause') or '').strip()
        if clause:
            for text in scripts.values():
                if not isinstance(text, str) or clause not in text:
                    return False
    return True


async def compose_firstcall(resp: dict[str, Any]) -> dict[str, Any]:
    facts = {
        'surface': 'firstcall',
        'nct_id': resp.get('nct_id'),
        'study_title': resp.get('study_title'),
        'status': resp.get('status'),
        'source_url': resp.get('source_url'),
        'source_retrieved': resp.get('source_retrieved'),
        'prerequisites': [
            {
                'target_nct': p.get('target_nct'),
                'predicate': p.get('predicate'),
                'support_status': p.get('support_status'),
                'kind_label': p.get('kind_label'),
                'qualifiers': p.get('qualifiers') or [],
                'completion_scope': p.get('completion_scope'),
                'verbatim_clause': p.get('verbatim_clause'),
                'citation_count': len(p.get('support') or []),
            }
            for p in (resp.get('prerequisites') or [])
        ],
        'hard_rules': [
            'never give medical advice or an eligibility verdict',
            'only the study team decides eligibility',
            'use only quoted registry-linked facts supplied here',
            'absence of a verified prerequisite is an unknown, never a negative',
        ],
    }
    instruction = (
        'Compose First Call answer text for a family preparing to phone a clinical trial team. '
        'Return strict JSON with keys text, opening_question, and answer_scripts. answer_scripts must be an object with keys '
        'never, started, completed, unsure when prerequisites exist; otherwise it may be an empty object. '
        'text must be 1-3 plain-text sentences. opening_question must be one plain-text question or cautious instruction. '
        'Each script must be a first-person phone script that quotes the exact registry clause when present, names the study ids accurately, '
        'says the person hoping to join matches the corresponding state, and asks what the requirement means and how it is confirmed. '
        'Never give medical advice, never infer eligibility, never say someone qualifies or does not qualify, and never use outside knowledge.'
    )
    fallback = _firstcall_fallback(resp)
    composed = await _compose('firstcall', facts, instruction, fallback, 1400)
    if composed.get('status') == 'generated' and not _firstcall_generated_safe(composed, resp):
        return {
            'surface': 'firstcall',
            'model': None,
            'status': 'fallback',
            'composer': 'deterministic',
            'fallback_reason': 'composer output failed server-side safety validation',
            'source_of_truth': 'deterministic witness retrieval and receipts; composition may reword but never override them',
            **fallback,
        }
    return composed
