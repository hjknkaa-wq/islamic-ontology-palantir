# Islamic Knowledge Graph Integration - Wave 1
## Priority 1-2 Adapters Implementation

**Goal**: Implement Hadith-Semantic and Quranic-Corpus adapters to establish the core knowledge graph foundation.

**Timeline**: Weeks 2-4

---

## Pre-requisites

- [ ] Wave 0: Infrastructure setup complete (Neo4j, Ontology schema, CI/CD)
  - Dependencies: Docker, Neo4j with APOC+GDS, Python 3.11+
  - Schema: Unified ontology defined in `src/ontology/unified.owl`

---

## Implementation Tasks

### Task 1: Hadith-Semantic Adapter (Priority 1)
**Source**: https://github.com/A-Kamran/SemanticHadith-V2
**License**: CC-BY-SA 4.0 (ontology), CC0 (data)

- [x] **T1.1**: Create adapter base class and structure
  - File: `src/adapters/base.py`
  - Define abstract base class for all adapters
  - Include source attribution headers
  - Evidence: pytest passes

- [x] **T1.2**: Implement SPARQL client for SemanticHadith endpoint
  - File: `src/adapters/hadith_semantic.py`
  - Connect to http://semantichadith.com/sparql/
  - Handle pagination for 34,458 hadiths
  - Evidence: Can fetch sample hadith with all properties

- [ ] **T1.3**: Build RDF to Property Graph transformer
  - Map SH ontology classes to unified schema:
    - `sh:Hadith` → `:Hadith`
    - `sh:Narrator` → `:Person:Narrator`
    - `sh:Topic` → `:Concept`
    - `sh:NarratorChain` → `:NarratorChain`
  - Preserve all source properties
  - Evidence: Mapped data validated against ontology

- [ ] **T1.4**: Implement Neo4j ingestion pipeline
  - Batch insert with UNWIND for performance
  - Create indexes on :Hadith(hadithID), :Person(name)
  - Handle duplicates gracefully
  - Evidence: 34,458 hadiths ingested, zero errors

- [ ] **T1.5**: Create cross-reference linker (Quran verse references)
  - Extract verse references from hadith text
  - Pattern: "Quran X:Y" or "surah:ayah"
  - Evidence: >80% of referencing hadiths linked

- [ ] **T1.6**: Write comprehensive tests
  - File: `tests/test_hadith_semantic.py`
  - Unit tests for each transformation function
  - Integration test with testcontainers Neo4j
  - Test data: 100 sample hadiths
  - Evidence: >90% test coverage

---

### Task 2: Quranic-Corpus Adapter (Priority 2)
**Source**: https://github.com/kaisdukes/quranic-corpus
**License**: GPL-3.0

- [ ] **T2.1**: Download and parse morphology data
  - File: `src/adapters/quranic_corpus.py`
  - Download `quran-uthmani-min.txt` or use local copy
  - Parse tab-separated format: `CH:VS:TK:WR\tARABIC\tPOS\tFEATS`
  - Evidence: Parse 77,430 words without errors

- [ ] **T2.2**: Build verse and word node creator
  - Create :QuranVerse nodes (surah, ayah, text)
  - Create :QuranWord nodes with position
  - Link words to verses via :CONTAINS_WORD
  - Evidence: 6,236 verses, 77,430 words created

- [ ] **T2.3**: Implement morphological feature parser
  - Parse features: ROOT, LEM, VF, Gender, Number, Case, etc.
  - Create :Morphology nodes or properties
  - Normalize Arabic text (remove diacritics for matching)
  - Evidence: All features correctly extracted

- [ ] **T2.4**: Integrate Quranic Ontology (OWL)
  - Import 300+ concepts from ontology
  - Create :Concept:OntologyConcept nodes
  - Link words to concepts via :MENTIONS_CONCEPT
  - Evidence: Full ontology imported, concepts linked

- [ ] **T2.5**: Build syntactic treebank importer (optional for v1)
  - Parse dependency relations
  - Create :SYNTACTIC_DEPENDENCY edges
  - Evidence: Treebank data connected (if available)

- [ ] **T2.6**: Write comprehensive tests
  - File: `tests/test_quranic_corpus.py`
  - Test verse coverage (all 6,236)
  - Test word count (77,430)
  - Test morphology feature parsing
  - Evidence: >90% test coverage

---

### Task 3: Cross-Source Linking (Quran ↔ Hadith)

