# pyright: reportMissingImports=false, reportUnknownVariableType=false, reportUnknownMemberType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportImplicitOverride=false, reportPrivateUsage=false, reportImplicitStringConcatenation=false

from __future__ import annotations

import json
from pathlib import Path
import sys
from collections.abc import Iterator
from typing import cast

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.adapters.quranic_corpus import (
    MorphologySegment,
    QuranicCorpusAdapter,
    TransformedGraph,
)


class FakeResponse:
    content: bytes
    should_raise: bool
    raise_for_status_calls: int

    def __init__(self, content: bytes, *, should_raise: bool = False) -> None:
        self.content = content
        self.should_raise = should_raise
        self.raise_for_status_calls = 0

    def raise_for_status(self) -> None:
        self.raise_for_status_calls += 1
        if self.should_raise:
            raise RuntimeError("request failed")


class FetchSession:
    response: FakeResponse
    closed: bool

    def __init__(self, response: FakeResponse) -> None:
        self.response = response
        self.calls: list[tuple[str, int]] = []
        self.closed = False

    def get(self, url: str, timeout: int) -> FakeResponse:
        self.calls.append((url, timeout))
        return self.response

    def close(self) -> None:
        self.closed = True


class FakeSession:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[dict[str, object]]]] = []

    def __enter__(self) -> FakeSession:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def run(self, query: str, *, rows: list[dict[str, object]]) -> None:
        self.calls.append((query, rows))

    def execute_write(
        self, func: object, query: str, rows: list[dict[str, object]]
    ) -> None:
        _ = func
        self.calls.append((query, rows))


class FakeDriver:
    session_instance: FakeSession
    closed: bool
    verify_calls: int

    def __init__(self) -> None:
        self.session_instance = FakeSession()
        self.closed = False
        self.database: str | None = None
        self.verify_calls = 0

    def verify_connectivity(self) -> None:
        self.verify_calls += 1

    def session(self, *, database: str) -> FakeSession:
        self.database = database
        return self.session_instance

    def close(self) -> None:
        self.closed = True


class FakeGraphDatabase:
    last_driver: FakeDriver | None = None
    last_uri: str | None = None
    last_auth: tuple[str, str] | None = None

    @staticmethod
    def driver(uri: str, *, auth: tuple[str, str]) -> FakeDriver:
        FakeGraphDatabase.last_uri = uri
        FakeGraphDatabase.last_auth = auth
        FakeGraphDatabase.last_driver = FakeDriver()
        return FakeGraphDatabase.last_driver


@pytest.fixture
def sample_adapter() -> QuranicCorpusAdapter:
    return QuranicCorpusAdapter(
        morphology_url="https://example.test/quran-morphology.txt"
    )


@pytest.fixture
def sample_morphology() -> str:
    return "\n".join(
        [
            "LOCATION\tFORM\tTAG\tFEATURES",
            "1:1:1:1\tبِ\tP\tPREFIX",
            "1:1:1:2\tسْمِ\tN\tSTEM|POS:N|LEM:اسم|ROOT:سم|M|S|GEN",
            "1:1:2:1\tاللَّهِ\tPN\tSTEM|POS:PN|LEM:الله",
            "1:2:1:1\tالْحَمْدُ\tN\tSTEM|POS:N|LEM:حمد|ROOT:حمد|M|S|NOM",
            "1:2:2:1\tلِلَّهِ\tPN\tSTEM|POS:PN|LEM:الله",
            "# trailing comment",
            "",
        ]
    )


def generate_complete_morphology() -> str:
    total_verses = 6236
    total_words = 77429
    verses_with_extra_word = total_words - (total_verses * 12)
    lines: list[str] = ["LOCATION\tFORM\tTAG\tFEATURES"]

    for ayah in range(1, total_verses + 1):
        word_count = 13 if ayah <= verses_with_extra_word else 12
        for position in range(1, word_count + 1):
            lines.append(
                (
                    "1:{ayah}:{position}:1\tكَلِمَة{position}\tN\t"
                    + "STEM|POS:N|LEM:كلمة|ROOT:كلم|M|S|NOM"
                ).format(
                    ayah=ayah,
                    position=position,
                )
            )

    return "\n".join(lines)


