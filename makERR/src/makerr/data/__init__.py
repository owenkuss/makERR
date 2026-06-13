"""Data provider package for the makERR pipeline."""

from makerr.data.base import DataProvider
from makerr.data.yfinance_provider import YFinanceProvider

__all__ = [
    "DataProvider",
    "YFinanceProvider",
]
