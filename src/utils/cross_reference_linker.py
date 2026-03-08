"""Cross-source Hadith-to-Quran reference linking.

Source hadith corpus: https://github.com/A-Kamran/SemanticHadith-V2
License: CC-BY-SA 4.0 (ontology), CC0 (data)
Source Quran corpus: https://github.com/kaisdukes/quranic-corpus
License: GPL-3.0
Accessed: 2026-03-09T00:00:00+00:00
Ingested by: src.utils.cross_reference_linker
"""

from __future__ import annotations

from collections.abc import Iterable
import re
from typing import cast

from .quran_reference_extractor import QuranReferenceExtractor

HadithEntry = dict[str, str]
QuranVerseEntry = dict[str, object]
GraphRelationship = dict[str, object]

_RANGE_SEPARATOR_RE = re.compile(r"\d\s*[\-\u2010\u2011\u2012\u2013\u2014\u2015]\s*\d")
_EXPLICIT_REFERENCE_RE = re.compile(
    r"\b(?:quran|qur'an|surah|sura|chapter|verse|verses|ayah|ayat|aya)\b|سورة|آية|اية",
    flags=re.IGNORECASE,
)
_LANG_SUFFIX_RE = re.compile(r"^(.*)@([A-Za-z-]+)$", flags=re.DOTALL)
_VERSE_NODE_ID_RE = re.compile(r"^quran-verse:(\d{1,3}):(\d{1,3})$")


def link_hadith_quran_references(
    hadith_records: Iterable[dict[str, object]],
    quran_verse_records: Iterable[dict[str, object]],
    *,
    min_confidence: float = 0.75,
    extractor: QuranReferenceExtractor | None = None,
) -> dict[str, object]:
    linker = CrossReferenceLinker(
        min_confidence=min_confidence,
        extractor=extractor,
    )
    return linker.link(
        hadith_records=hadith_records, quran_verse_records=quran_verse_records
    )


