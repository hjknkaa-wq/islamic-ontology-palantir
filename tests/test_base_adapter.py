# pyright: reportImplicitOverride=false

from __future__ import annotations

import inspect
from datetime import datetime, timezone

import pytest

from src.adapters import BaseAdapter


class SampleAdapter(BaseAdapter[list[str], list[dict[str, str]]]):
    def fetch_data(self) -> list[str]:
        return ["hadith-1", "hadith-2"]

    def transform(self, data: list[str]) -> list[dict[str, str]]:
        return [{"identifier": item} for item in data]

    def ingest(self, data: list[dict[str, str]]) -> int:
        return len(data)


def build_adapter(*, ingestion_date: datetime | None = None) -> SampleAdapter:
    return SampleAdapter(
        source_url="https://github.com/A-Kamran/SemanticHadith-V2",
        source_license="CC-BY-SA 4.0 (ontology), CC0 (data)",
        ingestion_date=ingestion_date,
    )


def test_base_adapter_pipeline_round_trip() -> None:
    adapter = build_adapter()

    raw_data = adapter.fetch_data()
    transformed = adapter.transform(raw_data)

    assert adapter.validate(transformed) is True
    assert adapter.ingest(transformed) == 2


def test_get_provenance_returns_expected_source_metadata() -> None:
    ingestion_date = datetime(2026, 3, 9, tzinfo=timezone.utc)
    adapter = build_adapter(ingestion_date=ingestion_date)

    assert adapter.get_provenance() == {
        "source_url": "https://github.com/A-Kamran/SemanticHadith-V2",
        "source_license": "CC-BY-SA 4.0 (ontology), CC0 (data)",
        "ingestion_date": ingestion_date.isoformat(),
    }


@pytest.mark.parametrize(
    ("source_url", "source_license", "expected"),
    [
        ("", "CC-BY-SA 4.0", False),
        ("https://example.com", "", False),
    ],
)
def test_validate_rejects_missing_provenance_fields(
    source_url: str,
    source_license: str,
    expected: bool,
) -> None:
    adapter = SampleAdapter(
        source_url=source_url,
        source_license=source_license,
        ingestion_date=datetime(2026, 3, 9, tzinfo=timezone.utc),
    )

    transformed = adapter.transform(adapter.fetch_data())

    assert adapter.validate(transformed) is expected


def test_validate_rejects_missing_transformed_payload() -> None:
    adapter = build_adapter()

    assert adapter.validate(None) is False


def test_base_adapter_is_abstract() -> None:
    assert inspect.isabstract(BaseAdapter) is True
