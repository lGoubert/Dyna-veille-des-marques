"""Colorimetric similarity comparison."""

import io
import logging
import math

from colorthief import ColorThief
from PIL import Image

logger = logging.getLogger(__name__)


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert hex color to RGB tuple."""
    hex_color = hex_color.lstrip("#")
    return (
        int(hex_color[0:2], 16),
        int(hex_color[2:4], 16),
        int(hex_color[4:6], 16),
    )


def _rgb_to_lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    """Convert RGB to CIE-LAB color space for perceptual distance."""
    # RGB to XYZ
    r, g, b = [v / 255.0 for v in rgb]
    r = ((r + 0.055) / 1.055) ** 2.4 if r > 0.04045 else r / 12.92
    g = ((g + 0.055) / 1.055) ** 2.4 if g > 0.04045 else g / 12.92
    b = ((b + 0.055) / 1.055) ** 2.4 if b > 0.04045 else b / 12.92

    x = (r * 0.4124564 + g * 0.3575761 + b * 0.1804375) / 0.95047
    y = r * 0.2126729 + g * 0.7151522 + b * 0.0721750
    z = (r * 0.0193339 + g * 0.1191920 + b * 0.9503041) / 1.08883

    # XYZ to LAB
    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    lab_l = 116 * f(y) - 16
    lab_a = 500 * (f(x) - f(y))
    lab_b = 200 * (f(y) - f(z))

    return lab_l, lab_a, lab_b


def _delta_e(lab1: tuple[float, float, float], lab2: tuple[float, float, float]) -> float:
    """Calculate CIE76 Delta-E color difference.

    Values:
    - 0-1: imperceptible
    - 1-2: very close
    - 2-10: close, noticeable upon close inspection
    - 10-50: different colors
    - 50+: very different
    """
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(lab1, lab2)))


class ColorComparator:
    """Compare trademark logos based on dominant colors."""

    def compare(self, candidate_image: bytes, reference: dict) -> dict:
        """Compare dominant colors of a candidate logo against reference brand colors.

        Args:
            candidate_image: Raw bytes of the candidate trademark logo.
            reference: Reference brand dict from config.

        Returns:
            Dict with score (0-100) and details.
        """
        ref_colors_hex = reference.get("colors", [])
        if not ref_colors_hex:
            return {
                "score": 0,
                "reference": reference["name"],
                "details": {"reason": "No reference colors defined"},
            }

        if not candidate_image:
            return {
                "score": 0,
                "reference": reference["name"],
                "details": {"reason": "No logo image available"},
            }

        try:
            candidate_colors = self._extract_colors(candidate_image)
        except Exception as e:
            logger.error("Failed to extract colors: %s", e)
            return {
                "score": 0,
                "reference": reference["name"],
                "details": {"error": str(e)},
            }

        if not candidate_colors:
            return {
                "score": 0,
                "reference": reference["name"],
                "details": {"reason": "Could not extract colors from logo"},
            }

        ref_colors_rgb = [_hex_to_rgb(c) for c in ref_colors_hex]
        ref_colors_lab = [_rgb_to_lab(c) for c in ref_colors_rgb]
        cand_colors_lab = [_rgb_to_lab(c) for c in candidate_colors]

        # Find minimum Delta-E between each reference color and candidate palette
        best_matches = []
        for i, ref_lab in enumerate(ref_colors_lab):
            min_de = min(_delta_e(ref_lab, cand_lab) for cand_lab in cand_colors_lab)
            best_matches.append({
                "reference_color": ref_colors_hex[i],
                "delta_e": round(min_de, 2),
                "similarity": self._delta_e_to_score(min_de),
            })

        # Overall score: average of best matches, weighted by primary color
        if best_matches:
            weights = [2.0] + [1.0] * (len(best_matches) - 1)  # Primary color counts double
            total_weight = sum(weights[: len(best_matches)])
            score = sum(
                m["similarity"] * w for m, w in zip(best_matches, weights)
            ) / total_weight
        else:
            score = 0

        details = {
            "candidate_palette": [
                f"#{r:02x}{g:02x}{b:02x}" for r, g, b in candidate_colors
            ],
            "reference_colors": ref_colors_hex,
            "matches": best_matches,
        }

        return {
            "score": round(score, 1),
            "reference": reference["name"],
            "details": details,
        }

    def _extract_colors(self, image_data: bytes, count: int = 5) -> list[tuple[int, int, int]]:
        """Extract dominant colors from image bytes."""
        # Ensure image is large enough for ColorThief
        img = Image.open(io.BytesIO(image_data))
        if img.mode != "RGB":
            img = img.convert("RGB")

        # ColorThief needs a minimum size
        if img.width < 10 or img.height < 10:
            img = img.resize((max(img.width, 50), max(img.height, 50)), Image.NEAREST)

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)

        ct = ColorThief(buf)
        try:
            palette = ct.get_palette(color_count=count, quality=5)
        except Exception:
            dominant = ct.get_color(quality=5)
            palette = [dominant]

        # Filter out near-white and near-black (likely background)
        filtered = []
        for r, g, b in palette:
            brightness = (r * 299 + g * 587 + b * 114) / 1000
            if 20 < brightness < 240:
                filtered.append((r, g, b))

        return filtered if filtered else palette

    def _delta_e_to_score(self, delta_e: float) -> float:
        """Convert Delta-E distance to a 0-100 similarity score."""
        if delta_e <= 1:
            return 100
        if delta_e <= 5:
            return 90 - (delta_e - 1) * 5
        if delta_e <= 15:
            return 70 - (delta_e - 5) * 3
        if delta_e <= 30:
            return 40 - (delta_e - 15) * 2
        if delta_e <= 50:
            return max(10 - (delta_e - 30) * 0.5, 0)
        return 0
