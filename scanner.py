#!/usr/bin/env python3
"""Brand Scanner — Trademark monitoring tool.

Fetches recently filed trademarks from INPI and compares them
against Dynacité and MyLi brand identities using 4 comparison methods:
1. Textual/phonetic similarity
2. Nice classification overlap
3. Visual logo comparison (Claude Vision)
4. Colorimetric analysis
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from comparators import ColorComparator, NiceClassComparator, TextualComparator, ViennaComparator, VisualComparator
from config import ALERT_THRESHOLD, DRY_RUN, ENABLE_PAID_FEATURES, NICE_CLASS_FILTER, REFERENCE_BRANDS, SCAN_PERIOD_DAYS
from inpi_client import INPIClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)
console = Console()


def extract_trademark_fields(trademark: dict) -> dict:
    """Pass through — data is already normalized by INPIClient._normalize_search_result."""
    return trademark


def analyze_trademark(
    tm: dict,
    inpi_client: INPIClient,
    textual: TextualComparator,
    nice_class: NiceClassComparator,
    vienna: ViennaComparator,
    visual: VisualComparator | None,
    color: ColorComparator,
) -> list[dict]:
    """Run all comparisons for a trademark against all reference brands."""
    results = []

    for ref in REFERENCE_BRANDS:
        comparison = {
            "trademark": {
                "name": tm["name"],
                "registration_number": tm["registration_number"],
                "filing_date": tm["filing_date"],
                "applicant": tm["applicant"],
                "nice_classes": tm["nice_classes"],
            },
            "reference": ref["name"],
            "scores": {},
        }

        # 1. Textual comparison
        if tm["name"]:
            text_result = textual.compare(tm["name"], ref)
            comparison["scores"]["textual"] = text_result
        else:
            comparison["scores"]["textual"] = {"score": 0, "details": {"reason": "No name"}}

        # 2. Nice class comparison
        nice_result = nice_class.compare(tm["nice_classes"], ref)
        comparison["scores"]["nice_class"] = nice_result

        # 3. Vienna classification comparison (figurative elements)
        vienna_codes = tm.get("vienna_codes", [])
        vienna_result = vienna.compare(vienna_codes, ref)
        comparison["scores"]["vienna"] = vienna_result

        # 4 & 5. Visual and color comparisons (only for figurative marks)
        logo_image = None
        if tm.get("is_figurative"):
            logo_image = inpi_client.get_trademark_image(tm["registration_number"])

        if logo_image:
            # Visual comparison (Claude Vision) — paid feature
            if ENABLE_PAID_FEATURES and visual:
                visual_result = visual.compare(logo_image, ref)
                comparison["scores"]["visual"] = visual_result
            else:
                comparison["scores"]["visual"] = {"score": 0, "details": {"reason": "Paid feature disabled (ENABLE_PAID_FEATURES=false)"}}

            # Colorimetric comparison — free (Pillow/ColorThief)
            color_result = color.compare(logo_image, ref)
            comparison["scores"]["colorimetric"] = color_result
        else:
            comparison["scores"]["visual"] = {"score": 0, "details": {"reason": "No logo (word mark)"}}
            comparison["scores"]["colorimetric"] = {"score": 0, "details": {"reason": "No logo (word mark)"}}

        # Composite score
        comparison["composite_score"] = compute_composite_score(
            comparison["scores"],
            has_logo=logo_image is not None,
            has_vienna=bool(vienna_codes),
            paid_enabled=ENABLE_PAID_FEATURES,
        )
        results.append(comparison)

    return results


def compute_composite_score(
    scores: dict,
    has_logo: bool,
    has_vienna: bool = False,
    paid_enabled: bool = False,
) -> float:
    """Compute weighted composite score with dynamic multi-match bonus.

    When multiple criteria match simultaneously (e.g. textual + Nice class),
    the real risk is higher than the sum of parts. A multiplicative bonus
    is applied when 2+ criteria score above their respective thresholds.
    """
    if has_logo and paid_enabled:
        weights = {
            "textual": 0.30,
            "nice_class": 0.10,
            "vienna": 0.10 if has_vienna else 0,
            "visual": 0.25,
            "colorimetric": 0.15,
        }
    elif has_logo:
        weights = {
            "textual": 0.40,
            "nice_class": 0.15,
            "vienna": 0.10 if has_vienna else 0,
            "visual": 0,
            "colorimetric": 0.30,
        }
    else:
        weights = {
            "textual": 0.60,
            "nice_class": 0.30,
            "vienna": 0.10 if has_vienna else 0,
            "visual": 0,
            "colorimetric": 0,
        }

    # Normalize weights to sum to 1.0
    total_weight = sum(weights.values())
    if total_weight > 0:
        weights = {k: v / total_weight for k, v in weights.items()}

    # Base weighted score
    individual_scores = {}
    total = 0
    for key, weight in weights.items():
        result = scores.get(key, {})
        score = result.get("score", 0) if isinstance(result, dict) else 0
        individual_scores[key] = score
        total += score * weight

    # Dynamic multi-match bonus
    match_thresholds = {
        "textual": 40,
        "nice_class": 30,
        "vienna": 20,
        "visual": 30,
        "colorimetric": 30,
    }

    matching_criteria = sum(
        1 for key, threshold in match_thresholds.items()
        if weights.get(key, 0) > 0 and individual_scores.get(key, 0) >= threshold
    )

    # Bonus: 2 criteria match → +10%, 3 → +20%, 4+ → +30%
    if matching_criteria >= 2:
        bonus_pct = min((matching_criteria - 1) * 0.10, 0.30)
        total = total * (1 + bonus_pct)

    return round(min(total, 100), 1)


def display_results(all_results: list[dict]):
    """Display results using Rich tables."""
    # Filter to alerts only
    alerts = [r for r in all_results if r["composite_score"] >= ALERT_THRESHOLD]
    alerts.sort(key=lambda r: r["composite_score"], reverse=True)

    console.print()
    console.print(Panel(
        f"[bold]Brand Scanner — Résultats[/bold]\n"
        f"Marques analysées : {len(all_results) // len(REFERENCE_BRANDS)}\n"
        f"Alertes (score >= {ALERT_THRESHOLD}) : {len(alerts)}",
        style="blue",
    ))

    if not alerts:
        console.print("\n[green]Aucune marque suspecte détectée.[/green]\n")
        return

    table = Table(title=f"Alertes (seuil >= {ALERT_THRESHOLD})")
    table.add_column("Score", style="bold red", justify="right", width=6)
    table.add_column("Marque candidate", style="cyan", width=25)
    table.add_column("vs Référence", style="yellow", width=12)
    table.add_column("Texte", justify="right", width=6)
    table.add_column("Nice", justify="right", width=6)
    table.add_column("Vienna", justify="right", width=6)
    table.add_column("Visuel", justify="right", width=6)
    table.add_column("Couleur", justify="right", width=6)
    table.add_column("Déposant", width=22)
    table.add_column("Date", width=10)

    for r in alerts:
        tm = r["trademark"]
        scores = r["scores"]
        table.add_row(
            f"{r['composite_score']:.0f}",
            tm["name"] or "(figuratif)",
            r["reference"],
            f"{scores.get('textual', {}).get('score', 0):.0f}",
            f"{scores.get('nice_class', {}).get('score', 0):.0f}",
            f"{scores.get('vienna', {}).get('score', 0):.0f}",
            f"{scores.get('visual', {}).get('score', 0):.0f}",
            f"{scores.get('colorimetric', {}).get('score', 0):.0f}",
            tm.get("applicant", "")[:22],
            tm.get("filing_date", "")[:10],
        )

    console.print(table)
    console.print()

    # Detail view for top alerts
    for r in alerts[:5]:
        tm = r["trademark"]
        console.print(Panel(
            f"[bold]{tm['name']}[/bold] (n° {tm['registration_number']})\n"
            f"Déposant : {tm.get('applicant', 'N/A')}\n"
            f"Classes Nice : {tm.get('nice_classes', [])}\n"
            f"Date dépôt : {tm.get('filing_date', 'N/A')}\n"
            f"\n[bold]Scores vs {r['reference']}[/bold] :\n"
            f"  Textuel     : {r['scores'].get('textual', {}).get('score', 0):.1f}/100\n"
            f"  Classes Nice: {r['scores'].get('nice_class', {}).get('score', 0):.1f}/100\n"
            f"  Vienna      : {r['scores'].get('vienna', {}).get('score', 0):.1f}/100\n"
            f"  Visuel      : {r['scores'].get('visual', {}).get('score', 0):.1f}/100\n"
            f"  Couleur     : {r['scores'].get('colorimetric', {}).get('score', 0):.1f}/100\n"
            f"  [bold]Composite   : {r['composite_score']:.1f}/100[/bold]",
            title=f"Alerte — Score {r['composite_score']:.0f}",
            style="red" if r["composite_score"] >= 70 else "yellow",
        ))


def save_report(all_results: list[dict]):
    """Save full results to JSON file."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = f"output/scan_{timestamp}.json"

    report = {
        "scan_date": datetime.now().isoformat(),
        "scan_period_days": SCAN_PERIOD_DAYS,
        "reference_brands": [r["name"] for r in REFERENCE_BRANDS],
        "alert_threshold": ALERT_THRESHOLD,
        "total_trademarks_analyzed": len(all_results) // len(REFERENCE_BRANDS),
        "alerts": [r for r in all_results if r["composite_score"] >= ALERT_THRESHOLD],
        "all_results": all_results,
    }

    # Remove raw INPI data from output to keep it readable
    for r in report["all_results"]:
        for score_data in r["scores"].values():
            if isinstance(score_data, dict) and "details" in score_data:
                details = score_data["details"]
                if isinstance(details, dict):
                    details.pop("raw_response", None)

    os.makedirs("output", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, default=str)

    console.print(f"\n[dim]Rapport JSON sauvegardé : {output_path}[/dim]")

    # Generate HTML report
    from report_html import generate_html_report
    html_path = generate_html_report(all_results, output_path.replace(".json", ".html"))
    console.print(f"[dim]Rapport HTML sauvegardé : {html_path}[/dim]")


