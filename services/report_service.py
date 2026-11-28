"""PDF farm report generation (ReportLab + matplotlib charts).

Reports are built strictly from records the farmer has saved in the
database - nothing is recomputed or invented at report time.
"""
from __future__ import annotations

import io
from datetime import datetime

from django.utils import timezone

GREEN = "#2e7d32"


def _styles():
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle("H1x", parent=ss["Title"], textColor=colors.HexColor(GREEN), fontSize=20, spaceAfter=4))
    ss.add(ParagraphStyle("H2x", parent=ss["Heading2"], textColor=colors.HexColor(GREEN), spaceBefore=10, spaceAfter=4))
    ss.add(ParagraphStyle("Small", parent=ss["BodyText"], fontSize=8, leading=10, textColor=colors.HexColor("#555555")))
    ss.add(ParagraphStyle("Body", parent=ss["BodyText"], fontSize=9.5, leading=13))
    return ss


def _table(rows, widths=None, header=True):
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle

    t = Table(rows, colWidths=widths, hAlign="LEFT")
    style = [
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c8e6c9")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f8e9")]),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(GREEN)), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
    t.setStyle(TableStyle(style))
    return t


def price_chart_png(forecast) -> bytes:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd

    hist = pd.DataFrame(forecast.history)
    fc = pd.DataFrame(forecast.forecast)
    fig, ax = plt.subplots(figsize=(7, 2.8))
    if not hist.empty:
        ax.plot(pd.to_datetime(hist["week"]), hist["price"], color=GREEN, lw=1.5, label="Actual (AGMARKNET)")
    if not fc.empty:
        x = pd.to_datetime(fc["week"])
        ax.plot(x, fc["price"], color="#8d6e63", lw=1.5, ls="--", marker="o", ms=3, label="Predicted")
        ax.fill_between(x, fc["lower"], fc["upper"], color="#d7ccc8", alpha=0.6, label="80% range")
    ax.set_ylabel("Rs / quintal")
    ax.set_title(f"{forecast.commodity} - {forecast.market}", fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7)
    fig.autofmt_xdate()
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=140)
    plt.close(fig)
    return buf.getvalue()


