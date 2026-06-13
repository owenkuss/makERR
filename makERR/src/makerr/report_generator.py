"""Report generator — assembles EquityResearchReport and dispatches to a renderer."""

from __future__ import annotations

import logging
from datetime import datetime

from makerr.models import (
    DCFResult,
    EquityResearchReport,
    OutputFormat,
    ReportOutput,
    StockReportSection,
)
from makerr.renderers.pdf_renderer import PDFRenderer
from makerr.renderers.text_renderer import TextRenderer

logger = logging.getLogger("makerr.report")


class ReportGenerator:
    """Assembles an EquityResearchReport and dispatches to the selected renderer."""

    def generate(
        self,
        shortlist: list[DCFResult],
        candidates: list[DCFResult],
        output_format: OutputFormat,
        output_path: str | None = None,
    ) -> ReportOutput:
        """Build and render an equity research report.

        Args:
            shortlist: DCFResult objects that passed the IRR threshold (ranked desc).
            candidates: All DCFResult objects that entered the DCF stage.
            output_format: OutputFormat.PDF or OutputFormat.TEXT.
            output_path: Required when output_format is PDF; filesystem path for the file.

        Returns:
            ReportOutput with file_path set (PDF) or text_content set (TEXT).

        Raises:
            ValueError: If output_format is PDF and output_path is None.
        """
        if output_format == OutputFormat.PDF and output_path is None:
            raise ValueError("output_path required for PDF output")

        # Determine sector
        if shortlist and shortlist[0].sector:
            sector = shortlist[0].sector
        elif candidates and candidates[0].sector:
            sector = candidates[0].sector
        else:
            sector = "Unknown"

        # Build shortlist sections
        sections = [
            StockReportSection(
                result=r,
                key_assumptions={
                    "irr": r.irr,
                    "tgr": r.terminal_growth_rate,
                    "projection_years": r.projection_years,
                },
            )
            for r in shortlist
        ]

        report = EquityResearchReport(
            sector=sector,
            shortlist=sections,
            all_candidate_irrs=[(r.ticker, r.irr) for r in candidates],
            generated_at=datetime.utcnow().isoformat() + "Z",
        )

        logger.info(
            "Generating %s report for sector '%s': %d shortlisted, %d candidates",
            output_format.value,
            sector,
            len(shortlist),
            len(candidates),
        )

        if output_format == OutputFormat.PDF:
            PDFRenderer().render(report, output_path)
            return ReportOutput(format=OutputFormat.PDF, file_path=output_path)

        # TEXT
        text = TextRenderer().render(report)
        return ReportOutput(format=OutputFormat.TEXT, text_content=text)
