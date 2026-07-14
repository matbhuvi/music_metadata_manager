from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from src.models.metadata_change import MetadataChange


@dataclass
class EnrichmentContext:
    """Shared, read-only context passed to every stage for one pipeline run.

    `report` is the full existing scan report dict (untouched, reused as-is).
    `providers` maps provider name -> MetadataProvider instance. `aliases` and
    `settings` are the loaded config/*.json contents.
    """

    report: dict[str, Any]
    providers: dict[str, Any] = field(default_factory=dict)
    aliases: dict[str, Any] = field(default_factory=dict)
    settings: dict[str, Any] = field(default_factory=dict)


class EnrichmentStage(ABC):
    """One stage of the enrichment pipeline (composer, year, label, artwork,
    artist, duplicates). Stages never mutate the input album dict — they
    only return recommendations for the caller (enrichment_pipeline.py) to
    collect.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Stage name shown in progress tracking, e.g. 'Composer Analysis'."""

    @abstractmethod
    def analyze(self, album: dict[str, Any], context: EnrichmentContext) -> list[MetadataChange]:
        """Return zero or more MetadataChange recommendations for this album."""
