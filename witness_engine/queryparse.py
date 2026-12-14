"""Boolean query parsing for QUEST-style compositional queries, plus clause-to-constraint mapping.

Parser uses only the natural `query` string. Validation/dev may compare against original_query
marks, but test inference never sees them.
"""
from __future__ import annotations

import re

DEMONYN_MAP = {
    'american': 'united states', 'british': 'united kingdom', 'english': 'united kingdom',
    'french': 'france', 'german': 'germany', 'italian': 'italy', 'spanish': 'spain',
    'japanese': 'japan', 'canadian': 'canada', 'australian': 'australia', 'indian': 'india',
    'mexican': 'mexico', 'brazilian': 'brazil', 'chinese': 'china', 'russian': 'russia',
    'korean': 'south korea', 'south korean': 'south korea', 'venezuelan': 'venezuela',
    'filipino': 'philippines', 'philippine': 'philippines', 'austrian': 'austria',
    'swedish': 'sweden', 'norwegian': 'norway', 'danish': 'denmark', 'dutch': 'netherlands',
    'polish': 'poland', 'turkish': 'turkey', 'iranian': 'iran', 'irish': 'ireland',
    'scottish': 'scotland', 'welsh': 'wales', 'argentinian': 'argentina', 'argentine': 'argentina',
    'chilean': 'chile', 'colombian': 'colombia', 'peruvian': 'peru', 'belgian': 'belgium',
    'swiss': 'switzerland', 'portuguese': 'portugal', 'greek': 'greece', 'egyptian': 'egypt',
    'nigerian': 'nigeria', 'kenyan': 'kenya', 'thai': 'thailand', 'vietnamese': 'vietnam',
    'indonesian': 'indonesia', 'malaysian': 'malaysia', 'singaporean': 'singapore',
    'taiwanese': 'taiwan', 'hong kong': 'hong kong', 'new zealand': 'new zealand',
    'czech': 'czech republic', 'hungarian': 'hungary', 'romanian': 'romania',
    'ukrainian': 'ukraine', 'finnish': 'finland', 'icelandic': 'iceland',
    'dominican': 'dominican republic', 'cuban': 'cuba', 'jamaican': 'jamaica',
    'nepalese': 'nepal', 'bangladeshi': 'bangladesh', 'pakistani': 'pakistan',
    'afghan': 'afghanistan', 'iraqi': 'iraq', 'israeli': 'israel', 'saudi': 'saudi arabia',
    'us': 'united states', 'u.s.': 'united states', 'usa': 'united states', 'uk': 'united kingdom',
    'u.k.': 'united kingdom', 'britain': 'united kingdom',
}

PERIODS = {'cretaceous', 'jurassic', 'triassic', 'devonian', 'ordovician', 'silurian', 'carboniferous',
           'permian', 'paleozoic', 'mesozoic', 'cenozoic', 'paleogene', 'neogene', 'quaternary',
           'pleistocene', 'miocene', 'pliocene', 'eocene', 'oligocene', 'paleocene', 'cambrian'}

TYPE_WORDS = {
    'film': 'type:film', 'films': 'type:film', 'movie': 'type:film', 'movies': 'type:film',
    'novel': 'type:novel', 'novels': 'type:novel', 'book': 'type:book', 'books': 'type:book',
    'species': 'type:species', 'genus': 'type:genus', 'genera': 'type:genus',
    'tree': 'taxon:tree', 'trees': 'taxon:tree', 'documentary': 'type:documentary', 'documentaries': 'type:documentary',
    'bird': 'taxon:bird', 'birds': 'taxon:bird', 'mammal': 'taxon:mammal', 'mammals': 'taxon:mammal', 'plant': 'taxon:plant', 'plants': 'taxon:plant',
}

STOP = {'the', 'a', 'an', 'of', 'in', 'on', 'at', 'by', 'for', 'with', 'from', 'that', 'are', 'is',
        'and', 'or', 'not', 'also', 'both', 'what', 'some', 'which', 'who', 'set', 'about', 'into',
        'first', 'published', 'their', 'they', 'them', 'was', 'were', 'been', 'being', 'be', 'to',
        'as', 'it', 'its', 'his', 'her', 'he', 'she', 'film', 'films', 'movie', 'movies'}

GEO_PREFIX_RE = re.compile(r'^(?:of|in|from)\s+')


def singular(w: str) -> str:
    if len(w) > 3 and w.endswith('ies'):
        return w[:-3] + 'y'
    if len(w) > 3 and w.endswith('s') and not w.endswith(('ss', 'us', 'is')):
        return w[:-1]
    return w


def norm(s: str) -> str:
    s = re.sub(r'\s+', ' ', s.strip().lower())
    s = s.replace('sci-fi', 'science fiction').replace('scifi', 'science fiction')
    return s


