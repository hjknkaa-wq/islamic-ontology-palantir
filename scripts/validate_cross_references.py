#!/usr/bin/env python3
"""Cross-reference validation script for Quran-Hadith links.

Validates that all Quran verse references in hadith text point to valid verses.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import cast

# Quran verse counts per surah (Al-Fatiha to An-Nas)
QURAN_STRUCTURE: dict[int, int] = {
    1: 7,
    2: 286,
    3: 200,
    4: 176,
    5: 120,
    6: 165,
    7: 206,
    8: 75,
    9: 129,
    10: 109,
    11: 123,
    12: 111,
    13: 43,
    14: 52,
    15: 99,
    16: 128,
    17: 111,
    18: 110,
    19: 98,
    20: 135,
    21: 112,
    22: 78,
    23: 118,
    24: 64,
    25: 77,
    26: 227,
    27: 93,
    28: 88,
    29: 69,
    30: 60,
    31: 34,
    32: 30,
    33: 73,
    34: 54,
    35: 45,
    36: 83,
    37: 182,
    38: 88,
    39: 75,
    40: 85,
    41: 54,
    42: 53,
    43: 89,
    44: 59,
    45: 37,
    46: 35,
    47: 38,
    48: 29,
    49: 18,
    50: 45,
    51: 60,
    52: 49,
    53: 62,
    54: 55,
    55: 78,
    56: 96,
    57: 29,
    58: 22,
    59: 24,
    60: 13,
    61: 14,
    62: 11,
    63: 11,
    64: 18,
    65: 12,
    66: 12,
    67: 30,
    68: 52,
    69: 52,
    70: 44,
    71: 28,
    72: 28,
    73: 20,
    74: 56,
    75: 40,
    76: 31,
    77: 50,
    78: 40,
    79: 46,
    80: 42,
    81: 29,
    82: 19,
    83: 36,
    84: 25,
    85: 22,
    86: 17,
    87: 19,
    88: 26,
    89: 30,
    90: 20,
    91: 15,
    92: 21,
    93: 11,
    94: 8,
    95: 8,
    96: 19,
    97: 5,
    98: 8,
    99: 8,
    100: 11,
    101: 11,
    102: 8,
    103: 3,
    104: 9,
    105: 5,
    106: 4,
    107: 7,
    108: 3,
    109: 6,
    110: 3,
    111: 5,
    112: 4,
    113: 5,
    114: 6,
}


@dataclass
class ValidationResult:
    """Result of validating a single reference."""

    surah: int
    ayah: int
    is_valid: bool
    error_message: str = ""


@dataclass
class ValidationReport:
    """Complete validation report."""

    total_references: int = 0
    valid_references: int = 0
    invalid_references: int = 0
    errors: list[dict[str, object]] = field(default_factory=list)

    def add_valid(self) -> None:
        self.total_references += 1
        self.valid_references += 1

    def add_invalid(self, surah: int, ayah: int, reason: str) -> None:
        self.total_references += 1
        self.invalid_references += 1
        self.errors.append(
            {
                "surah": surah,
                "ayah": ayah,
                "reason": reason,
            }
        )

    def print_report(self) -> None:
        print("=" * 60)
        print("Cross-Reference Validation Report")
        print("=" * 60)
        print(f"Total references checked: {self.total_references}")
        print(
            f"Valid references: {self.valid_references} ({self._percentage(self.valid_references)}%)"
        )
        print(
            f"Invalid references: {self.invalid_references} ({self._percentage(self.invalid_references)}%)"
        )

        if self.errors:
            print("\nInvalid References:")
            print("-" * 60)
            for error in self.errors[:20]:  # Show first 20
                print(
                    f"  Surah {error['surah']}, Ayah {error['ayah']}: {error['reason']}"
                )
            if len(self.errors) > 20:
                print(f"  ... and {len(self.errors) - 20} more")

        print("=" * 60)

        if self.invalid_references == 0:
            print("[PASS] All references are valid!")
        else:
            print(f"[WARNING] Found {self.invalid_references} invalid references")

    def _percentage(self, count: int) -> float:
        if self.total_references == 0:
            return 0.0
        return round((count / self.total_references) * 100, 2)


def validate_verse_reference(surah: int, ayah: int) -> ValidationResult:
    """Validate that a verse reference points to a real Quran verse."""
    # Check surah range
    if surah < 1 or surah > 114:
        return ValidationResult(
            surah=surah,
            ayah=ayah,
            is_valid=False,
            error_message=f"Invalid surah number: {surah} (must be 1-114)",
        )

    # Check ayah range for this surah
    max_ayah = QURAN_STRUCTURE.get(surah, 0)
    if ayah < 1 or ayah > max_ayah:
        return ValidationResult(
            surah=surah,
            ayah=ayah,
            is_valid=False,
            error_message=f"Invalid ayah {ayah} for surah {surah} (max: {max_ayah})",
        )

    return ValidationResult(surah=surah, ayah=ayah, is_valid=True)


def validate_references(references: Iterable[dict[str, object]]) -> ValidationReport:
    """Validate a collection of verse references."""
    report = ValidationReport()

    for ref in references:
        ref_dict = cast(dict[str, object], ref)
        surah = ref_dict.get("surah")
        ayah = ref_dict.get("ayah")

        if not isinstance(surah, int) or not isinstance(ayah, int):
            report.add_invalid(
                surah=surah if isinstance(surah, int) else 0,
                ayah=ayah if isinstance(ayah, int) else 0,
                reason="Invalid surah/ayah type",
            )
            continue

        result = validate_verse_reference(surah, ayah)
        if result.is_valid:
            report.add_valid()
        else:
            report.add_invalid(surah, ayah, result.error_message)

    return report


def main() -> int:
    """Main entry point for validation script."""
    # Example: Validate a sample set of references
    sample_references = [
        {"surah": 1, "ayah": 1},  # Valid: Al-Fatiha, verse 1
        {"surah": 2, "ayah": 255},  # Valid: Al-Baqarah, verse 255 (Ayat al-Kursi)
        {"surah": 114, "ayah": 6},  # Valid: An-Nas, verse 6
        {"surah": 115, "ayah": 1},  # Invalid: Surah doesn't exist
        {"surah": 2, "ayah": 300},  # Invalid: Ayah doesn't exist
        {"surah": 1, "ayah": 8},  # Invalid: Al-Fatiha only has 7 verses
    ]

    print("Running cross-reference validation...")
    print()

    report = validate_references(sample_references)
    report.print_report()

    # Return exit code based on validation result
    return 0 if report.invalid_references == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
