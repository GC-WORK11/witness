from __future__ import annotations

import re
import time

from selfgraph import Extraction
from selfgraph.ids import entity_id as _sg_entity_id
import unicodedata


def fold_name(name):
    # selfgraph derives every entity id canonically from its (type, name) — a name carrying
    # diacritics ('Bronté Woodard') derives an id no ascii endpoint can match, which makes
    # insert.text reject the relation. folding the name itself keeps id and endpoint equal.
    return unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode()


def entity_id(kind, name):
    return _sg_entity_id(kind, fold_name(name))

STOP_NAME = {
    'The', 'A', 'An', 'In', 'It', 'He', 'She', 'His', 'Her', 'Its', 'This', 'That',
    'American', 'British', 'English', 'French', 'German', 'Italian', 'Spanish', 'Japanese',
    'Film', 'Films', 'United', 'Universal', 'Pictures', 'Production', 'Directed', 'Written',
}
PERSON_RE = re.compile(r"\b[A-Z][\w'’.-]*(?:\s+(?:de|del|van|von|da|di|la|le|bin|ibn|[A-Z][\w'’.-]*)){0,4}")
CAST_BULLET_RE = re.compile(r'(?m)^\s*(?:\*|\u2022)\s*([^:\n*]{2,80}?)\s+as\s+')

PROSE_CUT_RE = re.compile(
    r'(?:\.[\'\'"”’)]*\s+(?=[A-Z][a-z])|;\s*|\n+|,\s+(?!(?:and|or|alongside)\b)(?=[a-z])|,\s+the\s|\s+(?:the|a|an|it|he|she|his|her|its|who|which|with|from|of|based|adapted|conceived|dominated|distributed|featuring|using)\b)',
)
INITIAL_PROTECT_RE = re.compile(r'\b([A-Z])\.\s+(?=[A-Z])')


def clean_name(name: str) -> str:
    name = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]+)\]\]', r'\1', name)
    name = name.replace("''", '').strip(' \t\r\n,.;:()[]')
    name = re.sub(r'^(?:and|with|the|by)\s+', '', name, flags=re.I)
    name = re.sub(r'\s+', ' ', name)
    return name.strip()


def ok_name(name: str) -> bool:
    if not name or name in STOP_NAME or len(name) < 2 or len(name.split()) > 6:
        return False
    if not re.search(r'[A-Za-zÀ-ÿ]', name):
        return False
    lowered = name.lower()
    return lowered not in {'film', 'movie', 'screenplay', 'story', 'supporting roles'}


def names_in(text: str, base: int = 0, roster=None):
    # roster: full multi-token person names visible in the surrounding document, used to
    # distinguish a bare SURNAME reference ('O'Bannon' when 'Dan O'Bannon' is in scope —
    # ambiguous across contexts, withheld) from a bare GIVEN name in shared-surname credit
    # order ('Marlon and Shawn Wayans' — recoverable, and only then with the quote span
    # extended to include the disambiguating sibling text).
    roster = roster or set()
    roster_surnames = {n.split()[-1] for n in roster if len(n.split()) >= 2}

    def _surname_lookup(token):
        matches = [n for n in roster if len(n.split()) >= 2 and n.split()[-1] == token]
        return matches

    found = []
    for match in PERSON_RE.finditer(text):
        name = clean_name(match.group(0))
        tail = text[match.end():]
        if re.match(r'\s*\((?:film|movie|television)\s+series\)|\s+franchise\b', tail, re.I):
            continue
        end_off = match.end()
        if ok_name(name) and name not in [x[0] for x in found]:
            if len(name.split()) == 1:
                tail2 = text[match.end():match.end() + 60]
                shared = re.match(r"\s+(?:and|or)\s+[A-Z][\w'’.\-]+\s+([A-Z][\w'’.\-]+)", tail2)
                if shared and not _surname_lookup(name):
                    # shared-surname credit order: the lone token is a given name (no full
                    # person in scope carries it as a surname), so 'Marlon and Shawn Wayans'
                    # resolves to Marlon Wayans. the evidence span extends through the end of
                    # the sibling surname so the quote carries the disambiguating text itself.
                    name = name + ' ' + shared.group(1)
                    end_off = match.end() + shared.end()
                elif len(name.split()) == 1:
                    # bare single-token reference with no local disambiguation — withheld
                    # rather than asserted or merged into an invented identity.
                    continue
            if len(name.split()) < 2 and not any(name == n for n in roster):
                continue
            if name not in [x[0] for x in found]:
                found.append((name, base + match.start(), base + end_off))
            continue
    return found


