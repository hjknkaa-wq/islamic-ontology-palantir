# pyright: reportMissingImports=false, reportUnknownVariableType=false, reportUnknownMemberType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportImplicitOverride=false

from __future__ import annotations

import json
from typing import cast

import pytest

from src.adapters.hadith_semantic import SemanticHadithAdapter, TransformedGraph


class FakeSession:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[dict[str, object]]]] = []

    def __enter__(self) -> FakeSession:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def run(self, query: str, *, rows: list[dict[str, object]]) -> None:
        self.calls.append((query, rows))


class FakeDriver:
    def __init__(self) -> None:
        self.session_instance: FakeSession = FakeSession()
        self.closed: bool = False
        self.database: str | None = None
        self.verify_calls: int = 0

    def verify_connectivity(self) -> None:
        self.verify_calls += 1

    def session(self, *, database: str) -> FakeSession:
        self.database = database
        return self.session_instance

    def close(self) -> None:
        self.closed = True


class FakeGraphDatabase:
    last_driver: FakeDriver | None = None
    last_auth: tuple[str, str] | None = None
    last_uri: str | None = None

    @staticmethod
    def driver(uri: str, *, auth: tuple[str, str]) -> FakeDriver:
        FakeGraphDatabase.last_uri = uri
        FakeGraphDatabase.last_auth = auth
        FakeGraphDatabase.last_driver = FakeDriver()
        return FakeGraphDatabase.last_driver


def build_payload(node_count: int = 2) -> TransformedGraph:
    nodes = [
        {
            "id": f"http://example.test/hadith/{index}",
            "labels": ["Hadith"],
            "properties": {
                "uri": f"http://example.test/hadith/{index}",
                "hadithID": f"hadith-{index}",
                "provenance": {"source_url": "https://example.test"},
            },
        }
        for index in range(node_count)
    ]
    return cast(
        TransformedGraph,
        {
            "metadata": {"source": "SemanticHadith-V2"},
            "nodes": nodes,
            "relationships": [
                {
                    "type": "HAS_NARRATOR_CHAIN",
                    "start_node": "http://example.test/hadith/0",
                    "end_node": "http://example.test/hadith/1",
                    "properties": {"detail": {"sequence_no": "1"}},
                }
            ],
        },
    )


def test_ingest_batches_and_merges_graph_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = SemanticHadithAdapter(endpoint_url="http://example.test/sparql")
    monkeypatch.setenv("NEO4J_URI", "bolt://localhost:7687")
    monkeypatch.setenv("NEO4J_USERNAME", "neo4j")
    monkeypatch.setenv("NEO4J_PASSWORD", "password")
    monkeypatch.setenv("NEO4J_DATABASE", "hadith")
    monkeypatch.setattr("src.adapters.hadith_semantic.GraphDatabase", FakeGraphDatabase)

    result = cast(dict[str, object], adapter.ingest(build_payload(1001)))

    assert result == {
        "database": "hadith",
        "nodes_processed": 1001,
        "relationships_processed": 1,
        "node_batches": 2,
        "relationship_batches": 1,
    }
    assert FakeGraphDatabase.last_uri == "bolt://localhost:7687"
    assert FakeGraphDatabase.last_auth == ("neo4j", "password")

    driver = FakeGraphDatabase.last_driver
    assert driver is not None
    assert driver.verify_calls == 1
    assert driver.database == "hadith"
    assert driver.closed is True
    assert len(driver.session_instance.calls) == 3

    first_query, first_rows = driver.session_instance.calls[0]
    assert "UNWIND $rows AS row" in first_query
    assert "MERGE (node:Hadith {node_id: row.id})" in first_query
    assert len(first_rows) == 1000
    first_properties = cast(dict[str, object], first_rows[0]["properties"])
    assert json.loads(cast(str, first_properties["provenance"])) == {
        "source_url": "https://example.test"
    }

    second_query, second_rows = driver.session_instance.calls[1]
    assert second_query == first_query
    assert len(second_rows) == 1

    rel_query, rel_rows = driver.session_instance.calls[2]
    assert "MERGE (start_node)-[rel:HAS_NARRATOR_CHAIN]->(end_node)" in rel_query
    rel_properties = cast(dict[str, object], rel_rows[0]["properties"])
    assert json.loads(cast(str, rel_properties["detail"])) == {"sequence_no": "1"}


def test_ingest_requires_neo4j_env(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = SemanticHadithAdapter(endpoint_url="http://example.test/sparql")
    monkeypatch.delenv("NEO4J_URI", raising=False)
    monkeypatch.delenv("NEO4J_USERNAME", raising=False)
    monkeypatch.delenv("NEO4J_USER", raising=False)
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)

    with pytest.raises(RuntimeError, match="Missing Neo4j connection settings"):
        _ = adapter.ingest(build_payload())
