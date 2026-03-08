"""Tests for Quranic Ontology integration."""

from __future__ import annotations

import pytest

from src.ontology.quran_concept_mapper import (
    integrate_quranic_ontology,
    OntologyConcept,
    QuranicOntologyMapper,
)


class TestOntologyConcept:
    """Test OntologyConcept dataclass."""

    def test_concept_creation(self) -> None:
        concept = OntologyConcept(
            concept_id="QC:Allah",
            label="Allah",
            arabic_label="الله",
            definition="The One God",
            category="Theology",
            parent_concept="QC:Divine",
        )
        assert concept.concept_id == "QC:Allah"
        assert concept.label == "Allah"
        assert concept.arabic_label == "الله"
        assert concept.category == "Theology"
        assert concept.parent_concept == "QC:Divine"


class TestQuranicOntologyMapper:
    """Test QuranicOntologyMapper functionality."""

    def test_mapper_initialization(self) -> None:
        mapper = QuranicOntologyMapper()
        concepts = mapper.get_all_concepts()
        assert len(concepts) > 0
        assert len(concepts) == len(mapper.CORE_CONCEPTS)

    def test_get_concept_by_id(self) -> None:
        mapper = QuranicOntologyMapper()
        concept = mapper.get_concept("QC:Allah")
        assert concept is not None
        assert concept.label == "Allah"
        assert concept.arabic_label == "الله"

    def test_get_concept_not_found(self) -> None:
        mapper = QuranicOntologyMapper()
        concept = mapper.get_concept("QC:NonExistent")
        assert concept is None

    def test_find_concepts_by_label(self) -> None:
        mapper = QuranicOntologyMapper()
        concepts = mapper.find_concepts_by_label("Allah")
        assert len(concepts) >= 1
        assert any(c.concept_id == "QC:Allah" for c in concepts)

    def test_find_concepts_by_arabic_label(self) -> None:
        mapper = QuranicOntologyMapper()
        concepts = mapper.find_concepts_by_label("الله")
        assert len(concepts) >= 1
        assert any(c.concept_id == "QC:Allah" for c in concepts)

    def test_get_concepts_by_category(self) -> None:
        mapper = QuranicOntologyMapper()
        theology_concepts = mapper.get_concepts_by_category("Theology")
        assert len(theology_concepts) > 0
        assert all(c.category == "Theology" for c in theology_concepts)

    def test_to_graph_nodes(self) -> None:
        mapper = QuranicOntologyMapper()
        nodes = mapper.to_graph_nodes()
        assert len(nodes) == len(mapper.get_all_concepts())

        # Check structure of first node
        first_node = nodes[0]
        assert "id" in first_node
        assert "labels" in first_node
        assert "properties" in first_node
        assert "OntologyConcept" in first_node["labels"]

    def test_to_graph_relationships(self) -> None:
        mapper = QuranicOntologyMapper()
        relationships = mapper.to_graph_relationships()

        # Should have IS_A relationships for concepts with parents
        concepts_with_parents = [
            c for c in mapper.get_all_concepts() if c.parent_concept
        ]
        assert len(relationships) == len(concepts_with_parents)

        if relationships:
            rel = relationships[0]
            assert rel["type"] == "IS_A"
            assert "start_node" in rel
            assert "end_node" in rel

    def test_link_word_to_concepts_exact_match(self) -> None:
        mapper = QuranicOntologyMapper()
        relationships = mapper.link_word_to_concepts("Allah")

        assert len(relationships) >= 1
        assert any("QC:Allah" in rel["end_node"] for rel in relationships)


class TestIntegrateQuranicOntology:
    """Test integration function."""

    def test_integration_returns_payload(self) -> None:
        payload = integrate_quranic_ontology()

        assert "nodes" in payload
        assert "relationships" in payload
        assert "metadata" in payload

        assert len(payload["nodes"]) > 0
        assert payload["metadata"]["concept_count"] == len(payload["nodes"])
        assert payload["metadata"]["source"] == "Quranic Arabic Corpus Ontology"

    def test_concept_categories(self) -> None:
        mapper = QuranicOntologyMapper()
        categories = {c.category for c in mapper.get_all_concepts() if c.category}

        expected_categories = {"Theology", "Practice", "Ethics", "Legal", "Cosmology"}
        assert categories == expected_categories