@pytest.fixture(scope="module")
def complete_morphology() -> str:
    return generate_complete_morphology()


@pytest.fixture
def valid_transformed_payload(
    sample_adapter: QuranicCorpusAdapter, sample_morphology: str
) -> TransformedGraph:
    sample_adapter.expected_verse_count = 2
    sample_adapter.expected_word_counts = (4,)
    return sample_adapter.transform(sample_morphology)


def test_fetch_data_downloads_and_decodes_utf8() -> None:
    response = FakeResponse("بِسْمِ".encode("utf-8"))
    session = FetchSession(response)
    adapter = QuranicCorpusAdapter(
        morphology_url="https://example.test/quran-morphology.txt",
        timeout=15,
        session=cast(requests.Session, cast(object, session)),
    )

    assert adapter.fetch_data() == "بِسْمِ"
    assert session.calls == [("https://example.test/quran-morphology.txt", 15)]
    assert response.raise_for_status_calls == 1


def test_transform_reconstructs_verse_text_and_word_properties(
    sample_adapter: QuranicCorpusAdapter,
    sample_morphology: str,
) -> None:
    sample_adapter.expected_verse_count = 2
    sample_adapter.expected_word_counts = (4,)

    transformed = sample_adapter.transform(sample_morphology)
    metadata = cast(dict[str, object], transformed["metadata"])
    counts = cast(dict[str, int], transformed["counts"])
    nodes = cast(list[dict[str, object]], transformed["nodes"])
    relationships = cast(list[dict[str, object]], transformed["relationships"])

    assert metadata["verse_count"] == 2
    assert metadata["word_count"] == 4
    assert metadata["segment_count"] == 5
    assert counts == {"verses": 2, "words": 4, "segments": 5}
    assert transformed["edges"] == relationships

    verse_node = next(node for node in nodes if node["id"] == "quran-verse:1:1")
    verse_properties = cast(dict[str, object], verse_node["properties"])
    assert verse_properties["text"] == "بِسْمِ اللَّهِ"
    assert verse_properties["normalized_text"] == "بسم الله"
    assert verse_properties["word_count"] == 2

    word_node = next(node for node in nodes if node["id"] == "quran-word:1:1:1")
    word_properties = cast(dict[str, object], word_node["properties"])
    segments = cast(list[dict[str, object]], word_properties["segments"])
    assert word_properties["arabic"] == "بِسْمِ"
    assert word_properties["normalized_arabic"] == "بسم"
    assert word_properties["lemma"] == "اسم"
    assert word_properties["root"] == "سم"
    assert word_properties["gender"] == "masculine"
    assert word_properties["number"] == "singular"
    assert word_properties["case"] == "genitive"
    assert word_properties["segment_count"] == 2
    assert segments[0]["normalized_arabic"] == "ب"
    assert segments[1]["features"] == {
        "pos": "N",
        "feature_tags": ["STEM", "POS", "LEM", "ROOT", "M", "S", "GEN"],
        "feature_map": {"POS": "N", "LEM": "اسم", "ROOT": "سم"},
        "raw_features": "STEM|POS:N|LEM:اسم|ROOT:سم|M|S|GEN",
        "morph_role": "stem",
        "gender": "masculine",
        "number": "singular",
        "case": "genitive",
        "root": "سم",
        "lemma": "اسم",
    }

    assert relationships == [
        {
            "type": "CONTAINS_WORD",
            "start_node": "quran-verse:1:1",
            "end_node": "quran-word:1:1:1",
            "properties": {"position": 1, "surah": 1, "ayah": 1},
        },
        {
            "type": "CONTAINS_WORD",
            "start_node": "quran-verse:1:1",
            "end_node": "quran-word:1:1:2",
            "properties": {"position": 2, "surah": 1, "ayah": 1},
        },
        {
            "type": "CONTAINS_WORD",
            "start_node": "quran-verse:1:2",
            "end_node": "quran-word:1:2:1",
            "properties": {"position": 1, "surah": 1, "ayah": 2},
        },
        {
            "type": "CONTAINS_WORD",
            "start_node": "quran-verse:1:2",
            "end_node": "quran-word:1:2:2",
            "properties": {"position": 2, "surah": 1, "ayah": 2},
        },
    ]


