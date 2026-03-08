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

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import cast
import time

import requests
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF

from .base import BaseAdapter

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
TransformedGraph = dict[str, list[dict[str, object]] | dict[str, str]]


@dataclass(frozen=True)
class ResourceSpec:
    """Unified node-mapping definition for one RDF resource type."""

    labels: tuple[str, ...]
    kind: str


class SemanticHadithAdapter(BaseAdapter[FetchedPayload, TransformedGraph]):
    """Fetch hadith records and related entities from SemanticHadith-V2.

    The adapter only retrieves remote RDF/SPARQL data. Neo4j ingestion is kept
    unimplemented on purpose for this task.
    """

    endpoint_url: str = "http://semantichadith.com/sparql/"
    ontology_prefix: str = "http://www.semantichadith.com/ontology/"

    def __init__(
        self,
        *,
        endpoint_url: str | None = None,
        max_retries: int = 3,
        timeout: int = 30,
        page_size: int = 1000,
        detail_batch_size: int = 200,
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
        """Fetch paginated hadith rows together with related entities."""

        return {
            "hadiths": self.fetch_all_hadiths(page_size=self.page_size),
            "related_entities": self.fetch_related_entities(page_size=self.page_size),
        }

    def transform(self, data: FetchedPayload) -> TransformedGraph:
        """Convert SemanticHadith RDF resources into graph-ready node/edge payloads."""

        graph = self._build_payload_graph(data)
        scoped_uris = self._enrich_graph(graph, data)
        hadith_scope = self._hadith_scope(data)

        node_index: dict[str, GraphNode] = {}
        for subject in self._iter_mapped_subjects(graph, scoped_uris):
            if (
                self._is_hadith_subject(graph, subject)
                and str(subject) not in hadith_scope
            ):
                continue
            node = self._build_node(graph, subject)
            if node is not None:
                node_index[str(subject)] = node

        relationships = self._build_relationships(graph, data, node_index, hadith_scope)
        nodes = sorted(node_index.values(), key=lambda node: cast(str, node["id"]))

        return {
            "metadata": {
                **self.get_provenance(),
                "source_name": "SemanticHadith-V2",
                "adapter": self.__class__.__name__,
            },
            "nodes": nodes,
            "relationships": relationships,
            "edges": relationships,
        }

    def ingest(self, data: TransformedGraph) -> object:
        """Neo4j ingestion is intentionally out of scope for this task."""

        raise NotImplementedError("Neo4j ingestion is not implemented yet.")

    def fetch_hadith_count(self) -> int:
        """Return the number of canonical hadith rows with textual content."""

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

    def fetch_hadith_page(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
        collection_prefix: str | None = None,
    ) -> HadithPage:
        """Fetch one page of hadith rows ordered by URI."""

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
        """Fetch all hadiths with LIMIT/OFFSET pagination.

        Repository documentation cites 34,458 hadiths; the live endpoint currently
        returns 34,457 text-bearing hadith rows for this canonical text query.
        This method paginates until the endpoint returns an empty page and splits
        requests by collection prefix to stay below Virtuoso's sorted TOP limit.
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

    def fetch_collection_prefixes(self) -> list[str]:
        """Return stable hadith collection prefixes used for partitioned pagination."""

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

    def fetch_related_entities(
        self,
        *,
        hadith_uri: str | None = None,
        page_size: int | None = None,
    ) -> RelatedEntities:
        """Fetch narrator, topic, and chain records for one hadith or all hadiths."""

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
        """Fetch narrator entities linked through narrator chains."""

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
        """Fetch topic resources linked by `hadith:discussesTopic`."""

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
        """Fetch narrator chains and segment ordering for hadiths."""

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
        """Fetch one hadith with its immediate linked RDF nodes as an RDFLib graph."""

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
        """Validate transformed graph payload shape and provenance fields."""

        if not super().validate(data):
            return False
        if not isinstance(data, dict):
            return False
        return "nodes" in data and "relationships" in data and "metadata" in data

    def _build_payload_graph(self, data: FetchedPayload) -> Graph:
        graph = Graph()
        sh = Namespace(self.ontology_prefix)
        graph.bind("sh", sh)
        graph.bind("rdf", RDF)

        hadith_rows = cast(HadithPage, data.get("hadiths", []))
        for row in hadith_rows:
            hadith_uri = row.get("hadith")
            if not isinstance(hadith_uri, str):
                continue

            hadith_ref = URIRef(hadith_uri)
            graph.add((hadith_ref, RDF.type, sh.Hadith))
            graph.add((hadith_ref, sh.hadithID, Literal(self._local_name(hadith_ref))))

            reference_no = row.get("reference_no")
            if isinstance(reference_no, str) and reference_no.strip():
                graph.add(
                    (hadith_ref, sh.hadithReferenceNo, Literal(reference_no.strip()))
                )

            grade = row.get("grade")
            if isinstance(grade, str) and grade.strip():
                graph.add((hadith_ref, sh.hadithGrade, Literal(grade.strip())))

            hadith_url = row.get("hadith_url")
            if isinstance(hadith_url, str) and hadith_url.strip():
                graph.add((hadith_ref, sh.hadithURL, Literal(hadith_url.strip())))

            text = row.get("text")
            if isinstance(text, str) and text:
                graph.add(
                    (hadith_ref, sh.fullHadithText, self._literal_from_value(text))
                )

            types = row.get("types")
            if isinstance(types, list):
                for type_uri in types:
                    if type_uri.strip():
                        graph.add(
                            (hadith_ref, sh.hasHadithType, URIRef(type_uri.strip()))
                        )

        related_entities = cast(RelatedEntities, data.get("related_entities", {}))
        self._add_narrator_triples(graph, related_entities.get("narrators", []))
        self._add_topic_triples(graph, related_entities.get("topics", []))
        self._add_chain_triples(graph, related_entities.get("chains", []))
        return graph

    def _add_narrator_triples(self, graph: Graph, rows: list[EntityRecord]) -> None:
        sh = Namespace(self.ontology_prefix)

        for row in rows:
            hadith_uri = row.get("hadith")
            chain_uri = row.get("chain")
            segment_uri = row.get("segment")
            narrator_uri = row.get("narrator")

            if not hadith_uri or not chain_uri or not narrator_uri:
                continue

            hadith_ref = URIRef(hadith_uri)
            chain_ref = URIRef(chain_uri)
            narrator_ref = URIRef(narrator_uri)
            graph.add((hadith_ref, sh.hasNarratorChain, chain_ref))
            graph.add((chain_ref, RDF.type, sh.NarratorChain))
            graph.add((narrator_ref, RDF.type, sh.HadithNarrator))

            if segment_uri:
                segment_ref = URIRef(segment_uri)
                graph.add((chain_ref, sh.hasNarratorSegment, segment_ref))
                graph.add((segment_ref, sh.refersToNarrator, narrator_ref))

            for key, predicate in {
                "narrator_id": sh.narratorID,
                "name": sh.name,
                "popular_name": sh.popularName,
                "lineage": sh.lineage,
                "generation": sh.generation,
            }.items():
                value = row.get(key)
                if value:
                    graph.add(
                        (narrator_ref, predicate, self._literal_from_value(value))
                    )

    def _add_topic_triples(self, graph: Graph, rows: list[EntityRecord]) -> None:
        sh = Namespace(self.ontology_prefix)

        for row in rows:
            hadith_uri = row.get("hadith")
            topic_uri = row.get("topic")
            if not hadith_uri or not topic_uri:
                continue

            hadith_ref = URIRef(hadith_uri)
            topic_ref = URIRef(topic_uri)
            graph.add((hadith_ref, sh.discussesTopic, topic_ref))
            graph.add((topic_ref, RDF.type, sh.Topic))

            label = row.get("label")
            if label:
                graph.add((topic_ref, sh.label, self._literal_from_value(label)))

    def _add_chain_triples(self, graph: Graph, rows: list[EntityRecord]) -> None:
        sh = Namespace(self.ontology_prefix)

        for row in rows:
            hadith_uri = row.get("hadith")
            chain_uri = row.get("chain")
            if not hadith_uri or not chain_uri:
                continue

            hadith_ref = URIRef(hadith_uri)
            chain_ref = URIRef(chain_uri)
            graph.add((hadith_ref, sh.hasNarratorChain, chain_ref))
            graph.add((chain_ref, RDF.type, sh.NarratorChain))

            graph.add((chain_ref, sh.chainID, Literal(self._local_name(chain_ref))))

            root_segment = row.get("root_segment")
            if root_segment:
                graph.add((chain_ref, sh.hasRootNarratorSegment, URIRef(root_segment)))

            segment_uri = row.get("segment")
            if segment_uri:
                segment_ref = URIRef(segment_uri)
                graph.add((chain_ref, sh.hasNarratorSegment, segment_ref))

                sequence_no = row.get("sequence_no")
                if sequence_no:
                    graph.add((segment_ref, sh.sequenceNo, Literal(sequence_no)))

                narrator_uri = row.get("narrator")
                if narrator_uri:
                    narrator_ref = URIRef(narrator_uri)
                    graph.add((segment_ref, sh.refersToNarrator, narrator_ref))
                    graph.add((narrator_ref, RDF.type, sh.HadithNarrator))

                next_segment = row.get("next_segment")
                if next_segment:
                    graph.add((segment_ref, sh.precedes, URIRef(next_segment)))

    def _enrich_graph(self, graph: Graph, data: FetchedPayload) -> set[str]:
        queue = self._seed_resource_uris(graph, data)
        seen: set[str] = set()

        while queue:
            resource_uri = queue.pop()
            if resource_uri in seen:
                continue
            seen.add(resource_uri)

            try:
                resource_graph = self.fetch_hadith_graph(resource_uri)
            except RuntimeError:
                continue

            graph += resource_graph

            for discovered_uri in self._discover_resource_uris(resource_graph):
                if discovered_uri not in seen:
                    queue.add(discovered_uri)

        return seen

    def _seed_resource_uris(self, graph: Graph, data: FetchedPayload) -> set[str]:
        queue = {
            str(subject)
            for subject in graph.subjects(RDF.type, None)
            if isinstance(subject, URIRef)
        }

        hadith_rows = cast(HadithPage, data.get("hadiths", []))
        for row in hadith_rows:
            hadith_uri = row.get("hadith")
            if isinstance(hadith_uri, str) and hadith_uri.startswith(
                self.ontology_prefix
            ):
                queue.add(hadith_uri)

        return queue

    def _discover_resource_uris(self, graph: Graph) -> set[str]:
        sh = Namespace(self.ontology_prefix)
        allowed_predicates = {
            sh.hasNarratorChain,
            sh.hasNarratorSegment,
            sh.hasRootNarratorSegment,
            sh.refersToNarrator,
            sh.discussesTopic,
            sh.isPartOfChapter,
            sh.isPartOfBook,
            sh.isPartOfCollection,
            sh.isPartOfHadith,
            sh.precedes,
        }
        discovered: set[str] = set()

        for _subject, predicate, obj in graph:
            if predicate not in allowed_predicates or not isinstance(obj, URIRef):
                continue
            obj_uri = str(obj)
            if obj_uri.startswith(self.ontology_prefix):
                discovered.add(obj_uri)

        return discovered

    def _iter_mapped_subjects(
        self, graph: Graph, scoped_uris: set[str]
    ) -> list[URIRef]:
        subjects: set[URIRef] = set()
        for rdf_type in self._resource_specs().keys():
            for subject in graph.subjects(RDF.type, rdf_type):
                if isinstance(subject, URIRef) and str(subject) in scoped_uris:
                    subjects.add(subject)
        return sorted(subjects, key=str)

    def _build_node(self, graph: Graph, subject: URIRef) -> GraphNode | None:
        resource_spec = self._resource_spec_for_subject(graph, subject)
        if resource_spec is None:
            return None

        properties = self._map_node_properties(graph, subject, resource_spec.kind)
        properties["source_properties"] = self._extract_source_properties(
            graph, subject
        )
        properties["provenance"] = self.get_provenance()

        return {
            "id": str(subject),
            "labels": list(resource_spec.labels),
            "properties": properties,
        }

    def _build_relationships(
        self,
        graph: Graph,
        data: FetchedPayload,
        node_index: dict[str, GraphNode],
        hadith_scope: set[str],
    ) -> list[GraphRelationship]:
        relationships: list[GraphRelationship] = []
        seen: set[tuple[str, str, str]] = set()
        sh = Namespace(self.ontology_prefix)

        for hadith in graph.subjects(RDF.type, sh.Hadith):
            if not isinstance(hadith, URIRef):
                continue

            hadith_id = str(hadith)
            if hadith_id not in hadith_scope or hadith_id not in node_index:
                continue
            for chain in graph.objects(hadith, sh.hasNarratorChain):
                if not isinstance(chain, URIRef) or str(chain) not in node_index:
                    continue
                relationships.append(
                    self._relationship(
                        seen, "HAS_NARRATOR_CHAIN", hadith_id, str(chain)
                    )
                )

            collection_uri = self._collection_uri_for_hadith(graph, hadith)
            if collection_uri is not None and collection_uri in node_index:
                relationships.append(
                    self._relationship(
                        seen, "FROM_COLLECTION", hadith_id, collection_uri
                    )
                )

            for topic in graph.objects(hadith, sh.discussesTopic):
                if not isinstance(topic, URIRef) or str(topic) not in node_index:
                    continue
                relationships.append(
                    self._relationship(seen, "DISCUSSES_TOPIC", hadith_id, str(topic))
                )

        chain_rows = cast(RelatedEntities, data.get("related_entities", {})).get(
            "chains", []
        )
        for row in chain_rows:
            chain_uri = row.get("chain")
            narrator_uri = row.get("narrator")
            if not chain_uri or not narrator_uri:
                continue
            if chain_uri not in node_index or narrator_uri not in node_index:
                continue

            sequence_no = None
            segment_uri = row.get("segment")
            if segment_uri:
                segment_ref = URIRef(segment_uri)
                sequence_no = self._first_literal_value(
                    graph, segment_ref, sh.sequenceNo
                )

            relationship = self._relationship(
                seen,
                "CONTAINS_NARRATOR",
                chain_uri,
                narrator_uri,
                {
                    "segment_uri": segment_uri,
                    "sequence_no": sequence_no,
                },
            )
            relationships.append(relationship)

        return [relationship for relationship in relationships if relationship]

    def _hadith_scope(self, data: FetchedPayload) -> set[str]:
        hadith_rows = cast(HadithPage, data.get("hadiths", []))
        return {
            hadith_uri
            for row in hadith_rows
            for hadith_uri in [row.get("hadith")]
            if isinstance(hadith_uri, str)
        }

    def _is_hadith_subject(self, graph: Graph, subject: URIRef) -> bool:
        sh = Namespace(self.ontology_prefix)
        return any(
            rdf_type == sh.Hadith for rdf_type in graph.objects(subject, RDF.type)
        )

    def _relationship(
        self,
        seen: set[tuple[str, str, str]],
        rel_type: str,
        start_node: str,
        end_node: str,
        properties: dict[str, object] | None = None,
    ) -> GraphRelationship:
        key = (rel_type, start_node, end_node)
        if key in seen:
            return {}
        seen.add(key)
        return {
            "type": rel_type,
            "start_node": start_node,
            "end_node": end_node,
            "properties": {
                k: v for k, v in (properties or {}).items() if v is not None
            },
        }

    def _collection_uri_for_hadith(self, graph: Graph, hadith: URIRef) -> str | None:
        sh = Namespace(self.ontology_prefix)
        for chapter in graph.objects(hadith, sh.isPartOfChapter):
            if not isinstance(chapter, URIRef):
                continue
            for book in graph.objects(chapter, sh.isPartOfBook):
                if not isinstance(book, URIRef):
                    continue
                for collection in graph.objects(book, sh.isPartOfCollection):
                    if isinstance(collection, URIRef):
                        return str(collection)
        return None

    def _resource_specs(self) -> dict[URIRef, ResourceSpec]:
        sh = Namespace(self.ontology_prefix)
        return {
            sh.Hadith: ResourceSpec(labels=("Hadith",), kind="hadith"),
            sh.Narrator: ResourceSpec(labels=("Person", "Narrator"), kind="narrator"),
            sh.HadithNarrator: ResourceSpec(
                labels=("Person", "Narrator"),
                kind="narrator",
            ),
            sh.Topic: ResourceSpec(labels=("Concept",), kind="topic"),
            sh.HadithCollection: ResourceSpec(
                labels=("HadithCollection",),
                kind="collection",
            ),
            sh.HadithBook: ResourceSpec(labels=("HadithBook",), kind="book"),
            sh.NarratorChain: ResourceSpec(
                labels=("NarratorChain",),
                kind="chain",
            ),
        }

    def _resource_spec_for_subject(
        self,
        graph: Graph,
        subject: URIRef,
    ) -> ResourceSpec | None:
        for rdf_type in graph.objects(subject, RDF.type):
            if not isinstance(rdf_type, URIRef):
                continue
            spec = self._resource_specs().get(rdf_type)
            if spec is not None:
                return spec
        return None

    def _map_node_properties(
        self,
        graph: Graph,
        subject: URIRef,
        kind: str,
    ) -> dict[str, object]:
        sh = Namespace(self.ontology_prefix)
        text_map = self._language_map(graph, subject, sh.fullHadithText)
        name_map = self._language_map(graph, subject, sh.name)
        label_map = self._language_map(graph, subject, sh.label)
        properties: dict[str, object] = {
            "uri": str(subject),
            "source_iri": str(subject),
        }

        if kind == "hadith":
            best_text = self._best_text_value(text_map)
            properties.update(
                {
                    "hadith_id": self._local_name(subject),
                    "hadithID": self._local_name(subject),
                    "text": best_text,
                    "arabic_text": text_map.get("ar"),
                    "arabicText": text_map.get("ar"),
                    "english_text": text_map.get("en"),
                    "englishText": text_map.get("en"),
                    "urdu_text": text_map.get("ur"),
                    "urduText": text_map.get("ur"),
                    "text_by_language": text_map or None,
                    "grade": self._first_literal_value(graph, subject, sh.hadithGrade),
                    "reference_number": self._first_literal_value(
                        graph,
                        subject,
                        sh.hadithReferenceNo,
                    ),
                    "hadith_url": self._first_literal_value(
                        graph, subject, sh.hadithURL
                    ),
                }
            )
        elif kind == "narrator":
            popular_name = self._language_map(graph, subject, sh.popularName)
            properties.update(
                {
                    "narrator_id": self._first_literal_value(
                        graph, subject, sh.narratorID
                    )
                    or self._local_name(subject),
                    "name": self._best_text_value(name_map)
                    or self._best_text_value(popular_name),
                    "arabic_name": name_map.get("ar") or popular_name.get("ar"),
                    "english_name": name_map.get("en") or popular_name.get("en"),
                    "urdu_name": name_map.get("ur") or popular_name.get("ur"),
                    "name_by_language": name_map or popular_name or None,
                    "popular_name": self._best_text_value(popular_name),
                    "lineage": self._first_literal_value(graph, subject, sh.lineage),
                    "kunya": self._first_literal_value(graph, subject, sh.teknonym)
                    or self._first_literal_value(graph, subject, sh.kunya)
                    or self._first_literal_value(graph, subject, sh.popularName),
                    "generation": self._first_literal_value(
                        graph, subject, sh.generation
                    ),
                }
            )
        elif kind == "topic":
            properties.update(
                {
                    "label": self._best_text_value(label_map)
                    or self._best_text_value(name_map),
                    "arabic_label": label_map.get("ar") or name_map.get("ar"),
                    "english_label": label_map.get("en") or name_map.get("en"),
                    "urdu_label": label_map.get("ur") or name_map.get("ur"),
                    "label_by_language": label_map or name_map or None,
                }
            )
        elif kind == "collection":
            properties.update(
                {
                    "collection_id": self._local_name(subject),
                    "name": self._best_text_value(name_map),
                    "arabic_name": name_map.get("ar"),
                    "english_name": name_map.get("en"),
                    "urdu_name": name_map.get("ur"),
                    "name_by_language": name_map or None,
                }
            )
        elif kind == "book":
            book_number = self._first_literal_value(
                graph, subject, sh.hadithBookNo
            ) or self._first_literal_value(graph, subject, sh.sequenceNo)
            book_name = self._best_text_value(name_map)
            properties.update(
                {
                    "book_number": book_number,
                    "bookNumber": book_number,
                    "book_name": book_name,
                    "bookName": book_name,
                    "arabic_name": name_map.get("ar"),
                    "english_name": name_map.get("en"),
                    "urdu_name": name_map.get("ur"),
                    "name_by_language": name_map or None,
                }
            )
        elif kind == "chain":
            chain_id = self._first_literal_value(
                graph, subject, sh.chainID
            ) or self._local_name(subject)
            properties.update(
                {
                    "chain_id": chain_id,
                    "chainID": chain_id,
                }
            )

        return {key: value for key, value in properties.items() if value is not None}

    def _extract_source_properties(
        self,
        graph: Graph,
        subject: URIRef,
    ) -> dict[str, object]:
        properties: dict[str, object] = {}
        multi_value_properties: defaultdict[str, list[object]] = defaultdict(list)

        for predicate, obj in graph.predicate_objects(subject):
            key = self._normalize_term(predicate)
            value = self._object_value(obj)
            if value is None:
                continue
            multi_value_properties[key].append(value)

        for key, values in multi_value_properties.items():
            unique_values: list[object] = []
            for value in values:
                if value not in unique_values:
                    unique_values.append(value)
            properties[key] = (
                unique_values[0] if len(unique_values) == 1 else unique_values
            )

        return properties

    def _language_map(
        self,
        graph: Graph,
        subject: URIRef,
        predicate: URIRef,
    ) -> dict[str, str]:
        values: dict[str, str] = {}
        for obj in graph.objects(subject, predicate):
            if not isinstance(obj, Literal):
                continue
            cleaned_value, language = self._normalized_literal_parts(obj)
            if cleaned_value is None:
                continue
            values[language] = cleaned_value
        return values

    def _best_text_value(self, language_map: dict[str, str]) -> str | None:
        for language in ("en", "ar", "ur", "und"):
            value = language_map.get(language)
            if value:
                return value
        return next(iter(language_map.values()), None)

    def _first_literal_value(
        self,
        graph: Graph,
        subject: URIRef,
        predicate: URIRef,
    ) -> str | None:
        for obj in graph.objects(subject, predicate):
            if isinstance(obj, Literal):
                value, _language = self._normalized_literal_parts(obj)
                return value
        return None

    def _normalize_term(self, term: object) -> str:
        if not isinstance(term, URIRef):
            return self._snake_case(str(term))
        term_value = str(term)
        if term_value.startswith(self.ontology_prefix):
            local_name = term_value.removeprefix(self.ontology_prefix)
            return f"sh_{self._snake_case(local_name)}"
        if term_value.startswith(str(RDF)):
            local_name = term_value.removeprefix(str(RDF))
            return f"rdf_{self._snake_case(local_name)}"
        namespace_manager = Graph().namespace_manager
        namespace_manager.bind("sh", Namespace(self.ontology_prefix))
        namespace_manager.bind("rdf", RDF)

        try:
            prefix, _namespace, local_name = namespace_manager.compute_qname(term)
            qname = f"{prefix}_{local_name}" if prefix else local_name
        except Exception:
            qname = str(term)

        return self._snake_case(qname)

    def _object_value(self, obj: object) -> object | None:
        if isinstance(obj, Literal):
            cleaned, _language = self._normalized_literal_parts(obj)
            return cleaned
        if isinstance(obj, URIRef):
            return str(obj)
        return None

    def _normalized_literal_parts(self, literal: Literal) -> tuple[str | None, str]:
        raw_value = str(literal)
        text, parsed_language = self._split_language_value(raw_value)
        cleaned_text = self._clean_text(text)
        language = (literal.language or parsed_language or "und").lower()
        return cleaned_text, language

    def _literal_from_value(self, value: str) -> Literal:
        text, language = self._split_language_value(value)
        return Literal(text, lang=language) if language else Literal(text)

    def _split_language_value(self, value: str) -> tuple[str, str | None]:
        if "@" not in value:
            return value, None

        text, language = value.rsplit("@", 1)
        normalized_language = language.strip().lower()
        if normalized_language in {"ar", "en", "ur"}:
            return text, normalized_language
        return value, None

    def _clean_text(self, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized or normalized == "0":
            return None
        return normalized

    def _local_name(self, resource: URIRef) -> str:
        namespace_manager = Graph().namespace_manager
        namespace_manager.bind("sh", Namespace(self.ontology_prefix))
        try:
            _prefix, _namespace, local_name = namespace_manager.compute_qname(resource)
            return local_name
        except Exception:
            return str(resource).rstrip("/").rsplit("/", 1)[-1]

    def _snake_case(self, value: str) -> str:
        characters: list[str] = []
        previous_was_lower = False
        for character in value:
            if character.isupper() and previous_was_lower:
                characters.append("_")
            if character in {":", "-", ".", " ", "/", "#"}:
                characters.append("_")
                previous_was_lower = False
                continue
            characters.append(character.lower())
            previous_was_lower = character.isalpha() and character.islower()
        normalized = "".join(characters)
        while "__" in normalized:
            normalized = normalized.replace("__", "_")
        return normalized.strip("_")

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

    def _run_select(self, query: str) -> SparqlBindings:
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                if SparqlClient is not None and sparql_json is not None:
                    wrapper = SparqlClient(self.endpoint_url)
                    wrapper.setTimeout(self.timeout)
                    wrapper.setReturnFormat(sparql_json)
                    wrapper.setMethod("POST")
                    wrapper.setQuery(query)
                    result = wrapper.queryAndConvert()
                    payload = cast(dict[str, object], result)
                    results = cast(dict[str, object], payload.get("results", {}))
                    bindings = results.get("bindings", [])
                    if not isinstance(bindings, list):
                        return []
                    return cast(SparqlBindings, bindings)

                response = self.session.post(
                    self.endpoint_url,
                    data={
                        "query": query,
                        "format": "application/sparql-results+json",
                    },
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
            except Exception as exc:  # pragma: no cover - exercised by integration.
                last_error = exc
                if attempt == self.max_retries:
                    break
                time.sleep(self.backoff_seconds * attempt)

        raise RuntimeError(f"SPARQL SELECT query failed after retries: {last_error}")

    def _run_construct(self, query: str) -> Graph:
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                if SparqlClient is not None and sparql_turtle is not None:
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
                else:
                    response = self.session.post(
                        self.endpoint_url,
                        data={"query": query, "format": "text/turtle"},
                        headers={"Accept": "text/turtle"},
                        timeout=self.timeout,
                    )
                    response.raise_for_status()
                    data = response.text

                graph = Graph()
                graph.parse(data=data, format="turtle")
                return graph
            except Exception as exc:  # pragma: no cover - exercised by integration.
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

    def close(self) -> None:
        """Close the fallback HTTP session."""

        self.session.close()

    def __enter__(self) -> SemanticHadithAdapter:
        return self

    def __exit__(self, *_args: Iterable[object]) -> None:
        self.close()