- [ ] **T3.1**: Build Quran reference extractor
  - Pattern matching for verse citations
  - Handle multiple formats (Arabic numerals, names)
  - Evidence: Extract references from 1000+ hadiths

- [ ] **T3.2**: Create :REFERENCES_QURAN edges
  - Link :Hadith nodes to :QuranVerse nodes
  - Store reference context (quote, mention type)
  - Evidence: >90% accuracy on validation set

- [ ] **T3.3**: Validate cross-reference integrity
  - All referenced verses exist in graph
  - No broken links
  - Evidence: Validation script passes

- [ ] **T3.4**: Write integration tests
  - File: `tests/test_cross_references.py`
  - End-to-end Quran-Hadith linking
  - Evidence: Tests pass

---

### Task 4: Ontology Alignment & Schema

- [x] **T4.1**: Finalize unified ontology OWL file
  - File: `src/ontology/unified.owl`
  - Define all core classes and properties
  - Include mappings to source ontologies
  - Evidence: Validated with Protégé

- [x] **T4.2**: Create Neo4j schema constraints
  - File: `config/neo4j-schema.cypher`
  - Unique constraints on IDs
  - Indexes for query performance
  - Evidence: Schema applied successfully

- [ ] **T4.3**: Document property mappings
  - File: `docs/ontology-mappings.md`
  - Table: source property → unified property
  - Evidence: Documentation complete

---

## Validation & Quality Gates

### Automated Checks (run after each task)
- [ ] LSP diagnostics: Zero errors
- [ ] pytest: All tests pass
- [ ] Code coverage: >90%
- [ ] Type checking: mypy strict mode

### Manual Verification
- [ ] Sample query: Fetch hadith with full narrator chain
- [ ] Sample query: Fetch Quran verse with morphology
- [ ] Sample query: Cross-reference from hadith to Quran
- [ ] Visual inspection: Neo4j Browser graph visualization

---

## Final Verification Wave (F1-F4)

**F1**: Code Review Agent
- Review all adapter implementations
- Check for best practices, error handling, documentation
- **Verdict**: APPROVE / REJECT

**F2**: Test Coverage Agent
- Verify test coverage >90%
- Check edge cases and error paths
- **Verdict**: APPROVE / REJECT

**F3**: Data Quality Agent
- Validate 34,458 hadiths ingested
- Validate 6,236 verses, 77,430 words
- Validate cross-reference accuracy >90%
- **Verdict**: APPROVE / REJECT

**F4**: Integration Agent
- End-to-end workflow test
- GraphRAG compatibility check
- **Verdict**: APPROVE / REJECT

---

## Success Criteria

✅ **COMPLETE** when ALL of the following are true:
1. Hadith-Semantic adapter ingests 34,458 hadiths with full metadata
2. Quranic-Corpus adapter ingests 6,236 verses, 77,430 words
3. Cross-references link >90% of Quran-referencing hadiths
4. All tests pass with >90% coverage
5. All F1-F4 verification agents APPROVE
6. Zero LSP errors, successful build

---

## File Structure Expected

```
src/
├── adapters/
│   ├── __init__.py
│   ├── base.py                 # T1.1
│   ├── hadith_semantic.py      # T1.2-T1.5
│   └── quranic_corpus.py       # T2.1-T2.5
├── ontology/
│   ├── __init__.py
│   ├── unified.owl             # T4.1
│   └── mappings.py             # T4.3
└── utils/
    └── neo4j_client.py
tests/
├── test_hadith_semantic.py     # T1.6
├── test_quranic_corpus.py      # T2.6
└── test_cross_references.py    # T3.4
config/
└── neo4j-schema.cypher         # T4.2
docs/
└── ontology-mappings.md        # T4.3
```

---

## Agent Delegation Guide

| Task | Category | Skills |
|------|----------|--------|
| T1.1-T1.5 | `build` | Python, SPARQL, RDF, Neo4j |
| T1.6, T2.6, T3.4 | `build` | pytest, testcontainers |
| T2.1-T2.5 | `build` | Python, Arabic NLP, OWL |
| T3.1-T3.3 | `build` | Graph algorithms, Cypher |
| T4.1-T4.3 | `oracle` | OWL, ontology engineering |
| F1-F4 | `momus` | Code review, QA |

---

**Plan Created**: 2026-03-09
**Session ID**: ses_33134deceffe691khZ6X3jPFqP
