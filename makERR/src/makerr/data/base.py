"""Abstract DataProvider protocol for the makERR pipeline."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from makerr.models import ConsensusEstimates, StockFinancials, StockMetadata


@runtime_checkable
class DataProvider(Protocol):
    """Protocol defining the interface for financial data providers."""

    def get_sector_tickers(self, sector: str) -> list[str]: ...

    def get_stock_metadata(self, ticker: str) -> StockMetadata: ...

    def get_financials(self, ticker: str) -> StockFinancials: ...

    def get_price(self, ticker: str) -> float: ...

    def get_consensus_estimates(self, ticker: str) -> ConsensusEstimates: ...
