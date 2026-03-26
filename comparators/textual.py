"""Textual, phonetic, and n-gram similarity comparison."""

import logging
import re
import unicodedata

import jellyfish

logger = logging.getLogger(__name__)

# French phonetic replacement rules (applied sequentially)
_FR_PHONETIC_RULES = [
    # Vowel groups
    (r"eau", "o"), (r"aux", "o"), (r"au", "o"),
    (r"ai", "e"), (r"ei", "e"), (r"ey", "e"),
    (r"ou", "u"), (r"oi", "wa"),
    (r"eu", "e"), (r"oeu", "e"),
    (r"an", "ã"), (r"am", "ã"), (r"en", "ã"), (r"em", "ã"),
    (r"in", "ẽ"), (r"im", "ẽ"), (r"ain", "ẽ"), (r"ein", "ẽ"),
    (r"on", "õ"), (r"om", "õ"),
    (r"un", "ẽ"),
    # Consonants
    (r"ph", "f"), (r"gn", "ny"),
    (r"qu", "k"), (r"ck", "k"),
    (r"ch", "sh"), (r"sch", "sh"),
    (r"th", "t"),
    (r"tion", "sion"),
    # Silent endings
    (r"e$", ""), (r"es$", ""), (r"ent$", ""),
    (r"s$", ""), (r"t$", ""), (r"d$", ""), (r"x$", ""),
    # Double consonants
    (r"([a-z])\1", r"\1"),
    # c/g softening
    (r"ce", "se"), (r"ci", "si"), (r"cy", "sy"),
    (r"ge([aou])", r"je\1"), (r"gi", "ji"),
    # y as vowel
    (r"y", "i"),
]


def _normalize(text: str) -> str:
    """Normalize text for comparison: lowercase, strip accents, remove non-alpha."""
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^a-z0-9]", "", text)
    return text


def _french_phonetic(text: str) -> str:
    """Generate a French phonetic key for a word."""
    text = text.lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^a-z]", "", text)

    for pattern, replacement in _FR_PHONETIC_RULES:
        text = re.sub(pattern, replacement, text)

    return text


def _ngrams(text: str, n: int = 3) -> set[str]:
    """Generate character n-grams from text."""
    if len(text) < n:
        return {text} if text else set()
    return {text[i:i + n] for i in range(len(text) - n + 1)}


def _ngram_similarity(text1: str, text2: str, n: int = 3) -> float:
    """Compute Jaccard similarity between n-gram sets (0-100)."""
    ng1 = _ngrams(text1, n)
    ng2 = _ngrams(text2, n)
    if not ng1 or not ng2:
        return 0
    intersection = ng1 & ng2
    union = ng1 | ng2
    return (len(intersection) / len(union)) * 100