def main():
    parser = argparse.ArgumentParser(description="Brand Scanner — Veille des marques INPI")
    parser.add_argument("--no-cache", action="store_true", help="Ignorer le cache, tout re-télécharger")
    parser.add_argument("--clear-cache", action="store_true", help="Vider le cache avant de lancer le scan")
    parser.add_argument("--days", type=int, default=None, help="Nombre de jours à scanner (override SCAN_PERIOD_DAYS)")
    args = parser.parse_args()

    scan_days = args.days or SCAN_PERIOD_DAYS

    paid_label = "[green]ON[/green]" if ENABLE_PAID_FEATURES else "[red]OFF[/red]"
    mode_label = "[yellow]DRY-RUN (données mock)[/yellow]" if DRY_RUN else "INPI"
    console.print(Panel(
        "[bold blue]Brand Scanner[/bold blue]\n"
        f"Source : {mode_label}\n"
        f"Comparaison visuelle (Claude Vision) : {paid_label}",
        style="blue",
    ))

    # Handle cache options
    if args.clear_cache:
        cache_path = Path("data/cache.db")
        if cache_path.exists():
            cache_path.unlink()
            console.print("[yellow]Cache vidé.[/yellow]")

    # Initialize components
    console.print("\n[dim]Initialisation...[/dim]")
    inpi_client = INPIClient()

    if args.no_cache:
        inpi_client.cache = None
    textual = TextualComparator()
    nice_class = NiceClassComparator()
    vienna = ViennaComparator()
    visual = VisualComparator() if ENABLE_PAID_FEATURES else None
    color = ColorComparator()

    if DRY_RUN:
        from mock_data import MOCK_TRADEMARKS
        trademarks_raw = MOCK_TRADEMARKS
        console.print(f"[yellow]Mode dry-run : {len(trademarks_raw)} marques mock chargées.[/yellow]")
    else:
        # Authenticate with INPI
        console.print("[dim]Connexion à l'API INPI...[/dim]")
        if not inpi_client.authenticate():
            console.print("[red]Erreur : impossible de se connecter à l'API INPI.[/red]")
            console.print("[dim]Vérifiez vos identifiants dans .env (INPI_USERNAME, INPI_PASSWORD)[/dim]")
            sys.exit(1)

        # Fetch recent trademarks
        filter_label = f", classes Nice {NICE_CLASS_FILTER}" if NICE_CLASS_FILTER else ""
        console.print(f"[dim]Recherche des marques déposées sur les {scan_days} derniers jours{filter_label}...[/dim]")
        trademarks_raw = inpi_client.search_recent_trademarks(
            days_back=scan_days,
            nice_classes=NICE_CLASS_FILTER,
        )

    if not trademarks_raw:
        console.print("[yellow]Aucune marque trouvée pour la période.[/yellow]")
        sys.exit(0)

    console.print(f"[green]{len(trademarks_raw)} marques trouvées.[/green]")

    # Analyze each trademark
    all_results = []
    with console.status("[bold green]Analyse en cours...") as status:
        for i, tm in enumerate(trademarks_raw):
            status.update(f"[bold green]Analyse {i + 1}/{len(trademarks_raw)} : {tm['name'] or tm['registration_number']}")

            # Enrich with Nice classes, mark type, dates from XML notice (skip in dry-run)
            if not DRY_RUN:
                tm = inpi_client.enrich_from_notice(tm)

            results = analyze_trademark(tm, inpi_client, textual, nice_class, vienna, visual, color)
            all_results.extend(results)

    # Display and save results
    display_results(all_results)
    save_report(all_results)


if __name__ == "__main__":
    main()
