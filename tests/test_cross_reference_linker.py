# pyright: reportMissingImports=false, reportUnknownVariableType=false

from __future__ import annotations

from typing import cast

from src.utils.cross_reference_linker import link_hadith_quran_references

GraphRelationship = dict[str, object]
UnresolvedReference = dict[str, object]
LinkedResult = dict[str, object]
AccuracyCase = tuple[str, str, set[tuple[int, int]]]


def _hadith_node(hadith_id: str, text: str) -> dict[str, object]:
    return {
        "id": f"http://example.test/hadith/{hadith_id}",
        "labels": ["Hadith"],
        "properties": {
            "hadith_id": hadith_id,
            "text": text,
        },
    }


def _verse_node(surah: int, ayah: int) -> dict[str, object]:
    return {
        "id": f"quran-verse:{surah}:{ayah}",
        "labels": ["QuranVerse"],
        "properties": {
            "node_id": f"quran-verse:{surah}:{ayah}",
            "surah": surah,
            "ayah": ayah,
        },
    }


def test_linker_creates_validated_edges_with_context() -> None:
    hadith_records = [
        _hadith_node("h-1", "The Prophet recited Quran 2:255 before sleeping."),
        _hadith_node("h-2", "He said to recite Surah al-Ikhlas verse 1-4 each night."),
        _hadith_node("h-3", "It was mentioned in Surah Yusuf as a lesson."),
        _hadith_node("h-4", "Reflect on chapter 18, verse 10 for guidance."),
    ]
    quran_verses = [
        _verse_node(2, 255),
        _verse_node(18, 10),
        _verse_node(112, 1),
        _verse_node(112, 2),
        _verse_node(112, 3),
    ]

    result = cast(
        LinkedResult, link_hadith_quran_references(hadith_records, quran_verses)
    )

    links = cast(list[GraphRelationship], result["links"])
    assert len(links) == 5

    by_target = {
        (
            cast(str, link["start_value"]),
            cast(dict[str, int], link["end_key"])["surah"],
            cast(dict[str, int], link["end_key"])["ayah"],
        ): link
        for link in links
    }
    assert ("h-1", 2, 255) in by_target
    first_properties = cast(dict[str, object], by_target[("h-1", 2, 255)]["properties"])
    assert first_properties["mention_type"] == "explicit_numeric_citation"
    assert first_properties["quote"] == "Quran 2:255"
    assert by_target[("h-1", 2, 255)]["end_value"] == "quran-verse:2:255"

    assert ("h-2", 112, 1) in by_target
    range_properties = cast(dict[str, object], by_target[("h-2", 112, 1)]["properties"])
    assert range_properties["mention_type"] == "verse_range"
    assert cast(str, range_properties["context"]).startswith("He said")

    unresolved = cast(list[UnresolvedReference], result["unresolved_references"])
    assert len(unresolved) == 2
    assert {item["reason"] for item in unresolved} == {
        "ambiguous_reference",
        "missing_quran_verse",
    }
    assert any(item["mention_type"] == "ambiguous_surah_mention" for item in unresolved)
    assert any(item["surah"] == 112 and item["ayah"] == 4 for item in unresolved)

    stats = cast(dict[str, object], result["stats"])
    assert stats == {
        "hadiths_processed": 4,
        "quran_verses_indexed": 5,
        "references_extracted": 7,
        "links_created": 5,
        "unresolved_references": 2,
        "min_confidence": 0.75,
    }


def test_linker_supports_semantic_hadith_raw_rows() -> None:
    hadith_records: list[dict[str, object]] = [
        {
            "hadith": "http://www.semantichadith.com/ontology/hadith-99",
            "text": "Read Surah al-Baqarah verse 286@en",
        }
    ]
    quran_verses: list[dict[str, object]] = [
        {"surah": 2, "ayah": 286, "node_id": "quran-verse:2:286"}
    ]

    result = cast(
        LinkedResult, link_hadith_quran_references(hadith_records, quran_verses)
    )

    assert cast(list[GraphRelationship], result["links"]) == [
        {
            "start_label": "Hadith",
            "start_key": "hadith_id",
            "start_value": "hadith-99",
            "end_label": "QuranVerse",
            "end_key": {"surah": 2, "ayah": 286},
            "end_value": "quran-verse:2:286",
            "type": "REFERENCES_QURAN",
            "properties": {
                "context": "Read Surah al-Baqarah verse 286",
                "quote": "Surah al-Baqarah verse 286",
                "mention_type": "named_verse_citation",
                "confidence": 0.95,
                "needs_review": False,
            },
        }
    ]


def test_linker_clears_ninety_percent_accuracy_threshold() -> None:
    cases: list[AccuracyCase] = [
        ("a-1", "Quran 2:255 is recited at night.", {(2, 255)}),
        ("a-2", "Recite Surah al-Ikhlas verse 1.", {(112, 1)}),
        ("a-3", "Reflect on chapter 18, verse 10.", {(18, 10)}),
        ("a-4", "In سورة الإخلاص آية 2 there is clarity.", {(112, 2)}),
        ("a-5", "He recited Surah al-Baqarah verse 286.", {(2, 286)}),
        ("a-6", "The lesson appears in Surah Yusuf.", set()),
        ("a-7", "Quran 114:1 is a protection.", {(114, 1)}),
        ("a-8", "They remembered Surah al-Falaq verse 1.", {(113, 1)}),
        ("a-9", "The prayer included Quran 1:1.", {(1, 1)}),
        ("a-10", "He cited Surah al-Nas verse 6.", {(114, 6)}),
    ]
    hadith_records = [_hadith_node(case_id, text) for case_id, text, _ in cases]
    quran_verses = [
        _verse_node(1, 1),
        _verse_node(2, 255),
        _verse_node(2, 286),
        _verse_node(18, 10),
        _verse_node(112, 1),
        _verse_node(112, 2),
        _verse_node(113, 1),
        _verse_node(114, 1),
        _verse_node(114, 6),
    ]

    result = cast(
        LinkedResult, link_hadith_quran_references(hadith_records, quran_verses)
    )
    links = cast(list[GraphRelationship], result["links"])
    actual = {
        (
            cast(str, link["start_value"]),
            cast(dict[str, int], link["end_key"])["surah"],
            cast(dict[str, int], link["end_key"])["ayah"],
        )
        for link in links
    }
    expected = {
        (case_id, surah, ayah)
        for case_id, _text, references in cases
        for surah, ayah in references
    }

    accuracy = len(actual & expected) / len(expected)

    assert accuracy > 0.9
    assert actual == expected
