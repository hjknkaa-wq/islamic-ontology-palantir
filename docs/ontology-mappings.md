# Ontology Mappings Documentation

This document describes the mapping from five source Islamic knowledge ontologies to the unified Islamic Knowledge Graph ontology.

## Table of Contents

1. [Namespace Prefixes](#namespace-prefixes)
2. [Class Mappings](#class-mappings)
3. [Property Mappings](#property-mappings)
4. [Source Ontology Details](#source-ontology-details)
5. [Transformation Rules](#transformation-rules)

---

## Namespace Prefixes

| Prefix | Namespace | Description |
|--------|-----------|-------------|
| `core` | `http://islamic-ontology.org/core#` | Unified Islamic Ontology (target) |
| `sh` | `http://www.semantichadith.com/ontology/` | SemanticHadith-V2 ontology |
| `qc` | `http://quranic-corpus.org/ontology#` | Quranic Arabic Corpus ontology |
| `ta` | `http://tafsir-api.org/ontology#` | Tafsir API ontology |
| `hj` | `http://hadith-json.org/ontology#` | Hadith-JSON ontology |
| `fc` | `http://fiqh-corpus.org/ontology#` | Fiqh Corpus ontology |
| `rdf` | `http://www.w3.org/1999/02/22-rdf-syntax-ns#` | RDF core vocabulary |
| `rdfs` | `http://www.w3.org/2000/01/rdf-schema#` | RDF Schema vocabulary |
| `owl` | `http://www.w3.org/2002/07/owl#` | OWL Web Ontology Language |
| `xsd` | `http://www.w3.org/2001/XMLSchema#` | XML Schema datatypes |
| `skos` | `http://www.w3.org/2004/02/skos/core#` | Simple Knowledge Organization System |

---

## Class Mappings

### Top-Level Classes

| Source Class | Unified Class | Neo4j Label | Notes |
|--------------|---------------|-------------|-------|
| `sh:Hadith` | `core:Hadith` | `:Hadith` | Exact match via SKOS mapping |
| `qc:Word` | `core:QuranWord` | `:QuranWord` | Tokenized Quranic words |
| `qc:Concept` | `core:OntologyConcept` | `:Concept` | Normalized concepts |
| `sh:HadithNarrator` | `core:Narrator` | `:Person:Narrator` | Transmission chain narrators |
| `sh:Topic` | `core:OntologyConcept` | `:Concept` | Hadith topics normalized to concepts |
| `ta:TafsirEntry` | `core:TafsirExegesis` | `:TafsirExegesis` | Exegetical commentary |
| `hj:HadithEntry` | `core:Hadith` | `:Hadith` | JSON-based hadith records |
| `fc:LegalRule` | `core:FiqhRule` | `:FiqhRule` | Jurisprudential rulings |
| `fc:Scholar` | `core:Scholar` | `:Person:Scholar` | Islamic scholars |
| `sh:HadithCollection` | `core:HadithCollection` | `:HadithCollection` | Canonical collections |
| `sh:Chapter` | `core:HadithChapter` | `:HadithChapter` | Collection chapters |
| `sh:NarratorChain` | `core:NarratorChain` | `:NarratorChain` | Isnad chains |
| `qc:Verse` | `core:QuranVerse` | `:QuranVerse` | Quranic verses |
| `sh:Prophet` | `core:Prophet` | `:Person:Prophet` | Prophets and messengers |
| `sh:Companion` | `core:Companion` | `:Person:Companion` | Sahaba companions |
| `fc:Madhhab` | `core:Madhhab` | `:Madhhab` | Legal schools |
| `fc:FiqhBook` | `core:FiqhBook` | `:FiqhBook` | Jurisprudential works |
| `sh:HistoricalPlace` | `core:HistoricalLocation` | `:HistoricalLocation` | Geographic locations |

### Class Hierarchy in Unified Ontology

```
core:Entity
├── core:TextualSource
│   ├── core:QuranVerse
│   ├── core:Hadith
│   ├── core:TafsirExegesis
│   └── core:FiqhRule
├── core:QuranWord
├── core:Person
│   ├── core:Prophet
│   ├── core:Companion
│   ├── core:Narrator
│   ├── core:Scholar
│   └── core:Author
├── core:Concept
│   ├── core:TheologicalConcept
│   ├── core:LegalConcept
│   ├── core:EthicalConcept
│   └── core:OntologyConcept
├── core:Location
│   └── core:HistoricalLocation
└── core:Organization
    ├── core:HadithCollection
    ├── core:HadithBook
    ├── core:HadithChapter
    ├── core:NarratorChain
    ├── core:Madhhab
    └── core:FiqhBook
```

---

## Property Mappings

### SemanticHadith-V2 (SH) Properties

| Source Property | Unified Property | Data Type | Transformation |
|-----------------|------------------|-----------|----------------|
| `sh:hadithID` | `core:hadithID` | `xsd:string` | Direct mapping |
| `sh:fullHadithText` | `core:arabicText` | `xsd:string` | Direct mapping |
| `sh:hadithText` | `core:arabicText` | `xsd:string` | Direct mapping |
| `sh:hadithReferenceNo` | `core:hadithID` | `xsd:string` | Concatenate with collection prefix |
| `sh:hadithGrade` | `core:grade` | `xsd:string` | Normalize grade terminology |
| `sh:hadithURL` | `core:sourceURL` | `xsd:anyURI` | Direct mapping |
| `sh:name` | `core:name` | `xsd:string` | Direct mapping |
| `sh:popularName` | `core:kunya` | `xsd:string` | Map to honorific field |
| `sh:lineage` | `core:lineage` | `xsd:string` | Direct mapping |
| `sh:generation` | `core:generation` | `xsd:string` | Normalize generation labels |
| `sh:narratorID` | `core:narratorID` | `xsd:string` | Direct mapping |
| `sh:sequenceNo` | `core:sequenceNumber` | `xsd:positiveInteger` | Cast to integer |
| `sh:hasNarratorChain` | `core:HAS_NARRATOR_CHAIN` | Object property | Direct mapping |
| `sh:hasNarratorSegment` | `core:CONTAINS_NARRATOR` | Object property | Chain membership |
| `sh:refersToNarrator` | `core:PART_OF_CHAIN` | Object property | Inverse mapping |
| `sh:discussesTopic` | `core:MENTIONS_CONCEPT` | Object property | Topic to concept |
| `sh:precedes` | `core:TRANSMITTED_TO` | Object property | Chain ordering |
| `sh:referencesQuran` | `core:REFERENCES` | Object property | Link to Quran verses |

### Quranic Arabic Corpus (QC) Properties

| Source Property | Unified Property | Data Type | Transformation |
|-----------------|------------------|-----------|----------------|
| `qc:surahNumber` | `core:surah` | `xsd:positiveInteger` | Direct mapping |
| `qc:ayahNumber` | `core:ayah` | `xsd:positiveInteger` | Direct mapping |
| `qc:verseText` | `core:text` | `xsd:string` | Arabic text content |
| `qc:wordForm` | `core:wordForm` | `xsd:string` | Direct mapping |
| `qc:root` | `core:root` | `xsd:string` | Triliteral root |
| `qc:lemma` | `core:lemma` | `xsd:string` | Canonical form |
| `qc:partOfSpeech` | `core:partOfSpeech` | `xsd:string` | Normalize POS tags |
| `qc:morphology` | `core:morphologicalFeatures` | `xsd:string` | JSON serialization |
| `qc:conceptReference` | `core:MENTIONS_CONCEPT` | Object property | Link to concepts |
| `qc:wordPosition` | `core:wordPosition` | `xsd:positiveInteger` | Index in verse |
| `qc:buckwalter` | `core:buckwalter` | `xsd:string` | ASCII transliteration |
| `qc:englishTranslation` | `core:englishText` | `xsd:string` | Direct mapping |

### Tafsir API (TA) Properties

| Source Property | Unified Property | Data Type | Transformation |
|-----------------|------------------|-----------|----------------|
| `ta:tafsirID` | `core:tafsirID` | `xsd:string` | Direct mapping |
| `ta:authorName` | `core:author` | `xsd:string` | Map to Author node |
| `ta:exegesisText` | `core:text` | `xsd:string` | Full commentary text |
| `ta:surahNumber` | `core:surah` (via INTERPRETS) | `xsd:positiveInteger` | Via relationship |
| `ta:ayahNumber` | `core:ayah` (via INTERPRETS) | `xsd:positiveInteger` | Via relationship |
| `ta:verseRange` | `core:startVerse`, `core:endVerse` | `xsd:positiveInteger` | Parse range |
| `ta:interpretsVerse` | `core:INTERPRETS` | Object property | Link to QuranVerse |
| `ta:language` | `core:language` | `xsd:string` | ISO 639-1 code |
| `ta:edition` | `core:edition` | `xsd:string` | Direct mapping |
| `ta:mentionsHadith` | `core:REFERENCES_HADITH` | Object property | Link to Hadith |
| `ta:legalOpinion` | `core:DERIVED_FROM` | Object property | Link to FiqhRule |

### Hadith-JSON (HJ) Properties

| Source Property | Unified Property | Data Type | Transformation |
|-----------------|------------------|-----------|----------------|
| `hj:hadithNumber` | `core:hadithID` | `xsd:string` | Normalize ID format |
| `hj:arabicText` | `core:arabicText` | `xsd:string` | Direct mapping |
| `hj:englishText` | `core:englishText` | `xsd:string` | Direct mapping |
| `hj:grade` | `core:grade` | `xsd:string` | Normalize grading |
| `hj:collection` | `core:collectionName` | `xsd:string` | Map to HadithCollection |
| `hj:bookName` | `core:bookName` | `xsd:string` | Map to HadithBook |
| `hj:chapterName` | `core:chapterName` | `xsd:string` | Map to HadithChapter |
| `hj:narratorChain` | `core:HAS_NARRATOR_CHAIN` | Object property | Parse chain array |
| `hj:annotator` | `core:annotator` | `xsd:string` | Direct mapping |
| `hj:reference` | `core:sourceReference` | `xsd:string` | Direct mapping |

### Fiqh Corpus (FC) Properties

| Source Property | Unified Property | Data Type | Transformation |
|-----------------|------------------|-----------|----------------|
| `fc:ruleID` | `core:ruleID` | `xsd:string` | Direct mapping |
| `fc:rulingText` | `core:text` | `xsd:string` | Direct mapping |
| `fc:legalCategory` | `core:legalCategory` | `xsd:string` | Normalize categories |
| `fc:madhhab` | `core:BELONGS_TO_MADHHAB` | Object property | Link to Madhhab |
| `fc:sourceBook` | `core:sourceBook` | `xsd:string` | Map to FiqhBook |
| `fc:chapter` | `core:fiqhChapter` | `xsd:string` | Direct mapping |
| `fc:section` | `core:section` | `xsd:string` | Direct mapping |
| `fc:evidenceQuran` | `core:DERIVED_FROM` | Object property | Link to QuranVerse |
| `fc:evidenceHadith` | `core:DERIVED_FROM` | Object property | Link to Hadith |
| `fc:authorScholar` | `core:authoredBy` | Object property | Link to Scholar |
| `fc:conditions` | `core:conditions` | `xsd:string` | JSON array |
| `fc:exceptions` | `core:exceptions` | `xsd:string` | JSON array |
| `fc:relatedRulings` | `core:RELATED_TO_RULE` | Object property | Cross-reference rules |

---

## Source Ontology Details

### 1. SemanticHadith-V2 (SH)

- **URL**: https://github.com/A-Kamran/SemanticHadith-V2
- **License**: CC-BY-SA 4.0 (ontology), CC0 (data)
- **Access Method**: SPARQL endpoint at `http://semantichadith.com/sparql/`
- **Size**: ~34,457 hadith records with full transmission chains
- **Coverage**: Six canonical collections (Bukhari, Muslim, etc.)
- **Key Features**:
  - Complete isnad (transmission chain) data
  - Narrator biographical information
  - Topic classification
  - Grading information

### 2. Quranic Arabic Corpus (QC)

- **URL**: https://github.com/kaisdukes/quranic-corpus
- **Documentation**: https://corpus.quran.com/documentation
- **License**: Open data (check repository for specifics)
- **Access Method**: REST API, downloadable datasets
- **Size**: Complete Quran with morphological analysis
- **Coverage**: All 6,236 verses with word-level tokenization
- **Key Features**:
  - Morphological analysis (part-of-speech, roots, lemmas)
  - Concept ontology linking
  - Dependency parsing
  - Buckwalter transliteration

### 3. Tafsir API (TA)

- **URL**: https://github.com/spa5k/tafsir_api
- **License**: MIT License
- **Access Method**: REST API endpoints
- **Size**: Multiple tafsir commentaries
- **Coverage**: Major classical and contemporary tafsirs
- **Key Features**:
  - Verse-by-verse commentary
  - Multiple language support
  - Author attribution
  - Structured exegesis data

### 4. Hadith-JSON (HJ)

- **URL**: https://github.com/AhmedBaset/hadith-json
- **License**: Check repository
- **Access Method**: JSON files, CDN distribution
- **Size**: Major hadith collections
- **Coverage**: Bukhari, Muslim, and other collections
- **Key Features**:
  - Bilingual text (Arabic/English)
  - JSON format for easy parsing
  - Collection metadata
  - Grading information

### 5. Fiqh Corpus (FC)

- **URL**: https://github.com/arabic-digital-humanities/fiqh
- **License**: Check repository
- **Access Method**: TEI/XML files, processed datasets
- **Size**: Classical fiqh texts
- **Coverage**: Multiple madhhabs and legal traditions
- **Key Features**:
  - Structured legal rulings
  - Evidence citations
  - Madhhab attribution
  - Cross-references

---

## Transformation Rules

### 1. Identifier Normalization

All identifiers are normalized to snake_case in Neo4j property keys:

```python
# Examples
"hadithID" -> "hadith_id"
"referenceNo" -> "reference_no"
"bookName" -> "book_name"
"chainID" -> "chain_id"
```

### 2. Grade Normalization

Hadith grades are normalized to a controlled vocabulary:

| Source Value | Normalized Value |
|--------------|------------------|
| Sahih, صحيح | `sahih` |
| Hasan, حسن | `hasan` |
| Daif, ضعيف | `daif` |
| Sahih Bukhari | `sahih` |
| Sahih Muslim | `sahih` |
| Hasan Sahih | `hasan_sahih` |

### 3. Generation Normalization

Narrator generations are normalized:

| Source Value | Normalized Value |
|--------------|------------------|
| Sahabi, Companion | `companion` |
| Tabi'i | `tabi_i` |
| Tabi' al-Tabi'in | `tabi_al_tabi_in` |

### 4. Verse Reference Parsing

Verse references are parsed and stored as structured data:

```
"2:255" -> surah=2, ayah=255
"2:1-5" -> surah=2, start_ayah=1, end_ayah=5
```

### 5. Chain Ordering

Narrator chains maintain transmission order:

```
Sequence 0: Prophet (source)
Sequence 1: First narrator
...
Sequence N: Final narrator (before collector)
```

### 6. Text Encoding

- Arabic text: UTF-8 encoding
- Buckwalter: ASCII transliteration for search
- English: Standard ASCII/UTF-8

### 7. Date Handling

- Hijri dates stored as strings with format: `YYYY-MM-DD AH`
- Gregorian dates: ISO 8601 format
- Unknown dates: NULL or empty string

### 8. Relationship Direction

Object properties maintain consistent directionality:

- `REFERENCES`: From Hadith to QuranVerse
- `INTERPRETS`: From TafsirExegesis to QuranVerse
- `DERIVED_FROM`: From FiqhRule to evidence
- `TRANSMITTED_TO`: From earlier to later narrator

---

## Neo4j Schema Integration

### Node Labels

Nodes in Neo4j receive multiple labels reflecting their ontology class hierarchy:

```cypher
// Example: A narrator who is also a companion
(:Person:Narrator:Companion {name: "Abu Hurairah"})

// Example: A hadith from Sahih Bukhari
(:Hadith:TextualSource {hadith_id: "bukhari_1", grade: "sahih"})
```

### Constraints and Indexes

See `config/neo4j-schema.cypher` for complete schema definitions. Key constraints:

- `:Hadith(hadith_id)` - UNIQUE
- `:QuranVerse(surah, ayah)` - UNIQUE
- `:Person(name)` - UNIQUE
- `:Concept(concept_id)` - UNIQUE

### Property Storage

- Multi-valued properties: Stored as JSON arrays in string properties
- Language-tagged strings: Separate properties (arabic_text, english_text)
- URIs: Stored as string properties with `_uri` suffix

---

## Version Information

- **Document Version**: 1.0
- **Unified Ontology Version**: 1.0
- **Last Updated**: 2026-03-09
- **Target Graph Database**: Neo4j 5.x

## References

1. A-Kamran et al. "SemanticHadith-V2 Knowledge Graph"
2. Kais Dukes. "The Quranic Arabic Corpus"
3. spa5k. "Tafsir API"
4. Ahmed Baset. "Hadith JSON"
5. Arabic Digital Humanities. "Fiqh Corpus"
