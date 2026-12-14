"""Deterministic facet extraction for QUEST-style encyclopedic documents.

Produces (key, start, end) facet tuples with evidence offsets into the source text.
Honest scope: extracts what the text states; no inference beyond documented normalization.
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
}

GEO_TERMS = [
    'united states', 'north america', 'south america', 'central america', 'europe', 'asia', 'africa',
    'east africa', 'north africa', 'west africa', 'southern africa', 'south africa', 'australia',
    'new zealand', 'melanesia', 'polynesia', 'micronesia', 'cape verde', 'madagascar', 'antarctica',
    'southern ocean', 'india', 'china', 'japan', 'mexico', 'brazil', 'canada', 'alaska', 'manitoba',
    'saskatchewan', 'sinaloa', 'sonora', 'chihuahua', 'bangladesh', 'nevada', 'vietnam', 'tamil nadu',
    'united kingdom', 'england', 'scotland', 'ireland', 'france', 'germany', 'italy', 'spain',
    'middle east', 'indian subcontinent', 'southeast asia', 'central asia', 'east asia',
    'florida', 'texas', 'california', 'yorkshire', 'victoria', 'queensland', 'gondwana',
    'amazon rainforest', 'amazon', 'andes', 'amazon basin', 'atlantic', 'pacific', 'caribbean',
    'mediterranean', 'scandinavia', 'iberia', 'iberian peninsula', 'balkans', 'alps', 'himalayas',
    'sahara', 'congo', 'amazonas', 'orinoco', 'central america', 'latin america', 'west indies',
    'east indies', 'sri lanka', 'philippines', 'indonesia', 'malaysia', 'thailand', 'myanmar',
    'laos', 'cambodia', 'papua new guinea', 'new guinea', 'borneo', 'sumatra', 'java', 'sulawesi',
    'south korea', 'north korea', 'czech republic', 'dominican republic', 'saudi arabia',
    'costa rica', 'panama', 'ecuador', 'peru', 'bolivia', 'venezuela', 'colombia', 'guyana',
    'suriname', 'french guiana', 'paraguay', 'uruguay', 'argentina', 'chile', 'honduras',
    'guatemala', 'nicaragua', 'belize', 'el salvador', 'cuba', 'haiti', 'jamaica', 'puerto rico',
    'trinidad', 'ghana', 'senegal', 'mali', 'niger', 'chad', 'sudan', 'ethiopia', 'somalia',
    'uganda', 'rwanda', 'burundi', 'tanzania', 'mozambique', 'zambia', 'zimbabwe', 'botswana',
    'namibia', 'angola', 'cameroon', 'gabon', 'ivory coast', 'burkina faso', 'guinea', 'liberia',
    'sierra leone', 'togo', 'benin', 'malawi', 'lesotho', 'eswatini', 'morocco', 'algeria',
    'tunisia', 'libya', 'egypt', 'mauritania', 'eritrea', 'djibouti', 'comoros', 'seychelles',
    'mauritius', 'turkey', 'georgia', 'armenia', 'azerbaijan', 'kazakhstan', 'uzbekistan',
    'turkmenistan', 'kyrgyzstan', 'tajikistan', 'mongolia', 'nepal', 'bhutan', 'afghanistan',
    'pakistan', 'bangladesh', 'maldives', 'yemen', 'oman', 'qatar', 'bahrain', 'kuwait',
    'united arab emirates', 'lebanon', 'jordan', 'syria', 'iraq', 'iran', 'israel', 'palestine',
    'cyprus', 'malta', 'norway', 'sweden', 'finland', 'denmark', 'netherlands', 'belgium',
    'luxembourg', 'switzerland', 'austria', 'hungary', 'romania', 'bulgaria', 'serbia',
    'croatia', 'bosnia', 'slovenia', 'slovakia', 'poland', 'ukraine', 'belarus', 'lithuania',
    'latvia', 'estonia', 'moldova', 'albania', 'macedonia', 'montenegro', 'kosovo', 'greece',
    'portugal', 'italy', 'spain', 'france', 'germany', 'ireland', 'iceland', 'southwestern europe',
    'western europe', 'eastern europe', 'northern europe', 'southern europe', 'central europe',
]

PERIOD_TERMS = [
    'cretaceous', 'jurassic', 'triassic', 'devonian', 'ordovician', 'silurian', 'carboniferous',
    'permian', 'paleozoic', 'mesozoic', 'cenozoic', 'paleogene', 'neogene', 'quaternary',
    'pleistocene', 'miocene', 'pliocene', 'eocene', 'oligocene', 'paleocene', 'cambrian',
]

TYPE_NOUNS = [
    'film', 'novel', 'book', 'documentary', 'miniseries', 'series', 'serial', 'musical',
    'species', 'genus', 'tree', 'shrub', 'herb', 'bird', 'mammal', 'insect', 'beetle',
    'plant', 'flowering plant', 'conifer', 'fern', 'album', 'play', 'sitra', 'comic',
]

GEO_RE = re.compile(r'\b(?:native|endemic|indigenous)\s+to\s+([^.\n;]{2,140})|found\s+(?:only\s+)?in\s+([^.\n;]{2,120})|distributed\s+in\s+([^.\n;]{2,120})|occurring\s+from\s+([^.\n;]{2,140})|occurs\s+in\s+([^.\n;]{2,120})', re.I)
SET_IN_RE = re.compile(r'\bset\s+in\s+([^.\n;]{2,80})', re.I)
ABOUT_RE = re.compile(r'\babout\s+([^.\n;]{2,90})', re.I)
YEAR_RE = re.compile(r'\b(1[5-9]\d{2}|20\d{2})\b')
DESCRIBED_RE = re.compile(r'\bdescribed\s+in\s+(1[5-9]\d{2}|20\d{2})')
TYPE_RE = re.compile(r'\bis\s+(?:a|an|the)\s+([^.;\n]{0,160}?)\b(' + '|'.join(TYPE_NOUNS) + r')s?\b', re.I)
LANG_RE = re.compile(r"\b([A-Z][a-z]+)-language\b")
EXTINCT_RE = re.compile(r'\bextinct\b', re.I)
FOSSIL_RE = re.compile(r'\bfossil(?:s|ized)?\b', re.I)
PREHISTORIC_RE = re.compile(r'\bprehistoric\b', re.I)


def singular(w: str) -> str:
    if len(w) > 3 and w.endswith('ies'):
        return w[:-3] + 'y'
    if len(w) > 3 and w.endswith('s') and not w.endswith(('ss', 'us', 'is')):
        return w[:-1]
    return w


CONTENT_WORDS = {'remake', 'sequel', 'prequel', 'adaptation', 'reboot', 'spin-off', 'spinoff'}


def norm(s: str) -> str:
    return re.sub(r'\s+', ' ', s.strip().lower())


def split_geo_list(segment: str) -> list[str]:
    seg = re.split(r'\s+(?:to|and)\s+(?=[A-Z])', segment)[0]
    seg = re.split(r'[.;\n]', seg)[0]
    parts = re.split(r',|\s+and\s+|\s+or\s+|\(|\)', segment)
    out = []
    for p in parts:
        p = norm(p)
        for _ in range(3):
            p = re.sub(r'^(?:only|the|in|of|to|from|found|parts|part)\s+', '', p)
        p = re.sub(r'\s+(?:to|and)\s+.*$', '', p)
        if 2 < len(p) < 60 and not p.startswith(('to ', 'and ')):
            out.append(p)
    return out


def extract_facets(title: str, text: str, version: int = 9) -> list[tuple[str, int, int]]:
    out: list[tuple[str, int, int]] = []

    def add(key: str, start: int, end: int):
        out.append((key, start, end))

    head = text[:3000]
    first_para = text[:1000]

    m = TYPE_RE.search(first_para)
    if m:
        desc = m.group(1)
        ttype = norm(m.group(2))
        base = m.start(1)
        add('type:' + ttype, m.start(2), m.end(2))
        if version >= 7:
            if ttype == 'novel':
                add('type:book', m.start(2), m.end(2))
            if ttype == 'documentary':
                add('type:film', m.start(2), m.end(2))
            if ttype in ('miniseries', 'serial'):
                add('type:series', m.start(2), m.end(2))
        ym = YEAR_RE.search(desc)
        rest = desc
        if ym:
            year = ym.group(1)
            add('year:' + year, base + ym.start(), base + ym.end())
            dec = year[:3] + '0s'
            add('decade:' + dec, base + ym.start(), base + ym.end())
            rest = desc[:ym.start()] + desc[ym.end():]
        for lm in re.finditer(r"([A-Z][a-z]+)-language", desc):
            lang = norm(lm.group(1))
            add('lang:' + lang, base + lm.start(), base + lm.end())
            rest = rest.replace(lm.group(0), ' ')
        words = [w for w in re.findall(r"[A-Za-z][a-z\-]+", rest) if len(w) > 2]
        for w in words:
            wl = w.lower()
            if wl in DEMONYN_MAP:
                idx = first_para.lower().find(wl, base)
                add('nat:' + DEMONYN_MAP[wl], idx if idx >= 0 else base, (idx if idx >= 0 else base) + len(w))
                add('country:' + DEMONYN_MAP[wl], idx if idx >= 0 else base, (idx if idx >= 0 else base) + len(w))
            elif wl not in {'the', 'and', 'with', 'for', 'same', 'new', 'short', 'feature', 'silent',
                            'color', 'black', 'white', 'first', 'second', 'third', 'part', 'two',
                            'three', 'episode', 'episodes', 'minute', 'minutes', 'hour', 'hours'}:
                idx = first_para.lower().find(wl, base)
                if idx >= 0:
                    add('desc:' + singular(wl), idx, idx + len(w))
        desc_flat = norm(re.sub(r"[^a-z\-\s]", ' ', rest))
        desc_flat = re.sub(r'\s+', ' ', desc_flat).strip()
        if 3 < len(desc_flat) < 80:
            di = first_para.lower().find(desc_flat[:20], base)
            if di >= 0:
                add('desc-phrase:' + desc_flat, di, di + len(desc_flat))
        if ttype in {'species', 'genus'}:
            ofm = re.search(r'\bof\s+([a-z][a-z\- ]{2,50}?)(?:\s+(?:in|native|endemic|found|of|that|which|with|occurring|occurs|,)|\.|,|$)', m.string[m.end(2):])
            if ofm:
                taxon = norm(ofm.group(1))
                pos = text.find(ofm.group(1), m.end(2))
                if taxon and pos >= 0:
                    add('taxon:' + taxon, pos, pos + len(ofm.group(1)))
            fm = re.search(r'\bfamily\s+([A-Z][a-z]+)', first_para)
            if fm:
                add('family:' + norm(fm.group(1)), fm.start(1), fm.end(1))
    else:
        ym = YEAR_RE.search(first_para)
        if ym:
            add('year:' + ym.group(1), ym.start(), ym.end())
            add('decade:' + ym.group(1)[:3] + '0s', ym.start(), ym.end())

    for gm in GEO_RE.finditer(head):
        seg = next((g for g in gm.groups() if g), None)
        if not seg:
            continue
        for part in split_geo_list(seg):
            key = 'geo:' + part
            idx = text.lower().find(part.lower(), gm.start())
            if idx >= 0 and len(part) > 2:
                add(key, idx, idx + len(part))

    for sm in SET_IN_RE.finditer(head):
        seg = sm.group(1)
        seg_clean = re.split(r'\s+(?:and|during|in|at|who|which)\s|,', seg)[0]
        seg_clean = norm(seg_clean)
        if 2 < len(seg_clean) < 60:
            add('setting:' + seg_clean, sm.start(1), sm.start(1) + len(seg_clean))
            ym = YEAR_RE.search(seg)
            if ym:
                add('setting-year:' + ym.group(1), sm.start(1), sm.end(1))

    for am in ABOUT_RE.finditer(head[:1500]):
        seg = am.group(1)
        seg = re.split(r'\s+(?:and|or|which|who|that|during|in|at)\s|,(?![^()]*\))', seg)[0]
        seg = norm(seg).strip(' ,')
        if 3 < len(seg) < 70 and not seg.startswith(('the ', 'a ', 'an ')):
            add('topic:' + seg, am.start(1), am.start(1) + len(seg))
        elif 3 < len(seg) < 70:
            seg2 = re.sub(r'^(?:the|a|an)\s+', '', seg)
            add('topic:' + seg2, am.start(1), am.start(1) + len(seg))

    if not any(k.startswith('year:') for k, _, _ in out):
        ym2 = re.search(r'\b(1[4-9]\d{2}|20[0-2]\d)\b', first_para)
        if ym2:
            add('year:' + ym2.group(1), ym2.start(), ym2.end())
            add('decade:' + ym2.group(1)[:3] + '0s', ym2.start(), ym2.end())
    if not any(k == 'type:fiction' or k == 'type:non-fiction' for k, _, _ in out):
        pass

    for gm2 in re.finditer(r'(?:native|endemic|indigenous)\s+to\s+(?:the\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})|found\s+(?:only\s+)?in\s+(?:the\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})', text[:2000]):
        span = gm2.group(1) or gm2.group(2)
        if span:
            gl = norm(span)
            if 3 < len(gl) < 60:
                add('geo:' + gl, gm2.start(), gm2.start() + len(span))

    for sm2 in re.finditer(r"\bset\s+in\s+(?:the\s+)?([A-Z][\w'’.-]+(?:\s+[A-Z][\w'’.-]+){0,3})|\bfilmed\s+in\s+(?:the\s+)?([A-Z][\w'’.-]+(?:\s+[A-Z][\w'’.-]+){0,3})|\bshot\s+in\s+(?:the\s+)?([A-Z][\w'’.-]+(?:\s+[A-Z][\w'’.-]+){0,3})", text[:2000]):
        span = sm2.group(1) or sm2.group(2) or sm2.group(3)
        if span:
            sl = norm(span).strip('.,;:')
            if 3 < len(sl) < 60:
                add('setting:' + sl, sm2.start(), sm2.start() + len(span))
                add('geo:' + sl, sm2.start(), sm2.start() + len(span))

    geo_zone = text[:2000].lower()
    # Length-first matching keeps longest-place precedence; the lexical tie
    # breaker is required because equal-length set iteration is otherwise
    # Python-hash-seed dependent, making exported facet order nonportable.
    geo_vocab = sorted(set(GEO_TERMS) | set(DEMONYN_MAP.values()), key=lambda x: (-len(x), x))
    for term in geo_vocab:
        start = 0
        while True:
            gi = geo_zone.find(term, start)
            if gi < 0:
                break
            ge = gi + len(term)
            if (gi == 0 or not geo_zone[gi-1].isalpha()) and (ge >= len(geo_zone) or not geo_zone[ge:ge+1].isalpha()):
                add('geo:' + term, gi, ge)
            start = ge

    mention_zone = text[:1500].lower()
    covered = [False] * len(mention_zone)
    for phrase in sorted(DEMONYN_MAP, key=len, reverse=True):
        start = 0
        while True:
            idx = mention_zone.find(phrase, start)
            if idx < 0:
                break
            end = idx + len(phrase)
            if (idx == 0 or not mention_zone[idx-1].isalpha()) and (end >= len(mention_zone) or not mention_zone[end:end+1].isalpha()):
                if not any(covered[idx:end]):
                    if version >= 8:
                        add('nat:' + DEMONYN_MAP[phrase], idx, end)
                    add('natm:' + DEMONYN_MAP[phrase], idx, end)
                    for i in range(idx, end):
                        covered[i] = True
            start = end
    low_para = first_para.lower()
    for cw in sorted(CONTENT_WORDS):
        ci = low_para.find(cw)
        if ci >= 0:
            add('desc:' + cw, ci, ci + len(cw))
    for p in PERIOD_TERMS:
        for pm in re.finditer(r'\b' + p + r'\b', head, re.I):
            add('period:' + p, pm.start(), pm.end())
            break

    if EXTINCT_RE.search(first_para):
        m2 = EXTINCT_RE.search(first_para)
        add('extinct:true', m2.start(), m2.end())
    if FOSSIL_RE.search(head):
        m2 = FOSSIL_RE.search(head)
        add('fossil:true', m2.start(), m2.end())
    if PREHISTORIC_RE.search(head):
        m2 = PREHISTORIC_RE.search(head)
        add('prehistoric:true', m2.start(), m2.end())
    dm = DESCRIBED_RE.search(head)
    if dm:
        add('described-year:' + dm.group(1), dm.start(1), dm.end(1))

    if version >= 9:
        AUTHOR_NAME = r"((?:[A-Z][a-z'’\-]+|[A-Z]\.)(?:(?:\s+(?:de|van|von|der|di))?\s+(?:[A-Z][a-z'’\-]+|[A-Z]\.)){0,3})"
        for bm in re.finditer(r'\b(?:written|authored)\s+by\s+' + AUTHOR_NAME, head):
            add('author:' + norm(bm.group(1).rstrip('.')), bm.start(1), bm.end(1))
        if any(k in ('type:novel', 'type:book', 'type:series') for k, _, _ in out):
            for bm2 in re.finditer(r'\bby\s+' + AUTHOR_NAME, first_para):
                nm = norm(bm2.group(1).rstrip('.'))
                if nm.split()[0] not in {'the', 'a', 'an'} and len(nm) > 3:
                    add('author:' + nm, bm2.start(1), bm2.end(1))
                    break
    if re.search(r'\bnon-?fiction\b', first_para, re.I):
        mm = re.search(r'\bnon-?fiction\b', first_para, re.I)
        add('type:non-fiction', mm.start(), mm.end())
    if re.search(r'\bfiction\b', first_para, re.I) and not re.search(r'\bnon-?fiction\b', first_para, re.I):
        mm = re.search(r'\bfiction\b', first_para, re.I)
        add('type:fiction', mm.start(), mm.end())

    seen = set()
    dedup = []
    for key, s, e in out:
        if key not in seen:
            seen.add(key)
            dedup.append((key, s, e))
    return dedup
