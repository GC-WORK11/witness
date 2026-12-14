#!/usr/bin/env python3
"""Facet identity modes for QUEST graph reproduction.

`canonical` reproduces the legacy SelfGraph entity_id('Facet', raw_key) surface,
including its measured collisions. `lossless` hex-encodes the raw UTF-8 key
before canonicalization; hexadecimal lowercase ASCII passes through SelfGraph's
canonicalizer unchanged, so distinct raw keys have distinct endpoint IDs and the
raw key remains stored in the entity name/properties.
"""
import os

from selfgraph.ids import entity_id


def identity_mode():
    mode = os.environ.get('QUEST_GRAPH_IDENTITY_MODE', 'lossless')
    if mode not in ('canonical', 'lossless'):
        raise ValueError("QUEST_GRAPH_IDENTITY_MODE must be 'canonical' or 'lossless'")
    return mode


def lossless_key(raw_key):
    return 'x' + raw_key.encode('utf-8').hex()


def facet_entity_id(raw_key, mode=None):
    mode = mode or identity_mode()
    if mode == 'canonical':
        return entity_id('Facet', raw_key)
    return entity_id('Facet', lossless_key(raw_key))