def cut_segment(segment: str) -> tuple[str, int]:
    protected = INITIAL_PROTECT_RE.sub(r'\1∯ ', segment)
    m = PROSE_CUT_RE.search(protected)
    cut = len(protected) if m is None else m.start()
    return segment[:cut], cut


def doc_type(title: str, text: str) -> str:
    head = text[:1500].lower()
    if 'film' in head or '(film)' in title.lower():
        return 'Film'
    if 'novel' in head or 'book' in head:
        return 'Book'
    if 'species' in head or 'genus' in head or 'family' in head:
        return 'Organism'
    return 'Topic'


CREDIT_KEYWORDS = r'(?:written|screenplay|story|produced|starring|stars|features|directed|dominated|conceived|distributed|adapted)'
# the segment terminates at the next credit keyword, the end of the host sentence, or end of
# text — requiring a following credit keyword alone starved real articles whose next credit
# verb sits beyond the capture cap (live Grease: zero writers extracted).
CREDIT_END = r'(?=\s*,?\s*(?:and\s+or\s+|and\s+)?(?:co-)?' + CREDIT_KEYWORDS + r'\b|\.\s|\n|$)'


class FilmCreditExtractor:
    """Deterministic film-credit extractor for the Witness pre-event fixture."""

    tier = 'witness-film-credit-v2'

    def __init__(self):
        self.last_extract_seconds = 0.0

    async def extract(self, document):
        started = time.perf_counter()
        text = document.text
        title = document.metadata.get('title', 'Untitled')
        source = document.metadata.get('extractor_source_id', 'manual')
        dtype = doc_type(title, text)
        doc_eid = entity_id(dtype, title)
        entities = {doc_eid: {'type': dtype, 'name': fold_name(title)}}
        relations = []
        seen = set()

        def add(person, rtype, quote_start, quote_end):
            peid = entity_id('Person', person)
            key = (peid, rtype, doc_eid)
            if key in seen:
                return
            seen.add(key)
            entities.setdefault(peid, {'type': 'Person', 'name': fold_name(person)})
            relations.append({
                'from_entity': peid,
                'type': rtype,
                'to_entity': doc_eid,
                'evidence': [{'source_id': source, 'quote': text[quote_start:quote_end], 'start_offset': quote_start, 'end_offset': quote_end}],
            })

        # document-level roster of full multi-token person names: bare single-token mentions
        # are resolved or withheld against it — never merged into invented identities.
        roster = set()
        for rm in PERSON_RE.finditer(text[:16000]):
            rn = clean_name(rm.group(0))
            if len(rn.split()) >= 2 and ok_name(rn):
                roster.add(rn)

        def add_segment(segment, rtype, seg_base, cue_start):
            lead, _cut = cut_segment(segment)
            if rtype == 'APPEARED_IN':
                lead = re.sub(r"\s+\bas\s+[A-Z][\w'’.\-]*(?:\s+[A-Z][\w'’.\-]*){0,3}(?=\s*(?:,|;|\band\b|$))", '', lead)
            for person, start, end in names_in(lead, seg_base, roster=roster):
                add(person, rtype, cue_start, end)

        if dtype == 'Film':
            head = text[:16000]

            def _sentence_window(pos):
                start = max(head.rfind('. ', 0, pos), head.rfind('\n', 0, pos), head.rfind(';', 0, pos)) + 1
                ends = [e for e in (head.find('. ', pos), head.find('\n', pos), head.find(';', pos)) if e != -1]
                end = min(ends) if ends else min(len(head), pos + 400)
                return head[start:end + 1]

            # crew credits (directed/written/produced) must scope to the actual subject film:
            # a sentence crediting a prequel/sequel/spinoff/remake/series or another titled work
            # never emits a credit for THIS document's film — exactly the Alien:Romulus poison
            # class. cast extraction already had this discipline; crew gets the same.
            OTHER_WORK_RE = re.compile(
                r'(?i)\b(?:prequel|sequel|spin-?offs?|reboot|remake|trilogy|series|franchise|follow-?up)\b'
                r'|\bbefore\s+[A-Z]|\bafter\s+[A-Z]|\bprior\s+to\s+[A-Z]|\bfollowed\s+by\b')
            PLURAL_ANAPHORA_RE = re.compile(
                r'(?i)\b(?:both|each|the\s+two|these\s+films|the\s+pair)\b')
            GENERIC_SUBJECT_RE = re.compile(
                r'(?i)^\s*(?:the\s+(?:film|movie|picture|feature|screenplay|script)|it|this\s+film|the\s+parody|the\s+comedy)\b')

            HYPOTHETICAL_RE = re.compile(
                r'(?i)\b(?:planned|originally|to\s+be\s+(?:directed|written|produced)|was\s+to\s+(?:have\s+)?(?:be\s+)?(?:directed|written)|would\s+have|unproduced|cancelled|canceled|considered\s+(?:directing|writing))\b')

            def other_work_involved(pos):
                window = _sentence_window(pos)
                if OTHER_WORK_RE.search(window):
                    return True
                # hypothetical or abandoned attribution: 'planned to make it into an animated
                # feature to be directed by Robert Taylor' never happened — not a credit of
                # THIS released film even when the title is named in the window.
                if HYPOTHETICAL_RE.search(window):
                    return True
                # plural anaphora binds LOCALLY: 'both/each/the two' only disqualifies when it
                # governs the credit verb itself — the clause segment before the verb in this
                # sentence. 'both written by Kevin Williamson' has the plural pronoun immediately
                # governing 'written' (two other films as subject) and is withheld; 'written by
                # Marlon and Shawn Wayans (who both also star)' has 'both' inside a trailing
                # parenthetical about the PEOPLE, not the films, and must still extract.
                sent_start = max(head.rfind('. ', 0, pos), head.rfind('\n', 0, pos), head.rfind(';', 0, pos)) + 1
                clause_before = head[sent_start:pos]
                if PLURAL_ANAPHORA_RE.search(clause_before):
                    return True
                # subject-specific role context: a crew credit is evidence for THIS film only when
                # the sentence affirmatively binds it to this film — the title core named in the
                # window, a generic subject ('the film', 'it') continuing the article's subject
                # thread, or a line-initial enumeration credit ('Directed by X' as its own line).
                # anything else is an uncertain attribution and withheld rather than asserted.
                # the title core strips the parenthetical article disambiguation: the stored
                # title 'Alien (film)' must match the running text 'Alien is a 1979 ...'.
                title_core = re.sub(r'\s*\([^)]*\)\s*$', '', (title or '').strip())
                if title_core and title_core.lower() in window.lower():
                    return False
                if GENERIC_SUBJECT_RE.match(window):
                    return False
                # line-initial enumeration: the credit verb begins its own line
                line_start = head.rfind('\n', 0, pos) + 1
                line_prefix = head[line_start:pos]
                if not line_prefix.strip():
                    return False
                return True

            joint = r'(?is)\b(?:written|screenplay(?:\s+was)?\s+written)\s+and\s+directed\s+by\s+([^\n;]{2,200}?)' + CREDIT_END
            for m in re.finditer(joint, head):
                if other_work_involved(m.start()):
                    continue
                add_segment(m.group(1), 'WROTE', m.start(1), m.start())
                add_segment(m.group(1), 'DIRECTED', m.start(1), m.start())
            for m in re.finditer(r'(?is)\b(?:co-)?directed\s+by\s+([^\n;]{2,200}?)' + CREDIT_END, head):
                if other_work_involved(m.start()):
                    continue
                add_segment(m.group(1), 'DIRECTED', m.start(1), m.start())
            for m in re.finditer(r'(?is)\b(?:screenplay\s+was\s+)?(?:co-)?(?:written|screenplay|story)\s+by\s+([^\n;]{2,200}?)' + CREDIT_END, head):
                if other_work_involved(m.start()):
                    continue
                add_segment(m.group(1), 'WROTE', m.start(1), m.start())
            for m in re.finditer(r'(?is)\b(?:co-)?produced\s+by\s+([^\n;]{2,200}?)' + CREDIT_END, head):
                if other_work_involved(m.start()):
                    continue
                add_segment(m.group(1), 'PRODUCED', m.start(1), m.start())
            # cast extraction is scoped to statements about the actual released work:
            # unrealized plans (original casting, shelved projects, discussed ideas,
            # hypothetical spinoffs) and review prose must not emit cast facts.
            UNREALIZED_RE = re.compile(
                r'(?i)\b(?:originally|planned|intended|proposed|slated|shelved|abandoned|cancelled|canceled|scrapped|unrealized|hypothetical|would\s+have|was\s+to|were\s+to|in\s+talks|never\s+(?:materialized|made|produced)|discussed\s+an\s+idea|was\s+(?:originally\s+)?set|were\s+set|set\s+to\s+star|dropped\s+out|turned\s+down|considered\s+(?:for|to)|the\s+project\s+was|concept\s+remains)\b')
            def sentence_window(pos):
                start = max(head.rfind('. ', 0, pos), head.rfind('\n', 0, pos), head.rfind(';', 0, pos)) + 1
                ends = [e for e in (head.find('. ', pos), head.find('\n', pos), head.find(';', pos)) if e != -1]
                end = min(ends) if ends else min(len(head), pos + 400)
                return head[start:end + 1]
            CAST_OTHER_WORK_RE = re.compile(
                r'(?i)\b(?:prequel|sequel|spin-?offs?|reboot|remake|trilogy|series|franchise|follow-?up|television|tv\s+show|episodes?)\b'
                r'|\bbefore\s+[A-Z]|\bafter\s+[A-Z]|\bprior\s+to\s+[A-Z]|\bfollowed\s+by\b')
            for m in re.finditer(r"(?is)(?<![\w'-])(?:starring|stars)\s+([^\n;]{2,240})", head):
                window = sentence_window(m.start())
                if UNREALIZED_RE.search(window):
                    continue
                # cross-work cast scope: a starring clause inside a sentence about another work
                # (a series that inspired the film, a sequel, a spinoff) credits THAT work,
                # never this document's film — the Steve-McQueen poison class.
                if CAST_OTHER_WORK_RE.search(window) and title.lower() not in window.lower():
                    continue
                add_segment(m.group(1), 'APPEARED_IN', m.start(1), m.start())
            for m in re.finditer(r'(?is)\bwith\s+([^\n;]{2,200}?)\s+in\s+supporting\s+roles', head):
                for person, start, end in names_in(m.group(1), m.start(1), roster=roster):
                    add(person, 'APPEARED_IN', m.start(), end)
            for m in re.finditer(r'(?is)\bfeatures\s+an\s+ensemble\s+cast\s+led\s+by\s+([^\n;]{2,260})', head):
                add_segment(m.group(1), 'APPEARED_IN', m.start(1), m.start())
            for fm in re.finditer(r"(?i)\bdirector\s+([A-Z][\w'’.-]*(?:\s+[A-Z][\w'’.-]*){0,3})['’]s\s+(?:previous\s+|earlier\s+)?films?\s*((?:\s*''[^']{2,120}''\s*(?:,?\s*(?:and|or)\s*)?)*)", head):
                director = clean_name(fm.group(1))
                seg = fm.group(2)
                titles = re.findall(r"''([^']{2,120})''", seg) or re.findall(r"'([^']{2,120})'", seg)
                if ok_name(director):
                    for ft in titles[:6]:
                        ft = clean_name(ft)
                        if ft and ft.lower() != title.lower():
                            feid = entity_id('Film', ft)
                            key = (entity_id('Person', director), 'DIRECTED', feid)
                            if key not in seen:
                                seen.add(key)
                                entities.setdefault(entity_id('Person', director), {'type': 'Person', 'name': fold_name(director)})
                                entities.setdefault(feid, {'type': 'Film', 'name': fold_name(ft)})
                                relations.append({
                                    'from_entity': entity_id('Person', director),
                                    'type': 'DIRECTED',
                                    'to_entity': feid,
                                    'evidence': [{'source_id': source, 'quote': text[fm.start():fm.end()], 'start_offset': fm.start(), 'end_offset': fm.end()}],
                                })
            for m in CAST_BULLET_RE.finditer(head):
                person = clean_name(m.group(1))
                if ok_name(person):
                    line_end = head.find('\n', m.end(1))
                    end = line_end if line_end != -1 and line_end - m.start(1) < 120 else m.end(1)
                    add(person, 'APPEARED_IN', m.start(1), end)

        self.last_extract_seconds = time.perf_counter() - started
        return Extraction(entities=list(entities.values()), relations=relations)
