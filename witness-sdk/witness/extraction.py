"""Pluggable typed extraction interface. Domain adapters implement TypedExtractor;
the core SDK never hardcodes a domain."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ExtractedEntity:
    entity_type: str
    key: str
    name: str
    aliases: tuple[str, ...] = ()
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractedRelation:
    subject_key: str
    subject_type: str
    predicate: str
    object_key: str
    object_type: str
    quote: str
    start_offset: int
    end_offset: int
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractionResult:
    entities: tuple[ExtractedEntity, ...]
    relations: tuple[ExtractedRelation, ...]


class TypedExtractor(Protocol):
    """Domain adapter contract: turn one source document into typed entities and relations.

    Implementations must be deterministic: identical input text and config must produce
    identical keys, quotes, and offsets, because ids are derived content hashes.
    """

    def extract(self, text: str, *, source_id: str) -> ExtractionResult:
        ...
