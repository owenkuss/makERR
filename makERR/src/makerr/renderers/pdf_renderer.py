"""PDF renderer for equity research reports using reportlab."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

if TYPE_CHECKING:
    from makerr.models import EquityResearchReport

logger = logging.getLogger("makerr.report")

# ── Styles ────────────────────────────────────────────────────────────────────

_BASE = getSampleStyleSheet()

STYLE_TITLE = ParagraphStyle(
    "ReportTitle",
    parent=_BASE["Title"],
    fontSize=28,
    spaceAfter=12,
)
STYLE_SUBTITLE = ParagraphStyle(
    "ReportSubtitle",
    parent=_BASE["Normal"],
    fontSize=14,
    textColor=colors.grey,
    spaceAfter=6,
)
STYLE_H1 = ParagraphStyle(
    "H1",
    parent=_BASE["Heading1"],
    fontSize=16,
    spaceBefore=18,
    spaceAfter=8,
)
STYLE_H2 = ParagraphStyle(
    "H2",
    parent=_BASE["Heading2"],
    fontSize=13,
    spaceBefore=12,
    spaceAfter=6,
)
STYLE_BODY = ParagraphStyle(
    "Body",
    parent=_BASE["Normal"],
    fontSize=10,
    spaceAfter=4,
)

# ── Table styles ──────────────────────────────────────────────────────────────

_HEADER_BG = colors.HexColor("#1a3a5c")
_ALT_ROW_BG = colors.HexColor("#f0f4f8")

TABLE_STYLE_BASE = TableStyle([
    ("BACKGROUND", (0, 0), (-1, 0), _HEADER_BG),
    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
    ("FONTSIZE", (0, 0), (-1, 0), 10),
    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _ALT_ROW_BG]),
    ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
    ("FONTSIZE", (0, 1), (-1, -1), 9),
    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
    ("TOPPADDING", (0, 0), (-1, -1), 5),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
])


def _hr() -> HRFlowable:
    return HRFlowable(width="100%", thickness=1, color=colors.HexColor("#cccccc"), spaceAfter=8)


def _spacer(h: float = 0.4) -> Spacer:
    return Spacer(1, h * cm)


# ── PDFRenderer ───────────────────────────────────────────────────────────────

class PDFRenderer:
    """Renders an EquityResearchReport to a PDF file using reportlab.platypus."""

    def render(self, report: "EquityResearchReport", output_path: str) -> None:
        """Write the report to *output_path* as a PDF.

        Args:
            report: The assembled EquityResearchReport to render.
            output_path: Filesystem path for the output PDF file.
        """
        logger.info("Rendering PDF report for sector '%s' to '%s'", report.sector, output_path)

        doc = SimpleDocTemplate(
            output_path,
            pagesize=A4,
            leftMargin=2 * cm,
            rightMargin=2 * cm,
            topMargin=2.5 * cm,
            bottomMargin=2.5 * cm,
        )

        story: list = []
        self._build_cover(story, report)
        self._build_executive_summary(story, report)
        for section in report.shortlist:
            self._build_stock_section(story, section)

        doc.build(story)
        logger.info("PDF report written successfully")

    # ── Cover page ────────────────────────────────────────────────────────────

    def _build_cover(self, story: list, report: "EquityResearchReport") -> None:
        story.append(_spacer(4))
        story.append(Paragraph("Equity Research Report", STYLE_TITLE))
        story.append(Paragraph(report.sector, STYLE_TITLE))
        story.append(_spacer(0.6))
        story.append(_hr())
        story.append(Paragraph(f"Generated: {report.generated_at}", STYLE_SUBTITLE))
        story.append(_spacer(2))

    # ── Executive summary ─────────────────────────────────────────────────────

    def _build_executive_summary(self, story: list, report: "EquityResearchReport") -> None:
        story.append(Paragraph("Executive Summary", STYLE_H1))
        story.append(_hr())

        if not report.shortlist:
            story.append(Paragraph(
                "No stocks met the IRR threshold of 12%.",
                STYLE_BODY,
            ))
            story.append(_spacer())
            return

        # Ranked table: Rank | Ticker | Company | IRR (%) | DCF Fair Value
        header = ["Rank", "Ticker", "Company", "IRR (%)", "DCF Fair Value"]
        rows = [header]
        for rank, section in enumerate(report.shortlist, start=1):
            r = section.result
            rows.append([
                str(rank),
                r.ticker,
                r.company_name,
                f"{r.irr * 100:.1f}%",
                f"${r.dcf_fair_value:,.2f}",
            ])

        col_widths = [1.2 * cm, 2.5 * cm, 7 * cm, 2.8 * cm, 3.5 * cm]
        tbl = Table(rows, colWidths=col_widths, repeatRows=1)
        tbl.setStyle(TABLE_STYLE_BASE)
        story.append(tbl)
        story.append(_spacer())

    # ── Per-stock section ─────────────────────────────────────────────────────

    def _build_stock_section(self, story: list, section) -> None:
        r = section.result

        story.append(_hr())
        story.append(Paragraph(f"{r.company_name} ({r.ticker})", STYLE_H1))
        story.append(Paragraph(
            f"Sector: {r.sector} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"Current Price: ${r.current_price:,.2f} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"IRR: {r.irr * 100:.1f}% &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"DCF Fair Value: ${r.dcf_fair_value:,.2f}",
            STYLE_BODY,
        ))
        story.append(_spacer(0.3))

        # FCF projections table
        story.append(Paragraph("FCF Projections", STYLE_H2))
        fcf_header = ["Year"] + [f"Year {i + 1}" for i in range(len(r.fcf_projections))]
        fcf_values = ["FCF ($M)"] + [f"{v:,.1f}" for v in r.fcf_projections]
        fcf_col_widths = [2.5 * cm] + [2.5 * cm] * len(r.fcf_projections)
        fcf_tbl = Table([fcf_header, fcf_values], colWidths=fcf_col_widths, repeatRows=1)
        fcf_tbl.setStyle(TABLE_STYLE_BASE)
        story.append(fcf_tbl)
        story.append(_spacer(0.3))

        # Key assumptions table
        if section.key_assumptions:
            story.append(Paragraph("Key Assumptions", STYLE_H2))
            assump_header = ["Assumption", "Value"]
            assump_rows = [assump_header] + [
                [name, f"{value:.4f}"] for name, value in section.key_assumptions.items()
            ]
            assump_col_widths = [8 * cm, 4 * cm]
            assump_tbl = Table(assump_rows, colWidths=assump_col_widths, repeatRows=1)
            assump_tbl.setStyle(TABLE_STYLE_BASE)
            story.append(assump_tbl)

        story.append(_spacer())
