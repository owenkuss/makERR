"""Yahoo Finance data provider for the makERR pipeline.

``YFinanceProvider`` wraps ``yfinance.Ticker`` and satisfies the
``DataProvider`` protocol.  It is used as the fallback when Bloomberg is
unavailable.

Field mapping from Bloomberg field names to yfinance equivalents:

    CUR_MKT_CAP        → info['marketCap']  (divided by 1e9 for billions)
    EBITDA_MARGIN      → computed from financials (EBITDA / Revenue)
    EV_TO_T12M_SALES   → computed from info['enterpriseValue'] / TTM revenue
    TOT_DEBT_TO_EBITDA → computed from balance_sheet + financials
    PX_LAST            → info['currentPrice']
    FCF projections    → extrapolated from trailing 3-year historical FCF CAGR

Limitations
-----------
* ``get_sector_tickers`` fetches the S&P 500 constituent list from Wikipedia
  and filters by GICS sector.  It requires an internet connection and only
  covers S&P 500 stocks.
* Forward consensus FCF estimates are unavailable; projections are
  extrapolated from the trailing 3-year historical FCF CAGR.  A WARNING
  is logged whenever extrapolated projections are returned.
"""

from __future__ import annotations

import logging
from typing import Any

import yfinance as yf

from makerr.exceptions import DataUnavailableError
from makerr.models import ConsensusEstimates, StockFinancials, StockMetadata

logger = logging.getLogger("makerr.data.yfinance")

# Number of historical years used to compute the FCF CAGR for projection.
_FCF_HISTORY_YEARS = 3
# Number of years to project FCF forward.
_FCF_PROJECTION_YEARS = 5
# Default terminal growth rate when none is available from the provider.
_DEFAULT_TGR = 0.025


