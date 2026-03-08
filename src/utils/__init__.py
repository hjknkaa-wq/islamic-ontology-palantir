# pyright: reportMissingImports=false, reportUnknownVariableType=false

"""Utility helpers for ontology enrichment."""

from .cross_reference_linker import CrossReferenceLinker, link_hadith_quran_references
from .quran_reference_extractor import (
    QuranReference,
    QuranReferenceExtractor,
    extract_quran_references,
)

__all__ = [
    "CrossReferenceLinker",
    "QuranReference",
    "QuranReferenceExtractor",
    "extract_quran_references",
    "link_hadith_quran_references",
]
