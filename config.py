"""Configuration for the brand scanner."""

import os
from dotenv import load_dotenv

load_dotenv()

# INPI API
INPI_USERNAME = os.getenv("INPI_USERNAME", "")
INPI_PASSWORD = os.getenv("INPI_PASSWORD", "")
INPI_GATEWAY = "https://api-gateway.inpi.fr"

# Anthropic (Claude Vision)
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# Paid features toggle (Claude Vision for visual comparison)
ENABLE_PAID_FEATURES = os.getenv("ENABLE_PAID_FEATURES", "false").lower() in ("true", "1", "yes")

# Dry-run mode: use mock data instead of calling INPI API
DRY_RUN = os.getenv("DRY_RUN", "false").lower() in ("true", "1", "yes")

# Scan settings
SCAN_PERIOD_DAYS = int(os.getenv("SCAN_PERIOD_DAYS", "30"))

# Reference brands to monitor
REFERENCE_BRANDS = [
    {
        "name": "Dynacité",
        "aliases": ["Dynacite", "DYNACITÉ", "DYNACITE"],
        "colors": ["#C6B408", "#A7981B", "#3C3B35"],
        "nice_classes": [36, 37, 43],
        "logo_path": "assets/dynacite_logo.png",
        "description": (
            "Logo Dynacité : icône cercle avec maison/smiley stylisé (toit chevron + visage souriant) "
            "en olive-doré #C6B408, wordmark 'Dynacité' en Montserrat Bold noir, "
            "descripteur 'LOGEMENT' en dessous. Style angulaire sans border-radius."
        ),
    },
    {
        "name": "MyLi",
        "aliases": ["Myli", "MYLI", "My Li", "MY LI", "MyLi Immobilier"],
        "colors": ["#8A7C56", "#000000"],
        "nice_classes": [36, 37, 43],
        "logo_path": "assets/myli_logo.png",
        "description": (
            "Logo MyLi : 'My' en script calligraphique bronze/or #8A7C56, "
            "'Li' en typographie géométrique même couleur avec swoosh/underline, "
            "'IMMOBILIER' en sans-serif noir espacé dessous. "
            "Badge Dynacité (cercle noir avec D blanc) en haut à droite."
        ),
    },
]

# Pre-filter: only fetch trademarks in these Nice classes from INPI
# Set to None to fetch all classes (more results, slower, more API calls)
NICE_CLASS_FILTER = [6, 19, 36, 37, 39, 42, 43]

# Scoring thresholds
ALERT_THRESHOLD = 40  # Score >= this triggers an alert (0-100)

# Nice classes relevant to real estate / housing
RELEVANT_NICE_CLASSES = {
    6: "Métaux communs (construction)",
    19: "Matériaux de construction non métalliques",
    36: "Assurances, affaires immobilières",
    37: "Construction, réparation, installation",
    39: "Transport, entreposage",
    42: "Services scientifiques, conception",
    43: "Services de restauration, hébergement",
}
