# pyright: reportMissingImports=false, reportUnknownVariableType=false, reportUnknownMemberType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportImplicitOverride=false

"""SemanticHadith SPARQL adapter for remote RDF retrieval.

Source: https://github.com/A-Kamran/SemanticHadith-V2
License: CC-BY-SA 4.0 (ontology), CC0 (data)
Accessed: 2026-03-09T00:00:00+00:00
Ingested by: src.adapters.hadith_semantic

Sample SPARQL queries:

```sparql
PREFIX hadith: <http://www.semantichadith.com/ontology/>
SELECT ?hadith ?text WHERE {
  ?hadith a hadith:Hadith .
  ?hadith hadith:hasHadithText ?ht .
  ?ht hadith:hadithText ?text .
}
LIMIT 100
```

```sparql
PREFIX hadith: <http://www.semantichadith.com/ontology/>
SELECT ?hadith ?topic WHERE {
  ?hadith a hadith:Hadith .
  ?hadith hadith:discussesTopic ?topic .
}
LIMIT 100
```
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from datetime import datetime
import json
import logging
import os
import re
from typing import LiteralString, Protocol, cast
import time

import requests
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF

from .base import BaseAdapter

try:
    from neo4j import GraphDatabase
    from neo4j.exceptions import Neo4jError
except ImportError:  # pragma: no cover - handled during runtime validation.
    GraphDatabase = None
    Neo4jError = Exception

try:
    from SPARQLWrapper import JSON as sparql_json
    from SPARQLWrapper import SPARQLWrapper as SparqlClient
    from SPARQLWrapper import TURTLE as sparql_turtle
except ImportError:  # pragma: no cover - handled via requests fallback.
    sparql_json = None
    sparql_turtle = None
    SparqlClient = None


SparqlBinding = dict[str, dict[str, str]]
SparqlBindings = list[SparqlBinding]
HadithRecord = dict[str, str | list[str] | None]
EntityRecord = dict[str, str]
HadithPage = list[HadithRecord]
RelatedEntities = dict[str, list[EntityRecord]]
FetchedPayload = dict[str, HadithPage | RelatedEntities]
GraphNode = dict[str, object]
GraphRelationship = dict[str, object]
TransformedGraph = dict[str, object]

logger = logging.getLogger(__name__)
_BATCH_SIZE = 1000
_SAFE_CYPHER_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class _Neo4jTransaction(Protocol):
    def run(self, query: str, *, rows: list[dict[str, object]]) -> object: ...


class SemanticHadithAdapter(BaseAdapter[FetchedPayload, TransformedGraph]):
    """Fetch paginated hadith rows and related entities from SemanticHadith-V2."""

    endpoint_url: str = "http://semantichadith.com/sparql/"
    ontology_prefix: str = "http://www.semantichadith.com/ontology/"

    def __init__(
        self,
        *,
        endpoint_url: str | None = None,
        max_retries: int = 3,
        timeout: int = 30,
        page_size: int = 200,
        detail_batch_size: int = 50,
        backoff_seconds: float = 1.5,
    ) -> None:
        super().__init__(
            source_url="https://github.com/A-Kamran/SemanticHadith-V2",
            source_license="CC-BY-SA 4.0 (ontology), CC0 (data)",
        )
        self.endpoint_url = endpoint_url or self.endpoint_url
        self.max_retries: int = max_retries
        self.timeout: int = timeout
        self.page_size: int = page_size
        self.detail_batch_size: int = detail_batch_size
        self.backoff_seconds: float = backoff_seconds
        self.session: requests.Session = requests.Session()

    def fetch_data(self) -> FetchedPayload:
        return {
            "hadiths": self.fetch_all_hadiths(page_size=self.page_size),
            "related_entities": self.fetch_related_entities(page_size=self.page_size),
        }

    def transform(self, data: FetchedPayload) -> TransformedGraph:
        nodes_by_id: dict[str, GraphNode] = {}
        relationships: list[GraphRelationship] = []
        relationship_keys: set[tuple[str, str, str, str]] = set()

        hadiths = cast(HadithPage, data.get("hadiths", []))
        related_entities = cast(RelatedEntities, data.get("related_entities", {}))
        chains_by_uri = {
            chain.get("chain", ""): chain
            for chain in related_entities.get("chains", [])
            if chain.get("chain")
        }

        for hadith in hadiths:
            hadith_uri = cast(str, hadith["hadith"])
            hadith_properties: dict[str, object] = {
                "uri": hadith_uri,
                "hadith_id": self._local_id(hadith_uri),
                "provenance": self.get_provenance(),
                "source_properties": {
                    "sh_hadith_reference_no": hadith.get("reference_no"),
                    "sh_hadith_grade": hadith.get("grade"),
                    "sh_hadith_url": hadith.get("hadith_url"),
                    "sh_hadith_types": hadith.get("types", []),
                },
            }
            text_value, text_language = self._split_lang_value(
                cast(str | None, hadith.get("text"))
            )
            if text_value is not None:
                hadith_properties["text"] = text_value
                hadith_properties["text_by_language"] = {
                    text_language or "und": text_value
                }
                if text_language == "en":
                    hadith_properties["english_text"] = text_value
                elif text_language == "ar":
                    hadith_properties["arabic_text"] = text_value
            if hadith.get("reference_no"):
                hadith_properties["reference_no"] = hadith["reference_no"]
            if hadith.get("grade"):
                hadith_properties["grade"] = hadith["grade"]
            if hadith.get("hadith_url"):
                hadith_properties["hadith_url"] = hadith["hadith_url"]
            self._upsert_node(nodes_by_id, hadith_uri, ["Hadith"], hadith_properties)

        for narrator in related_entities.get("narrators", []):
            narrator_uri = narrator.get("narrator")
            chain_uri = narrator.get("chain")
            hadith_uri = narrator.get("hadith")
            segment_uri = narrator.get("segment")
            if not narrator_uri or not chain_uri or not hadith_uri:
                continue

            narrator_properties: dict[str, object] = {
                "uri": narrator_uri,
                "narrator_id": narrator.get("narrator_id"),
                "lineage": narrator.get("lineage"),
                "generation": narrator.get("generation"),
                "provenance": self.get_provenance(),
                "source_properties": {
                    f"sh_{key}": value for key, value in narrator.items()
                },
            }
            self._apply_localized_property(
                narrator_properties,
                "name",
                narrator.get("name"),
                english_key="name",
                arabic_key="arabic_name",
            )
            self._apply_localized_property(
                narrator_properties,
                "popular_name",
                narrator.get("popular_name"),
                english_key="popular_name",
                arabic_key="arabic_name",
            )
            self._upsert_node(
                nodes_by_id,
                narrator_uri,
                ["Person", "Narrator"],
                narrator_properties,
            )

            self._upsert_node(
                nodes_by_id,
                chain_uri,
                ["NarratorChain"],
                {
                    "uri": chain_uri,
                    "chain_id": self._local_id(chain_uri),
                    "provenance": self.get_provenance(),
                },
            )
            self._append_relationship(
                relationships,
                relationship_keys,
                "HAS_NARRATOR_CHAIN",
                hadith_uri,
                chain_uri,
            )
            chain_record = chains_by_uri.get(chain_uri, {})
            self._append_relationship(
                relationships,
                relationship_keys,
                "CONTAINS_NARRATOR",
                chain_uri,
                narrator_uri,
                {
                    "segment_uri": segment_uri,
                    "sequence_no": chain_record.get("sequence_no")
                    or narrator.get("sequence_no"),
                },
            )

        for topic in related_entities.get("topics", []):
            topic_uri = topic.get("topic")
            hadith_uri = topic.get("hadith")
            if not topic_uri or not hadith_uri:
                continue

            topic_properties: dict[str, object] = {
                "uri": topic_uri,
                "topic_id": self._local_id(topic_uri),
                "topic_type": topic.get("topic_type"),
                "provenance": self.get_provenance(),
                "source_properties": {
                    f"sh_{key}": value for key, value in topic.items()
                },
            }
            self._apply_localized_property(
                topic_properties,
                "label",
                topic.get("label"),
                english_key="english_label",
                arabic_key="arabic_label",
            )
            self._upsert_node(nodes_by_id, topic_uri, ["Concept"], topic_properties)
            self._append_relationship(
                relationships,
                relationship_keys,
                "DISCUSSES_TOPIC",
                hadith_uri,
                topic_uri,
            )

        for hadith in hadiths:
            self._ingest_remote_graph(
                nodes_by_id,
                relationships,
                relationship_keys,
                cast(str, hadith["hadith"]),
            )

        transformed: TransformedGraph = {
            "metadata": {
                "source": "SemanticHadith-V2",
                "source_url": self.source_url,
                "source_license": self.source_license,
                "ingestion_date": self.ingestion_date.isoformat(),
            },
            "nodes": list(nodes_by_id.values()),
            "relationships": relationships,
        }
        transformed["edges"] = transformed["relationships"]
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
            if not isinstance(node_id, str) or not isinstance(labels, list):
                continue
            label_tuple = tuple(label for label in labels if isinstance(label, str))
            if not label_tuple:
                continue
            node_batches.setdefault(label_tuple, []).append(
                {
                    "id": node_id,
                    "properties": serialize_properties(node.get("properties")),
                }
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

        logger.info(
            "Starting SemanticHadith Neo4j ingestion: %s nodes, %s relationships",
            sum(len(rows) for rows in node_batches.values()),
            sum(len(rows) for rows in relationship_batches.values()),
        )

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
                        f"MERGE (node{cypher_labels} {{uri: row.id}}) "
                        "SET node += row.properties"
                    )
                    for batch in chunk_records(rows):
                        self._execute_batch(session, cast(LiteralString, query), batch)
                        nodes_processed += len(batch)
                        node_batches_count += 1
                        logger.info(
                            "Ingested node batch %s for labels %s (%s rows)",
                            node_batches_count,
                            ":".join(labels),
                            len(batch),
                        )

                for rel_type, rows in relationship_batches.items():
                    query = (
                        "UNWIND $rows AS row "
                        "MATCH (start_node {uri: row.start_node}) "
                        "MATCH (end_node {uri: row.end_node}) "
                        f"MERGE (start_node)-[rel:{cypher_identifier(rel_type)}]->(end_node) "
                        "SET rel += row.properties"
                    )
                    for batch in chunk_records(rows):
                        self._execute_batch(session, cast(LiteralString, query), batch)
                        relationships_processed += len(batch)
                        relationship_batches_count += 1
                        logger.info(
                            "Ingested relationship batch %s for type %s (%s rows)",
                            relationship_batches_count,
                            rel_type,
                            len(batch),
                        )
        except Neo4jError as exc:
            raise RuntimeError(f"Neo4j ingestion failed: {exc}") from exc
        except Exception as exc:
            raise RuntimeError(f"Neo4j connection failed: {exc}") from exc
        finally:
            if driver is not None:
                driver.close()

        logger.info(
            "Completed SemanticHadith Neo4j ingestion: %s nodes, %s relationships",
            nodes_processed,
            relationships_processed,
        )
        return {
            "database": neo4j_database,
            "nodes_processed": nodes_processed,
            "relationships_processed": relationships_processed,
            "node_batches": node_batches_count,
            "relationship_batches": relationship_batches_count,
        }

    def fetch_hadith_count(self) -> int:
        query = f"""
        PREFIX hadith: <{self.ontology_prefix}>
        SELECT (COUNT(DISTINCT ?hadith) AS ?count)
        WHERE {{
          ?hadith a hadith:Hadith .
          OPTIONAL {{ ?hadith hadith:fullHadithText ?full_text . }}
          OPTIONAL {{ ?hadith hadith:hasHadithText/hadith:hadithText ?nested_text . }}
          FILTER(BOUND(?full_text) || BOUND(?nested_text))
        }}
        """
        bindings = self._run_select(query)
        if not bindings:
            return 0
        return int(bindings[0]["count"]["value"])

    def fetch_collection_prefixes(self) -> list[str]:
        query = f"""
        PREFIX hadith: <{self.ontology_prefix}>
        SELECT DISTINCT ?prefix
        WHERE {{
          ?hadith a hadith:Hadith .
          OPTIONAL {{ ?hadith hadith:fullHadithText ?full_text . }}
          OPTIONAL {{ ?hadith hadith:hasHadithText/hadith:hadithText ?nested_text . }}
          FILTER(BOUND(?full_text) || BOUND(?nested_text))
          BIND(STRAFTER(STR(?hadith), "{self.ontology_prefix}") AS ?local_id)
          BIND(SUBSTR(?local_id, 1, 2) AS ?prefix)
        }}
        ORDER BY ?prefix
        """
        return [row["prefix"]["value"] for row in self._run_select(query)]

    def fetch_hadith_page(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
        collection_prefix: str | None = None,
    ) -> HadithPage:
        page_limit = limit or self.page_size
        hadith_uris = self._fetch_hadith_uris(
            limit=page_limit,
            offset=offset,
            collection_prefix=collection_prefix,
        )
        if not hadith_uris:
            return []

        page: HadithPage = []
        for uri_batch in self._chunked(hadith_uris, self.detail_batch_size):
            values = " ".join(f"(<{hadith_uri}>)" for hadith_uri in uri_batch)
            query = f"""
            PREFIX hadith: <{self.ontology_prefix}>
            SELECT ?hadith ?text ?reference_no ?grade ?hadith_url
                   (GROUP_CONCAT(DISTINCT STR(?type); separator="|") AS ?types)
            WHERE {{
              VALUES (?hadith) {{ {values} }}
              OPTIONAL {{ ?hadith hadith:fullHadithText ?full_text . }}
              OPTIONAL {{ ?hadith hadith:hasHadithText/hadith:hadithText ?nested_text . }}
              BIND(COALESCE(?full_text, ?nested_text) AS ?text)
              OPTIONAL {{ ?hadith hadith:hadithReferenceNo ?reference_no . }}
              OPTIONAL {{ ?hadith hadith:hadithGrade ?grade . }}
              OPTIONAL {{ ?hadith hadith:hadithURL ?hadith_url . }}
              OPTIONAL {{ ?hadith hadith:hasHadithType ?type . }}
            }}
            GROUP BY ?hadith ?text ?reference_no ?grade ?hadith_url
            ORDER BY ?hadith
            """
            page.extend(self._normalize_hadith_page(self._run_select(query)))

        return page

    def fetch_all_hadiths(self, *, page_size: int | None = None) -> HadithPage:
        """Fetch the canonical text-bearing hadith corpus with paginated partitions.

        Repository docs cite 34,458 hadiths. The live endpoint currently returns
        34,457 hadiths for this canonical text query, so pagination continues
        until all partition pages are exhausted.
        """

        limit = page_size or self.page_size
        collected: HadithPage = []

        for prefix in self.fetch_collection_prefixes():
            offset = 0
            while True:
                page = self.fetch_hadith_page(
                    limit=limit,
                    offset=offset,
                    collection_prefix=prefix,
                )
                if not page:
                    break
                collected.extend(page)
                if len(page) < limit:
                    break
                offset += limit

        return collected

    def fetch_related_entities(
        self,
        *,
        hadith_uri: str | None = None,
        page_size: int | None = None,
    ) -> RelatedEntities:
        limit = page_size or self.page_size
        return {
            "narrators": self.fetch_narrators(hadith_uri=hadith_uri, page_size=limit),
            "topics": self.fetch_topics(hadith_uri=hadith_uri, page_size=limit),
            "chains": self.fetch_chains(hadith_uri=hadith_uri, page_size=limit),
        }

    def fetch_narrators(
        self,
        *,
        hadith_uri: str | None = None,
        page_size: int | None = None,
    ) -> list[EntityRecord]:
        limit = page_size or self.page_size
        hadith_filter = self._hadith_filter(hadith_uri)
        query = f"""
        PREFIX hadith: <{self.ontology_prefix}>
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        SELECT ?hadith ?chain ?segment ?narrator ?narrator_id ?name ?popular_name ?lineage ?generation
        WHERE {{
          ?hadith a hadith:Hadith .
          {hadith_filter}
          ?hadith hadith:hasNarratorChain ?chain .
          ?chain hadith:hasNarratorSegment ?segment .
          ?segment hadith:refersToNarrator ?narrator .
          ?narrator rdf:type hadith:HadithNarrator .
          OPTIONAL {{ ?narrator hadith:narratorID ?narrator_id . }}
          OPTIONAL {{ ?narrator hadith:name ?name . }}
          OPTIONAL {{ ?narrator hadith:popularName ?popular_name . }}
          OPTIONAL {{ ?narrator hadith:lineage ?lineage . }}
          OPTIONAL {{ ?narrator hadith:generation ?generation . }}
        }}
        ORDER BY ?hadith ?chain ?segment ?narrator
        """
        return self._paginate_records(query, page_size=limit)

    def fetch_topics(
        self,
        *,
        hadith_uri: str | None = None,
        page_size: int | None = None,
    ) -> list[EntityRecord]:
        limit = page_size or self.page_size
        hadith_filter = self._hadith_filter(hadith_uri)
        query = f"""
        PREFIX hadith: <{self.ontology_prefix}>
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        SELECT ?hadith ?topic ?topic_type ?label
        WHERE {{
          ?hadith a hadith:Hadith .
          {hadith_filter}
          ?hadith hadith:discussesTopic ?topic .
          OPTIONAL {{ ?topic rdf:type ?topic_type . }}
          OPTIONAL {{ ?topic hadith:name ?label . }}
        }}
        ORDER BY ?hadith ?topic ?topic_type
        """
        return self._paginate_records(query, page_size=limit)

    def fetch_chains(
        self,
        *,
        hadith_uri: str | None = None,
        page_size: int | None = None,
    ) -> list[EntityRecord]:
        limit = page_size or self.page_size
        hadith_filter = self._hadith_filter(hadith_uri)
        query = f"""
        PREFIX hadith: <{self.ontology_prefix}>
        SELECT ?hadith ?chain ?root_segment ?segment ?sequence_no ?narrator ?next_segment
        WHERE {{
          ?hadith a hadith:Hadith .
          {hadith_filter}
          ?hadith hadith:hasNarratorChain ?chain .
          OPTIONAL {{ ?chain hadith:hasRootNarratorSegment ?root_segment . }}
          OPTIONAL {{
            ?chain hadith:hasNarratorSegment ?segment .
            OPTIONAL {{ ?segment hadith:sequenceNo ?sequence_no . }}
            OPTIONAL {{ ?segment hadith:refersToNarrator ?narrator . }}
            OPTIONAL {{ ?segment hadith:precedes ?next_segment . }}
          }}
        }}
        ORDER BY ?hadith ?chain ?sequence_no ?segment
        """
        return self._paginate_records(query, page_size=limit)

    def fetch_hadith_graph(self, hadith_uri: str) -> Graph:
        query = f"""
        PREFIX hadith: <{self.ontology_prefix}>
        CONSTRUCT {{
          <{hadith_uri}> ?predicate ?object .
          ?object ?linked_predicate ?linked_object .
        }}
        WHERE {{
          <{hadith_uri}> ?predicate ?object .
          OPTIONAL {{ ?object ?linked_predicate ?linked_object . }}
        }}
        """
        return self._run_construct(query)

    def validate(self, data: TransformedGraph | None) -> bool:
        if not super().validate(data):
            return False
        if not isinstance(data, dict):
            return False
        if "hadiths" in data and "related_entities" in data:
            return True
        return (
            "nodes" in data
            and ("relationships" in data or "edges" in data)
            and "metadata" in data
        )

    def _ingest_remote_graph(
        self,
        nodes_by_id: dict[str, GraphNode],
        relationships: list[GraphRelationship],
        relationship_keys: set[tuple[str, str, str, str]],
        root_uri: str,
    ) -> None:
        pending: deque[str] = deque([root_uri])
        visited: set[str] = set()

        while pending:
            current_uri = pending.popleft()
            if current_uri in visited:
                continue
            visited.add(current_uri)

            graph = self.fetch_hadith_graph(current_uri)
            for subject, predicate, obj in graph:
                if not isinstance(subject, URIRef):
                    continue

                subject_uri = str(subject)
                self._upsert_node(
                    nodes_by_id,
                    subject_uri,
                    self._labels_for_uri(subject_uri),
                    {"uri": subject_uri, "provenance": self.get_provenance()},
                )

                if predicate == RDF.type and isinstance(obj, URIRef):
                    self._upsert_node(
                        nodes_by_id,
                        subject_uri,
                        [self._class_label(str(obj))],
                        {"uri": subject_uri},
                    )
                    continue

                if isinstance(obj, Literal):
                    self._apply_graph_literal(
                        nodes_by_id, subject_uri, str(predicate), obj
                    )
                    continue

                if not isinstance(obj, URIRef):
                    continue

                object_uri = str(obj)
                self._upsert_node(
                    nodes_by_id,
                    object_uri,
                    self._labels_for_uri(object_uri),
                    {"uri": object_uri, "provenance": self.get_provenance()},
                )
                self._append_relationship(
                    relationships,
                    relationship_keys,
                    self._relationship_type(str(predicate)),
                    subject_uri,
                    object_uri,
                )
                if object_uri not in visited:
                    pending.append(object_uri)

    def _apply_graph_literal(
        self,
        nodes_by_id: dict[str, GraphNode],
        node_id: str,
        predicate_uri: str,
        value: Literal,
    ) -> None:
        predicate_name = self._local_id(predicate_uri)
        literal_value = str(value)
        properties = cast(dict[str, object], nodes_by_id[node_id]["properties"])
        if predicate_name == "name":
            properties["name"] = literal_value
            if value.language == "en":
                properties["english_name"] = literal_value
            elif value.language == "ar":
                properties["arabic_name"] = literal_value
            else:
                name_by_language = cast(
                    dict[str, str], properties.setdefault("name_by_language", {})
                )
                name_by_language[value.language or "und"] = literal_value
            return
        properties[predicate_name] = literal_value

    def _upsert_node(
        self,
        nodes_by_id: dict[str, GraphNode],
        node_id: str,
        labels: list[str],
        properties: dict[str, object],
    ) -> None:
        existing = nodes_by_id.get(node_id)
        if existing is None:
            nodes_by_id[node_id] = {
                "id": node_id,
                "labels": list(dict.fromkeys(labels)),
                "properties": dict(properties),
            }
            return

        current_labels = cast(list[str], existing["labels"])
        existing["labels"] = list(dict.fromkeys([*current_labels, *labels]))
        current_properties = cast(dict[str, object], existing["properties"])
        for key, value in properties.items():
            if value in (None, "", [], {}):
                continue
            if key not in current_properties:
                current_properties[key] = value
            elif isinstance(current_properties[key], dict) and isinstance(value, dict):
                cast(dict[str, object], current_properties[key]).update(value)
            else:
                current_properties[key] = value

    def _append_relationship(
        self,
        relationships: list[GraphRelationship],
        relationship_keys: set[tuple[str, str, str, str]],
        rel_type: str,
        start_node: str,
        end_node: str,
        properties: dict[str, object] | None = None,
    ) -> None:
        normalized_properties = {
            key: value
            for key, value in (properties or {}).items()
            if value not in (None, "", [], {})
        }
        dedupe_key = (
            rel_type,
            start_node,
            end_node,
            json.dumps(normalized_properties, sort_keys=True, ensure_ascii=False),
        )
        if dedupe_key in relationship_keys:
            return
        relationship_keys.add(dedupe_key)
        relationships.append(
            {
                "type": rel_type,
                "start_node": start_node,
                "end_node": end_node,
                "properties": normalized_properties,
            }
        )

    def _apply_localized_property(
        self,
        properties: dict[str, object],
        base_key: str,
        raw_value: str | None,
        *,
        english_key: str,
        arabic_key: str,
    ) -> None:
        value, language = self._split_lang_value(raw_value)
        if value is None:
            return
        properties[base_key] = value
        if language == "en":
            properties[english_key] = value
        elif language == "ar":
            properties[arabic_key] = value

    def _split_lang_value(self, value: str | None) -> tuple[str | None, str | None]:
        if not value:
            return None, None
        match = re.match(r"^(.*)@([A-Za-z-]+)$", value, flags=re.DOTALL)
        if match is None:
            return value, None
        return match.group(1), match.group(2).lower()

    def _local_id(self, value: str) -> str:
        if value.startswith(self.ontology_prefix):
            return value[len(self.ontology_prefix) :]
        if "#" in value:
            return value.rsplit("#", 1)[1]
        return value.rstrip("/").rsplit("/", 1)[-1]

    def _labels_for_uri(self, uri: str) -> list[str]:
        local_id = self._local_id(uri).lower()
        if local_id.startswith("chapter-"):
            return ["HadithChapter"]
        if local_id.startswith("book-"):
            return ["HadithBook"]
        if local_id.startswith("collection-"):
            return ["HadithCollection"]
        return []

    def _class_label(self, class_uri: str) -> str:
        local_id = self._local_id(class_uri)
        return re.sub(r"[^A-Za-z0-9]+", "", local_id) or "Entity"

    def _relationship_type(self, predicate_uri: str) -> str:
        local_id = self._local_id(predicate_uri)
        normalized = re.sub(r"(?<!^)(?=[A-Z])", "_", local_id).upper()
        normalized = re.sub(r"[^A-Z0-9_]+", "_", normalized)
        return normalized.strip("_") or "RELATED_TO"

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

    def _paginate_records(self, query: str, *, page_size: int) -> list[EntityRecord]:
        records: list[EntityRecord] = []
        offset = 0

        while True:
            page = self._run_select(
                self._with_pagination(query, limit=page_size, offset=offset)
            )
            if not page:
                break
            records.extend(self._normalize_bindings(page))
            if len(page) < page_size:
                break
            offset += page_size

        return records

    def _fetch_hadith_uris(
        self,
        *,
        limit: int,
        offset: int,
        collection_prefix: str | None,
    ) -> list[str]:
        prefix_filter = self._collection_prefix_filter(collection_prefix)
        query = f"""
        PREFIX hadith: <{self.ontology_prefix}>
        SELECT DISTINCT ?hadith
        WHERE {{
          ?hadith a hadith:Hadith .
          OPTIONAL {{ ?hadith hadith:fullHadithText ?full_text . }}
          OPTIONAL {{ ?hadith hadith:hasHadithText/hadith:hadithText ?nested_text . }}
          FILTER(BOUND(?full_text) || BOUND(?nested_text))
          {prefix_filter}
        }}
        ORDER BY ?hadith
        LIMIT {limit}
        OFFSET {offset}
        """
        return [row["hadith"]["value"] for row in self._run_select(query)]

    def _normalize_hadith_page(self, rows: SparqlBindings) -> HadithPage:
        page: HadithPage = []

        for row in rows:
            types_value = self._binding_value(row, "types")
            page.append(
                {
                    "hadith": row["hadith"]["value"],
                    "text": self._binding_value(row, "text"),
                    "reference_no": self._binding_value(row, "reference_no"),
                    "grade": self._binding_value(row, "grade"),
                    "hadith_url": self._binding_value(row, "hadith_url"),
                    "types": types_value.split("|") if types_value else [],
                }
            )

        return page

    def _normalize_bindings(self, rows: SparqlBindings) -> list[EntityRecord]:
        return [{key: value["value"] for key, value in row.items()} for row in rows]

    def _run_select(self, query: str) -> SparqlBindings:
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                if SparqlClient is not None and sparql_json is not None:
                    try:
                        wrapper = SparqlClient(self.endpoint_url)
                        wrapper.setTimeout(self.timeout)
                        wrapper.setReturnFormat(sparql_json)
                        wrapper.setMethod("POST")
                        wrapper.setQuery(query)
                        result = wrapper.queryAndConvert()
                        payload = cast(dict[str, object], result)
                        results = cast(dict[str, object], payload.get("results", {}))
                        bindings = results.get("bindings", [])
                        if isinstance(bindings, list):
                            return cast(SparqlBindings, bindings)
                    except Exception:
                        pass

                response = self.session.post(
                    self.endpoint_url,
                    data={"query": query, "format": "application/sparql-results+json"},
                    headers={"Accept": "application/sparql-results+json"},
                    timeout=self.timeout,
                )
                response.raise_for_status()
                payload = cast(dict[str, object], response.json())
                results = cast(dict[str, object], payload.get("results", {}))
                bindings = results.get("bindings", [])
                if not isinstance(bindings, list):
                    return []
                return cast(SparqlBindings, bindings)
            except Exception as exc:  # pragma: no cover - network path.
                last_error = exc
                if attempt == self.max_retries:
                    break
                time.sleep(self.backoff_seconds * attempt)

        raise RuntimeError(f"SPARQL SELECT query failed after retries: {last_error}")

    def _run_construct(self, query: str) -> Graph:
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                data: str | None = None
                if SparqlClient is not None and sparql_turtle is not None:
                    try:
                        wrapper = SparqlClient(self.endpoint_url)
                        wrapper.setTimeout(self.timeout)
                        wrapper.setReturnFormat(sparql_turtle)
                        wrapper.setMethod("POST")
                        wrapper.setQuery(query)
                        result = wrapper.query().convert()
                        data = (
                            result.decode("utf-8")
                            if isinstance(result, bytes)
                            else str(result)
                        )
                    except Exception:
                        data = None

                if data is None:
                    response = self.session.post(
                        self.endpoint_url,
                        data={"query": query, "format": "text/turtle"},
                        headers={"Accept": "text/turtle"},
                        timeout=self.timeout,
                    )
                    response.raise_for_status()
                    data = response.text

                graph = Graph()
                _ = graph.parse(data=data, format="turtle")
                return graph
            except Exception as exc:  # pragma: no cover - network path.
                last_error = exc
                if attempt == self.max_retries:
                    break
                time.sleep(self.backoff_seconds * attempt)

        raise RuntimeError(f"SPARQL CONSTRUCT query failed after retries: {last_error}")

    def _hadith_filter(self, hadith_uri: str | None) -> str:
        if hadith_uri is None:
            return ""
        return f"FILTER(?hadith = <{hadith_uri}>)"

    def _collection_prefix_filter(self, collection_prefix: str | None) -> str:
        if collection_prefix is None:
            return ""
        safe_prefix = collection_prefix.replace('"', "")
        return (
            "FILTER(STRSTARTS(STRAFTER(STR(?hadith), "
            f'"{self.ontology_prefix}"), "{safe_prefix}-"))'
        )

    def _with_pagination(self, query: str, *, limit: int, offset: int) -> str:
        return f"{query.rstrip()}\nLIMIT {limit}\nOFFSET {offset}"

    def _binding_value(self, row: SparqlBinding, key: str) -> str | None:
        value = row.get(key)
        if value is None:
            return None
        return value.get("value")

    def _chunked(self, items: list[str], size: int) -> list[list[str]]:
        return [items[index : index + size] for index in range(0, len(items), size)]

    def ingest(self, data: TransformedGraph) -> object:
        """Ingest transformed hadith data into Neo4j.

        Batch inserts nodes and relationships using UNWIND queries.
        Requires NEO4J_URI, NEO4J_USERNAME, and NEO4J_PASSWORD environment variables.
        """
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

    def _execute_batch(
        self, session: _Neo4jTransaction, query: str, batch: list[dict[str, object]]
    ) -> None:
        """Execute a batch of records using the provided session."""
        if not batch:
            return
        try:
            if hasattr(session, "execute_write"):
                session.execute_write(lambda tx: tx.run(query, rows=batch))
            else:
                session.run(query, rows=batch)
        except Exception as exc:
            raise RuntimeError(f"Batch execution failed: {exc}") from exc

    def close(self) -> None:
        self.session.close()

    def __enter__(self) -> SemanticHadithAdapter:
        return self

    def __exit__(self, *_args: Iterable[object]) -> None:
        self.close()
