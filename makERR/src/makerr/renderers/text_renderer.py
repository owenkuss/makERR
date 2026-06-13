"""Text renderer for equity research reports using box-drawing characters."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from makerr.models import EquityResearchReport

logger = logging.getLogger("makerr.report")

# ── Box-drawing helpers ───────────────────────────────────────────────────────

def _pad(text: str, width: int, align: str = "<") -> str:
    """Pad *text* to *width* characters using the given alignment (<, >, ^)."""
    return format(str(text), f"{align}{width}")


def _top_border(widths: list[int]) -> str:
    """┌─...─┬─...─┐"""
    parts = ["─" * (w + 2) for w in widths]
    return "┌" + "┬".join(parts) + "┐"


def _mid_border(widths: list[int]) -> str:
    """├─...─┼─...─┤"""
    parts = ["─" * (w + 2) for w in widths]
    return "├" + "┼".join(parts) + "┤"


def _bot_border(widths: list[int]) -> str:
    """└─...─┴─...─┘"""
    parts = ["─" * (w + 2) for w in widths]
    return "└" + "┴".join(parts) + "┘"


def _row(cells: list[str], widths: list[int], aligns: list[str] | None = None) -> str:
    """│ cell │ cell │"""
    if aligns is None:
        aligns = ["<"] * len(cells)
    parts = [f" {_pad(c, w, a)} " for c, w, a in zip(cells, widths, aligns)]
    return "│" + "│".join(parts) + "│"


def _table(headers: list[str], rows: list[list[str]], aligns: list[str] | None = None) -> list[str]:
    """Return lines for a box-drawing table."""
    all_rows = [headers] + rows
    widths = [max(len(str(r[i])) for r in all_rows) for i in range(len(headers))]
    if aligns is None:
        aligns = ["<"] * len(headers)

    lines: list[str] = []
    lines.append(_top_border(widths))
    lines.append(_row(headers, widths, aligns))
    lines.append(_mid_border(widths))
    for data_row in rows:
        lines.append(_row(data_row, widths, aligns))
    lines.append(_bot_border(widths))
    return lines


# ── TextRenderer ──────────────────────────────────────────────────────────────

class TextRenderer:
    """Renders an EquityResearchReport to a UTF-8 string with box-drawing tables."""

    def render(self, report: "EquityResearchReport") -> str:
        """Return the report as a formatted UTF-8 string.

        The caller is responsible for writing the string to a file or display.

        Args:
            report: The assembled EquityResearchReport to render.

        Returns:
            A UTF-8 string representation of the report.
        """
        logger.info("Rendering text report for sector '%s'", report.sector)

        lines: list[str] = []

        self._build_header(lines, report)
        self._build_executive_summary(lines, report)

        if report.shortlist:
            for section in report.shortlist:
                self._build_stock_section(lines, section)
        else:
            self._build_empty_shortlist_note(lines, report)

        return "\n".join(lines) + "\n"

    # ── Header ────────────────────────────────────────────────────────────────

    def _build_header(self, lines: list[str], report: "EquityResearchReport") -> None:
        title = f"EQUITY RESEARCH REPORT — {report.sector}"
        lines.append(title)
        lines.append("=" * len(title))
        lines.append(f"Generated: {report.generated_at}")
        lines.append("")

    # ── Executive summary ─────────────────────────────────────────────────────

    def _build_executive_summary(self, lines: list[str], report: "EquityResearchReport") -> None:
        lines.append("EXECUTIVE SUMMARY")
        lines.append("-" * 17)
        lines.append("")

        if not report.shortlist:
            lines.append("No stocks met the IRR threshold of 12%.")
            lines.append("")
            return

        headers = ["Rank", "Ticker", "Company", "IRR (%)", "DCF Fair Value"]
        aligns = ["^", "<", "<", ">", ">"]
        rows = []
        for rank, section in enumerate(report.shortlist, start=1):
            r = section.result
            rows.append([
                str(rank),
                r.ticker,
                r.company_name,
                f"{r.irr * 100:.1f}%",
                f"${r.dcf_fair_value:,.2f}",
            ])

        for line in _table(headers, rows, aligns):
            lines.append(line)
        lines.append("")

    # ── Per-stock section ─────────────────────────────────────────────────────

    def _build_stock_section(self, lines: list[str], section) -> None:
        r = section.result

        lines.append("─" * 60)
        lines.append(f"{r.company_name} ({r.ticker})")
        lines.append("─" * 60)
        lines.append(f"  Sector:        {r.sector}")
        lines.append(f"  Current Price: ${r.current_price:,.2f}")
        lines.append(f"  IRR:           {r.irr * 100:.1f}%")
        lines.append(f"  DCF Fair Value: ${r.dcf_fair_value:,.2f}")
        lines.append("")

        # FCF projections table
        lines.append("FCF Projections")
        fcf_headers = [f"Year {i + 1}" for i in range(len(r.fcf_projections))]
        fcf_values = [f"{v:,.1f}" for v in r.fcf_projections]
        for line in _table(fcf_headers, [fcf_values], [">" for _ in fcf_headers]):
            lines.append(line)
        lines.append("")

        # Key assumptions table
        if section.key_assumptions:
            lines.append("Key Assumptions")
            assump_rows = [[name, f"{value:.4f}"] for name, value in section.key_assumptions.items()]
            for line in _table(["Assumption", "Value"], assump_rows, ["<", ">"]):
                lines.append(line)
            lines.append("")

    # ── Empty shortlist note ──────────────────────────────────────────────────

    def _build_empty_shortlist_note(self, lines: list[str], report: "EquityResearchReport") -> None:
        if report.all_candidate_irrs:
            lines.append("Candidate IRR Summary")
            lines.append("-" * 21)
            rows = [[ticker, f"{irr * 100:.1f}%"] for ticker, irr in report.all_candidate_irrs]
            for line in _table(["Ticker", "IRR (%)"], rows, ["<", ">"]):
                lines.append(line)
            lines.append("")
