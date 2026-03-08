// Islamic Knowledge Graph Neo4j schema
// Native Neo4j DDL for Neo4j 5.x; APOC remains available for operational checks.

// -----------------------------------------------------------------------------
// Hadith
// -----------------------------------------------------------------------------

// Ensure each hadith report has a single canonical identifier for safe upserts.
CREATE CONSTRAINT hadith_hadith_id_unique IF NOT EXISTS
FOR (hadith:Hadith)
REQUIRE hadith.hadithID IS UNIQUE;

// Speed up filtering and aggregations by hadith grading labels such as Sahih/Hasan/Daif.
CREATE INDEX hadith_grade_idx IF NOT EXISTS
FOR (hadith:Hadith)
ON (hadith.grade);

// -----------------------------------------------------------------------------
// Quran
// -----------------------------------------------------------------------------

// Ensure each Quran verse is uniquely addressed by its surah and ayah pair.
CREATE CONSTRAINT quran_verse_surah_ayah_unique IF NOT EXISTS
FOR (verse:QuranVerse)
REQUIRE (verse.surah, verse.ayah) IS UNIQUE;

// Speed up morphology and lexical searches by triliteral root or normalized root value.
CREATE INDEX quran_word_root_idx IF NOT EXISTS
FOR (word:QuranWord)
ON (word.root);

// -----------------------------------------------------------------------------
// People
// -----------------------------------------------------------------------------

// Ensure each normalized person node resolves to one canonical name until a stable URI is introduced.
CREATE CONSTRAINT person_name_unique IF NOT EXISTS
FOR (person:Person)
REQUIRE person.name IS UNIQUE;

// Speed up isnad and biographical queries that filter narrators by generation/tabaqah.
CREATE INDEX person_generation_idx IF NOT EXISTS
FOR (person:Person)
ON (person.generation);

// -----------------------------------------------------------------------------
// Concepts
// -----------------------------------------------------------------------------

// Ensure imported and normalized concepts keep a stable cross-source concept identifier.
CREATE CONSTRAINT concept_concept_id_unique IF NOT EXISTS
FOR (concept:Concept)
REQUIRE concept.conceptID IS UNIQUE;

// -----------------------------------------------------------------------------
// Optional verification snippets for Neo4j Browser / cypher-shell
// -----------------------------------------------------------------------------
// SHOW CONSTRAINTS;
// SHOW INDEXES;
// RETURN apoc.version() AS apocVersion;