class CrossReferenceLinker:
    """Link hadith text references to validated Quran verse nodes."""

    def __init__(
        self,
        *,
        min_confidence: float = 0.75,
        extractor: QuranReferenceExtractor | None = None,
    ) -> None:
        self.min_confidence: float = min_confidence
        self.extractor: QuranReferenceExtractor = extractor or QuranReferenceExtractor()

    def link(
        self,
        *,
        hadith_records: Iterable[dict[str, object]],
        quran_verse_records: Iterable[dict[str, object]],
    ) -> dict[str, object]:
        hadith_entries = self._iter_hadith_entries(hadith_records)
        verse_index = self._index_quran_verses(quran_verse_records)
        links: list[GraphRelationship] = []
        unresolved_references: list[dict[str, object]] = []
        seen_links: set[tuple[str, int, int, str]] = set()
        extracted_count = 0

        for hadith in hadith_entries:
            extracted = self.extractor.extract(
                hadith_id=hadith["hadith_id"], text=hadith["text"]
            )
            references = extracted.get("references", [])
            if not isinstance(references, list):
                continue
            reference_items = cast(list[object], references)

            for reference in reference_items:
                if not isinstance(reference, dict):
                    continue
                extracted_count += 1
                reference_obj = cast(dict[str, object], reference)
                normalized_reference = self._normalize_reference(reference_obj)
                if normalized_reference is None:
                    continue

                unresolved_reason = self._unresolved_reason(
                    normalized_reference, verse_index
                )
                if unresolved_reason is not None:
                    unresolved_references.append(
                        self._build_unresolved_reference(
                            hadith_id=hadith["hadith_id"],
                            reference=normalized_reference,
                            reason=unresolved_reason,
                        )
                    )
                    continue

                surah_value = normalized_reference["surah"]
                ayah_value = normalized_reference["ayah"]
                if not isinstance(surah_value, int) or not isinstance(ayah_value, int):
                    continue
                surah = surah_value
                ayah = ayah_value
                mention_type = str(normalized_reference["mention_type"])
                dedupe_key = (hadith["hadith_id"], surah, ayah, mention_type)
                if dedupe_key in seen_links:
                    continue
                seen_links.add(dedupe_key)

                links.append(
                    {
                        "start_label": "Hadith",
                        "start_key": "hadith_id",
                        "start_value": hadith["hadith_id"],
                        "end_label": "QuranVerse",
                        "end_key": {"surah": surah, "ayah": ayah},
                        "end_value": verse_index[(surah, ayah)],
                        "type": "REFERENCES_QURAN",
                        "properties": {
                            "context": normalized_reference["context"],
                            "quote": normalized_reference["quote"],
                            "mention_type": mention_type,
                            "confidence": normalized_reference["confidence"],
                            "needs_review": normalized_reference["needs_review"],
                        },
                    }
                )

        return {
            "links": links,
            "relationships": links,
            "edges": links,
            "unresolved_references": unresolved_references,
            "stats": {
                "hadiths_processed": len(hadith_entries),
                "quran_verses_indexed": len(verse_index),
                "references_extracted": extracted_count,
                "links_created": len(links),
                "unresolved_references": len(unresolved_references),
                "min_confidence": self.min_confidence,
            },
        }

    def _iter_hadith_entries(
        self,
        hadith_records: Iterable[dict[str, object]],
    ) -> list[HadithEntry]:
        entries: list[HadithEntry] = []
        for record in hadith_records:
            labels = record.get("labels")
            if isinstance(labels, list) and "Hadith" not in labels:
                continue

            properties = record.get("properties")
            props = (
                cast(dict[str, object], properties)
                if isinstance(properties, dict)
                else record
            )

            hadith_id = self._coerce_hadith_id(props, record)
            text = self._coerce_hadith_text(props)
            if hadith_id is None or text is None:
                continue
            entries.append({"hadith_id": hadith_id, "text": text})
        return entries

    def _index_quran_verses(
        self,
        quran_verse_records: Iterable[dict[str, object]],
    ) -> dict[tuple[int, int], str]:
        verse_index: dict[tuple[int, int], str] = {}
        for record in quran_verse_records:
            labels = record.get("labels")
            if isinstance(labels, list) and "QuranVerse" not in labels:
                continue

            properties = record.get("properties")
            props = (
                cast(dict[str, object], properties)
                if isinstance(properties, dict)
                else record
            )
            surah = props.get("surah")
            ayah = props.get("ayah")
            if not isinstance(surah, int) or not isinstance(ayah, int):
                parsed = self._parse_verse_node_id(
                    record.get("id") or props.get("node_id")
                )
                if parsed is None:
                    continue
                surah, ayah = parsed

            node_id = self._coerce_verse_node_id(record, props, surah=surah, ayah=ayah)
            verse_index[(surah, ayah)] = node_id
        return verse_index

    def _normalize_reference(
        self,
        reference: dict[str, object],
    ) -> QuranVerseEntry | None:
        context = reference.get("context")
        if not isinstance(context, str) or not context.strip():
            return None

        confidence = reference.get("confidence")
        if not isinstance(confidence, (int, float)):
            return None

        surah = reference.get("surah")
        ayah = reference.get("ayah")
        matched_text = reference.get("matched_text")
        quote = (
            matched_text
            if isinstance(matched_text, str) and matched_text.strip()
            else context
        )

        return {
            "surah": surah if isinstance(surah, int) else None,
            "ayah": ayah if isinstance(ayah, int) else None,
            "context": context,
            "quote": quote,
            "confidence": round(float(confidence), 2),
            "needs_review": bool(reference.get("needs_review", False)),
            "mention_type": self._infer_mention_type(
                matched_text=matched_text if isinstance(matched_text, str) else None,
                surah=surah if isinstance(surah, int) else None,
                ayah=ayah if isinstance(ayah, int) else None,
            ),
        }

    def _unresolved_reason(
        self,
        reference: QuranVerseEntry,
        verse_index: dict[tuple[int, int], str],
    ) -> str | None:
        surah = reference.get("surah")
        ayah = reference.get("ayah")
        if not isinstance(surah, int) or not isinstance(ayah, int):
            return "ambiguous_reference"
        confidence = reference.get("confidence")
        if not isinstance(confidence, (int, float)):
            return "low_confidence"
        if float(confidence) < self.min_confidence:
            return "low_confidence"
        if (surah, ayah) not in verse_index:
            return "missing_quran_verse"
        return None

    def _build_unresolved_reference(
        self,
        *,
        hadith_id: str,
        reference: QuranVerseEntry,
        reason: str,
    ) -> dict[str, object]:
        return {
            "hadith_id": hadith_id,
            "surah": reference.get("surah"),
            "ayah": reference.get("ayah"),
            "context": reference.get("context"),
            "quote": reference.get("quote"),
            "mention_type": reference.get("mention_type"),
            "confidence": reference.get("confidence"),
            "needs_review": reference.get("needs_review"),
            "reason": reason,
        }

    def _infer_mention_type(
        self,
        *,
        matched_text: str | None,
        surah: int | None,
        ayah: int | None,
    ) -> str:
        if surah is None or ayah is None:
            return "ambiguous_surah_mention"
        if not matched_text:
            return "quran_reference"
        if _RANGE_SEPARATOR_RE.search(matched_text):
            return "verse_range"
        if _EXPLICIT_REFERENCE_RE.search(matched_text):
            if ":" in matched_text or "/" in matched_text:
                return "explicit_numeric_citation"
            return "named_verse_citation"
        if ":" in matched_text or "/" in matched_text:
            return "numeric_citation"
        return "quran_reference"

    def _coerce_hadith_id(
        self,
        properties: dict[str, object],
        record: dict[str, object],
    ) -> str | None:
        for key in ("hadith_id", "hadithID", "reference_no"):
            value = properties.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()

        for key in ("uri", "hadith", "id"):
            value = properties.get(key)
            if isinstance(value, str) and value.strip():
                return self._local_id(value)

        record_id = record.get("id")
        if isinstance(record_id, str) and record_id.strip():
            return self._local_id(record_id)
        return None

    def _coerce_hadith_text(self, properties: dict[str, object]) -> str | None:
        for key in ("text", "english_text", "arabic_text"):
            value = properties.get(key)
            if isinstance(value, str) and value.strip():
                return self._strip_lang_suffix(value.strip())
        return None

    def _coerce_verse_node_id(
        self,
        record: dict[str, object],
        properties: dict[str, object],
        *,
        surah: int,
        ayah: int,
    ) -> str:
        for candidate in (record.get("id"), properties.get("node_id")):
            if isinstance(candidate, str) and candidate.strip():
                return candidate
        return f"quran-verse:{surah}:{ayah}"

    def _parse_verse_node_id(self, value: object) -> tuple[int, int] | None:
        if not isinstance(value, str):
            return None
        match = _VERSE_NODE_ID_RE.match(value)
        if match is None:
            return None
        return int(match.group(1)), int(match.group(2))

    def _strip_lang_suffix(self, value: str) -> str:
        match = _LANG_SUFFIX_RE.match(value)
        if match is None:
            return value
        return match.group(1)

    def _local_id(self, value: str) -> str:
        if "#" in value:
            return value.rsplit("#", 1)[1]
        return value.rstrip("/").rsplit("/", 1)[-1]


__all__ = ["CrossReferenceLinker", "link_hadith_quran_references"]
