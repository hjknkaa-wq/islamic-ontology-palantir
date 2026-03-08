"""Rule-based Quran reference extraction from hadith text.

Source hadith corpus: https://github.com/A-Kamran/SemanticHadith-V2
License: CC-BY-SA 4.0 (ontology), CC0 (data)
Accessed: 2026-03-09T00:00:00+00:00
Ingested by: src.utils.quran_reference_extractor
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Final


@dataclass(frozen=True)
class QuranReference:
    surah: int | None
    ayah: int | None
    context: str
    confidence: float
    needs_review: bool = False
    ayah_end: int | None = None
    matched_text: str | None = None

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "surah": self.surah,
            "ayah": self.ayah,
            "context": self.context,
            "confidence": self.confidence,
        }
        if self.needs_review:
            payload["needs_review"] = True
        if self.ayah_end is not None and self.ayah_end != self.ayah:
            payload["ayah_end"] = self.ayah_end
        if self.matched_text:
            payload["matched_text"] = self.matched_text
        return payload


_ARABIC_INDIC_DIGITS: Final[dict[str, str]] = {
    "0": "0",
    "1": "1",
    "2": "2",
    "3": "3",
    "4": "4",
    "5": "5",
    "6": "6",
    "7": "7",
    "8": "8",
    "9": "9",
    "٠": "0",
    "١": "1",
    "٢": "2",
    "٣": "3",
    "٤": "4",
    "٥": "5",
    "٦": "6",
    "٧": "7",
    "٨": "8",
    "٩": "9",
    "۰": "0",
    "۱": "1",
    "۲": "2",
    "۳": "3",
    "۴": "4",
    "۵": "5",
    "۶": "6",
    "۷": "7",
    "۸": "8",
    "۹": "9",
}

_QURAN_CONTEXT_KEYWORDS: Final[tuple[str, ...]] = (
    "quran",
    "qur'an",
    "koran",
    "surah",
    "sura",
    "chapter",
    "verse",
    "ayah",
    "ayat",
    "aya",
    "quranic",
    "quranic",
    "al-quran",
    "al quran",
    "al qur'an",
    "qur'anic",
    "القران",
    "القرآن",
    "سورة",
    "سوره",
    "آية",
    "اية",
    "الايه",
    "الاية",
)

_RANGE_SEPARATORS: Final[str] = r"[\-\u2010\u2011\u2012\u2013\u2014\u2015]"
_ARABIC_LETTERS_RE: Final[re.Pattern[str]] = re.compile(r"[\u0600-\u06FF]")


def _normalize_text(text: str) -> str:
    translated = "".join(_ARABIC_INDIC_DIGITS.get(char, char) for char in text)
    translated = translated.replace("\u0640", "")
    translated = translated.replace("\u2019", "'")
    translated = translated.replace("\u2018", "'")
    translated = translated.replace("\u06d4", ".")
    return translated


def _normalize_surah_name(name: str) -> str:
    normalized = _normalize_text(name).lower()
    normalized = re.sub(r"[\u064b-\u065f\u0670]", "", normalized)
    normalized = re.sub(r"[^\w\s\u0600-\u06FF'-]", " ", normalized)
    normalized = re.sub(r"\b(?:surah|sura|chapter|سورة)\b", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip(" -'")
    return normalized


def _safe_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _is_valid_reference(surah: int, ayah: int, ayah_end: int | None) -> bool:
    if surah < 1 or surah > 114:
        return False
    if ayah < 1 or ayah > 286:
        return False
    if ayah_end is None:
        return True
    return 1 <= ayah_end <= 286


def _snippet(text: str, span: tuple[int, int], radius: int = 48) -> str:
    start, end = span
    window_start = max(0, start - radius)
    window_end = min(len(text), end + radius)
    snippet = text[window_start:window_end].strip()
    return re.sub(r"\s+", " ", snippet)


def _dict_int(item: dict[str, object], key: str) -> int:
    value = item.get(key)
    return value if isinstance(value, int) else 0


def _build_surah_name_map() -> dict[str, int]:
    aliases: dict[int, tuple[str, ...]] = {
        1: ("al-fatiha", "al fatiha", "fatiha", "fatihah", "الفاتحة", "الفاتحه"),
        2: ("al-baqarah", "al baqarah", "baqarah", "baqara", "البقرة", "البقره"),
        3: (
            "aal imran",
            "ali imran",
            "al imran",
            "aali imran",
            "al-imran",
            "aal-imran",
            "ali-imran",
            "آل عمران",
            "ال عمران",
        ),
        4: ("an-nisa", "an nisa", "nisa", "نساء", "النساء"),
        5: ("al-maidah", "al maidah", "maidah", "ma'idah", "المائدة", "المائده"),
        6: ("al-anam", "al anam", "anam", "an'am", "الأنعام", "الانعام"),
        7: ("al-araf", "al araf", "araf", "a'raf", "الأعراف", "الاعراف"),
        8: ("al-anfal", "al anfal", "anfal", "الأنفال", "الانفال"),
        9: ("at-tawbah", "at tawbah", "tawbah", "taubah", "التوبة", "التوبه"),
        10: ("yunus", "يونس"),
        11: ("hud", "هود"),
        12: ("yusuf", "يوسف"),
        13: ("ar-rad", "ar rad", "raad", "ra'd", "الرعد"),
        14: ("ibrahim", "ابراهيم", "إبراهيم"),
        15: ("al-hijr", "al hijr", "hijr", "الحجر"),
        16: ("an-nahl", "an nahl", "nahl", "النحل"),
        17: (
            "al-isra",
            "al isra",
            "isra",
            "bani israel",
            "الإسراء",
            "الاسراء",
            "بني اسرائيل",
            "بني إسرائيل",
        ),
        18: ("al-kahf", "al kahf", "kahf", "الكهف"),
        19: ("maryam", "مريم"),
        20: ("ta ha", "ta-ha", "طه"),
        21: ("al-anbiya", "al anbiya", "anbiya", "الأنبياء", "الانبياء"),
        22: ("al-hajj", "al hajj", "hajj", "الحج"),
        23: ("al-muminun", "al muminun", "muminun", "mu'minun", "المؤمنون", "المومنون"),
        24: ("an-nur", "an nur", "nur", "النور"),
        25: ("al-furqan", "al furqan", "furqan", "الفرقان"),
        26: ("ash-shuara", "ash shuara", "shuara", "الشعراء"),
        27: ("an-naml", "an naml", "naml", "النمل"),
        28: ("al-qasas", "al qasas", "qasas", "القصص"),
        29: ("al-ankabut", "al ankabut", "ankabut", "العنكبوت"),
        30: ("ar-rum", "ar rum", "rum", "الروم"),
        31: ("luqman", "لقمان"),
        32: ("as-sajdah", "as sajdah", "sajdah", "السجدة", "السجده"),
        33: ("al-ahzab", "al ahzab", "ahzab", "الأحزاب", "الاحزاب"),
        34: ("saba", "سبأ", "سبا"),
        35: ("fatir", "فاطر"),
        36: ("ya sin", "ya-sin", "yasin", "يس"),
        37: ("as-saffat", "as saffat", "saffat", "الصافات"),
        38: ("sad", "ص"),
        39: ("az-zumar", "az zumar", "zumar", "الزمر"),
        40: ("ghafir", "غافر", "المؤمن", "al-mumin", "al mumin"),
        41: ("fussilat", "فصلت"),
        42: ("ash-shura", "ash shura", "shura", "الشورى", "الشوري"),
        43: ("az-zukhruf", "az zukhruf", "zukhruf", "الزخرف"),
        44: ("ad-dukhan", "ad dukhan", "dukhan", "الدخان"),
        45: ("al-jathiyah", "al jathiyah", "jathiyah", "الجاثية", "الجاثيه"),
        46: ("al-ahqaf", "al ahqaf", "ahqaf", "الأحقاف", "الاحقاف"),
        47: ("muhammad", "محمد"),
        48: ("al-fath", "al fath", "fath", "الفتح"),
        49: ("al-hujurat", "al hujurat", "hujurat", "الحجرات"),
        50: ("qaf", "ق"),
        51: ("adh-dhariyat", "adh dhariyat", "dhariyat", "الذاريات"),
        52: ("at-tur", "at tur", "tur", "الطور"),
        53: ("an-najm", "an najm", "najm", "النجم"),
        54: ("al-qamar", "al qamar", "qamar", "القمر"),
        55: ("ar-rahman", "ar rahman", "rahman", "الرحمن"),
        56: ("al-waqiah", "al waqiah", "waqiah", "waqi'ah", "الواقعة", "الواقعه"),
        57: ("al-hadid", "al hadid", "hadid", "الحديد"),
        58: ("al-mujadilah", "al mujadilah", "mujadilah", "المجادلة", "المجادله"),
        59: ("al-hashr", "al hashr", "hashr", "الحشر"),
        60: ("al-mumtahanah", "al mumtahanah", "mumtahanah", "الممتحنة", "الممتحنه"),
        61: ("as-saff", "as saff", "saff", "الصف"),
        62: ("al-jumuah", "al jumuah", "jumuah", "jumu'ah", "الجمعة", "الجمعه"),
        63: ("al-munafiqun", "al munafiqun", "munafiqun", "المنافقون"),
        64: ("at-taghabun", "at taghabun", "taghabun", "التغابن"),
        65: ("at-talaq", "at talaq", "talaq", "الطلاق"),
        66: ("at-tahrim", "at tahrim", "tahrim", "التحريم"),
        67: ("al-mulk", "al mulk", "mulk", "الملك"),
        68: ("al-qalam", "al qalam", "qalam", "القلم"),
        69: ("al-haqqah", "al haqqah", "haqqah", "الحاقة", "الحاقه"),
        70: ("al-maarij", "al maarij", "maarij", "ma'arij", "المعارج"),
        71: ("nuh", "نوح"),
        72: ("al-jinn", "al jinn", "jinn", "الجن"),
        73: ("al-muzzammil", "al muzzammil", "muzzammil", "المزمل"),
        74: ("al-muddaththir", "al muddaththir", "muddaththir", "المدثر"),
        75: ("al-qiyamah", "al qiyamah", "qiyamah", "القيامة", "القيامه"),
        76: (
            "al-insan",
            "al insan",
            "insan",
            "ad-dahr",
            "ad dahr",
            "الانسان",
            "الإنسان",
            "الدهر",
        ),
        77: ("al-mursalat", "al mursalat", "mursalat", "المرسلات"),
        78: ("an-naba", "an naba", "naba", "النبأ", "النبا"),
        79: ("an-naziat", "an naziat", "naziat", "النازعات"),
        80: ("abasa", "عبس"),
        81: ("at-takwir", "at takwir", "takwir", "التكوير"),
        82: ("al-infitar", "al infitar", "infitar", "الإنفطار", "الانفطار"),
        83: ("al-mutaffifin", "al mutaffifin", "mutaffifin", "المطففين"),
        84: ("al-inshiqaq", "al inshiqaq", "inshiqaq", "الإنشقاق", "الانشقاق"),
        85: ("al-buruj", "al buruj", "buruj", "البروج"),
        86: ("at-tariq", "at tariq", "tariq", "الطارق"),
        87: ("al-ala", "al ala", "a'la", "الأعلى", "الاعلى"),
        88: ("al-ghashiyah", "al ghashiyah", "ghashiyah", "الغاشية", "الغاشيه"),
        89: ("al-fajr", "al fajr", "fajr", "الفجر"),
        90: ("al-balad", "al balad", "balad", "البلد"),
        91: ("ash-shams", "ash shams", "shams", "الشمس"),
        92: ("al-layl", "al layl", "layl", "الليل"),
        93: ("ad-duha", "ad duha", "duha", "الضحى", "الضحي"),
        94: ("ash-sharh", "ash sharh", "sharh", "al inshirah", "الشرح", "الانشراح"),
        95: ("at-tin", "at tin", "tin", "التين"),
        96: ("al-alaq", "al alaq", "alaq", "العلق"),
        97: ("al-qadr", "al qadr", "qadr", "القدر"),
        98: ("al-bayyinah", "al bayyinah", "bayyinah", "البينة", "البينه"),
        99: ("az-zalzalah", "az zalzalah", "zalzalah", "الزلزلة", "الزلزله"),
        100: ("al-adiyat", "al adiyat", "adiyat", "العاديات"),
        101: ("al-qariah", "al qariah", "qariah", "القارعة", "القارعه"),
        102: ("at-takathur", "at takathur", "takathur", "التكاثر"),
        103: ("al-asr", "al asr", "asr", "العصر"),
        104: ("al-humazah", "al humazah", "humazah", "الهمزة", "الهمزه"),
        105: ("al-fil", "al fil", "fil", "الفيل"),
        106: ("quraysh", "قريش"),
        107: ("al-maun", "al maun", "maun", "ma'un", "الماعون"),
        108: ("al-kawthar", "al kawthar", "kawthar", "الكوثر"),
        109: ("al-kafirun", "al kafirun", "kafirun", "الكافرون"),
        110: ("an-nasr", "an nasr", "nasr", "النصر"),
        111: ("al-masad", "al masad", "masad", "lahab", "المسد", "لهب"),
        112: ("al-ikhlas", "al ikhlas", "ikhlas", "الإخلاص", "الاخلاص"),
        113: ("al-falaq", "al falaq", "falaq", "الفلق"),
        114: ("an-nas", "an nas", "nas", "الناس"),
    }

    mapping: dict[str, int] = {}
    for surah_number, names in aliases.items():
        for name in names:
            mapping[_normalize_surah_name(name)] = surah_number
    return mapping


_SURAH_NAME_TO_NUMBER: Final[dict[str, int]] = _build_surah_name_map()
_SURAH_NAME_PATTERN: Final[str] = "|".join(
    sorted(
        (re.escape(name) for name in _SURAH_NAME_TO_NUMBER),
        key=len,
        reverse=True,
    )
)
_VERSE_PATTERN: Final[str] = (
    rf"(?P<ayah>\d{{1,3}})(?:\s*{_RANGE_SEPARATORS}\s*(?P<ayah_end>\d{{1,3}}))?"
)

_DIRECT_REFERENCE_RE: Final[re.Pattern[str]] = re.compile(
    (
        rf"(?P<prefix>\b(?:qur(?:an|['']an)|quran|surah|sura|chapter)\b\s*)?"
        rf"(?P<surah>\d{{1,3}})\s*[:/]\s*{_VERSE_PATTERN}"
    ),
    flags=re.IGNORECASE,
)

_NAMED_REFERENCE_RE: Final[re.Pattern[str]] = re.compile(
    (
        rf"(?:\b(?:surah|sura)\b\s+)?(?P<surah_name>{_SURAH_NAME_PATTERN})"
        rf"(?:\s*(?:,|:)\s*|\s+(?:verse|verses|ayah|ayat|aya)\s+)"
        rf"{_VERSE_PATTERN}"
    ),
    flags=re.IGNORECASE,
)

_CHAPTER_VERSE_RE: Final[re.Pattern[str]] = re.compile(
    rf"\bchapter\b\s*(?P<surah>\d{{1,3}})\s*,?\s*\bverse(?:s)?\b\s*{_VERSE_PATTERN}",
    flags=re.IGNORECASE,
)

_ARABIC_NAMED_REFERENCE_RE: Final[re.Pattern[str]] = re.compile(
    rf"(?P<surah_name>{_SURAH_NAME_PATTERN})\s*[:،]\s*{_VERSE_PATTERN}",
    flags=re.IGNORECASE,
)

_ARABIC_SURAH_VERSE_RE: Final[re.Pattern[str]] = re.compile(
    rf"(?:سورة\s+)?(?P<surah_name>{_SURAH_NAME_PATTERN})\s+(?:ال)?(?:آية|اية|الاية|الايه)\s+{_VERSE_PATTERN}",
    flags=re.IGNORECASE,
)

_AMBIGUOUS_SURAH_RE: Final[re.Pattern[str]] = re.compile(
    rf"(?:\b(?:surah|sura)\b\s+|سورة\s+)?(?P<surah_name>{_SURAH_NAME_PATTERN})(?!\s*[:/]\s*\d)",
    flags=re.IGNORECASE,
)


def extract_quran_references(hadith_id: str, text: str) -> dict[str, object]:
    extractor = QuranReferenceExtractor()
    return extractor.extract(hadith_id=hadith_id, text=text)


class QuranReferenceExtractor:
    """Extract structured Quran verse references from Arabic and English hadith text."""

    def extract(self, hadith_id: str, text: str) -> dict[str, object]:
        normalized_text = _normalize_text(text)
        matches: list[QuranReference] = []
        seen: set[tuple[int | None, int | None, int | None, str]] = set()

        for pattern_name, pattern in (
            ("named", _NAMED_REFERENCE_RE),
            ("chapter_verse", _CHAPTER_VERSE_RE),
            ("arabic_named", _ARABIC_NAMED_REFERENCE_RE),
            ("arabic_surah_verse", _ARABIC_SURAH_VERSE_RE),
            ("direct", _DIRECT_REFERENCE_RE),
        ):
            for match in pattern.finditer(normalized_text):
                reference = self._build_reference(match, pattern_name, normalized_text)
                if reference is None:
                    continue
                key = (
                    reference.surah,
                    reference.ayah,
                    reference.ayah_end,
                    reference.context,
                )
                if key in seen:
                    continue
                seen.add(key)
                matches.extend(self._expand_reference(reference))

        ambiguous = self._extract_ambiguous_mentions(normalized_text, matches)
        output_references = sorted(
            [reference.to_dict() for reference in [*matches, *ambiguous]],
            key=lambda item: (
                _dict_int(item, "surah"),
                _dict_int(item, "ayah"),
                str(item.get("context")),
            ),
        )
        return {"hadith_id": hadith_id, "references": output_references}

    def build_reference_links(
        self,
        hadith_id: str,
        references: list[dict[str, object]],
    ) -> list[dict[str, object]]:
        links: list[dict[str, object]] = []
        for reference in references:
            surah = reference.get("surah")
            ayah = reference.get("ayah")
            if not isinstance(surah, int) or not isinstance(ayah, int):
                continue
            links.append(
                {
                    "start_label": "Hadith",
                    "start_key": "hadith_id",
                    "start_value": hadith_id,
                    "end_label": "QuranVerse",
                    "end_key": {"surah": surah, "ayah": ayah},
                    "type": "REFERENCES_QURAN",
                    "properties": {
                        "context": reference.get("context"),
                        "confidence": reference.get("confidence"),
                        "matched_text": reference.get("matched_text"),
                        "needs_review": reference.get("needs_review", False),
                    },
                }
            )
        return links

    def _build_reference(
        self,
        match: re.Match[str],
        pattern_name: str,
        text: str,
    ) -> QuranReference | None:
        surah = self._resolve_surah(match)
        ayah = _safe_int(match.groupdict().get("ayah"))
        ayah_end = _safe_int(match.groupdict().get("ayah_end")) or ayah
        if ayah is None:
            return None
        if surah is None:
            return QuranReference(
                surah=None,
                ayah=ayah,
                ayah_end=ayah_end,
                context=_snippet(text, match.span()),
                confidence=0.45,
                needs_review=True,
                matched_text=match.group(0),
            )
        if not _is_valid_reference(surah, ayah, ayah_end):
            return None
        confidence = self._score_match(
            match,
            pattern_name,
            text,
            surah_name_present=match.groupdict().get("surah_name") is not None,
        )
        needs_review = confidence < 0.8 or bool(
            ayah_end is not None and ayah_end < ayah
        )
        return QuranReference(
            surah=surah,
            ayah=ayah,
            ayah_end=ayah_end,
            context=_snippet(text, match.span()),
            confidence=confidence,
            needs_review=needs_review,
            matched_text=match.group(0),
        )

    def _resolve_surah(self, match: re.Match[str]) -> int | None:
        groups = match.groupdict()
        if groups.get("surah"):
            return _safe_int(groups["surah"])
        surah_name = groups.get("surah_name")
        if not surah_name:
            return None
        return _SURAH_NAME_TO_NUMBER.get(_normalize_surah_name(surah_name))

    def _score_match(
        self,
        match: re.Match[str],
        pattern_name: str,
        text: str,
        *,
        surah_name_present: bool,
    ) -> float:
        matched_text = match.group(0)
        score = 0.7
        if pattern_name in {"named", "arabic_named", "arabic_surah_verse"}:
            score += 0.15
        if pattern_name == "chapter_verse":
            score += 0.18
        if surah_name_present:
            score += 0.05
        if re.search(
            r"\b(?:quran|qur'an|surah|chapter|verse|ayah)\b",
            matched_text,
            re.IGNORECASE,
        ):
            score += 0.05
        if _ARABIC_LETTERS_RE.search(matched_text):
            score += 0.03
        if not self._has_context_keyword(text, match.span()):
            score -= 0.2
        if match.groupdict().get("ayah_end"):
            score -= 0.03
        return round(max(0.35, min(score, 0.98)), 2)

    def _has_context_keyword(self, text: str, span: tuple[int, int]) -> bool:
        start, end = span
        window_start = max(0, start - 32)
        window_end = min(len(text), end + 32)
        window = text[window_start:window_end].lower()
        return any(keyword in window for keyword in _QURAN_CONTEXT_KEYWORDS)

    def _expand_reference(self, reference: QuranReference) -> list[QuranReference]:
        if reference.surah is None or reference.ayah is None:
            return [reference]
        ayah_end = reference.ayah_end or reference.ayah
        if ayah_end <= reference.ayah:
            return [reference]
        span = ayah_end - reference.ayah
        if span > 20:
            return [
                QuranReference(
                    surah=reference.surah,
                    ayah=reference.ayah,
                    ayah_end=ayah_end,
                    context=reference.context,
                    confidence=round(max(reference.confidence - 0.1, 0.4), 2),
                    needs_review=True,
                    matched_text=reference.matched_text,
                )
            ]
        return [
            QuranReference(
                surah=reference.surah,
                ayah=ayah,
                ayah_end=ayah,
                context=reference.context,
                confidence=reference.confidence,
                needs_review=reference.needs_review,
                matched_text=reference.matched_text,
            )
            for ayah in range(reference.ayah, ayah_end + 1)
        ]

    def _extract_ambiguous_mentions(
        self,
        text: str,
        extracted: list[QuranReference],
    ) -> list[QuranReference]:
        exact_surahs = {
            reference.surah for reference in extracted if reference.surah is not None
        }
        ambiguous: list[QuranReference] = []
        for match in _AMBIGUOUS_SURAH_RE.finditer(text):
            surah_name = match.group("surah_name")
            surah = _SURAH_NAME_TO_NUMBER.get(_normalize_surah_name(surah_name))
            if surah is None or surah in exact_surahs:
                continue
            if not self._has_context_keyword(text, match.span()):
                continue
            ambiguous.append(
                QuranReference(
                    surah=surah,
                    ayah=None,
                    context=_snippet(text, match.span()),
                    confidence=0.4,
                    needs_review=True,
                    matched_text=match.group(0),
                )
            )
            exact_surahs.add(surah)
        return ambiguous


__all__ = ["QuranReference", "QuranReferenceExtractor", "extract_quran_references"]
