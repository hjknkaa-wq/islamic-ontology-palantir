from pathlib import Path

ONTOLOGY_DIR = Path(__file__).resolve().parent
UNIFIED_ONTOLOGY_PATH = ONTOLOGY_DIR / "unified.owl"

__all__ = ["ONTOLOGY_DIR", "UNIFIED_ONTOLOGY_PATH"]
