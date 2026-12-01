"""Generate data/business/price-list.pdf (the clinic's printable price list).

Kept as code so the PDF is reproducible and its prices stay in sync with the docs.
Usage: python scripts/build_price_list.py   (needs: pip install reportlab)
"""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).resolve().parent.parent / "data" / "business" / "price-list.pdf"

PRICES = [
    ("Check-up and professional cleaning (X-rays included)", "$90"),
    ("Children's check-up (under 12)", "$60"),
    ("Fissure sealant (per tooth)", "$35"),
    ("Tooth-coloured filling (per tooth)", "from $120"),
    ("Deep cleaning (per quarter of the mouth)", "$160"),
    ("In-clinic teeth whitening", "$250"),
    ("Take-home whitening kit", "$180"),
    ("Simple extraction", "$110"),
    ("Surgical or wisdom tooth extraction", "from $250"),
    ("Root canal treatment, front tooth", "from $450"),
    ("Root canal treatment, back (molar) tooth", "from $650"),
    ("Porcelain crown", "$700"),
    ("Bridge (three-unit)", "from $1,600"),
    ("Emergency consultation", "$75"),
    ("Late cancellation or missed appointment", "$30"),
]


def build(path: Path = OUT) -> Path:
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=A4, title="Bright Smile Dental Price List")
    table = Table([("Treatment", "Price"), *PRICES], colWidths=[360, 110])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f766e")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f4")]),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5d3")),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    doc.build(
        [
            Paragraph("Bright Smile Dental: Price List 2026", styles["Title"]),
            Paragraph(
                "Prices are per treatment and may vary after examination; you always receive a "
                "written estimate before treatment over $200. Payment plans are available for "
                "treatment of $500 or more.",
                styles["BodyText"],
            ),
            Spacer(1, 12),
            table,
            Spacer(1, 12),
            Paragraph(
                "Bright Smile Dental is a fictional clinic created for a software demo.",
                styles["Italic"],
            ),
        ]
    )
    return path


if __name__ == "__main__":
    print(f"Wrote {build()}")
