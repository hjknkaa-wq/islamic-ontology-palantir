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

from collections.abc import Iterable
from typing import cast
import time

import requests
from rdflib import Graph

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


class SemanticHadithAdapter(BaseAdapter[FetchedPayload, FetchedPayload]):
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
        self.backoff_seconds: float = backoff_seconds
        self.session: requests.Session = requests.Session()

    def fetch_data(self) -> FetchedPayload:
        """Fetch paginated hadith rows together with related entities."""

        return {
            "hadiths": self.fetch_all_hadiths(page_size=self.page_size),
            "related_entities": self.fetch_related_entities(page_size=self.page_size),
        }

    def transform(self, data: FetchedPayload) -> FetchedPayload:
        """Keep the remote payload intact until graph transformation exists."""

        return data

    def ingest(self, data: FetchedPayload) -> object:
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
        prefix_filter = self._collection_prefix_filter(collection_prefix)
        query = f"""
        PREFIX hadith: <{self.ontology_prefix}>
        SELECT ?hadith ?text ?reference_no ?grade ?hadith_url
               (GROUP_CONCAT(DISTINCT STR(?type); separator="|") AS ?types)
        WHERE {{
          ?hadith a hadith:Hadith .
          OPTIONAL {{ ?hadith hadith:fullHadithText ?full_text . }}
          OPTIONAL {{ ?hadith hadith:hasHadithText/hadith:hadithText ?nested_text . }}
          FILTER(BOUND(?full_text) || BOUND(?nested_text))
          {prefix_filter}
          BIND(COALESCE(?full_text, ?nested_text) AS ?text)
          OPTIONAL {{ ?hadith hadith:hadithReferenceNo ?reference_no . }}
          OPTIONAL {{ ?hadith hadith:hadithGrade ?grade . }}
          OPTIONAL {{ ?hadith hadith:hadithURL ?hadith_url . }}
          OPTIONAL {{ ?hadith hadith:hasHadithType ?type . }}
        }}
        GROUP BY ?hadith ?text ?reference_no ?grade ?hadith_url
        ORDER BY ?hadith
        LIMIT {page_limit}
        OFFSET {offset}
        """
        return self._normalize_hadith_page(self._run_select(query))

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
          BIND(STRAFTER(STR(?hadith), STR(hadith:)) AS ?local_id)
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

    def validate(self, data: FetchedPayload | None) -> bool:
        """Validate payload presence, provenance, and top-level result shape."""

        if not super().validate(data):
            return False
        if not isinstance(data, dict):
            return False
        return "hadiths" in data and "related_entities" in data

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

    def _run_select(self, query: str) -> SparqlBindings:
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                if SparqlClient is not None and sparql_json is not None:
                    wrapper = SparqlClient(self.endpoint_url)
                    wrapper.setTimeout(self.timeout)
                    wrapper.setReturnFormat(sparql_json)
                    wrapper.setMethod("GET")
                    wrapper.setQuery(query)
                    result = wrapper.queryAndConvert()
                    payload = cast(dict[str, object], result)
                    results = cast(dict[str, object], payload.get("results", {}))
                    bindings = results.get("bindings", [])
                    if not isinstance(bindings, list):
                        return []
                    return cast(SparqlBindings, bindings)

                response = self.session.get(
                    self.endpoint_url,
                    params={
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
                    wrapper.setMethod("GET")
                    wrapper.setQuery(query)
                    result = wrapper.query().convert()
                    data = (
                        result.decode("utf-8")
                        if isinstance(result, bytes)
                        else str(result)
                    )
                else:
                    response = self.session.get(
                        self.endpoint_url,
                        params={"query": query, "format": "text/turtle"},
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
            f'FILTER(STRSTARTS(STRAFTER(STR(?hadith), STR(hadith:)), "{safe_prefix}-"))'
        )

    def _with_pagination(self, query: str, *, limit: int, offset: int) -> str:
        return f"{query.rstrip()}\nLIMIT {limit}\nOFFSET {offset}"

    def _binding_value(self, row: SparqlBinding, key: str) -> str | None:
        value = row.get(key)
        if value is None:
            return None
        return value.get("value")

    def close(self) -> None:
        """Close the fallback HTTP session."""

        self.session.close()

    def __enter__(self) -> SemanticHadithAdapter:
        return self

    def __exit__(self, *_args: Iterable[object]) -> None:
        self.close()
