# pyright: reportImplicitOverride=false, reportUnknownVariableType=false, reportUnknownMemberType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false

"""Quranic Corpus morphology adapter for Quran verse and word ingestion.

Source: https://github.com/kaisdukes/quranic-corpus
Mirror used for machine-readable morphology download:
https://github.com/mustafa0x/quran-morphology
License: GPL-3.0
Accessed: 2026-03-09T00:00:00+00:00
Ingested by: src.adapters.quranic_corpus
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
import json
import os
import re
from typing import LiteralString, Protocol, cast

import requests

from .base import BaseAdapter

try:
    from neo4j import GraphDatabase
    from neo4j.exceptions import Neo4jError
except ImportError:  # pragma: no cover - handled during runtime validation.
    GraphDatabase = None
    Neo4jError = Exception


MorphologyLine = str
RawMorphologyData = str
GraphNode = dict[str, object]
GraphRelationship = dict[str, object]
TransformedGraph = dict[str, object]

_BATCH_SIZE = 1000
_ARABIC_DIACRITICS_RE = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_TATWEEL = "\u0640"
_SAFE_CYPHER_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_GENDER_MAP = {"M": "masculine", "F": "feminine"}
_NUMBER_MAP = {"S": "singular", "D": "dual", "P": "plural"}
_CASE_MAP = {"NOM": "nominative", "GEN": "genitive", "ACC": "accusative"}
_MORPH_ROLE_MARKERS = {
    "STEM",
    "PREFIX",
    "PREF",
    "SUFFIX",
    "SUFF",
    "CIRCUM",
    "CIRCUMFIX",
}


class _Neo4jTransaction(Protocol):
    def run(self, query: str, *, rows: list[dict[str, object]]) -> object: ...


@dataclass(frozen=True)
class MorphologySegment:
    surah: int
    ayah: int
    token_position: int
    segment_position: int
    arabic: str
    pos: str
    raw_features: str
    parsed_features: dict[str, object]


class QuranicCorpusAdapter(BaseAdapter[RawMorphologyData, TransformedGraph]):
    """Parse Quranic Corpus morphology into graph-ready verse and word payloads."""

    corpus_url: str = "https://github.com/kaisdukes/quranic-corpus"
    morphology_url: str = (
        "https://raw.githubusercontent.com/mustafa0x/quran-morphology/"
        "master/quran-morphology.txt"
    )
    expected_verse_count: int = 6236
    expected_word_counts: tuple[int, ...] = (77429, 77430)
    timeout: int
    session: requests.Session

    def __init__(
        self,
        *,
        morphology_url: str | None = None,
        timeout: int = 60,
        session: requests.Session | None = None,
    ) -> None:
        super().__init__(
            source_url=self.corpus_url,
            source_license="GPL-3.0",
        )
        self.morphology_url = morphology_url or self.morphology_url
        self.timeout = timeout
        self.session = session or requests.Session()

    def fetch_data(self) -> RawMorphologyData:
        response = self.session.get(self.morphology_url, timeout=self.timeout)
        response.raise_for_status()
        return response.content.decode("utf-8")

    def transform(self, data: RawMorphologyData) -> TransformedGraph:
        nodes: list[GraphNode] = []
        relationships: list[GraphRelationship] = []
        verse_segments: dict[tuple[int, int], dict[int, list[MorphologySegment]]] = (
            defaultdict(lambda: defaultdict(list))
        )
        segment_count = 0

        for line_number, line in enumerate(data.splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("LOCATION\t"):
                continue

            segment = self._parse_line(stripped, line_number=line_number)
            verse_segments[(segment.surah, segment.ayah)][
                segment.token_position
            ].append(segment)
            segment_count += 1

        word_count = 0
        for (surah, ayah), tokens in sorted(verse_segments.items()):
            verse_id = self._verse_id(surah, ayah)
            verse_words: list[str] = []

            for token_position, segments in sorted(tokens.items()):
                word_count += 1
                word_node = self._build_word_node(
                    surah=surah,
                    ayah=ayah,
                    token_position=token_position,
                    segments=segments,
                )
                word_properties = cast(dict[str, object], word_node["properties"])
                nodes.append(word_node)
                verse_words.append(cast(str, word_properties["arabic"]))
                relationships.append(
                    {
                        "type": "CONTAINS_WORD",
                        "start_node": verse_id,
                        "end_node": word_node["id"],
                        "properties": {
                            "position": token_position,
                            "surah": surah,
                            "ayah": ayah,
                        },
                    }
                )

            verse_text = " ".join(verse_words)
            nodes.append(
                {
                    "id": verse_id,
                    "labels": ["QuranVerse"],
                    "properties": {
                        "node_id": verse_id,
                        "surah": surah,
                        "ayah": ayah,
                        "text": verse_text,
                        "normalized_text": self.normalize_arabic(verse_text),
                        "word_count": len(tokens),
                        "provenance": self._provenance_payload(),
                    },
                }
            )

        transformed: TransformedGraph = {
            "metadata": {
                "source": "Quranic Arabic Corpus",
                "source_url": self.source_url,
                "source_license": self.source_license,
                "download_url": self.morphology_url,
                "ingestion_date": self.ingestion_date.isoformat(),
                "verse_count": len(verse_segments),
                "word_count": word_count,
                "segment_count": segment_count,
            },
            "nodes": nodes,
            "relationships": relationships,
        }
        transformed["edges"] = transformed["relationships"]
        transformed["counts"] = {
            "verses": len(verse_segments),
            "words": word_count,
            "segments": segment_count,
        }
        self.assert_expected_coverage(transformed)
        return transformed

    def ingest(self, data: TransformedGraph) -> object:
        if not self.validate(data):
            raise ValueError("Invalid transformed payload for Neo4j ingestion.")

        if GraphDatabase is None:
            raise RuntimeError(
                "neo4j Python driver is required for ingestion. Install `neo4j`."
            )

        neo4j_uri = os.getenv("NEO4J_URI")
        neo4j_user = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER")
        neo4j_password = os.getenv("NEO4J_PASSWORD")
        neo4j_database = os.getenv("NEO4J_DATABASE", "neo4j")

        if not neo4j_uri or not neo4j_user or not neo4j_password:
            raise RuntimeError(
                "Missing Neo4j connection settings. Set NEO4J_URI, "
                + "NEO4J_USERNAME (or NEO4J_USER), and NEO4J_PASSWORD."
            )

        def cypher_identifier(value: str) -> str:
            if not _SAFE_CYPHER_IDENTIFIER.match(value):
                raise ValueError(f"Unsafe Cypher identifier: {value}")
            return value

        def serialize_property(value: object) -> object:
            if isinstance(value, datetime):
                return value.isoformat()
            if isinstance(value, (str, int, float, bool)):
                return value
            if isinstance(value, list):
                if all(isinstance(item, (str, int, float, bool)) for item in value):
                    return value
                return json.dumps(value, ensure_ascii=False, sort_keys=True)
            if isinstance(value, dict):
                return json.dumps(value, ensure_ascii=False, sort_keys=True)
            return str(value)

        def serialize_properties(properties: object) -> dict[str, object]:
            if not isinstance(properties, dict):
                return {}
            return {
                key: serialize_property(value)
                for key, value in properties.items()
                if value is not None
            }

        def chunk_records(
            items: list[dict[str, object]],
        ) -> list[list[dict[str, object]]]:
            return [
                items[index : index + _BATCH_SIZE]
                for index in range(0, len(items), _BATCH_SIZE)
            ]

        node_batches: dict[tuple[str, ...], list[dict[str, object]]] = {}
        for node in cast(list[GraphNode], data.get("nodes", [])):
            node_id = node.get("id")
            labels = node.get("labels")
            properties = serialize_properties(node.get("properties"))
            if not isinstance(node_id, str) or not isinstance(labels, list):
                continue
            label_tuple = tuple(label for label in labels if isinstance(label, str))
            if not label_tuple:
                continue
            node_batches.setdefault(label_tuple, []).append(
                {"id": node_id, "properties": properties}
            )

        relationship_batches: dict[str, list[dict[str, object]]] = {}
        raw_relationships = cast(
            list[GraphRelationship], data.get("relationships", data.get("edges", []))
        )
        for relationship in raw_relationships:
            rel_type = relationship.get("type")
            start_node = relationship.get("start_node")
            end_node = relationship.get("end_node")
            if (
                not isinstance(rel_type, str)
                or not isinstance(start_node, str)
                or not isinstance(end_node, str)
            ):
                continue
            relationship_batches.setdefault(rel_type, []).append(
                {
                    "start_node": start_node,
                    "end_node": end_node,
                    "properties": serialize_properties(relationship.get("properties")),
                }
            )

        nodes_processed = 0
        relationships_processed = 0
        node_batches_count = 0
        relationship_batches_count = 0

        driver = None
        try:
            driver = GraphDatabase.driver(neo4j_uri, auth=(neo4j_user, neo4j_password))
            driver.verify_connectivity()

            with driver.session(database=neo4j_database) as session:
                for labels, rows in node_batches.items():
                    cypher_labels = "".join(
                        f":{cypher_identifier(label)}" for label in labels
                    )
                    query = (
                        f"UNWIND $rows AS row "
                        f"MERGE (node{cypher_labels} {{node_id: row.id}}) "
                        "SET node += row.properties"
                    )
                    for batch in chunk_records(rows):
                        self._execute_batch(session, cast(LiteralString, query), batch)
                        nodes_processed += len(batch)
                        node_batches_count += 1

                for rel_type, rows in relationship_batches.items():
                    query = (
                        "UNWIND $rows AS row "
                        "MATCH (start_node {node_id: row.start_node}) "
                        "MATCH (end_node {node_id: row.end_node}) "
                        f"MERGE (start_node)-[rel:{cypher_identifier(rel_type)}]->(end_node) "
                        "SET rel += row.properties"
                    )
                    for batch in chunk_records(rows):
                        self._execute_batch(session, cast(LiteralString, query), batch)
                        relationships_processed += len(batch)
                        relationship_batches_count += 1
        except Neo4jError as exc:
            raise RuntimeError(f"Neo4j ingestion failed: {exc}") from exc
        except Exception as exc:
            raise RuntimeError(f"Neo4j connection failed: {exc}") from exc
        finally:
            if driver is not None:
                driver.close()

        return {
            "database": neo4j_database,
            "nodes_processed": nodes_processed,
            "relationships_processed": relationships_processed,
            "node_batches": node_batches_count,
            "relationship_batches": relationship_batches_count,
        }

    def validate(self, data: TransformedGraph | None) -> bool:
        if not super().validate(data):
            return False
        if not isinstance(data, dict):
            return False
        return (
            "nodes" in data
            and ("relationships" in data or "edges" in data)
            and "metadata" in data
        )

    def assert_expected_coverage(self, data: TransformedGraph) -> None:
        metadata = cast(dict[str, object], data.get("metadata", {}))
        verse_count = metadata.get("verse_count")
        word_count = metadata.get("word_count")

        if verse_count != self.expected_verse_count:
            raise ValueError(
                f"Expected {self.expected_verse_count} verses, got {verse_count}."
            )
        if word_count not in self.expected_word_counts:
            raise ValueError(
                "Expected one of word counts "
                + f"{self.expected_word_counts}, got {word_count}."
            )

    @classmethod
    def normalize_arabic(cls, text: str) -> str:
        normalized = _ARABIC_DIACRITICS_RE.sub("", text)
        return normalized.replace(_TATWEEL, "")

    def parse_morphological_features(
        self,
        *,
        pos: str,
        features: str,
    ) -> dict[str, object]:
        parsed: dict[str, object] = {
            "pos": pos,
            "feature_tags": [],
            "feature_map": {},
            "raw_features": features,
        }
        feature_tags = cast(list[str], parsed["feature_tags"])
        feature_map = cast(dict[str, str], parsed["feature_map"])

        for token in (item.strip() for item in features.split("|") if item.strip()):
            if ":" in token:
                key, value = token.split(":", 1)
                feature_map[key] = value
                feature_tags.append(key)
                continue
            feature_tags.append(token)
            if token in _MORPH_ROLE_MARKERS:
                parsed["morph_role"] = token.lower()
            elif token in _GENDER_MAP:
                parsed["gender"] = _GENDER_MAP[token]
            elif token in _NUMBER_MAP:
                parsed["number"] = _NUMBER_MAP[token]
            elif token in _CASE_MAP:
                parsed["case"] = _CASE_MAP[token]

        if "ROOT" in feature_map:
            parsed["root"] = feature_map["ROOT"]
        if "LEM" in feature_map:
            parsed["lemma"] = feature_map["LEM"]
        if "VF" in feature_map:
            parsed["verbal_form"] = feature_map["VF"]
        if "MOOD" in feature_map:
            parsed["mood"] = feature_map["MOOD"]
        if "VOICE" in feature_map:
            parsed["voice"] = feature_map["VOICE"]

        return parsed

    def _parse_line(
        self, line: MorphologyLine, *, line_number: int
    ) -> MorphologySegment:
        parts = line.split("\t")
        if len(parts) != 4:
            raise ValueError(
                f"Invalid morphology line {line_number}: expected 4 columns, got {len(parts)}."
            )

        location, arabic, pos, raw_features = parts
        surah, ayah, token_position, segment_position = self._parse_location(location)
        parsed_features = self.parse_morphological_features(
            pos=pos,
            features=raw_features,
        )
        return MorphologySegment(
            surah=surah,
            ayah=ayah,
            token_position=token_position,
            segment_position=segment_position,
            arabic=arabic,
            pos=pos,
            raw_features=raw_features,
            parsed_features=parsed_features,
        )

    def _parse_location(self, location: str) -> tuple[int, int, int, int]:
        normalized = location.strip().strip("()")
        pieces = normalized.split(":")
        if len(pieces) != 4:
            raise ValueError(f"Invalid location format: {location}")
        surah, ayah, token_position, segment_position = (int(piece) for piece in pieces)
        return surah, ayah, token_position, segment_position

    def _build_word_node(
        self,
        *,
        surah: int,
        ayah: int,
        token_position: int,
        segments: list[MorphologySegment],
    ) -> GraphNode:
        ordered_segments = sorted(segments, key=lambda item: item.segment_position)
        arabic = "".join(segment.arabic for segment in ordered_segments)
        preferred = self._preferred_segment(ordered_segments)
        preferred_features = preferred.parsed_features
        segment_payload = [
            {
                "segment_position": segment.segment_position,
                "arabic": segment.arabic,
                "normalized_arabic": self.normalize_arabic(segment.arabic),
                "pos": segment.pos,
                "features": segment.parsed_features,
            }
            for segment in ordered_segments
        ]
        word_id = self._word_id(surah, ayah, token_position)

        return {
            "id": word_id,
            "labels": ["QuranWord"],
            "properties": {
                "node_id": word_id,
                "surah": surah,
                "ayah": ayah,
                "position": token_position,
                "arabic": arabic,
                "normalized_arabic": self.normalize_arabic(arabic),
                "pos": preferred.pos,
                "root": preferred_features.get("root"),
                "lemma": preferred_features.get("lemma"),
                "verbal_form": preferred_features.get("verbal_form"),
                "gender": preferred_features.get("gender"),
                "number": preferred_features.get("number"),
                "case": preferred_features.get("case"),
                "segment_count": len(ordered_segments),
                "segments": segment_payload,
                "provenance": self._provenance_payload(),
            },
        }

    def _preferred_segment(
        self, segments: list[MorphologySegment]
    ) -> MorphologySegment:
        for segment in segments:
            morph_role = segment.parsed_features.get("morph_role")
            if morph_role == "stem":
                return segment
        return segments[0]

    def _provenance_payload(self) -> dict[str, str]:
        provenance = self.get_provenance()
        provenance["download_url"] = self.morphology_url
        return provenance

    def _verse_id(self, surah: int, ayah: int) -> str:
        return f"quran-verse:{surah}:{ayah}"

    def _word_id(self, surah: int, ayah: int, position: int) -> str:
        return f"quran-word:{surah}:{ayah}:{position}"

    @staticmethod
    def _run_batch(
        tx: object,
        query: LiteralString,
        rows: list[dict[str, object]],
    ) -> None:
        _ = cast(_Neo4jTransaction, tx).run(query, rows=rows)

    def _execute_batch(
        self,
        session: object,
        query: LiteralString,
        rows: list[dict[str, object]],
    ) -> None:
        execute_write = getattr(session, "execute_write", None)
        if callable(execute_write):
            _ = execute_write(self._run_batch, query, rows)
            return
        _ = cast(_Neo4jTransaction, session).run(query, rows=rows)

    def close(self) -> None:
        self.session.close()

    def __enter__(self) -> QuranicCorpusAdapter:
        return self

    def __exit__(self, *_args: Iterable[object]) -> None:
        self.close()


__all__ = ["MorphologySegment", "QuranicCorpusAdapter", "TransformedGraph"]