def split_unions(query: str) -> tuple[list[str], list[str]]:
    """Split into positive union members and negative clauses."""
    negatives = []
    text = ' ' + norm(query) + ' '
    text = re.sub(r'^(what are|what is|name|list|give me|show me)\s+', '', text.strip())
    neg_patterns = [
        r'\bexcluding\s+(.+?)(?=,?\s+or\s+|,\s|\.$|$)',
        r'\bbut not\s+(.+?)(?=,?\s+or\s+|,\s|\.$|$)',
        r'\bthat are not\s+(.+?)(?=,?\s+or\s+|,\s|\.$|$)',
        r"\bthat aren't\s+(.+?)(?=,?\s+or\s+|,\s|\.$|$)",
        r'\bexcept\s+(.+?)(?=,?\s+or\s+|,\s|\.$|$)',
    ]
    for pat in neg_patterns:
        for m in re.finditer(pat, text):
            negatives.append(m.group(1).strip(' ,.'))
        text = re.sub(pat, ' ', text)
    text = re.sub(r'\bthat are also both\b', ',', text)
    text = re.sub(r'\bthat are also\b', ',', text)
    text = re.sub(r'\bthat are\b', ',', text)
    parts = re.split(r'\s+or\s+|,(?!\s*(?:early|late|mid)\b)', text)
    positives = [p.strip(' ,.') for p in parts if p.strip(' ,.')]
    positives = [re.sub(r'^and\s+', '', p) for p in positives]
    return positives, negatives


def clause_constraints(clause: str) -> dict:
    """Map one atomic clause to positive constraints: exact facet keys plus residual keywords."""
    c = norm(clause)
    keys = []
    residual = []
    years = re.findall(r"\b(1[5-9]\d{2}|20\d{2})'?s\b", c)
    for y in years:
        if y.endswith('0'):
            keys.append('decade:' + y + 's')
        else:
            keys.append('year:' + y)
    c2 = re.sub(r"\b(1[5-9]\d{2}|20\d{2})'?s\b", ' ', c)
    dmatch = re.search(r'\bdescribed in\s+(1[5-9]\d{2}|20\d{2})', c2)
    for y in re.findall(r'\b(1[5-9]\d{2}|20\d{2})\b', c2):
        if dmatch and y == dmatch.group(1):
            keys.append('described-year:' + y)
        else:
            keys.append('year:' + y)
    c2 = re.sub(r'\b1[5-9]\d{2}\b|\b20\d{2}\b', ' ', c2)
    for lm in re.finditer(r'\b([a-z]+)-language\b', c2):
        keys.append('lang:' + lm.group(1))
    c2 = re.sub(r'\b[a-z]+-language\b', ' ', c2)
    for phrase in sorted((d for d in DEMONYN_MAP if ' ' in d), key=len, reverse=True):
        if re.search(r'\b' + re.escape(phrase) + r'\b', c2):
            keys.append('nat:' + DEMONYN_MAP[phrase])
            c2 = re.sub(r'\b' + re.escape(phrase) + r'\b', ' ', c2)
    for word in re.findall(r"[a-z][a-z\-]+", c2):
        if word in DEMONYN_MAP:
            keys.append('nat:' + DEMONYN_MAP[word])
        elif word in PERIODS:
            keys.append('period:' + word)
    for tw, key in TYPE_WORDS.items():
        if re.search(r'\b' + tw + r'\b', c2) and key:
            keys.append(key)
    if re.search(r'\bdocumentar', c2):
        keys.append('type:film')
    if 'non-fiction' in c2 or 'nonfiction' in c2:
        keys.append('type:non-fiction')
    if 'extinct' in c2:
        keys.append('extinct:true')
    if 'fossil' in c2:
        keys.append('fossil:true')
    if 'prehistoric' in c2:
        keys.append('prehistoric:true')
    sm = re.search(r'\bset in\s+(.+?)(?:\s+(?:and|or|that)\b|$)', c2)
    if sm:
        seg = sm.group(1).strip()
        keys.append('setting:' + seg)
        c2 = c2.replace('set in ' + seg, ' ')
    gm = re.match(r'(?:flora|fauna|birds|mammals|trees|plants)\s+(?:of|in|from)\s+(.+)$', c2)
    if gm:
        g = re.sub(r'^(?:the|a|an)\s+', '', gm.group(1).strip())
        keys.append('geo:' + g)
    for word in re.findall(r"[a-z][a-z\-']+", c2):
        if word not in STOP and len(word) > 2 and word not in DEMONYN_MAP and word not in PERIODS:
            residual.append(singular(word))
    return {'keys': sorted(set(keys)), 'residual': sorted(set(residual)), 'raw': clause}


