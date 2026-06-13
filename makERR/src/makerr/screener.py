"""Screener: retrieves the stock universe for a sector and applies mandate filters."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from makerr.exceptions import DataUnavailableError, EmptyResultError, InvalidSectorError
from makerr.models import FilterLog, MandateCriteria

if TYPE_CHECKING:
    from makerr.data.base import DataProvider

logger = logging.getLogger("makerr.screener")

# Standard GICS sectors
VALID_SECTORS: list[str] = [
    "Communication Services",
    "Consumer Discretionary",
    "Consumer Staples",
    "Energy",
    "Financials",
    "Health Care",
    "Industrials",
    "Information Technology",
    "Materials",
    "Real Estate",
    "Utilities",
]


class Screener:
    def __init__(self, provider: DataProvider) -> None:
        self.provider = provider

    def get_universe(self, sector: str) -> list[str]:
        """Return the list of tickers for the given sector.

        Raises InvalidSectorError if the sector is unknown or returns no tickers.
        """
        try:
            tickers = self.provider.get_sector_tickers(sector)
        except Exception as exc:
            raise InvalidSectorError(sector, VALID_SECTORS) from exc

        if not tickers:
            raise InvalidSectorError(sector, VALID_SECTORS)

        logger.info("Universe size for sector '%s': %d tickers", sector, len(tickers))
        return tickers

    def apply_mandate(
        self,
        tickers: list[str],
        criteria: MandateCriteria,
    ) -> tuple[list[str], list[FilterLog]]:
        """Filter tickers against mandate criteria.

        Returns (candidate_list, filter_logs).
        Raises EmptyResultError if no tickers pass all criteria.
        """
        candidates: list[str] = []
        filter_logs: list[FilterLog] = []

        for ticker in tickers:
            # Fetch data; exclude on DataUnavailableError
            try:
                metadata = self.provider.get_stock_metadata(ticker)
            except DataUnavailableError:
                filter_logs.append(FilterLog(ticker, "data_fetch", "missing_data"))
                logger.warning("Excluded %s: missing metadata", ticker)
                continue

            try:
                financials = self.provider.get_financials(ticker)
            except DataUnavailableError:
                filter_logs.append(FilterLog(ticker, "data_fetch", "missing_data"))
                logger.warning("Excluded %s: missing financials", ticker)
                continue

            failed = False

            # ── Quantitative criteria ─────────────────────────────────────────

            if criteria.min_market_cap_bn is not None:
                if metadata.market_cap_bn < criteria.min_market_cap_bn:
                    filter_logs.append(FilterLog(ticker, "min_market_cap_bn", "failed_filter"))
                    failed = True

            if criteria.max_market_cap_bn is not None:
                if metadata.market_cap_bn > criteria.max_market_cap_bn:
                    filter_logs.append(FilterLog(ticker, "max_market_cap_bn", "failed_filter"))
                    failed = True

            if criteria.min_ebitda_margin is not None:
                if financials.ebitda_margin <= criteria.min_ebitda_margin:
                    filter_logs.append(FilterLog(ticker, "min_ebitda_margin", "failed_filter"))
                    failed = True

            if criteria.max_ev_revenue is not None:
                if financials.ev_revenue > criteria.max_ev_revenue:
                    filter_logs.append(FilterLog(ticker, "max_ev_revenue", "failed_filter"))
                    failed = True

            if criteria.max_debt_ebitda is not None:
                if financials.debt_ebitda >= criteria.max_debt_ebitda:
                    filter_logs.append(FilterLog(ticker, "max_debt_ebitda", "failed_filter"))
                    failed = True

            if criteria.min_interest_coverage is not None:
                if financials.interest_coverage < criteria.min_interest_coverage:
                    filter_logs.append(FilterLog(ticker, "min_interest_coverage", "failed_filter"))
                    failed = True

            if criteria.min_revenue_cagr_2y is not None:
                if financials.revenue_cagr_2y < criteria.min_revenue_cagr_2y:
                    filter_logs.append(FilterLog(ticker, "min_revenue_cagr_2y", "failed_filter"))
                    failed = True

            if criteria.min_history_years is not None:
                if financials.history_years < criteria.min_history_years:
                    filter_logs.append(FilterLog(ticker, "min_history_years", "failed_filter"))
                    failed = True

            if criteria.max_customer_concentration is not None:
                if financials.max_customer_concentration is not None and \
                        financials.max_customer_concentration >= criteria.max_customer_concentration:
                    filter_logs.append(FilterLog(ticker, "max_customer_concentration", "failed_filter"))
                    failed = True

            if criteria.min_us_revenue_pct is not None:
                if financials.us_revenue_pct is not None and \
                        financials.us_revenue_pct <= criteria.min_us_revenue_pct:
                    filter_logs.append(FilterLog(ticker, "min_us_revenue_pct", "failed_filter"))
                    failed = True

            # ── Qualitative criteria ──────────────────────────────────────────

            if criteria.require_nyse_nasdaq:
                # yfinance returns exchange codes: NMS/NGM/NCM = Nasdaq, NYQ/NYS = NYSE
                exchange = metadata.exchange.upper()
                is_us_listed = exchange in ("NYSE", "NASDAQ", "NYQ", "NYS", "NMS", "NGM", "NCM")
                if not is_us_listed:
                    filter_logs.append(FilterLog(ticker, "require_nyse_nasdaq", "failed_filter"))
                    failed = True

            if criteria.exclude_reits:
                if metadata.is_reit:
                    filter_logs.append(FilterLog(ticker, "exclude_reits", "failed_filter"))
                    failed = True

            if criteria.require_fraud_check:
                if len(financials.fraud_flags) != 0:
                    filter_logs.append(FilterLog(ticker, "require_fraud_check", "failed_filter"))
                    failed = True

            if not failed:
                candidates.append(ticker)

        if not candidates:
            raise EmptyResultError(
                "No stocks passed the mandate filter. Check criteria."
            )

        logger.info(
            "Mandate applied: %d/%d tickers passed", len(candidates), len(tickers)
        )
        return candidates, filter_logs