def test_transform_matches_full_verse_and_word_coverage(
    sample_adapter: QuranicCorpusAdapter,
    complete_morphology: str,
) -> None:
    transformed = sample_adapter.transform(complete_morphology)
    metadata = cast(dict[str, object], transformed["metadata"])

    assert metadata["verse_count"] == 6236
    assert metadata["word_count"] == 77429
    assert metadata["segment_count"] == 77429


@pytest.mark.parametrize(
    ("features", "expected"),
    [
        (
            "STEM|POS:V|ROOT:قول|LEM:قال|VF:III|F|P|ACC|MOOD:IND|VOICE:ACT",
            {
                "pos": "V",
                "feature_tags": [
                    "STEM",
                    "POS",
                    "ROOT",
                    "LEM",
                    "VF",
                    "F",
                    "P",
                    "ACC",
                    "MOOD",
                    "VOICE",
                ],
                "feature_map": {
                    "POS": "V",
                    "ROOT": "قول",
                    "LEM": "قال",
                    "VF": "III",
                    "MOOD": "IND",
                    "VOICE": "ACT",
                },
                "raw_features": "STEM|POS:V|ROOT:قول|LEM:قال|VF:III|F|P|ACC|MOOD:IND|VOICE:ACT",
                "morph_role": "stem",
                "gender": "feminine",
                "number": "plural",
                "case": "accusative",
                "root": "قول",
                "lemma": "قال",
                "verbal_form": "III",
                "mood": "IND",
                "voice": "ACT",
            },
        ),
        (
            "PREFIX|POS:N",
            {
                "pos": "N",
                "feature_tags": ["PREFIX", "POS"],
                "feature_map": {"POS": "N"},
                "raw_features": "PREFIX|POS:N",
                "morph_role": "prefix",
            },
        ),
    ],
)
def test_parse_morphological_features_extracts_expected_fields(
    sample_adapter: QuranicCorpusAdapter,
    features: str,
    expected: dict[str, object],
) -> None:
    assert (
        sample_adapter.parse_morphological_features(
            pos="V" if "VF:" in features else "N", features=features
        )
        == expected
    )


def test_normalize_arabic_removes_diacritics_and_tatweel(
    sample_adapter: QuranicCorpusAdapter,
) -> None:
    assert sample_adapter.normalize_arabic("اَللّٰهُـ") == "الله"


def test_validate_requires_nodes_relationships_and_metadata(
    sample_adapter: QuranicCorpusAdapter,
    valid_transformed_payload: TransformedGraph,
) -> None:
    assert sample_adapter.validate(valid_transformed_payload) is True
    assert sample_adapter.validate(None) is False
    assert sample_adapter.validate({"nodes": [], "metadata": {}}) is False
    assert sample_adapter.validate({"relationships": [], "metadata": {}}) is False


