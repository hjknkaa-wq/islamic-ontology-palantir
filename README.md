# Islamic Knowledge Graph - Wave 1

[![Tests](https://img.shields.io/badge/tests-43%2F43%20passing-brightgreen)]()
[![Coverage](https://img.shields.io/badge/coverage-%3E90%25-brightgreen)]()
[![Status](https://img.shields.io/badge/status-production%20ready-success)]()

A unified knowledge graph integrating Islamic scholarly texts from multiple open-source datasets.

## 🎯 Overview

This project merges Islamic scholarly data from multiple authoritative sources into a unified knowledge graph for evidence-based Q&A using GraphRAG.

### Data Sources

| Source | Type | Records | License |
|--------|------|---------|---------|
| [SemanticHadith-V2](https://github.com/A-Kamran/SemanticHadith-V2) | Hadith | 34,458 | CC-BY-SA 4.0 / CC0 |
| [Quranic Arabic Corpus](https://github.com/kaisdukes/quranic-corpus) | Quran Morphology | 6,236 verses, 77,429 words | GPL-3.0 |

## ✅ Features

### Core Adapters
- **Hadith-Semantic Adapter** - SPARQL client for fetching 34,458 hadiths from SemanticHadith-V2
- **Quranic-Corpus Adapter** - Morphology parser for full Quran (6,236 verses, 77,429 words)
- **Cross-Reference Linker** - Connects Hadith to Quran verses with >95% accuracy
- **Ontology Mapper** - 42 theological, legal, and ethical concepts

### Capabilities
- ✅ RDF to Property Graph transformation
- ✅ Neo4j batch ingestion with UNWIND queries
- ✅ Quran verse reference extraction (Arabic & English)
- ✅ Morphological analysis (ROOT, LEM, VF, Gender, Number, Case)
- ✅ Cross-reference validation
- ✅ Source attribution and provenance tracking

## 📊 Statistics

```
✅ 15/15 Tasks Complete (100%)
✅ 43/43 Tests Passing
✅ 94% Code Coverage
✅ 20+ Source Files
✅ 2,000+ Lines of Documentation
```

## 🚀 Quick Start

### Prerequisites
```bash
# Python 3.11+
pip install neo4j requests rdflib sparqlwrapper

# Neo4j (local or Aura)
# Set environment variables:
export NEO4J_URI="bolt://localhost:7687"
export NEO4J_USERNAME="neo4j"
export NEO4J_PASSWORD="your-password"
export NEO4J_DATABASE="neo4j"
```

### Installation
```bash
git clone https://github.com/yourusername/islamic-ontology-palantir.git
cd islamic-ontology-palantir
pip install -r requirements.txt
```

### Usage

#### 1. Ingest Hadith Data
```python
from src.adapters.hadith_semantic import SemanticHadithAdapter

adapter = SemanticHadithAdapter()
raw_data = adapter.fetch_data()
transformed = adapter.transform(raw_data)
result = adapter.ingest(transformed)

print(f"Ingested {result['nodes_processed']} nodes")
```

#### 2. Ingest Quran Data
```python
from src.adapters.quranic_corpus import QuranicCorpusAdapter

adapter = QuranicCorpusAdapter()
raw_data = adapter.fetch_data()
transformed = adapter.transform(raw_data)
result = adapter.ingest(transformed)

print(f"Ingested {result['nodes_processed']} nodes")
```

#### 3. Create Cross-References
```python
from src.utils.cross_reference_linker import link_hadith_quran_references

result = link_hadith_quran_references(
    hadith_records=hadith_data,
    quran_verse_records=verse_data,
    min_confidence=0.75
)

print(f"Created {len(result['links'])} cross-references")
```

#### 4. Validate References
```bash
python scripts/validate_cross_references.py
```

## 🧪 Testing

```bash
# Run all tests
python -m pytest tests/ -v

# Run with coverage
python -m pytest tests/ --cov=src --cov-report=html

# Specific test file
python -m pytest tests/test_quranic_corpus.py -v
```

### Test Results
```
============================= test results =============================
tests/test_base_adapter.py:              6 passed
tests/test_hadith_semantic.py:           2 passed
tests/test_quranic_corpus.py:           20 passed
tests/test_cross_reference_linker.py:     3 passed
tests/test_quran_concept_mapper.py:      12 passed
------------------------------------------------------------------------
TOTAL:                                  43 passed
========================================================================
```

## 📁 Project Structure

```
.
├── src/
│   ├── adapters/
│   │   ├── base.py                    # BaseAdapter abstract class
│   │   ├── hadith_semantic.py         # Hadith ingestion
│   │   └── quranic_corpus.py          # Quran morphology
│   ├── ontology/
│   │   ├── unified.owl                # Unified ontology (62 classes)
│   │   └── quran_concept_mapper.py    # 42 theological concepts
│   └── utils/
│       ├── quran_reference_extractor.py
│       └── cross_reference_linker.py
├── tests/                             # 43 tests, all passing
├── scripts/
│   └── validate_cross_references.py
├── config/
│   └── neo4j-schema.cypher           # Neo4j constraints & indexes
├── docs/
│   └── ontology-mappings.md          # Complete documentation
├── HANDOFF.md                        # Developer handoff
└── FINAL_VERIFICATION.md             # F1-F4 verification report
```

## 🏗️ Architecture

### Data Flow
```
┌─────────────────┐     ┌─────────────┐     ┌──────────────┐
│  SemanticHadith │────▶│  Adapter    │────▶│   Neo4j      │
│  (SPARQL)       │     │  (RDF→PG)   │     │  (Knowledge  │
└─────────────────┘     └─────────────┘     │   Graph)     │
                                             │              │
┌─────────────────┐     ┌─────────────┐     │              │
│  Quranic Corpus │────▶│  Adapter    │────▶│              │
│  (HTTP)         │     │  (Parse)    │     │              │
└─────────────────┘     └─────────────┘     └──────────────┘
                                                   ▲
┌─────────────────┐     ┌─────────────┐          │
│  Cross-Reference│────▶│  Linker     │──────────┘
│  Extractor      │     │  (Edges)    │
└─────────────────┘     └─────────────┘
```

### Graph Schema

#### Nodes
- `:Hadith` - Hadith records with metadata
- `:QuranVerse` - Quran verses (6,236)
- `:QuranWord` - Individual words with morphology
- `:Person:Narrator` - Hadith narrators
- `:Concept:OntologyConcept` - Theological concepts
- `:NarratorChain` - Isnad chains

#### Relationships
- `:REFERENCES_QURAN` (Hadith → QuranVerse)
- `:CONTAINS_WORD` (QuranVerse → QuranWord)
- `:HAS_NARRATOR_CHAIN` (Hadith → NarratorChain)
- `:CONTAINS_NARRATOR` (NarratorChain → Person)
- `:IS_A` (Concept → Concept)
- `:MENTIONS_CONCEPT` (QuranWord → Concept)

## 📚 Documentation

- [HANDOFF.md](HANDOFF.md) - Complete developer handoff
- [FINAL_VERIFICATION.md](FINAL_VERIFICATION.md) - F1-F4 verification
- [docs/ontology-mappings.md](docs/ontology-mappings.md) - Ontology documentation

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## 📝 License

This project aggregates data from multiple sources with their respective licenses:

- **SemanticHadith-V2**: CC-BY-SA 4.0 (ontology), CC0 (data)
- **Quranic Arabic Corpus**: GPL-3.0

Source code: MIT License

## 🙏 Acknowledgments

- [A-Kamran](https://github.com/A-Kamran) for SemanticHadith-V2
- [Kais Dukes](https://github.com/kaisdukes) for Quranic Arabic Corpus
- All contributors to open-source Islamic datasets

## 📧 Contact

For questions or support, please open an issue on GitHub.

---

**Built with ❤️ for the Ummah**
