"""Base adapter abstractions for Islamic Knowledge Graph ingestion.

Source attribution template for concrete adapters:
Source: https://github.com/A-Kamran/SemanticHadith-V2
License: CC-BY-SA 4.0 (ontology), CC0 (data)
Accessed: {timestamp}
Ingested by: {module_name}
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Generic, TypeVar

RawDataT = TypeVar("RawDataT")
TransformedDataT = TypeVar("TransformedDataT")


class BaseAdapter(ABC, Generic[RawDataT, TransformedDataT]):
    """Abstract interface shared by all ingestion adapters.

    Concrete adapters should replace the placeholders below with source-specific
    attribution metadata in their module or class docstrings:

    Source: {source_url}
    License: {source_license}
    Accessed: {timestamp}
    Ingested by: {module_name}
    """

    source_url: str
    source_license: str
    ingestion_date: datetime

    def __init__(
        self,
        *,
        source_url: str,
        source_license: str,
        ingestion_date: datetime | None = None,
    ) -> None:
        self.source_url = source_url
        self.source_license = source_license
        self.ingestion_date = ingestion_date or datetime.now(timezone.utc)

    @abstractmethod
    def fetch_data(self) -> RawDataT:
        """Fetch raw source data for downstream transformation."""

    @abstractmethod
    def transform(self, data: RawDataT) -> TransformedDataT:
        """Normalize raw data into the unified graph-ready representation."""

    @abstractmethod
    def ingest(self, data: TransformedDataT) -> object:
        """Persist transformed data into the target knowledge graph."""

    def validate(self, data: TransformedDataT | None) -> bool:
        """Validate transformed data before ingestion.

        The default implementation ensures the transformed payload is present and
        that provenance fields required for attribution are populated.
        """

        return (
            data is not None
            and bool(self.source_url.strip())
            and bool(self.source_license.strip())
        )

    def get_provenance(self) -> dict[str, str]:
        """Return source attribution metadata for the current ingestion run."""

        return {
            "source_url": self.source_url,
            "source_license": self.source_license,
            "ingestion_date": self.ingestion_date.isoformat(),
        }
