"""Fallback data provider for the makERR pipeline.

``FallbackDataProvider`` wraps a primary provider (``BloombergProvider``) and a
fallback provider (``YFinanceProvider``).  For every ``DataProvider`` method it
calls the primary first; if the primary raises ``DataUnavailableError`` or
returns ``None``, it retries the same call against the fallback and emits a
WARNING log entry containing the ticker, the field name, and the string
"yfinance".

If both providers fail (raise ``DataUnavailableError`` or return ``None``),
``DataUnavailableError`` is re-raised so the caller can treat the stock as
having incomplete data.

Special case — ``get_sector_tickers``:
    ``YFinanceProvider`` always raises ``DataUnavailableError`` for this method
    because Yahoo Finance does not support sector-level universe queries.
    Therefore, if the primary provider fails, the error is propagated directly
    without attempting the fallback.
"""

from __future__ import annotations

import logging
from typing import Any

from makerr.data.base import DataProvider
from makerr.exceptions import DataUnavailableError
from makerr.models import ConsensusEstimates, StockFinancials, StockMetadata

logger = logging.getLogger("makerr.data.fallback")


class FallbackDataProvider:
    """``DataProvider`` that delegates to *primary* and falls back to *fallback*.

    Parameters
    ----------
    primary:
        The primary data provider (typically ``BloombergProvider``).
    fallback:
        The fallback data provider (typically ``YFinanceProvider``).
    """

    def __init__(self, primary: DataProvider, fallback: DataProvider) -> None:
        self._primary = primary
        self._fallback = fallback
        self._primary_name = type(primary).__name__
        self._fallback_name = type(fallback).__name__

    # ── Internal helper ───────────────────────────────────────────────────────

    def _with_fallback(
        self,
        ticker: str,
        field: str,
        primary_call,
        fallback_call,
    ) -> Any:
        """Call *primary_call*; on failure retry *fallback_call*.

        Emits a WARNING log when the fallback is activated.  If both calls
        fail, re-raises ``DataUnavailableError``.
        """
        try:
            result = primary_call()
            if result is not None:
                return result
            # Primary returned None — treat as unavailable and fall through.
            logger.debug(
                "Primary provider %s returned None for ticker=%s field=%s; "
                "activating fallback.",
                self._primary_name, ticker, field,
            )
        except DataUnavailableError:
            logger.debug(
                "Primary provider %s raised DataUnavailableError for "
                "ticker=%s field=%s; activating fallback.",
                self._primary_name, ticker, field,
            )

        # Log the fallback activation at WARNING level as required.
        logger.warning(
            "Fallback activated: ticker=%s field=%s primary=%s fallback=%s",
            ticker, field, self._primary_name, self._fallback_name,
        )

        try:
            result = fallback_call()
            if result is not None:
                return result
            logger.debug(
                "Fallback provider %s also returned None for ticker=%s field=%s.",
                self._fallback_name, ticker, field,
            )
        except DataUnavailableError:
            logger.debug(
                "Fallback provider %s also raised DataUnavailableError for "
                "ticker=%s field=%s.",
                self._fallback_name, ticker, field,
            )

        raise DataUnavailableError(ticker, field)

    # ── DataProvider protocol ─────────────────────────────────────────────────

    def get_sector_tickers(self, sector: str) -> list[str]:
        """Return sector tickers from the primary provider only.

        ``YFinanceProvider`` does not support sector-level universe queries, so
        there is no useful fallback.  If the primary provider fails, the error
        propagates to the caller unchanged.
        """
        logger.info("get_sector_tickers sector=%s (primary only)", sector)
        return self._primary.get_sector_tickers(sector)

    def get_stock_metadata(self, ticker: str) -> StockMetadata:
        """Return stock metadata, falling back to the secondary provider on failure."""
        logger.info("get_stock_metadata ticker=%s", ticker)
        return self._with_fallback(
            ticker=ticker,
            field="metadata",
            primary_call=lambda: self._primary.get_stock_metadata(ticker),
            fallback_call=lambda: self._fallback.get_stock_metadata(ticker),
        )

    def get_financials(self, ticker: str) -> StockFinancials:
        """Return financial metrics, falling back to the secondary provider on failure."""
        logger.info("get_financials ticker=%s", ticker)
        return self._with_fallback(
            ticker=ticker,
            field="financials",
            primary_call=lambda: self._primary.get_financials(ticker),
            fallback_call=lambda: self._fallback.get_financials(ticker),
        )

    def get_price(self, ticker: str) -> float:
        """Return the last traded price, falling back to the secondary provider on failure."""
        logger.info("get_price ticker=%s", ticker)
        result = self._with_fallback(
            ticker=ticker,
            field="PX_LAST",
            primary_call=lambda: self._primary.get_price(ticker),
            fallback_call=lambda: self._fallback.get_price(ticker),
        )
        return float(result)

    def get_consensus_estimates(self, ticker: str) -> ConsensusEstimates:
        """Return consensus estimates, falling back to the secondary provider on failure."""
        logger.info("get_consensus_estimates ticker=%s", ticker)
        return self._with_fallback(
            ticker=ticker,
            field="consensus_estimates",
            primary_call=lambda: self._primary.get_consensus_estimates(ticker),
            fallback_call=lambda: self._fallback.get_consensus_estimates(ticker),
        )
