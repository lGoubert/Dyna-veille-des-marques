"""Nice classification similarity comparison."""

import logging

from config import RELEVANT_NICE_CLASSES

logger = logging.getLogger(__name__)


class NiceClassComparator:
    """Compare trademarks based on Nice classification overlap."""

    def compare(self, candidate_classes: list[int], reference: dict) -> dict:
        """Compare Nice classes of a candidate trademark against a reference brand.

        Args:
            candidate_classes: Nice classes of the candidate trademark.
            reference: Reference brand dict from config.

        Returns:
            Dict with score (0-100) and details.
        """
        ref_classes = set(reference.get("nice_classes", []))
        cand_classes = set(candidate_classes)

        if not cand_classes or not ref_classes:
            return {
                "score": 0,
                "reference": reference["name"],
                "details": {"reason": "No classes to compare"},
            }

        # Direct overlap with reference brand classes
        direct_overlap = cand_classes & ref_classes
        direct_score = (len(direct_overlap) / len(ref_classes)) * 100

        # Overlap with broader relevant classes (real estate / housing sector)
        relevant_set = set(RELEVANT_NICE_CLASSES.keys())
        relevant_overlap = cand_classes & relevant_set
        sector_score = (len(relevant_overlap) / len(relevant_set)) * 50  # Max 50 from sector

        # Combined: direct match is most important
        score = min(direct_score * 0.7 + sector_score * 0.3, 100)

        details = {
            "candidate_classes": sorted(cand_classes),
            "reference_classes": sorted(ref_classes),
            "direct_overlap": sorted(direct_overlap),
            "relevant_sector_overlap": sorted(relevant_overlap),
            "relevant_classes_matched": {
                cls: RELEVANT_NICE_CLASSES[cls] for cls in sorted(relevant_overlap)
            },
        }

        return {
            "score": round(score, 1),
            "reference": reference["name"],
            "details": details,
        }
