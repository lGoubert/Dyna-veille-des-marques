"""HTML report generator for Brand Scanner results."""

import base64
import os
from datetime import datetime
from pathlib import Path

from config import ALERT_THRESHOLD, REFERENCE_BRANDS, SCAN_PERIOD_DAYS


def _score_color(score: float) -> str:
    """Return a CSS color based on score severity."""
    if score >= 70:
        return "#dc3545"  # Red
    if score >= 50:
        return "#fd7e14"  # Orange
    if score >= 40:
        return "#ffc107"  # Yellow
    return "#28a745"  # Green


def _score_bar(score: float, width: int = 120) -> str:
    """Generate an inline SVG score bar."""
    fill_width = max(1, int(score / 100 * width))
    color = _score_color(score)
    return (
        f'<svg width="{width}" height="18" style="vertical-align:middle">'
        f'<rect width="{width}" height="18" rx="3" fill="#e9ecef"/>'
        f'<rect width="{fill_width}" height="18" rx="3" fill="{color}"/>'
        f'<text x="{width // 2}" y="13" text-anchor="middle" '
        f'font-size="11" font-family="monospace" fill="#fff" font-weight="bold">'
        f'{score:.0f}</text></svg>'
    )


def _encode_logo(path: str) -> str:
    """Encode a logo file to base64 data URI."""
    if not path or not os.path.exists(path):
        return ""
    with open(path, "rb") as f:
        data = base64.b64encode(f.read()).decode()
    ext = Path(path).suffix.lstrip(".")
    mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
    return f"data:{mime.get(ext, 'image/png')};base64,{data}"


def _ref_logo_img(ref_name: str) -> str:
    """Get the <img> tag for a reference brand logo."""
    for brand in REFERENCE_BRANDS:
        if brand["name"] == ref_name:
            uri = _encode_logo(brand.get("logo_path", ""))
            if uri:
                return f'<img src="{uri}" alt="{ref_name}" style="max-height:60px;max-width:150px;">'
    return f'<span style="color:#999">{ref_name}</span>'


def generate_html_report(all_results: list[dict], output_path: str | None = None) -> str:
    """Generate a full HTML report from scan results.

    Args:
        all_results: List of comparison result dicts from the scanner.
        output_path: If set, write the HTML file there. Otherwise auto-generate path.

    Returns:
        Path to the generated HTML file.
    """
    if not output_path:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        os.makedirs("output", exist_ok=True)
        output_path = f"output/scan_{timestamp}.html"

    alerts = [r for r in all_results if r["composite_score"] >= ALERT_THRESHOLD]
    alerts.sort(key=lambda r: r["composite_score"], reverse=True)

    total_trademarks = len(all_results) // max(len(REFERENCE_BRANDS), 1)
    scan_date = datetime.now().strftime("%d/%m/%Y %H:%M")

    html = _build_html(alerts, all_results, total_trademarks, scan_date)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    return output_path


def _build_html(alerts: list[dict], all_results: list[dict], total_trademarks: int, scan_date: str) -> str:
    """Build the complete HTML string."""
    # Summary stats
    score_distribution = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for r in all_results:
        s = r["composite_score"]
        if s >= 70:
            score_distribution["critical"] += 1
        elif s >= 50:
            score_distribution["high"] += 1
        elif s >= 40:
            score_distribution["medium"] += 1
        else:
            score_distribution["low"] += 1

    ref_names = ", ".join(b["name"] for b in REFERENCE_BRANDS)

    # Build alert cards
    alert_cards = ""
    for r in alerts:
        alert_cards += _build_alert_card(r)

    # Build summary table for all results above 0
    notable_results = [r for r in all_results if r["composite_score"] > 5]
    notable_results.sort(key=lambda r: r["composite_score"], reverse=True)
    results_table = _build_results_table(notable_results)

    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Brand Scanner — Rapport {scan_date}</title>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #f5f6fa; color: #2d3436; line-height: 1.6; }}
