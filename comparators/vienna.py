"""Vienna classification comparison for figurative marks.

The Vienna Classification is an international system for classifying
the figurative elements of trademarks. Codes follow a hierarchical
structure: Category.Division.Section (e.g., "26.01.01" = geometric figures, circles).

Matching Vienna codes between a candidate and reference mark indicates
similar visual elements (houses, circles, letters, etc.).
"""

import logging

logger = logging.getLogger(__name__)

# Vienna codes relevant to Dynacité / MyLi brand elements
# See: https://www.wipo.int/classifications/vienna/en/
REFERENCE_VIENNA_CODES = {
    "Dynacité": {
        "codes": [
            "07.01",  # Buildings, houses
            "07.03",  # Other constructions (roofs, chimneys)
            "26.01",  # Circles, ellipses
            "02.09",  # Stylized human figures / smileys
        ],
        "description": "Maison/smiley stylisé dans un cercle avec toit en chevron",
    },
    "MyLi": {
        "codes": [
            "27.05",  # Letters (stylized)
            "26.03",  # Curved lines, swooshes
            "07.01",  # Buildings, houses (Dynacité badge)
        ],
        "description": "Lettres My (script) + Li (géométrique) avec swoosh et badge Dynacité",
    },
}


class ViennaComparator:
    """Compare trademarks based on Vienna classification codes."""

    def compare(self, candidate_vienna_codes: list[str], reference: dict) -> dict:
        """Compare Vienna codes of a candidate against reference brand.

        Args:
            candidate_vienna_codes: Vienna codes from the candidate trademark.
            reference: Reference brand dict from config.

        Returns:
            Dict with score (0-100) and details.
        """
        ref_name = reference["name"]
        ref_vienna = REFERENCE_VIENNA_CODES.get(ref_name, {})
        ref_codes = ref_vienna.get("codes", [])

        if not candidate_vienna_codes or not ref_codes:
            return {
                "score": 0,
                "reference": ref_name,
                "details": {"reason": "No Vienna codes to compare"},
            }

        # Compare at different levels of granularity
        # Level 1: Category match (first 2 digits, e.g., "07" = buildings)
        # Level 2: Division match (e.g., "07.01" = houses)
        # Level 3: Section match (e.g., "07.01.01" = specific type)

        cand_categories = {self._category(c) for c in candidate_vienna_codes}
        ref_categories = {self._category(c) for c in ref_codes}

        cand_divisions = {self._division(c) for c in candidate_vienna_codes}
        ref_divisions = {self._division(c) for c in ref_codes}

        # Category overlap (broad)
        cat_overlap = cand_categories & ref_categories
        cat_score = (len(cat_overlap) / len(ref_categories)) * 100 if ref_categories else 0

        # Division overlap (specific)
        div_overlap = cand_divisions & ref_divisions
        div_score = (len(div_overlap) / len(ref_divisions)) * 100 if ref_divisions else 0

        # Exact code overlap
        cand_set = set(candidate_vienna_codes)
        ref_set = set(ref_codes)
        exact_overlap = cand_set & ref_set
        exact_score = (len(exact_overlap) / len(ref_set)) * 100 if ref_set else 0

        # Combined: more weight on specific matches
        score = cat_score * 0.20 + div_score * 0.40 + exact_score * 0.40

        details = {
            "candidate_codes": candidate_vienna_codes,
            "reference_codes": ref_codes,
            "category_overlap": sorted(cat_overlap),
            "division_overlap": sorted(div_overlap),
            "exact_overlap": sorted(exact_overlap),
            "category_score": round(cat_score, 1),
            "division_score": round(div_score, 1),
            "exact_score": round(exact_score, 1),
        }

        return {
            "score": round(min(score, 100), 1),
            "reference": ref_name,
            "details": details,
        }

    def _category(self, code: str) -> str:
        """Extract category (first 2 digits) from a Vienna code."""
        parts = code.split(".")
        return parts[0] if parts else code

    def _division(self, code: str) -> str:
        """Extract category.division from a Vienna code."""
        parts = code.split(".")
        return ".".join(parts[:2]) if len(parts) >= 2 else code
