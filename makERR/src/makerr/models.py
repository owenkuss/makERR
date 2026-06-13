"""Data models for the sector equity research report pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


# ── Output Format ─────────────────────────────────────────────────────────────

class OutputFormat(Enum):
    PDF = "pdf"
    TEXT = "text"


# ── Mandate ───────────────────────────────────────────────────────────────────

@dataclass
class MandateCriteria:
    # Quantitative (None = unconstrained)
    min_market_cap_bn: Optional[float] = 1.0
    max_market_cap_bn: Optional[float] = 75.0
    min_ebitda_margin: Optional[float] = 0.0
    max_ev_revenue: Optional[float] = 6.0
    max_debt_ebitda: Optional[float] = 5.0
    min_interest_coverage: Optional[float] = 1.2
    min_revenue_cagr_2y: Optional[float] = 0.0
    min_history_years: Optional[int] = 5
    max_customer_concentration: Optional[float] = 0.30
    min_us_revenue_pct: Optional[float] = 0.50
    # Qualitative
    require_nyse_nasdaq: Optional[bool] = True
    exclude_reits: Optional[bool] = True
    require_fraud_check: Optional[bool] = True


# ── Stock ─────────────────────────────────────────────────────────────────────

@dataclass
class StockMetadata:
    ticker: str
    company_name: str
    sector: str
    exchange: str           # "NYSE" | "NASDAQ" | other
    is_reit: bool
    market_cap_bn: float    # USD billions


@dataclass
class StockFinancials:
    ticker: str
    ebitda_margin: float
    ev_revenue: float
    debt_ebitda: float
    interest_coverage: float
    revenue_cagr_2y: float
    history_years: int
    max_customer_concentration: Optional[float]  # None = data unavailable, skip criterion
    us_revenue_pct: Optional[float]              # None = data unavailable, skip criterion
    fraud_flags: list[str]  # empty = clean


@dataclass
class ConsensusEstimates:
    ticker: str
    fcf_projections: list[float]    # at least 5 years, USD millions
    terminal_growth_rate: float     # e.g. 0.025
    current_price: float            # USD


# ── DCF ───────────────────────────────────────────────────────────────────────

@dataclass
class DCFResult:
    ticker: str
    company_name: str
    sector: str
    current_price: float
    irr: float                      # e.g. 0.15 = 15%
    dcf_fair_value: float           # implied price at IRR threshold
    fcf_projections: list[float]
    terminal_growth_rate: float
    projection_years: int


# ── Report ────────────────────────────────────────────────────────────────────

@dataclass
class StockReportSection:
    result: DCFResult
    key_assumptions: dict[str, float]   # e.g. {"wacc": 0.10, "tgr": 0.025}


@dataclass
class EquityResearchReport:
    sector: str
    shortlist: list[StockReportSection]             # ranked by IRR desc
    all_candidate_irrs: list[tuple[str, float]]     # (ticker, irr) for summary table
    generated_at: str                               # ISO-8601 timestamp


@dataclass
class ReportOutput:
    format: OutputFormat
    file_path: Optional[str] = None     # set for PDF
    text_content: Optional[str] = None  # set for TEXT


# ── Logging ───────────────────────────────────────────────────────────────────

@dataclass
class FilterLog:
    ticker: str
    criterion: str
    reason: str     # "missing_data" | "failed_filter"