.container {{ max-width: 1200px; margin: 0 auto; padding: 20px; }}
header {{ background: linear-gradient(135deg, #2c3e50 0%, #3498db 100%); color: white; padding: 30px 40px; border-radius: 12px; margin-bottom: 24px; }}
header h1 {{ font-size: 28px; margin-bottom: 8px; }}
header p {{ opacity: 0.85; font-size: 14px; }}

.stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 16px; margin-bottom: 24px; }}
.stat-card {{ background: white; border-radius: 10px; padding: 20px; text-align: center; box-shadow: 0 2px 8px rgba(0,0,0,0.06); }}
.stat-card .number {{ font-size: 36px; font-weight: 700; }}
.stat-card .label {{ font-size: 13px; color: #636e72; margin-top: 4px; }}

.section-title {{ font-size: 20px; font-weight: 600; margin: 32px 0 16px; padding-bottom: 8px; border-bottom: 2px solid #dfe6e9; }}

.alert-card {{ background: white; border-radius: 10px; padding: 24px; margin-bottom: 16px; box-shadow: 0 2px 8px rgba(0,0,0,0.06); border-left: 5px solid; }}
.alert-card.critical {{ border-left-color: #dc3545; }}
.alert-card.high {{ border-left-color: #fd7e14; }}
.alert-card.medium {{ border-left-color: #ffc107; }}

.alert-header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; flex-wrap: wrap; gap: 12px; }}
.alert-header h3 {{ font-size: 18px; }}
.alert-score {{ font-size: 32px; font-weight: 700; }}

.comparison-grid {{ display: grid; grid-template-columns: 1fr auto 1fr; gap: 20px; align-items: center; margin-bottom: 16px; }}
.brand-box {{ text-align: center; padding: 16px; background: #f8f9fa; border-radius: 8px; }}
.brand-box img {{ display: block; margin: 0 auto 8px; }}
.brand-box .brand-name {{ font-weight: 600; font-size: 15px; }}
.brand-box .brand-meta {{ font-size: 12px; color: #636e72; margin-top: 4px; }}
.vs {{ font-size: 20px; font-weight: 700; color: #b2bec3; }}

.scores-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }}
.score-item {{ padding: 10px; background: #f8f9fa; border-radius: 6px; }}
.score-item .score-label {{ font-size: 11px; color: #636e72; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 4px; }}

.details-toggle {{ cursor: pointer; color: #3498db; font-size: 13px; margin-top: 8px; }}
.details-content {{ display: none; margin-top: 12px; padding: 12px; background: #f8f9fa; border-radius: 6px; font-size: 12px; font-family: monospace; white-space: pre-wrap; }}

table {{ width: 100%; border-collapse: collapse; background: white; border-radius: 10px; overflow: hidden; box-shadow: 0 2px 8px rgba(0,0,0,0.06); }}
th {{ background: #2c3e50; color: white; padding: 12px 16px; text-align: left; font-size: 13px; text-transform: uppercase; letter-spacing: 0.5px; }}
td {{ padding: 10px 16px; border-bottom: 1px solid #ecf0f1; font-size: 13px; }}
tr:hover {{ background: #f8f9fa; }}
tr:last-child td {{ border-bottom: none; }}

footer {{ text-align: center; padding: 24px; color: #b2bec3; font-size: 12px; }}
</style>
</head>
<body>
<div class="container">

<header>
    <h1>Brand Scanner</h1>
    <p>Rapport de veille des marques — {scan_date}</p>
    <p>Marques surveillees : {ref_names} | Periode : {SCAN_PERIOD_DAYS} jours | Seuil d'alerte : {ALERT_THRESHOLD}/100</p>
</header>

<div class="stats">
    <div class="stat-card">
        <div class="number">{total_trademarks}</div>
        <div class="label">Marques analysees</div>
    </div>
    <div class="stat-card">
        <div class="number" style="color:#dc3545">{len(alerts)}</div>
        <div class="label">Alertes</div>
    </div>
    <div class="stat-card">
        <div class="number" style="color:#dc3545">{score_distribution['critical']}</div>
        <div class="label">Critiques (70+)</div>
    </div>
    <div class="stat-card">
        <div class="number" style="color:#fd7e14">{score_distribution['high']}</div>
        <div class="label">Elevees (50-69)</div>
    </div>
</div>

<h2 class="section-title">Alertes ({len(alerts)})</h2>
{alert_cards if alerts else '<p style="color:#28a745;padding:20px;">Aucune marque suspecte detectee.</p>'}

<h2 class="section-title">Tous les resultats</h2>
{results_table}

<footer>
    Brand Scanner — Genere le {scan_date}
</footer>

</div>

<script>
function toggleDetails(id) {{
    const el = document.getElementById(id);
    el.style.display = el.style.display === 'block' ? 'none' : 'block';
}}
</script>
</body>
</html>"""


def _build_alert_card(result: dict) -> str:
    """Build an HTML alert card for a single result."""
    tm = result["trademark"]
    scores = result["scores"]
    composite = result["composite_score"]
    ref_name = result["reference"]

    severity = "critical" if composite >= 70 else ("high" if composite >= 50 else "medium")
    score_color = _score_color(composite)

    # Score items
    score_items = ""
    for key, label in [("textual", "Textuel"), ("nice_class", "Classes Nice"), ("vienna", "Vienna"),
                        ("visual", "Visuel"), ("colorimetric", "Couleur")]:
        s = scores.get(key, {}).get("score", 0)
        score_items += f"""
        <div class="score-item">
            <div class="score-label">{label}</div>
            {_score_bar(s)}
        </div>"""

    # Details JSON
    card_id = f"details-{tm['registration_number']}-{ref_name}".replace(" ", "-")
    details_parts = []
    for key in ["textual", "nice_class", "vienna", "visual", "colorimetric"]:
        d = scores.get(key, {}).get("details", {})
        if d and not (isinstance(d, dict) and d.get("reason")):
            details_parts.append(f"--- {key} ---\n{_format_details(d)}")
    details_text = "\n\n".join(details_parts) if details_parts else "Pas de details"

    nice_str = ", ".join(str(c) for c in tm.get("nice_classes", []))

    return f"""
    <div class="alert-card {severity}">
        <div class="alert-header">
            <h3>{tm['name'] or '(figuratif)'}</h3>
            <div class="alert-score" style="color:{score_color}">{composite:.0f}<span style="font-size:16px;color:#636e72">/100</span></div>
        </div>

        <div class="comparison-grid">
            <div class="brand-box">
                <div class="brand-name">{tm['name'] or '(figuratif)'}</div>
                <div class="brand-meta">N° {tm['registration_number']}</div>
                <div class="brand-meta">Deposant : {tm.get('applicant', 'N/A')}</div>
                <div class="brand-meta">Classes : {nice_str or 'N/A'}</div>
                <div class="brand-meta">Depot : {tm.get('filing_date', 'N/A')}</div>
            </div>
            <div class="vs">VS</div>
            <div class="brand-box">
                {_ref_logo_img(ref_name)}
                <div class="brand-name">{ref_name}</div>
            </div>
        </div>

        <div class="scores-grid">
            {score_items}
        </div>

        <div class="details-toggle" onclick="toggleDetails('{card_id}')">Voir les details</div>
        <div class="details-content" id="{card_id}">{details_text}</div>
    </div>
    """


def _build_results_table(results: list[dict]) -> str:
    """Build an HTML table for all results."""
    rows = ""
    for r in results[:100]:  # Cap at 100 rows
        tm = r["trademark"]
        scores = r["scores"]
        composite = r["composite_score"]
        color = _score_color(composite)

        rows += f"""
        <tr>
            <td style="font-weight:600;color:{color}">{composite:.0f}</td>
            <td>{tm['name'] or '(figuratif)'}</td>
            <td>{r['reference']}</td>
            <td>{scores.get('textual', {}).get('score', 0):.0f}</td>
            <td>{scores.get('nice_class', {}).get('score', 0):.0f}</td>
            <td>{scores.get('vienna', {}).get('score', 0):.0f}</td>
            <td>{scores.get('visual', {}).get('score', 0):.0f}</td>
            <td>{scores.get('colorimetric', {}).get('score', 0):.0f}</td>
            <td>{tm.get('applicant', '')[:25]}</td>
            <td>{tm.get('filing_date', '')[:10]}</td>
        </tr>"""

    return f"""
    <table>
        <thead>
            <tr>
                <th>Score</th>
                <th>Marque</th>
                <th>vs Ref.</th>
                <th>Texte</th>
                <th>Nice</th>
                <th>Vienna</th>
                <th>Visuel</th>
                <th>Couleur</th>
                <th>Deposant</th>
                <th>Date</th>
            </tr>
        </thead>
        <tbody>{rows}</tbody>
    </table>"""


def _format_details(details: dict, indent: int = 0) -> str:
    """Format a details dict for display."""
    lines = []
    prefix = "  " * indent
    for key, value in details.items():
        if isinstance(value, dict):
            lines.append(f"{prefix}{key}:")
            lines.append(_format_details(value, indent + 1))
        elif isinstance(value, list):
            lines.append(f"{prefix}{key}: {value}")
        else:
            lines.append(f"{prefix}{key}: {value}")
    return "\n".join(lines)
