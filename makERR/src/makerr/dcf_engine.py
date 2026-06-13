"""DCF Engine for computing IRR and fair value per stock."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from scipy.optimize import brentq

from makerr.data.base import DataProvider
from makerr.exceptions import DataUnavailableError, DCFDataError
from makerr.models import DCFResult

if TYPE_CHECKING:
    pass

# Discount rate used to compute DCF fair value (IRR threshold)
IRR_THRESHOLD = 0.12


class DCFEngine:
    """Runs a mini DCF model per stock and solves for IRR."""

    def __init__(self, provider: DataProvider) -> None:
        self._provider = provider
        self._log = logging.getLogger("makerr.dcf")

    def value(self, ticker: str) -> DCFResult:
        """Compute DCF valuation for a single ticker.

        Raises:
            DCFDataError: if required data is missing or IRR cannot be solved.
        """
        # Fetch consensus estimates
        try:
            estimates = self._provider.get_consensus_estimates(ticker)
        except DataUnavailableError:
            raise DCFDataError(ticker, ["consensus_estimates"])

        tgr = estimates.terminal_growth_rate
        current_price = estimates.current_price

        # Validate current price
        if current_price <= 0:
            raise DCFDataError(ticker, ["current_price"])

        # Convert total FCF (raw USD) to per-share FCF using shares outstanding
        # so the DCF is on the same scale as current_price (USD per share).
        try:
            import yfinance as yf
            info = yf.Ticker(ticker).info
            shares = info.get("sharesOutstanding") or info.get("impliedSharesOutstanding")
            if not shares or shares <= 0:
                raise ValueError("no shares")
            fcf = [v / shares for v in estimates.fcf_projections]
        except Exception as e:
            self._log.warning("Could not convert FCF to per-share for %s: %s", ticker, e)
            fcf = estimates.fcf_projections

        # Validate FCF projections
        if len(fcf) < 5:
            raise DCFDataError(ticker, ["fcf_projections"])

        n = len(fcf)

        def npv(r: float) -> float:
            """Net present value at discount rate r minus current price."""
            pv_fcfs = sum(fcf[i] / (1 + r) ** (i + 1) for i in range(n))
            tv = fcf[-1] * (1 + tgr) / (r - tgr)
            pv_tv = tv / (1 + r) ** n
            return pv_fcfs + pv_tv - current_price

        # Solve for IRR using Brent's method
        try:
            irr = brentq(npv, tgr + 1e-6, 5.0)
        except ValueError:
            # Log the NPV at bounds to help diagnose
            self._log.warning(
                "IRR solve failed for %s: npv(%.4f)=%.4f, npv(5.0)=%.4f, "
                "fcf[0]=%.4f, price=%.4f",
                ticker, tgr + 1e-6, npv(tgr + 1e-6), npv(5.0), fcf[0], current_price
            )
            raise DCFDataError(ticker, ["irr_solve"])

        # Compute DCF fair value at IRR_THRESHOLD (0.12)
        tv_at_threshold = fcf[-1] * (1 + tgr) / (IRR_THRESHOLD - tgr)
        dcf_fair_value = (
            sum(fcf[i] / (1 + IRR_THRESHOLD) ** (i + 1) for i in range(n))
            + tv_at_threshold / (1 + IRR_THRESHOLD) ** n
        )

        # Fetch company metadata (best-effort)
        company_name = ticker
        sector = ""
        try:
            metadata = self._provider.get_stock_metadata(ticker)
            company_name = metadata.company_name
            sector = metadata.sector
        except Exception:
            self._log.warning(
                "Could not fetch metadata for %s; using ticker as company name", ticker
            )

        return DCFResult(
            ticker=ticker,
            company_name=company_name,
            sector=sector,
            current_price=current_price,
            irr=irr,
            dcf_fair_value=dcf_fair_value,
            fcf_projections=fcf,
            terminal_growth_rate=tgr,
            projection_years=n,
        )

    def value_all(self, tickers: list[str]) -> list[DCFResult]:
        """Compute DCF valuations for all tickers, skipping failures.

        Stocks that raise DCFDataError are logged and skipped.
        Returns a list of successful DCFResult objects.
        """
        results: list[DCFResult] = []
        for ticker in tickers:
            try:
                results.append(self.value(ticker))
            except DCFDataError as exc:
                self._log.warning(
                    "Skipping %s — DCF data incomplete. Missing fields: %s",
                    ticker,
                    exc.missing_fields,
                )
        return results
