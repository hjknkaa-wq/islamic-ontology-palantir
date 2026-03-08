- 2026-03-09: SemanticHadith's live endpoint works reliably with POSTed SPARQL queries and small `VALUES` batches; large GET URIs and large Virtuoso sorted windows fail.
- 2026-03-09: Canonical hadith pagination is safer when split by collection prefixes (`IM`, `JT`, `SB`, `SD`, `SM`, `SN`) before applying `LIMIT`/`OFFSET`.
- 2026-03-09: Keep SemanticHadith graph payloads backward-compatible by exposing `edges` as an alias of `relationships`, and support both `session.run` and `session.execute_write` in Neo4j ingestion for tests and real drivers.
- 2026-03-09: Quran cross-reference extraction works best when Arabic-Indic digits are normalized first, named-surah aliases cover both English and Arabic spellings, and low-context numeric matches are kept with `needs_review=True` instead of being dropped.
- 2026-03-09: Quranic Corpus morphology is segmented, so adapters should group records by  to rebuild verse text and word nodes; the widely cited 77,430-word figure corresponds to the corpus, but the mirrored machine-readable morphology file currently yields 77,429 unique token positions across 6,236 verses and 130,030 segments.
- 2026-03-09: Quranic Corpus morphology is segmented, so adapters should group records by surah-ayah-token to rebuild verse text and word nodes; the widely cited 77,430-word figure corresponds to the corpus, but the mirrored machine-readable morphology file currently yields 77,429 unique token positions across 6,236 verses and 130,030 segments.

-  enforces canonical coverage counts, so small-fixture tests must override  and  to isolate transformation behavior.
-  strips Quranic diacritics, including dagger alif, so normalized expectations should prefer bare consonantal forms such as .

- `QuranicCorpusAdapter.transform()` enforces canonical coverage counts, so small-fixture tests must override `expected_verse_count` and `expected_word_counts` to isolate transformation behavior.
- `normalize_arabic()` strips Quranic diacritics, including dagger alif, so normalized expectations should prefer bare consonantal forms such as `وكتب`.
- 2026-03-09: `CrossReferenceLinker` can safely reuse `QuranReferenceExtractor` outputs if it validates `(surah, ayah)` pairs against indexed `QuranVerse` nodes and keeps ambiguous or missing-verse matches in an `unresolved_references` bucket instead of emitting broken edges.