class YFinanceProvider:
    """Fallback ``DataProvider`` backed by ``yfinance``."""

    # ── DataProvider protocol ─────────────────────────────────────────────────

    def get_sector_tickers(self, sector: str) -> list[str]:
        """Return S&P 500 tickers for *sector* via the Wikipedia constituent table.

        Reads https://en.wikipedia.org/wiki/List_of_S%26P_500_companies,
        filters by the GICS Sector column, and returns matching tickers.
        Raises ``DataUnavailableError`` if the page cannot be fetched or the
        sector is not found.
        """
        import io
        import pandas as pd
        import requests

        logger.info("get_sector_tickers sector=%r (Wikipedia S&P 500)", sector)
        try:
            resp = requests.get(
                "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
                headers={"User-Agent": "Mozilla/5.0 (compatible; makERR/1.0)"},
                timeout=15,
            )
            resp.raise_for_status()
            tables = pd.read_html(io.StringIO(resp.text), attrs={"id": "constituents"})
            df = tables[0]
        except Exception as exc:
            logger.error("Failed to fetch S&P 500 Wikipedia table: %s", exc)
            raise DataUnavailableError(sector, "sector_tickers") from exc

        # Column names vary slightly; normalise
        col_map = {c.lower(): c for c in df.columns}
        sector_col = col_map.get("gics sector") or col_map.get("sector")
        ticker_col = col_map.get("symbol") or col_map.get("ticker")

        if sector_col is None or ticker_col is None:
            logger.error("Unexpected Wikipedia table columns: %s", list(df.columns))
            raise DataUnavailableError(sector, "sector_tickers")

        filtered = df[df[sector_col].str.strip() == sector.strip()]
        tickers = filtered[ticker_col].str.replace(".", "-", regex=False).tolist()

        if not tickers:
            logger.warning("No tickers found for sector=%r in S&P 500", sector)
            raise DataUnavailableError(sector, "sector_tickers")

        logger.info("Found %d tickers for sector=%r", len(tickers), sector)
        return tickers

    def get_stock_metadata(self, ticker: str) -> StockMetadata:
        """Fetch stock metadata from yfinance ``info`` dict."""
        logger.info("get_stock_metadata ticker=%s", ticker)
        info = self._get_info(ticker)

        company_name = info.get("longName") or info.get("shortName") or ticker
        sector = self._require(ticker, "sector", info.get("sector"))
        exchange = self._require(ticker, "exchange", info.get("exchange"))
        market_cap_raw = self._require(ticker, "CUR_MKT_CAP", info.get("marketCap"))
        quote_type = (info.get("quoteType") or "").upper()
        fund_family = (info.get("fundFamily") or "").upper()
        is_reit = "REIT" in quote_type or "REIT" in fund_family

        logger.debug(
            "get_stock_metadata ticker=%s company=%r sector=%r exchange=%r "
            "market_cap_bn=%.3f is_reit=%s",
            ticker, company_name, sector, exchange,
            float(market_cap_raw) / 1e9, is_reit,
        )
        return StockMetadata(
            ticker=ticker,
            company_name=str(company_name),
            sector=str(sector),
            exchange=str(exchange),
            is_reit=is_reit,
            market_cap_bn=float(market_cap_raw) / 1e9,
        )

    def get_financials(self, ticker: str) -> StockFinancials:
        """Compute financial metrics from yfinance data frames."""
        logger.info("get_financials ticker=%s", ticker)
        t = yf.Ticker(ticker)
        info = self._get_info(ticker)

        # ── EBITDA margin ─────────────────────────────────────────────────────
        ebitda_margin = self._compute_ebitda_margin(ticker, t)

        # ── EV / TTM Revenue ──────────────────────────────────────────────────
        ev_revenue = self._compute_ev_revenue(ticker, t, info)

        # ── Total Debt / EBITDA ───────────────────────────────────────────────
        debt_ebitda = self._compute_debt_ebitda(ticker, t)

        # ── Interest coverage: (EBITDA - Capex) / Interest ───────────────────
        interest_coverage = self._compute_interest_coverage(ticker, t)

        # ── Revenue 2-year CAGR ───────────────────────────────────────────────
        revenue_cagr_2y = self._compute_revenue_cagr_2y(ticker, t)

        # Derive history_years from number of annual periods available
        try:
            history_years = len(t.financials.columns)
        except Exception:
            history_years = 0

        logger.debug(
            "get_financials ticker=%s ebitda_margin=%.4f ev_revenue=%.4f "
            "debt_ebitda=%.4f interest_coverage=%.4f revenue_cagr_2y=%.4f "
            "history_years=%d",
            ticker, ebitda_margin, ev_revenue, debt_ebitda,
            interest_coverage, revenue_cagr_2y, history_years,
        )
        return StockFinancials(
            ticker=ticker,
            ebitda_margin=ebitda_margin,
            ev_revenue=ev_revenue,
            debt_ebitda=debt_ebitda,
            interest_coverage=interest_coverage,
            revenue_cagr_2y=revenue_cagr_2y,
            history_years=history_years,
            max_customer_concentration=None,  # not available from yfinance
            us_revenue_pct=None,              # not available from yfinance
            fraud_flags=[],
        )

    def get_price(self, ticker: str) -> float:
        """Return the last traded price from ``info['currentPrice']``."""
        logger.info("get_price ticker=%s", ticker)
        info = self._get_info(ticker)
        price = self._require(ticker, "PX_LAST", info.get("currentPrice"))
        logger.debug("get_price ticker=%s price=%.4f", ticker, float(price))
        return float(price)

    def get_consensus_estimates(self, ticker: str) -> ConsensusEstimates:
        """Return FCF projections extrapolated from trailing 3-year historical CAGR.

        Yahoo Finance does not provide forward consensus FCF estimates.
        Projections are computed by:
          1. Fetching the trailing ``_FCF_HISTORY_YEARS`` years of Free Cash Flow
             from ``cashflow['Free Cash Flow']``.
          2. Computing the CAGR over that period.
          3. Projecting ``_FCF_PROJECTION_YEARS`` years forward from the most
             recent historical FCF value.

        A WARNING is always logged to make the extrapolation explicit.
        """
        logger.info("get_consensus_estimates ticker=%s", ticker)
        t = yf.Ticker(ticker)
        fcf_projections = self._extrapolate_fcf(ticker, t)
        current_price = self.get_price(ticker)

        logger.warning(
            "get_consensus_estimates ticker=%s — FCF projections are EXTRAPOLATED "
            "from trailing %d-year historical FCF CAGR (not consensus estimates). "
            "Treat with caution.",
            ticker, _FCF_HISTORY_YEARS,
        )
        return ConsensusEstimates(
            ticker=ticker,
            fcf_projections=fcf_projections,
            terminal_growth_rate=_DEFAULT_TGR,
            current_price=current_price,
        )

    # ── Private helpers ───────────────────────────────────────────────────────

    def _get_info(self, ticker: str) -> dict[str, Any]:
        """Fetch and return the yfinance ``info`` dict for *ticker*."""
        logger.debug("Fetching yfinance info for ticker=%s", ticker)
        try:
            info = yf.Ticker(ticker).info
        except Exception as exc:
            logger.error("yfinance info fetch failed ticker=%s: %s", ticker, exc)
            raise DataUnavailableError(ticker, "info") from exc
        if not info:
            logger.warning("yfinance returned empty info for ticker=%s", ticker)
            raise DataUnavailableError(ticker, "info")
        return info

    def _require(self, ticker: str, field: str, value: Any) -> Any:
        """Return *value* or raise ``DataUnavailableError`` if it is ``None``."""
        if value is None:
            logger.warning(
                "Missing yfinance field ticker=%s field=%s", ticker, field
            )
            raise DataUnavailableError(ticker, field)
        return value

    # ── Financial computation helpers ─────────────────────────────────────────

    def _compute_ebitda_margin(self, ticker: str, t: yf.Ticker) -> float:
        """Compute EBITDA margin = EBITDA / Total Revenue from ``financials``."""
        try:
            fin = t.financials
        except Exception as exc:
            logger.error("yfinance financials fetch failed ticker=%s: %s", ticker, exc)
            raise DataUnavailableError(ticker, "EBITDA_MARGIN") from exc

        if fin is None or fin.empty:
            raise DataUnavailableError(ticker, "EBITDA_MARGIN")

        ebitda = self._latest_row_value(fin, ["EBITDA", "Normalized EBITDA"])
        revenue = self._latest_row_value(fin, ["Total Revenue", "Operating Revenue"])

        ebitda = self._require(ticker, "EBITDA", ebitda)
        revenue = self._require(ticker, "Total Revenue", revenue)

        if float(revenue) == 0.0:
            raise DataUnavailableError(ticker, "EBITDA_MARGIN")

        return float(ebitda) / float(revenue)

    def _compute_ev_revenue(
        self, ticker: str, t: yf.Ticker, info: dict[str, Any]
    ) -> float:
        """Compute EV / TTM Revenue = enterpriseValue / TTM Total Revenue."""
        ev = self._require(ticker, "EV_TO_T12M_SALES", info.get("enterpriseValue"))

        try:
            fin = t.financials
        except Exception as exc:
            logger.error("yfinance financials fetch failed ticker=%s: %s", ticker, exc)
            raise DataUnavailableError(ticker, "EV_TO_T12M_SALES") from exc

        if fin is None or fin.empty:
            raise DataUnavailableError(ticker, "EV_TO_T12M_SALES")

        revenue = self._latest_row_value(fin, ["Total Revenue", "Operating Revenue"])
        revenue = self._require(ticker, "Total Revenue (EV/Rev)", revenue)

        if float(revenue) == 0.0:
            raise DataUnavailableError(ticker, "EV_TO_T12M_SALES")

        return float(ev) / float(revenue)

    def _compute_debt_ebitda(self, ticker: str, t: yf.Ticker) -> float:
        """Compute Total Debt / EBITDA. Returns 0.0 if the company has no debt."""
        try:
            bs = t.balance_sheet
            fin = t.financials
        except Exception as exc:
            logger.error(
                "yfinance balance_sheet/financials fetch failed ticker=%s: %s",
                ticker, exc,
            )
            raise DataUnavailableError(ticker, "TOT_DEBT_TO_EBITDA") from exc

        if fin is None or fin.empty:
            raise DataUnavailableError(ticker, "TOT_DEBT_TO_EBITDA")

        ebitda = self._latest_row_value(fin, ["EBITDA", "Normalized EBITDA"])
        ebitda = self._require(ticker, "EBITDA (debt/ebitda)", ebitda)

        if float(ebitda) == 0.0:
            raise DataUnavailableError(ticker, "TOT_DEBT_TO_EBITDA")

        # No balance sheet or no debt row → company has no debt → ratio = 0
        if bs is None or bs.empty:
            logger.debug("ticker=%s has no balance sheet; assuming zero debt", ticker)
            return 0.0

        total_debt = self._latest_row_value(
            bs, ["Total Debt", "Long Term Debt And Capital Lease Obligation",
                 "Long Term Debt", "Current Debt And Capital Lease Obligation"]
        )
        if total_debt is None:
            logger.debug("ticker=%s has no debt row; assuming zero debt", ticker)
            return 0.0

        return float(total_debt) / float(ebitda)

    def _compute_interest_coverage(self, ticker: str, t: yf.Ticker) -> float:
        """Compute interest coverage = (EBITDA - Capex) / Interest Expense.

        Returns a large value (999) if the company has no interest expense,
        indicating effectively infinite coverage (no debt service required).
        """
        try:
            fin = t.financials
            cf = t.cashflow
        except Exception as exc:
            logger.error(
                "yfinance financials/cashflow fetch failed ticker=%s: %s",
                ticker, exc,
            )
            raise DataUnavailableError(ticker, "INT_COVERAGE_RATIO") from exc

        if fin is None or fin.empty:
            raise DataUnavailableError(ticker, "INT_COVERAGE_RATIO")

        ebitda = self._latest_row_value(fin, ["EBITDA", "Normalized EBITDA"])
        ebitda = self._require(ticker, "EBITDA (coverage)", ebitda)

        # Capex: negative in cashflow statement, so abs() it
        capex: float = 0.0
        if cf is not None and not cf.empty:
            capex_raw = self._latest_row_value(cf, ["Capital Expenditure"])
            if capex_raw is not None:
                capex = abs(float(capex_raw))

        # Interest expense: try multiple row names; yfinance uses different names
        # depending on the company. Non-operating interest is most reliable.
        interest = self._latest_row_value(
            fin, [
                "Interest Expense Non Operating",
                "Interest Expense",
                "Net Non Operating Interest Income Expense",
            ]
        )

        if interest is None or float(interest) == 0.0:
            # No interest expense → company has no debt obligations → very high coverage
            logger.debug(
                "ticker=%s has no interest expense; returning max coverage", ticker
            )
            return 999.0

        interest_abs = abs(float(interest))
        return (float(ebitda) - capex) / interest_abs

    def _compute_revenue_cagr_2y(self, ticker: str, t: yf.Ticker) -> float:
        """Compute 2-year revenue CAGR from the annual financials."""
        try:
            fin = t.financials
        except Exception as exc:
            logger.error("yfinance financials fetch failed ticker=%s: %s", ticker, exc)
            raise DataUnavailableError(ticker, "SALES_2YR_CAGR") from exc

        if fin is None or fin.empty:
            raise DataUnavailableError(ticker, "SALES_2YR_CAGR")

        rev_row = None
        for label in ["Total Revenue", "Operating Revenue"]:
            if label in fin.index:
                rev_row = fin.loc[label]
                break

        if rev_row is None or len(rev_row) < 3:
            raise DataUnavailableError(ticker, "SALES_2YR_CAGR")

        # yfinance returns columns in descending date order (most recent first).
        sorted_vals = rev_row.sort_index(ascending=False)
        rev_latest = float(sorted_vals.iloc[0])
        rev_2y_ago = float(sorted_vals.iloc[2])

        if rev_2y_ago <= 0.0:
            raise DataUnavailableError(ticker, "SALES_2YR_CAGR")

        return (rev_latest / rev_2y_ago) ** (1 / 2) - 1

    def _extrapolate_fcf(self, ticker: str, t: yf.Ticker) -> list[float]:
        """Extrapolate FCF projections from trailing historical CAGR.

        Fetches ``cashflow['Free Cash Flow']``, computes the trailing
        ``_FCF_HISTORY_YEARS``-year CAGR, and projects ``_FCF_PROJECTION_YEARS``
        years forward from the most recent value.
        """
        try:
            cf = t.cashflow
        except Exception as exc:
            logger.error("yfinance cashflow fetch failed ticker=%s: %s", ticker, exc)
            raise DataUnavailableError(ticker, "fcf_projections") from exc

        if cf is None or cf.empty:
            raise DataUnavailableError(ticker, "fcf_projections")

        fcf_row = None
        for label in ["Free Cash Flow", "FreeCashFlow"]:
            if label in cf.index:
                fcf_row = cf.loc[label]
                break

        if fcf_row is None:
            raise DataUnavailableError(ticker, "fcf_projections")

        # Sort descending (most recent first) and take up to _FCF_HISTORY_YEARS + 1
        # values so we have enough to compute the CAGR.
        sorted_fcf = fcf_row.sort_index(ascending=False).dropna()
        n_needed = _FCF_HISTORY_YEARS + 1
        if len(sorted_fcf) < 2:
            raise DataUnavailableError(ticker, "fcf_projections")

        available = min(len(sorted_fcf), n_needed)
        fcf_recent = float(sorted_fcf.iloc[0])
        fcf_oldest = float(sorted_fcf.iloc[available - 1])
        years = available - 1

        if fcf_oldest <= 0.0 or fcf_recent <= 0.0:
            # Cannot compute a meaningful CAGR with non-positive FCF; use 0% growth.
            logger.warning(
                "ticker=%s has non-positive FCF in history; using 0%% growth for "
                "FCF projections.",
                ticker,
            )
            cagr = 0.0
        else:
            cagr = (fcf_recent / fcf_oldest) ** (1 / years) - 1

        logger.debug(
            "ticker=%s FCF CAGR=%.4f over %d years; projecting %d years forward",
            ticker, cagr, years, _FCF_PROJECTION_YEARS,
        )

        projections = [
            fcf_recent * (1 + cagr) ** yr
            for yr in range(1, _FCF_PROJECTION_YEARS + 1)
        ]
        return projections

    # ── Utility ───────────────────────────────────────────────────────────────

    @staticmethod
    def _latest_row_value(df: Any, labels: list[str]) -> Any:
        """Return the most recent (first column) value for the first matching row label.

        Returns ``None`` if no label is found in *df*.
        """
        for label in labels:
            if label in df.index:
                row = df.loc[label]
                # Columns are dates; take the most recent (first after sort desc).
                sorted_row = row.sort_index(ascending=False)
                val = sorted_row.iloc[0]
                # pandas may return NaN; treat as None.
                try:
                    import math
                    if math.isnan(float(val)):
                        return None
                except (TypeError, ValueError):
                    pass
                return val
        return None