def build_report(user, crop=None, disease=None, price=None, fertilizer=None, irrigation=None, weather=None) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer

    ss = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.5 * cm,
                            bottomMargin=1.5 * cm, title="Agri Veer Farm Report", author="Agri Veer")
    P = lambda t, s="Body": Paragraph(t, ss[s])  # noqa: E731
    now = timezone.localtime()
    els = [P("Agri Veer – Farm Advisory Report", "H1x"),
           P(f"Generated on {now:%d %B %Y, %H:%M} ({now.tzname()})", "Small"), Spacer(1, 8)]

    prof = getattr(user, "profile", None)
    rows = [["Farmer", user.full_name or "-"], ["Email", user.email]]
    if prof:
        rows += [["Phone", prof.phone or "-"], ["Location", prof.location_name or "-"],
                 ["Land area", f"{prof.land_area_acres} acres" if prof.land_area_acres else "-"],
                 ["Soil type", prof.get_soil_type_display() or "-"], ["Preferred crops", prof.preferred_crops or "-"]]
    els += [P("Farmer details", "H2x"), _table(rows, [4 * cm, 12 * cm], header=False)]

    def when(obj):
        return timezone.localtime(obj.created_at).strftime("%d %b %Y %H:%M")

    if crop:
        els += [P("Crop recommendation", "H2x"),
                P(f"Saved {when(crop)} · Model: {crop.model_name} (v{crop.model_version})", "Small"),
                _table([["N", "P", "K", "pH", "Temp (°C)", "Humidity (%)", "Rainfall (mm)"],
                        [f"{crop.nitrogen:g}", f"{crop.phosphorus:g}", f"{crop.potassium:g}", f"{crop.ph:g}",
                         f"{crop.temperature:g}", f"{crop.humidity:g}", f"{crop.rainfall:g}"]]),
                Spacer(1, 4),
                P(f"<b>Recommended crop:</b> {crop.recommended_crop.title()} "
                  f"(model probability {crop.confidence:.0%})"),
                P("<b>Alternatives:</b> " + (", ".join(f"{a['crop'].title()} ({a['probability']:.0%})" for a in crop.alternatives) or "none")),
                P(crop.explanation.get("narrative", ""))]
    if disease:
        els += [P("Plant disease analysis", "H2x"), P(f"Saved {when(disease)}", "Small")]
        try:
            disease.image.open("rb")
            els.append(Image(io.BytesIO(disease.image.read()), width=4 * cm, height=4 * cm, kind="proportional"))
            disease.image.close()
        except Exception:
            pass
        els.append(P(f"<b>Prediction:</b> {disease.display_name} (confidence {disease.confidence:.0%})"
                     + (" – <i>low confidence, verify with an expert</i>" if disease.is_uncertain else "")))
        from services.disease_service import knowledge

        info = knowledge().get(disease.predicted_class, {})
        for title, key in [("Symptoms", "symptoms"), ("Prevention", "prevention"), ("Management", "management")]:
            if info.get(key):
                els.append(P(f"<b>{title}:</b> " + " ".join(f"• {x}" for x in info[key])))
    if price:
        els += [P("Market price forecast", "H2x"),
                P(f"Saved {when(price)} · Model: {price.model_name} · Last actual data: week of {price.last_actual_date}", "Small"),
                Image(io.BytesIO(price_chart_png(price)), width=16.5 * cm, height=6.6 * cm),
                P(f"<b>Last actual price:</b> Rs {price.last_actual_price:,.0f}/quintal · <b>Predicted after "
                  f"{price.horizon_weeks} week(s):</b> Rs {price.predicted_price:,.0f}/quintal · <b>Trend:</b> "
                  f"{price.trend} ({price.trend_pct:+.1f}%)"),
                _table([["Week", "Predicted (Rs/q)", "80% range"]] +
                       [[f["week"], f"{f['price']:,.0f}", f"{f['lower']:,.0f} – {f['upper']:,.0f}"] for f in price.forecast])]
    if fertilizer:
        r = fertilizer.result
        els += [P("Fertilizer assessment", "H2x"), P(f"Saved {when(fertilizer)}", "Small"), P(r.get("summary", "")),
                _table([["Nutrient", "Soil value", "Status", "Crop demand", "Need"]] +
                       [[a["nutrient"].title(), f"{a['value']:g} {a['unit']}", a["status"], a["crop_demand"], a["need"]]
                        for a in r.get("nutrient_assessment", [])]),
                P("<b>Fertilizer categories:</b> " + "; ".join(
                    f"{c['category']} ({c['priority']})" for c in r.get("fertilizer_categories", []))),
                P("<b>Soil improvement:</b> " + " ".join(r.get("soil_improvement", [])))]
    if irrigation:
        r = irrigation.result
        w = r.get("water_requirement", {})
        els += [P("Irrigation advice", "H2x"), P(f"Saved {when(irrigation)}", "Small"),
                P(f"<b>Priority:</b> {irrigation.priority.upper()} – {r.get('recommendation', '')}"),
                P(f"Net irrigation ≈ {w.get('net_irrigation_mm', 0)} mm "
                  f"(≈ {w.get('litres_per_acre_net', 0):,} litres/acre); ETc ≈ {w.get('etc_mm_per_day')} mm/day."),
                P(" ".join(r.get("explanation", [])))]
    if weather:
        c = weather.current
        els += [P("Weather snapshot (Open-Meteo)", "H2x"),
                P(f"Fetched {timezone.localtime(weather.fetched_at):%d %b %Y %H:%M} for "
                  f"{weather.location_name or f'{weather.latitude}, {weather.longitude}'}", "Small"),
                P(f"Temperature {c.get('temperature_c')} °C, humidity {c.get('humidity_pct')}%, wind {c.get('wind_kmh')} km/h, "
                  f"{c.get('description', '')}.")]
        if weather.alerts:
            els.append(P("<b>Alerts:</b> " + " ".join(f"• {a['message']}" for a in weather.alerts)))

    if not any([crop, disease, price, fertilizer, irrigation, weather]):
        els.append(P("No saved analyses were selected for this report."))

    els += [Spacer(1, 12), P("Important disclaimers", "H2x"),
            P("• All AI and rule-based outputs in this report are advisory and must be verified by a qualified "
              "agricultural expert (e.g. your local KVK) before acting on them.", "Small"),
            P("• Price forecasts are statistical estimates from historical AGMARKNET data and are not a guarantee of "
              "future prices.", "Small"),
            P("• No fertilizer or pesticide doses are provided; follow your Soil Health Card and product labels.", "Small"),
            P("• Weather data is provided by Open-Meteo and reflects the forecast at the time it was fetched.", "Small")]
    doc.build(els)
    return buf.getvalue()


def default_title(now: datetime | None = None) -> str:
    now = now or timezone.localtime()
    return f"Farm report {now:%d %b %Y %H:%M}"