class TextualComparator:
    """Compare trademark names using textual, phonetic, and n-gram similarity."""

    def compare(self, candidate_name: str, reference: dict) -> dict:
        """Compare a candidate trademark name against a reference brand.

        Args:
            candidate_name: Name of the newly filed trademark.
            reference: Reference brand dict from config.

        Returns:
            Dict with score (0-100) and details.
        """
        ref_name = reference["name"]
        all_ref_names = [ref_name] + reference.get("aliases", [])

        best_score = 0
        best_details = {}

        for ref_variant in all_ref_names:
            score, details = self._compare_pair(candidate_name, ref_variant)
            if score > best_score:
                best_score = score
                best_details = details

        return {
            "score": min(best_score, 100),
            "reference": ref_name,
            "details": best_details,
        }

    def _compare_pair(self, candidate: str, reference: str) -> tuple[float, dict]:
        """Compare two names and return a combined score."""
        norm_cand = _normalize(candidate)
        norm_ref = _normalize(reference)

        if not norm_cand or not norm_ref:
            return 0, {}

        # 1. Exact match (after normalization)
        if norm_cand == norm_ref:
            return 100, {"method": "exact_match", "normalized": norm_cand}

        # 2. Containment check (substring)
        containment_score = self._containment_score(norm_cand, norm_ref)

        # 3. Levenshtein distance (normalized)
        lev_distance = jellyfish.levenshtein_distance(norm_cand, norm_ref)
        max_len = max(len(norm_cand), len(norm_ref))
        lev_score = max(0, (1 - lev_distance / max_len) * 100) if max_len > 0 else 0

        # 4. Jaro-Winkler similarity (good for short names and typos)
        jw_score = jellyfish.jaro_winkler_similarity(norm_cand, norm_ref) * 100

        # 5. Soundex + Metaphone (English-oriented)
        soundex_match = jellyfish.soundex(norm_cand) == jellyfish.soundex(norm_ref)
        metaphone_match = jellyfish.metaphone(norm_cand) == jellyfish.metaphone(norm_ref)

        # 6. French phonetic comparison
        fr_cand = _french_phonetic(candidate)
        fr_ref = _french_phonetic(reference)
        fr_phonetic_match = fr_cand == fr_ref
        fr_phonetic_lev = 0
        if fr_cand and fr_ref:
            fr_dist = jellyfish.levenshtein_distance(fr_cand, fr_ref)
            fr_max = max(len(fr_cand), len(fr_ref))
            fr_phonetic_lev = max(0, (1 - fr_dist / fr_max) * 100) if fr_max > 0 else 0

        # 7. N-gram similarity (bigrams and trigrams)
        bigram_score = _ngram_similarity(norm_cand, norm_ref, 2)
        trigram_score = _ngram_similarity(norm_cand, norm_ref, 3)
        ngram_score = bigram_score * 0.4 + trigram_score * 0.6

        # Phonetic bonus
        phonetic_bonus = 0
        if soundex_match:
            phonetic_bonus += 10
        if metaphone_match:
            phonetic_bonus += 10
        if fr_phonetic_match:
            phonetic_bonus += 15
        phonetic_bonus = min(phonetic_bonus, 30)

        # Combined score: weighted average of all methods
        combined = (
            lev_score * 0.20
            + jw_score * 0.20
            + containment_score * 0.15
            + ngram_score * 0.15
            + fr_phonetic_lev * 0.15
            + phonetic_bonus * 0.15 / 0.15  # Scale: max 30 → contributes up to 30 * 0.15 = 4.5
        )
        # Recalculate properly
        combined = (
            lev_score * 0.20
            + jw_score * 0.20
            + containment_score * 0.15
            + ngram_score * 0.15
            + fr_phonetic_lev * 0.15
            + min(phonetic_bonus, 30) * 0.15
        )
        combined = min(combined, 100)

        details = {
            "candidate_normalized": norm_cand,
            "reference_normalized": norm_ref,
            "levenshtein_score": round(lev_score, 1),
            "jaro_winkler_score": round(jw_score, 1),
            "containment_score": round(containment_score, 1),
            "ngram_score": round(ngram_score, 1),
            "fr_phonetic": {
                "candidate": fr_cand,
                "reference": fr_ref,
                "match": fr_phonetic_match,
                "similarity": round(fr_phonetic_lev, 1),
            },
            "soundex_match": soundex_match,
            "metaphone_match": metaphone_match,
            "soundex": {
                "candidate": jellyfish.soundex(norm_cand),
                "reference": jellyfish.soundex(norm_ref),
            },
        }

        return round(combined, 1), details

    def _containment_score(self, candidate: str, reference: str) -> float:
        """Check if one name contains the other, or if they share a significant prefix."""
        # Direct containment
        if reference in candidate:
            return (len(reference) / len(candidate)) * 100
        if candidate in reference:
            return (len(candidate) / len(reference)) * 100

        # Common prefix bonus (e.g. "dyna" in "dynacite" vs "dynalog")
        prefix_len = 0
        for c1, c2 in zip(candidate, reference):
            if c1 == c2:
                prefix_len += 1
            else:
                break
        min_len = min(len(candidate), len(reference))
        if min_len > 0 and prefix_len >= 3:
            return (prefix_len / min_len) * 80  # Cap at 80 for prefix-only match

        return 0
