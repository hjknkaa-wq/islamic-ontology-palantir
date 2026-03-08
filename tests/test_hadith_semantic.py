# pyright: reportMissingImports=false, reportUnknownVariableType=false, reportUnknownMemberType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportImplicitOverride=false

from __future__ import annotations

from datetime import datetime, timezone
from typing import cast

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF

from src.adapters.hadith_semantic import FetchedPayload, SemanticHadithAdapter


class StubSemanticHadithAdapter(SemanticHadithAdapter):
    def __init__(self) -> None:
        super().__init__(endpoint_url="http://example.test/sparql")
        self.ingestion_date: datetime = datetime(2026, 3, 9, tzinfo=timezone.utc)
        self._graphs: dict[str, Graph] = self._build_graphs()

    def _build_graphs(self) -> dict[str, Graph]:
        sh = Namespace(self.ontology_prefix)
        hadith = URIRef(f"{self.ontology_prefix}ba-1")
        chapter = URIRef(f"{self.ontology_prefix}chapter-1")
        book = URIRef(f"{self.ontology_prefix}book-1")
        collection = URIRef(f"{self.ontology_prefix}collection-1")

        hadith_graph = Graph()
        hadith_graph.bind("sh", sh)
        hadith_graph.add((hadith, sh.isPartOfChapter, chapter))
        hadith_graph.add((chapter, sh.isPartOfBook, book))

        book_graph = Graph()
        book_graph.bind("sh", sh)
        book_graph.add((book, sh.isPartOfCollection, collection))
        book_graph.add((collection, RDF.type, sh.HadithCollection))
        book_graph.add((collection, sh.name, Literal("Sahih al-Bukhari", lang="en")))
        book_graph.add((collection, sh.name, Literal("صحيح البخاري", lang="ar")))

        return {
            str(hadith): hadith_graph,
            str(chapter): Graph(),
            str(book): book_graph,
            str(collection): Graph(),
        }

    def fetch_hadith_graph(self, hadith_uri: str) -> Graph:
        return self._graphs.get(hadith_uri, Graph())


def test_transform_builds_property_graph_payload() -> None:
    adapter = StubSemanticHadithAdapter()

    payload: FetchedPayload = {
        "hadiths": [
            {
                "hadith": f"{adapter.ontology_prefix}ba-1",
                "text": "The reward of deeds depends upon the intentions.@en",
                "reference_no": "1",
                "grade": "Sahih",
                "hadith_url": "https://example.test/hadith/1",
                "types": [],
            }
        ],
        "related_entities": {
            "narrators": [
                {
                    "hadith": f"{adapter.ontology_prefix}ba-1",
                    "chain": f"{adapter.ontology_prefix}chain-1",
                    "segment": f"{adapter.ontology_prefix}segment-1",
                    "narrator": f"{adapter.ontology_prefix}narrator-1",
                    "narrator_id": "N-1",
                    "name": "Umar ibn al-Khattab@en",
                    "popular_name": "عمر بن الخطاب@ar",
                    "lineage": "Qurashi",
                    "generation": "Companion",
                }
            ],
            "topics": [
                {
                    "hadith": f"{adapter.ontology_prefix}ba-1",
                    "topic": f"{adapter.ontology_prefix}topic-1",
                    "topic_type": f"{adapter.ontology_prefix}Topic",
                    "label": "Intentions@en",
                }
            ],
            "chains": [
                {
                    "hadith": f"{adapter.ontology_prefix}ba-1",
                    "chain": f"{adapter.ontology_prefix}chain-1",
                    "root_segment": f"{adapter.ontology_prefix}segment-1",
                    "segment": f"{adapter.ontology_prefix}segment-1",
                    "sequence_no": "1",
                    "narrator": f"{adapter.ontology_prefix}narrator-1",
                    "next_segment": "",
                }
            ],
        },
    }

    transformed = adapter.transform(payload)

    assert adapter.validate(transformed) is True
    assert transformed["edges"] == transformed["relationships"]

    raw_nodes = cast(list[dict[str, object]], transformed["nodes"])
    raw_relationships = cast(list[dict[str, object]], transformed["relationships"])

    nodes = {cast(str, node["id"]): node for node in raw_nodes}
    relationships = {
        (
            cast(str, edge["type"]),
            cast(str, edge["start_node"]),
            cast(str, edge["end_node"]),
        ): edge
        for edge in raw_relationships
    }

    hadith = nodes[f"{adapter.ontology_prefix}ba-1"]
    hadith_properties = cast(dict[str, object], hadith["properties"])
    assert hadith["labels"] == ["Hadith"]
    assert hadith_properties["hadith_id"] == "ba-1"
    assert hadith_properties["english_text"] == (
        "The reward of deeds depends upon the intentions."
    )
    assert hadith_properties["text_by_language"] == {
        "en": "The reward of deeds depends upon the intentions."
    }
    hadith_provenance = cast(dict[str, str], hadith_properties["provenance"])
    hadith_source_properties = cast(
        dict[str, object], hadith_properties["source_properties"]
    )
    assert hadith_provenance["source_url"]
    assert "sh_hadith_reference_no" in hadith_source_properties

    narrator = nodes[f"{adapter.ontology_prefix}narrator-1"]
    narrator_properties = cast(dict[str, object], narrator["properties"])
    assert narrator["labels"] == ["Person", "Narrator"]
    assert narrator_properties["narrator_id"] == "N-1"
    assert narrator_properties["name"] == "Umar ibn al-Khattab"
    assert narrator_properties["arabic_name"] == "عمر بن الخطاب"

    topic = nodes[f"{adapter.ontology_prefix}topic-1"]
    topic_properties = cast(dict[str, object], topic["properties"])
    assert topic["labels"] == ["Concept"]
    assert topic_properties["label"] == "Intentions"
    assert topic_properties["english_label"] == "Intentions"

    chain = nodes[f"{adapter.ontology_prefix}chain-1"]
    chain_properties = cast(dict[str, object], chain["properties"])
    assert chain["labels"] == ["NarratorChain"]
    assert chain_properties["chain_id"] == "chain-1"

    collection = nodes[f"{adapter.ontology_prefix}collection-1"]
    collection_properties = cast(dict[str, object], collection["properties"])
    assert collection["labels"] == ["HadithCollection"]
    assert collection_properties["collection_id"] == "collection-1"
    assert collection_properties["english_name"] == "Sahih al-Bukhari"
    assert collection_properties["arabic_name"] == "صحيح البخاري"

    assert (
        "HAS_NARRATOR_CHAIN",
        f"{adapter.ontology_prefix}ba-1",
        f"{adapter.ontology_prefix}chain-1",
    ) in relationships
    contains_narrator = relationships[
        (
            "CONTAINS_NARRATOR",
            f"{adapter.ontology_prefix}chain-1",
            f"{adapter.ontology_prefix}narrator-1",
        )
    ]
    assert cast(dict[str, object], contains_narrator["properties"]) == {
        "segment_uri": f"{adapter.ontology_prefix}segment-1",
        "sequence_no": "1",
    }
    assert (
        "DISCUSSES_TOPIC",
        f"{adapter.ontology_prefix}ba-1",
        f"{adapter.ontology_prefix}topic-1",
    ) in relationships


def test_ingest_remains_unimplemented() -> None:
    adapter = StubSemanticHadithAdapter()

    try:
        _ = adapter.ingest({"nodes": [], "relationships": [], "metadata": {}})
    except NotImplementedError as exc:
        assert "Neo4j ingestion is not implemented yet" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("ingest() should remain unimplemented")
