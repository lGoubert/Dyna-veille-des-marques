# Brand Scanner

Outil de veille des marques qui surveille les nouvelles marques deposees a l'INPI et detecte les similarites avec des marques de reference (Dynacite, MyLi).

## Fonctionnalites

Le scanner effectue **5 types de comparaison** sur chaque marque nouvellement deposee :

| # | Comparaison | Methode | Cout |
|---|---|---|---|
| 1 | **Textuelle / phonetique** | Levenshtein, Jaro-Winkler, Soundex, Metaphone, phonetique francaise, n-grams | Gratuit |
| 2 | **Classes Nice** | Overlap direct + secteur immobilier elargi | Gratuit |
| 3 | **Classification Vienna** | Comparaison des codes d'elements figuratifs | Gratuit |
| 4 | **Colorimetrique** | Delta-E CIE-LAB sur palettes dominantes (Pillow/ColorThief) | Gratuit |
| 5 | **Visuelle** | Comparaison de logos via Claude Vision API | Payant |

Un **score composite** (0-100) est calcule avec ponderation dynamique et bonus multi-match quand plusieurs criteres matchent simultanement.

## Installation

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Configuration

```bash
cp .env.example .env
```

Editer `.env` :

| Variable | Description | Requis |
|---|---|---|
| `INPI_USERNAME` | Email du compte [data.inpi.fr](https://data.inpi.fr/login) | Oui |
| `INPI_PASSWORD` | Mot de passe INPI | Oui |
| `ANTHROPIC_API_KEY` | Cle API [console.anthropic.com](https://console.anthropic.com/) | Non (comparaison visuelle uniquement) |
| `ENABLE_PAID_FEATURES` | Active la comparaison visuelle Claude Vision (`true`/`false`) | Non (defaut: `false`) |
| `DRY_RUN` | Mode test avec donnees mock, sans appeler l'API INPI (`true`/`false`) | Non (defaut: `false`) |
| `SCAN_PERIOD_DAYS` | Nombre de jours a scanner en arriere | Non (defaut: `30`) |

### Acces API INPI

1. Creer un compte sur [data.inpi.fr](https://data.inpi.fr/login)
2. Demander l'acces **APIs PI** (Propriete Industrielle) > cocher **Marques**
3. Renseigner `INPI_USERNAME` et `INPI_PASSWORD` dans `.env`

### Logos de reference

Placer les logos dans `assets/` :
- `assets/dynacite_logo.png`
- `assets/myli_logo.png`

## Utilisation

```bash
source venv/bin/activate

# Scan reel sur les 30 derniers jours (defaut)
python scanner.py

# Scanner les 7 derniers jours uniquement
python scanner.py --days 7

# Ignorer le cache (tout re-telecharger depuis l'INPI)
python scanner.py --no-cache

# Vider le cache avant de lancer le scan
python scanner.py --clear-cache

# Combiner les options
python scanner.py --clear-cache --days 7

# Mode test (donnees mock, sans API)
DRY_RUN=true python scanner.py
```

### Options CLI

| Option | Description |
|---|---|
| `--days N` | Nombre de jours a scanner (override `SCAN_PERIOD_DAYS`) |
| `--no-cache` | Ignorer le cache, tout re-telecharger depuis l'API |
| `--clear-cache` | Supprimer le cache SQLite avant le scan |

### Sorties

Les rapports sont generes dans `output/` :
- `scan_YYYYMMDD_HHMMSS.json` — resultats complets en JSON
- `scan_YYYYMMDD_HHMMSS.html` — rapport visuel avec logos, barres de score et details depliables

## Structure

```
brand-scanner/
├── scanner.py              # Script principal
├── config.py               # Configuration (marques de reference, seuils, classes)
├── inpi_client.py          # Client API INPI (auth, recherche, notices XML, images)
├── cache.py                # Cache SQLite (notices + images)
├── report_html.py          # Generateur de rapport HTML
├── mock_data.py            # Donnees de test pour le mode dry-run
├── comparators/
│   ├── textual.py          # Levenshtein, Jaro-Winkler, phonetique FR, n-grams
│   ├── nice_class.py       # Overlap classes Nice
│   ├── vienna.py           # Classification de Vienne (elements figuratifs)
│   ├── colorimetric.py     # Delta-E CIE-LAB
│   └── visual.py           # Claude Vision API
├── assets/                 # Logos de reference
├── output/                 # Rapports generes
├── data/                   # Cache SQLite (auto-genere)
├── requirements.txt
├── .env.example
└── .gitignore
```

## Rate limiting INPI

L'API INPI impose un quota de requetes. Le client gere automatiquement :
- **Throttle** : 1s entre chaque requete
- **Retry** : lecture du header `X-Rate-Limit-Retry-After-Seconds` et attente automatique
- **Cache SQLite** : les notices et images deja recuperees ne sont pas re-telechargees (TTL 30 jours)
- **Pre-filtrage** : seules les marques des classes Nice pertinentes (immobilier/construction) sont recuperees

## Scoring

Le score composite utilise des poids dynamiques selon les donnees disponibles :

| Contexte | Textuel | Nice | Vienna | Visuel | Couleur |
|---|---|---|---|---|---|
| Avec logo + payant | 30% | 10% | 10% | 25% | 15% |
| Avec logo (gratuit) | 40% | 15% | 10% | — | 30% |
| Sans logo | 60% | 30% | 10% | — | — |

**Bonus multi-match** : quand 2+ criteres depassent leur seuil, un bonus multiplicatif est applique (+10% a +30%).

**Seuil d'alerte** : 40/100 (configurable dans `config.py`).
