"""Pipeline entry point for the makERR sector equity research report.

Usage (programmatic)::

    from makerr.ui import run_pipeline
    from makerr.models import OutputFormat

    output = run_pipeline(sector="Information Technology", output_format=OutputFormat.TEXT)
    print(output.text_content)

Usage (CLI)::

    python -m makerr.ui --sector "Information Technology" --format text
    python -m makerr.ui --sector "Energy" --docx mandate.docx --format pdf --output report.pdf
"""

from __future__ import annotations

import argparse
import logging

from makerr.dcf_engine import DCFEngine
from makerr.exceptions import PipelineError
from makerr.irr_filter import filter_and_rank
from makerr.logging_config import configure_logging
from makerr.mandate_parser import MandateParser
from makerr.models import MandateCriteria, OutputFormat, ReportOutput
from makerr.report_generator import ReportGenerator
from makerr.screener import Screener

logger = logging.getLogger("makerr.ui")


def run_pipeline(
    sector: str,
    criteria: MandateCriteria | None = None,
    docx_path: str | None = None,
    output_format: OutputFormat = OutputFormat.TEXT,
    output_path: str | None = None,
    provider=None,
) -> ReportOutput:
    """Orchestrate the full sector equity research pipeline.

    Args:
        sector: GICS sector name (e.g. "Information Technology").
        criteria: Pre-built mandate criteria from UI controls. Ignored if
            *docx_path* is provided.
        docx_path: Path to a ``.docx`` mandate document. When supplied, the
            document is parsed and its values override *criteria*.
        output_format: ``OutputFormat.PDF`` or ``OutputFormat.TEXT``.
        output_path: Required when *output_format* is PDF; filesystem path for
            the generated file.
        provider: A ``DataProvider`` instance. When ``None``, a
            ``YFinanceProvider`` is used.

    Returns:
        ``ReportOutput`` with ``file_path`` set (PDF) or ``text_content`` set
        (TEXT).

    Raises:
        PipelineError: Any ``PipelineError`` subclass is re-raised with a
            user-friendly message prefix.
    """
    configure_logging()

    # ── 1. Build data provider ────────────────────────────────────────────────
    if provider is None:
        from makerr.data.yfinance_provider import YFinanceProvider
        provider = YFinanceProvider()

    # ── 2. Resolve mandate criteria ───────────────────────────────────────────
    if docx_path is not None:
        criteria = MandateParser().parse(docx_path)
        logger.info("Mandate loaded from document: %s", docx_path)
    elif criteria is None:
        criteria = MandateCriteria()
        logger.info("No mandate provided; using default MandateCriteria.")

    # ── 3. Run pipeline ───────────────────────────────────────────────────────
    try:
        logger.info("Pipeline start: sector=%s", sector)

        screener = Screener(provider)
        tickers = screener.get_universe(sector)
        logger.info("Universe retrieved: %d tickers", len(tickers))

        candidates, filter_logs = screener.apply_mandate(tickers, criteria)
        logger.info("Mandate applied: %d candidates", len(candidates))

        dcf_results = DCFEngine(provider).value_all(candidates)
        logger.info("DCF complete: %d results", len(dcf_results))

        shortlist = filter_and_rank(dcf_results)
        logger.info(
            "Pipeline end: sector=%s candidates=%d shortlist=%d",
            sector,
            len(candidates),
            len(shortlist),
        )

        return ReportGenerator().generate(shortlist, dcf_results, output_format, output_path)

    except PipelineError as exc:
        logger.error("Pipeline error: %s", exc)
        raise RuntimeError(f"Pipeline failed: {exc}") from exc


# ── CLI ───────────────────────────────────────────────────────────────────────

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="makerr",
        description="Generate a sector equity research report.",
    )
    parser.add_argument(
        "--sector",
        required=True,
        help="GICS sector name (e.g. 'Information Technology').",
    )
    parser.add_argument(
        "--docx",
        dest="docx",
        default=None,
        metavar="PATH",
        help="Path to a .docx mandate document.",
    )
    parser.add_argument(
        "--format",
        dest="format",
        choices=["pdf", "text"],
        default="text",
        help="Output format: 'pdf' or 'text' (default: text).",
    )
    parser.add_argument(
        "--output",
        dest="output",
        default=None,
        metavar="PATH",
        help="Output file path (required for PDF format).",
    )
    return parser


if __name__ == "__main__":
    args = _build_parser().parse_args()

    fmt = OutputFormat.PDF if args.format == "pdf" else OutputFormat.TEXT

    result = run_pipeline(
        sector=args.sector,
        docx_path=args.docx,
        output_format=fmt,
        output_path=args.output,
    )

    if result.text_content is not None:
        print(result.text_content)
    elif result.file_path is not None:
        print(f"Report written to: {result.file_path}")