def split_conjunctions(query: str) -> tuple[list[list[str]], list[str]]:
    """Split into positive groups (union members), each a list of conjunct clauses, plus negatives.

    'or' separates union members; 'that are also', 'and', and commas form intersections,
    except that commas inside an 'or' enumeration are union separators.
    """
    negatives = []
    text = norm(query)
    text = re.sub(r'^(what are|what is|name|list|give me|show me)\s+', '', text.strip())
    neg_patterns = [
        r'\bexcluding\s+(.+?)(?=,?\s+or\s+|,\s|\.$|$)',
        r'\bbut not\s+(.+?)(?=,?\s+or\s+|,\s|\.$|$)',
        r'\bthat are not\s+(.+?)(?=,?\s+or\s+|,\s|\.$|$)',
        r"\bthat aren't\s+(.+?)(?=,?\s+or\s+|,\s|\.$|$)",
        r'\bexcept\s+(.+?)(?=,?\s+or\s+|,\s|\.$|$)',
    ]
    for pat in neg_patterns:
        for m in re.finditer(pat, text):
            negatives.append(m.group(1).strip(' ,.'))
        text = re.sub(pat, ' ', text)
    conjuncts = []
    for pat in (r'\bthat are also both\s+', r'\bthat are also\s+', r'\bthat are\s+(?=not\b)'):
        pass
    cm = re.search(r'\bthat are also both\s+(.+)$', text)
    if cm:
        seg = cm.group(1)
        text = text[:cm.start()]
        parts = re.split(r',\s*|\s+and\s+', seg)
        conjuncts += [x.strip(' ,.') for x in parts if x.strip(' ,.')]
    for m in re.finditer(r'\bthat are also\s+(.+?)(?=\s+or\s+|\s+and\s+|,|$)', text):
        conjuncts.append(m.group(1).strip(' ,.'))
    text = re.sub(r'\bthat are also\b[^,]*', ' ', text) if conjuncts else text
    members = re.split(r'\s+or\s+|\s+and\s+|,(?!\s*(?:early|late|mid)\b)', text)
    groups = []
    for memb in members:
        memb = re.sub(r'^and\s+', '', memb.strip(' ,.'))
        if memb:
            groups.append([memb])
    if conjuncts and groups:
        groups[0].extend(conjuncts)
    elif conjuncts:
        groups = [conjuncts]
    return groups, negatives


INHERITABLE = ('nat:', 'decade:', 'year:', 'country:', 'lang:')


def inherit_modifiers(groups: list[list[dict]]) -> list[list[dict]]:
    """Distribute leading constraints across union members that lack them.

    'Nepalese documentary or coming-of-age films' means Nepalese applies to both.
    Only fill keys the member has none of (per key-prefix), never override.
    """
    flat = [c for group in groups for c in group]
    if len(flat) < 2:
        return groups
    head_keys = flat[0]['keys']
    out_flat = [flat[0]]
    for member in flat[1:]:
        member = dict(member)
        keys = list(member['keys'])
        added = []
        has_own_time = any(k.startswith(('year:', 'decade:')) for k in keys)
        for hk in head_keys:
            prefix = hk.split(':', 1)[0] + ':'
            if hk.startswith(INHERITABLE) and not any(k.startswith(prefix) for k in keys):
                if has_own_time and hk.startswith(('nat:', 'country:', 'lang:')):
                    continue
                added.append(hk)
        if added:
            member['keys'] = sorted(set(keys) | set(added))
            member['inherited'] = added
        out_flat.append(member)
    out = []
    i = 0
    for group in groups:
        out.append(out_flat[i:i + len(group)])
        i += len(group)
    return out


AUTHOR_NAME_RE = r"(?:written|authored)?\s*\bby\s+((?:[A-Z][a-z'’\-]+|[A-Z]\.)(?:(?:\s+(?:de|van|von|der|di))?\s+(?:[A-Z][a-z'’\-]+|[A-Z]\.)){0,3})"


def _author_keys(query: str) -> list[tuple[str, str, bool]]:
    out = []
    for m in re.finditer(AUTHOR_NAME_RE, query):
        name = m.group(1).strip().rstrip('.')
        key = 'author:' + norm(name)
        written = bool(re.search(r'(?:written|authored)\s*$', query[:m.start(1)].rstrip()[:-2].rstrip() + ' ')) or bool(re.search(r'\b(?:written|authored)\s+by\s+$', query[:m.start(1)]))
        out.append((norm(name), key, written))
    return out


def parse(query: str) -> dict:
    authors = _author_keys(query)
    groups, negatives = split_conjunctions(query)
    constrained = inherit_modifiers([[clause_constraints(c) for c in group] for group in groups])
    bookish = re.compile(r'\b(?:book|books|novel|novels|poem|poems|novella|memoir|memoirs|series)\b')
    for group in constrained:
        for clause in group:
            for low_name, key, written in authors:
                if low_name in clause['raw'].lower() and key not in clause['keys']:
                    if written or bookish.search(clause['raw'].lower()):
                        clause['keys'] = sorted(set(clause['keys'] + [key]))
    return {
        'positive_groups': constrained,
        'positive': [c for group in constrained for c in group],
        'negative': [clause_constraints(n) for n in negatives],
    }
