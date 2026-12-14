"""Deterministic shallow noun-phrase extraction used by the scaling harness.

The extractor is intentionally explicit and version-pinned: TreebankWordTokenizer
plus NLTK 3.10.4 averaged_perceptron_tagger_eng, followed by a small deterministic
chunking rule. It is not presented as a linguistic gold-standard noun-phrase
parser; the README discloses this limitation. The graph is nevertheless a real
passage--noun-phrase incidence graph because nodes are shallow NP chunks emitted
by this exact rule.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Iterable

# Make the benchmark-private runtime dependency importable without touching the
# shared benchmark virtualenv or SDK installation.
_SCALING_ROOT = Path(__file__).resolve().parents[1]
_RUNTIME_PYTHON = _SCALING_ROOT / ".runtime" / "python"
if _RUNTIME_PYTHON.exists() and str(_RUNTIME_PYTHON) not in sys.path:
    sys.path.insert(0, str(_RUNTIME_PYTHON))

import nltk  # noqa: E402

_NLTK_DATA = _SCALING_ROOT / ".runtime" / "nltk_data"
if _NLTK_DATA.exists() and str(_NLTK_DATA) not in nltk.data.path:
    nltk.data.path.insert(0, str(_NLTK_DATA))

NOUN_TAGS = {"NN", "NNS", "NNP", "NNPS"}
MODIFIER_TAGS = {"JJ", "JJR", "JJS", "CD", "VBG", "VBN", "HYPH"}
DETERMINER_TAGS = {"DT", "PDT", "PRP$", "WP$"}
LEADING_DETERMINERS = {"a", "an", "the", "this", "that", "these", "those"}
MAX_NP_TOKENS = 12
TOKENIZER = nltk.tokenize.TreebankWordTokenizer()
_ALPHABETIC = re.compile(r"[A-Za-z]")


def normalize_np_tokens(tokens: Iterable[str]) -> str | None:
    words = [t.lower() for t in tokens]
    while words and words[0] in LEADING_DETERMINERS:
        words.pop(0)
    norm = " ".join(words).strip()
    norm = re.sub(r"\s+", " ", norm)
    if len(norm) < 3 or len(words) > MAX_NP_TOKENS or not _ALPHABETIC.search(norm):
        return None
    return norm


def treebank_tokens_with_sentence_breaks(text: str) -> list[str]:
    """Tokenize with TreebankWordTokenizer, splitting trailing sentence punctuation.

    TreebankWordTokenizer sometimes leaves a period attached to a sentence-final
    token when more text follows. Treating that period as part of the word would
    both corrupt normalization and hide the sentence boundary, allowing two noun
    phrases to merge. This wrapper preserves Treebank hyphen handling while
    splitting trailing ., ?, and ! characters into explicit punctuation tokens.
    """
    out: list[str] = []
    for raw in TOKENIZER.tokenize(text):
        token = raw
        trailing: list[str] = []
        while len(token) > 1 and token[-1] in ".?!" and not token.endswith("..."):
            trailing.insert(0, token[-1])
            token = token[:-1]
        if token:
            out.append(token)
        out.extend(trailing)
    return out


def _emit(candidate: list[tuple[str, str]], out: set[str]) -> None:
    # A valid shallow NP must end in a noun/proper noun. Trailing participles or
    # other modifiers after the final noun are trimmed rather than invalidating
    # the whole chunk (for example, "self-governed societies based on ...").
    while candidate and candidate[-1][1] not in NOUN_TAGS:
        candidate.pop()
    # Leading determiners are canonicalized away because they are contextual
    # articles, not phrase identity.
    while candidate and candidate[0][1] in DETERMINER_TAGS:
        candidate.pop(0)
    if not candidate or candidate[-1][1] not in NOUN_TAGS:
        return
    norm = normalize_np_tokens(tok for tok, _tag in candidate)
    if norm is not None:
        out.add(norm)


def extract_noun_phrases(text: str) -> list[str]:
    """Return the sorted unique normalized shallow NP set for one text span."""
    if not text:
        return []
    tokens = treebank_tokens_with_sentence_breaks(text)
    if not tokens:
        return []
    tagged = nltk.pos_tag(tokens)
    out: set[str] = set()
    current: list[tuple[str, str]] = []
    for tok, tag in tagged:
        allowed = tag in NOUN_TAGS or tag in MODIFIER_TAGS or (not current and tag in DETERMINER_TAGS)
        if allowed:
            current.append((tok, tag))
        else:
            _emit(current, out)
            current = []
    _emit(current, out)
    return sorted(out)


def extract_passage_noun_phrases(title: str, text: str) -> list[str]:
    """Union of shallow NPs extracted independently from title and passage text.

    Title and body are tagged separately so a title noun phrase can never merge
    with the first body sentence across a missing punctuation boundary.
    """
    return sorted(set(extract_noun_phrases(title)) | set(extract_noun_phrases(text)))


def extraction_probe() -> dict:
    probe_text = "Anarchism is a political philosophy that advocates self-governed societies based on voluntary institutions."
    tokens = treebank_tokens_with_sentence_breaks(probe_text)
    return {
        "probe_text": probe_text,
        "tokens": tokens,
        "tags": nltk.pos_tag(tokens),
        "nps": extract_noun_phrases(probe_text),
    }


EXTRACTION_CONFIG = {
    "algorithm": "NLTK TreebankWordTokenizer with trailing sentence-punctuation split + averaged_perceptron POS tags + deterministic shallow noun-phrase scan with trailing-modifier trim",
    "noun_terminal_tags": sorted(NOUN_TAGS),
    "modifier_tags": sorted(MODIFIER_TAGS),
    "determiner_tags": sorted(DETERMINER_TAGS),
    "leading_determiners_stripped_in_normalization": sorted(LEADING_DETERMINERS),
    "max_np_tokens": MAX_NP_TOKENS,
    "normalization": "lowercase tokens, join with one ASCII space, strip leading articles/demonstratives, require len>=3 and at least one ASCII alphabetic character, unique sorted set",
    "title_body_handling": "title and body text are tagged separately and their normalized NP sets are unioned",
}