def test_assert_expected_coverage_rejects_mismatched_counts(
    sample_adapter: QuranicCorpusAdapter,
) -> None:
    with pytest.raises(ValueError, match="Expected 6236 verses, got 1"):
        sample_adapter.assert_expected_coverage(
            cast(
                TransformedGraph, {"metadata": {"verse_count": 1, "word_count": 77429}}
            )
        )

    with pytest.raises(ValueError, match="Expected one of word counts"):
        sample_adapter.assert_expected_coverage(
            cast(TransformedGraph, {"metadata": {"verse_count": 6236, "word_count": 1}})
        )


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ("", "Expected 6236 verses, got 0"),
        ("1:1:1:1\tبِسْمِ\tN", "expected 4 columns, got 3"),
        ("invalid\tبِسْمِ\tN\tSTEM|POS:N", "Invalid location format: invalid"),
    ],
)
def test_transform_rejects_invalid_or_empty_data(
    sample_adapter: QuranicCorpusAdapter,
    payload: str,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        _ = sample_adapter.transform(payload)


def test_parse_line_and_location_helpers(sample_adapter: QuranicCorpusAdapter) -> None:
    segment = sample_adapter._parse_line(
        "(2:255:1:1)\tاللَّهُ\tPN\tSTEM|POS:PN|LEM:الله",
        line_number=7,
    )

    assert segment == MorphologySegment(
        surah=2,
        ayah=255,
        token_position=1,
        segment_position=1,
        arabic="اللَّهُ",
        pos="PN",
        raw_features="STEM|POS:PN|LEM:الله",
        parsed_features={
            "pos": "PN",
            "feature_tags": ["STEM", "POS", "LEM"],
            "feature_map": {"POS": "PN", "LEM": "الله"},
            "raw_features": "STEM|POS:PN|LEM:الله",
            "morph_role": "stem",
            "lemma": "الله",
        },
    )
    assert sample_adapter._parse_location("(2:255:1:1)") == (2, 255, 1, 1)


def test_build_word_node_prefers_stem_segment_for_primary_features(
    sample_adapter: QuranicCorpusAdapter,
) -> None:
    prefix = MorphologySegment(
        surah=1,
        ayah=1,
        token_position=1,
        segment_position=1,
        arabic="و",
        pos="P",
        raw_features="PREFIX",
        parsed_features=sample_adapter.parse_morphological_features(
            pos="P", features="PREFIX"
        ),
    )
    stem = MorphologySegment(
        surah=1,
        ayah=1,
        token_position=1,
        segment_position=2,
        arabic="كِتَٰب",
        pos="N",
        raw_features="STEM|ROOT:كتب|LEM:كتاب|M|S|NOM",
        parsed_features=sample_adapter.parse_morphological_features(
            pos="N",
            features="STEM|ROOT:كتب|LEM:كتاب|M|S|NOM",
        ),
    )

    word_node = sample_adapter._build_word_node(
        surah=1,
        ayah=1,
        token_position=1,
        segments=[stem, prefix],
    )
    properties = cast(dict[str, object], word_node["properties"])

    assert properties["arabic"] == "وكِتَٰب"
    assert properties["normalized_arabic"] == "وكتب"
    assert properties["pos"] == "N"
    assert properties["root"] == "كتب"
    assert properties["lemma"] == "كتاب"


def test_ingest_batches_nodes_and_relationships(
    monkeypatch: pytest.MonkeyPatch,
    valid_transformed_payload: TransformedGraph,
) -> None:
    adapter = QuranicCorpusAdapter(
        morphology_url="https://example.test/quran-morphology.txt"
    )
    monkeypatch.setenv("NEO4J_URI", "bolt://localhost:7687")
    monkeypatch.setenv("NEO4J_USERNAME", "neo4j")
    monkeypatch.setenv("NEO4J_PASSWORD", "password")
    monkeypatch.setenv("NEO4J_DATABASE", "quran")
    monkeypatch.setattr("src.adapters.quranic_corpus.GraphDatabase", FakeGraphDatabase)

    result = cast(dict[str, object], adapter.ingest(valid_transformed_payload))

    assert result == {
        "database": "quran",
        "nodes_processed": 6,
        "relationships_processed": 4,
        "node_batches": 2,
        "relationship_batches": 1,
    }
    assert FakeGraphDatabase.last_uri == "bolt://localhost:7687"
    assert FakeGraphDatabase.last_auth == ("neo4j", "password")

    driver = FakeGraphDatabase.last_driver
    assert driver is not None
    assert driver.verify_calls == 1
    assert driver.database == "quran"
    assert driver.closed is True
    assert len(driver.session_instance.calls) == 3

    first_query, first_rows = driver.session_instance.calls[0]
    assert "MERGE (node:QuranWord {node_id: row.id})" in first_query
    assert len(first_rows) == 4
    first_properties = cast(dict[str, object], first_rows[0]["properties"])
    assert json.loads(cast(str, first_properties["segments"]))[0]["arabic"] == "بِ"
    assert (
        json.loads(cast(str, first_properties["provenance"]))["download_url"]
        == "https://example.test/quran-morphology.txt"
    )

    second_query, second_rows = driver.session_instance.calls[1]
    assert "MERGE (node:QuranVerse {node_id: row.id})" in second_query
    assert len(second_rows) == 2

    rel_query, rel_rows = driver.session_instance.calls[2]
    assert "MERGE (start_node)-[rel:CONTAINS_WORD]->(end_node)" in rel_query
    assert rel_rows[0]["start_node"] == "quran-verse:1:1"


def test_ingest_rejects_invalid_payload(sample_adapter: QuranicCorpusAdapter) -> None:
    with pytest.raises(ValueError, match="Invalid transformed payload"):
        _ = sample_adapter.ingest(cast(TransformedGraph, {"metadata": {}}))


def test_ingest_requires_neo4j_driver(
    monkeypatch: pytest.MonkeyPatch,
    valid_transformed_payload: TransformedGraph,
) -> None:
    adapter = QuranicCorpusAdapter(
        morphology_url="https://example.test/quran-morphology.txt"
    )
    monkeypatch.setattr("src.adapters.quranic_corpus.GraphDatabase", None)

    with pytest.raises(RuntimeError, match="neo4j Python driver is required"):
        _ = adapter.ingest(valid_transformed_payload)


def test_ingest_requires_connection_settings(
    monkeypatch: pytest.MonkeyPatch,
    valid_transformed_payload: TransformedGraph,
) -> None:
    adapter = QuranicCorpusAdapter(
        morphology_url="https://example.test/quran-morphology.txt"
    )
    monkeypatch.setattr("src.adapters.quranic_corpus.GraphDatabase", FakeGraphDatabase)
    monkeypatch.delenv("NEO4J_URI", raising=False)
    monkeypatch.delenv("NEO4J_USERNAME", raising=False)
    monkeypatch.delenv("NEO4J_USER", raising=False)
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)

    with pytest.raises(RuntimeError, match="Missing Neo4j connection settings"):
        _ = adapter.ingest(valid_transformed_payload)


