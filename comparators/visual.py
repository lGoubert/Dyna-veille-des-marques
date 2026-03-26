"""Visual logo similarity comparison using Claude Vision."""

import base64
import logging
import os
import re

import anthropic

from config import ANTHROPIC_API_KEY

logger = logging.getLogger(__name__)


class VisualComparator:
    """Compare trademark logos using Claude Vision API."""

    def __init__(self):
        self.client = None
        if ANTHROPIC_API_KEY:
            self.client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    def compare(self, candidate_image: bytes, reference: dict) -> dict:
        """Compare a candidate logo image against a reference brand.

        Args:
            candidate_image: Raw bytes of the candidate trademark logo.
            reference: Reference brand dict from config.

        Returns:
            Dict with score (0-100) and details.
        """
        if not self.client:
            return {
                "score": 0,
                "reference": reference["name"],
                "details": {"error": "ANTHROPIC_API_KEY not configured"},
            }

        if not candidate_image:
            return {
                "score": 0,
                "reference": reference["name"],
                "details": {"reason": "No logo image available"},
            }

        # Load reference logo if available
        ref_logo_b64 = None
        ref_media_type = "image/png"
        logo_path = reference.get("logo_path", "")
        if logo_path and os.path.exists(logo_path):
            with open(logo_path, "rb") as f:
                ref_logo_b64 = base64.standard_b64encode(f.read()).decode()

        candidate_b64 = base64.standard_b64encode(candidate_image).decode()
        candidate_media_type = self._detect_media_type(candidate_image)

        content = self._build_prompt(
            candidate_b64, candidate_media_type, ref_logo_b64, ref_media_type, reference
        )

        try:
            response = self.client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=1024,
                messages=[{"role": "user", "content": content}],
            )

            return self._parse_response(response.content[0].text, reference["name"])

        except anthropic.APIError as e:
            logger.error("Claude Vision API error: %s", e)
            return {
                "score": 0,
                "reference": reference["name"],
                "details": {"error": str(e)},
            }

    def _build_prompt(
        self,
        candidate_b64: str,
        candidate_media_type: str,
        ref_logo_b64: str | None,
        ref_media_type: str,
        reference: dict,
    ) -> list[dict]:
        """Build the multimodal prompt for Claude Vision."""
        content: list[dict] = []

        # Candidate image
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": candidate_media_type,
                "data": candidate_b64,
            },
        })

        # Reference image if available
        if ref_logo_b64:
            content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": ref_media_type,
                    "data": ref_logo_b64,
                },
            })

        ref_desc = reference.get("description", "")
        prompt = f"""Analyse la similarité visuelle entre le premier logo (marque candidate) et la marque de référence "{reference['name']}".

Description de la marque de référence : {ref_desc}

{"Le second logo est celui de la marque de référence." if ref_logo_b64 else "Pas d'image de référence disponible, base-toi uniquement sur la description."}

Évalue la ressemblance sur ces critères :
1. **Forme/Symbole** : similarité des formes, icônes, symboles utilisés
2. **Typographie** : style de police, épaisseur, casse
3. **Composition** : disposition des éléments, proportions
4. **Impression générale** : risque de confusion pour un consommateur moyen

Réponds EXACTEMENT dans ce format :
SCORE: [nombre entre 0 et 100]
FORME: [score 0-100] - [commentaire bref]
TYPO: [score 0-100] - [commentaire bref]
COMPOSITION: [score 0-100] - [commentaire bref]
CONFUSION: [score 0-100] - [commentaire bref]
RESUME: [1-2 phrases résumant le risque]"""

        content.append({"type": "text", "text": prompt})

        return content

    def _parse_response(self, response_text: str, ref_name: str) -> dict:
        """Parse Claude's structured response."""
        score = 0
        details = {"raw_response": response_text}

        score_match = re.search(r"SCORE:\s*(\d+)", response_text)
        if score_match:
            score = min(int(score_match.group(1)), 100)

        for field in ["FORME", "TYPO", "COMPOSITION", "CONFUSION"]:
            match = re.search(rf"{field}:\s*(\d+)\s*-\s*(.+?)(?:\n|$)", response_text)
            if match:
                details[field.lower()] = {
                    "score": int(match.group(1)),
                    "comment": match.group(2).strip(),
                }

        resume_match = re.search(r"RESUME:\s*(.+?)$", response_text, re.DOTALL)
        if resume_match:
            details["resume"] = resume_match.group(1).strip()

        return {
            "score": score,
            "reference": ref_name,
            "details": details,
        }

    def _detect_media_type(self, image_data: bytes) -> str:
        """Detect image MIME type from magic bytes."""
        if image_data[:8] == b"\x89PNG\r\n\x1a\n":
            return "image/png"
        if image_data[:2] == b"\xff\xd8":
            return "image/jpeg"
        if image_data[:4] == b"GIF8":
            return "image/gif"
        if image_data[:4] == b"RIFF" and image_data[8:12] == b"WEBP":
            return "image/webp"
        return "image/png"