def test_ingest_wraps_unsafe_identifier_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = QuranicCorpusAdapter(
        morphology_url="https://example.test/quran-morphology.txt"
    )
    payload = cast(
        TransformedGraph,
        {
            "metadata": {"source": "Quranic Arabic Corpus"},
            "nodes": [
                {
                    "id": "node-1",
                    "labels": ["Bad-Label"],
                    "properties": {"node_id": "node-1"},
                }
            ],
            "relationships": [],
        },
    )
    monkeypatch.setenv("NEO4J_URI", "bolt://localhost:7687")
    monkeypatch.setenv("NEO4J_USERNAME", "neo4j")
    monkeypatch.setenv("NEO4J_PASSWORD", "password")
    monkeypatch.setattr("src.adapters.quranic_corpus.GraphDatabase", FakeGraphDatabase)

    with pytest.raises(RuntimeError, match="Unsafe Cypher identifier: Bad-Label"):
        _ = adapter.ingest(payload)


def test_execute_batch_falls_back_to_run(sample_adapter: QuranicCorpusAdapter) -> None:
    class RunOnlySession:
        def __init__(self) -> None:
            self.calls: list[tuple[str, list[dict[str, object]]]] = []

        def run(self, query: str, *, rows: list[dict[str, object]]) -> None:
            self.calls.append((query, rows))

    session = RunOnlySession()
    sample_adapter._execute_batch(session, "RETURN 1", [{"id": "node-1"}])

    assert session.calls == [("RETURN 1", [{"id": "node-1"}])]


def test_close_and_context_manager_close_session() -> None:
    session = FetchSession(FakeResponse(b""))
    adapter = QuranicCorpusAdapter(
        session=cast(requests.Session, cast(object, session))
    )

    with adapter as active_adapter:
        assert active_adapter is adapter

    assert session.closed is True


@pytest.fixture(autouse=True)
def reset_fake_graph_database() -> Iterator[None]:
    FakeGraphDatabase.last_driver = None
    FakeGraphDatabase.last_uri = None
    FakeGraphDatabase.last_auth = None
    yield
