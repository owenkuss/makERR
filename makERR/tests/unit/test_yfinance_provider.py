"""Unit tests for YFinanceProvider.

Tests use unittest.mock to patch yfinance so the suite runs without a live
internet connection or the yfinance package installed in the test environment.
"""

from __future__ import annotations

import math
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from makerr.data.yfinance_provider import YFinanceProvider, _FCF_PROJECTION_YEARS
from makerr.exceptions import DataUnavailableError
from makerr.models import ConsensusEstimates, StockFinancials, StockMetadata


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_ticker_mock(
    info: dict | None = None,
    financials: pd.DataFrame | None = None,
    balance_sheet: pd.DataFrame | None = None,
    cashflow: pd.DataFrame | None = None,
) -> MagicMock:
    """Return a mock yfinance.Ticker with the supplied data frames."""
    mock = MagicMock()
    mock.info = info or {}
    mock.financials = financials if financials is not None else pd.DataFrame()
    mock.balance_sheet = balance_sheet if balance_sheet is not None else pd.DataFrame()
    mock.cashflow = cashflow if cashflow is not None else pd.DataFrame()
    return mock


def _financials_df(ebitda: float, revenue: float) -> pd.DataFrame:
    """Minimal financials DataFrame with EBITDA and Total Revenue rows."""
    import pandas as pd
    cols = pd.to_datetime(["2023-12-31", "2022-12-31", "2021-12-31"])
    return pd.DataFrame(
        {
            cols[0]: [ebitda, revenue],
            cols[1]: [ebitda * 0.9, revenue * 0.9],
            cols[2]: [ebitda * 0.8, revenue * 0.8],
        },
        index=["EBITDA", "Total Revenue"],
    )


def _cashflow_df(fcf_values: list[float]) -> pd.DataFrame:
    """Minimal cashflow DataFrame with Free Cash Flow row."""
    import pandas as pd
    cols = pd.to_datetime(
        [f"{2023 - i}-12-31" for i in range(len(fcf_values))]
    )
    return pd.DataFrame(
        {col: [val] for col, val in zip(cols, fcf_values)},
        index=["Free Cash Flow"],
    )


def _balance_sheet_df(total_debt: float) -> pd.DataFrame:
    """Minimal balance sheet DataFrame with Total Debt row."""
    import pandas as pd
    cols = pd.to_datetime(["2023-12-31", "2022-12-31"])
    return pd.DataFrame(
        {cols[0]: [total_debt], cols[1]: [total_debt * 0.9]},
        index=["Total Debt"],
    )


# ── get_sector_tickers ────────────────────────────────────────────────────────

class TestGetSectorTickers:
    def test_always_raises(self):
        provider = YFinanceProvider()
        with pytest.raises(DataUnavailableError) as exc_info:
            provider.get_sector_tickers("Technology")
        assert exc_info.value.field == "sector_tickers"
        assert exc_info.value.ticker == "Technology"

    def test_raises_for_any_sector(self):
        provider = YFinanceProvider()
        for sector in ["Energy", "Healthcare", "Financials"]:
            with pytest.raises(DataUnavailableError):
                provider.get_sector_tickers(sector)


# ── get_stock_metadata ────────────────────────────────────────────────────────

class TestGetStockMetadata:
    _GOOD_INFO = {
        "longName": "Apple Inc.",
        "sector": "Technology",
        "exchange": "NASDAQ",
        "marketCap": 3_000_000_000_000,
        "quoteType": "EQUITY",
        "fundFamily": None,
    }

    def test_returns_stock_metadata(self):
        provider = YFinanceProvider()
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(info=self._GOOD_INFO)
            result = provider.get_stock_metadata("AAPL")

        assert isinstance(result, StockMetadata)
        assert result.ticker == "AAPL"
        assert result.company_name == "Apple Inc."
        assert result.sector == "Technology"
        assert result.exchange == "NASDAQ"
        assert math.isclose(result.market_cap_bn, 3_000.0, rel_tol=1e-6)
        assert result.is_reit is False

    def test_market_cap_converted_to_billions(self):
        info = {**self._GOOD_INFO, "marketCap": 1_000_000_000}
        provider = YFinanceProvider()
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(info=info)
            result = provider.get_stock_metadata("TEST")
        assert math.isclose(result.market_cap_bn, 1.0, rel_tol=1e-6)

    def test_missing_market_cap_raises(self):
        info = {**self._GOOD_INFO, "marketCap": None}
        provider = YFinanceProvider()
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(info=info)
            with pytest.raises(DataUnavailableError) as exc_info:
                provider.get_stock_metadata("AAPL")
        assert exc_info.value.field == "CUR_MKT_CAP"

    def test_missing_sector_raises(self):
        info = {**self._GOOD_INFO, "sector": None}
        provider = YFinanceProvider()
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(info=info)
            with pytest.raises(DataUnavailableError) as exc_info:
                provider.get_stock_metadata("AAPL")
        assert exc_info.value.field == "sector"

    def test_reit_detection_via_quote_type(self):
        info = {**self._GOOD_INFO, "quoteType": "REIT"}
        provider = YFinanceProvider()
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(info=info)
            result = provider.get_stock_metadata("SPG")
        assert result.is_reit is True


# ── get_price ─────────────────────────────────────────────────────────────────

class TestGetPrice:
    def test_returns_current_price(self):
        provider = YFinanceProvider()
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(info={"currentPrice": 182.50})
            price = provider.get_price("AAPL")
        assert math.isclose(price, 182.50, rel_tol=1e-6)

    def test_missing_price_raises(self):
        provider = YFinanceProvider()
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(info={"currentPrice": None})
            with pytest.raises(DataUnavailableError) as exc_info:
                provider.get_price("AAPL")
        assert exc_info.value.field == "PX_LAST"
        assert exc_info.value.ticker == "AAPL"


# ── get_financials ────────────────────────────────────────────────────────────

class TestGetFinancials:
    def _make_full_mock(
        self,
        ebitda: float = 100.0,
        revenue: float = 500.0,
        ev: float = 2_000_000_000,
        total_debt: float = 200.0,
        interest_expense: float = -20.0,
    ) -> MagicMock:
        fin = _financials_df(ebitda, revenue)
        # Add interest expense row
        cols = fin.columns
        fin.loc["Interest Expense"] = [interest_expense, interest_expense * 0.9, interest_expense * 0.8]
        bs = _balance_sheet_df(total_debt)
        cf = _cashflow_df([80.0, 70.0, 60.0])
        info = {
            "enterpriseValue": ev,
            "currentPrice": 100.0,
        }
        return _make_ticker_mock(info=info, financials=fin, balance_sheet=bs, cashflow=cf)

    def test_returns_stock_financials(self):
        provider = YFinanceProvider()
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = self._make_full_mock(
                ebitda=100.0, revenue=500.0, ev=3_000_000_000,
                total_debt=300.0, interest_expense=-25.0,
            )
            result = provider.get_financials("MSFT")

        assert isinstance(result, StockFinancials)
        assert result.ticker == "MSFT"
        assert math.isclose(result.ebitda_margin, 100.0 / 500.0, rel_tol=1e-6)

    def test_ebitda_margin_computed_correctly(self):
        provider = YFinanceProvider()
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = self._make_full_mock(ebitda=200.0, revenue=1000.0)
            result = provider.get_financials("X")
        assert math.isclose(result.ebitda_margin, 0.20, rel_tol=1e-6)

    def test_missing_ebitda_raises(self):
        provider = YFinanceProvider()
        # financials with no EBITDA row
        cols = pd.to_datetime(["2023-12-31", "2022-12-31", "2021-12-31"])
        fin = pd.DataFrame(
            {cols[0]: [500.0], cols[1]: [450.0], cols[2]: [400.0]},
            index=["Total Revenue"],
        )
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(
                info={"enterpriseValue": 1e9, "currentPrice": 50.0},
                financials=fin,
            )
            with pytest.raises(DataUnavailableError):
                provider.get_financials("X")

    def test_empty_financials_raises(self):
        provider = YFinanceProvider()
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(
                info={"enterpriseValue": 1e9, "currentPrice": 50.0},
                financials=pd.DataFrame(),
            )
            with pytest.raises(DataUnavailableError):
                provider.get_financials("X")


# ── get_consensus_estimates ───────────────────────────────────────────────────

class TestGetConsensusEstimates:
    def test_returns_consensus_estimates(self):
        provider = YFinanceProvider()
        cf = _cashflow_df([100.0, 90.0, 80.0, 70.0])
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(
                info={"currentPrice": 150.0},
                cashflow=cf,
            )
            result = provider.get_consensus_estimates("AAPL")

        assert isinstance(result, ConsensusEstimates)
        assert result.ticker == "AAPL"
        assert len(result.fcf_projections) == _FCF_PROJECTION_YEARS
        assert math.isclose(result.current_price, 150.0, rel_tol=1e-6)

    def test_projections_grow_at_cagr(self):
        """Projections should compound at the computed CAGR from the base FCF."""
        provider = YFinanceProvider()
        # 3-year history: 100 → 121 → 146.41 (≈ 10% CAGR over 2 years from oldest to newest)
        # oldest = 100, newest = 121, years = 2 → CAGR = (121/100)^(1/2) - 1 ≈ 0.1
        cf = _cashflow_df([121.0, 110.0, 100.0])
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(
                info={"currentPrice": 50.0},
                cashflow=cf,
            )
            result = provider.get_consensus_estimates("X")

        cagr = (121.0 / 100.0) ** (1 / 2) - 1
        expected_yr1 = 121.0 * (1 + cagr) ** 1
        assert math.isclose(result.fcf_projections[0], expected_yr1, rel_tol=1e-6)

    def test_missing_fcf_raises(self):
        provider = YFinanceProvider()
        # cashflow with no Free Cash Flow row
        cols = pd.to_datetime(["2023-12-31"])
        cf = pd.DataFrame({cols[0]: [50.0]}, index=["Operating Cash Flow"])
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(
                info={"currentPrice": 50.0},
                cashflow=cf,
            )
            with pytest.raises(DataUnavailableError) as exc_info:
                provider.get_consensus_estimates("X")
        assert exc_info.value.field == "fcf_projections"

    def test_extrapolation_warning_logged(self, caplog):
        import logging
        provider = YFinanceProvider()
        cf = _cashflow_df([100.0, 90.0, 80.0])
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(
                info={"currentPrice": 50.0},
                cashflow=cf,
            )
            with caplog.at_level(logging.WARNING, logger="makerr.data.yfinance"):
                provider.get_consensus_estimates("X")

        assert any("EXTRAPOLATED" in r.message for r in caplog.records)

    def test_non_positive_fcf_uses_zero_growth(self):
        """When historical FCF is non-positive, projections should use 0% growth."""
        provider = YFinanceProvider()
        cf = _cashflow_df([-50.0, -40.0, -30.0])
        with patch("makerr.data.yfinance_provider.yf.Ticker") as mock_cls:
            mock_cls.return_value = _make_ticker_mock(
                info={"currentPrice": 50.0},
                cashflow=cf,
            )
            result = provider.get_consensus_estimates("X")

        # All projections should equal the most recent FCF (0% growth)
        assert all(
            math.isclose(p, result.fcf_projections[0], rel_tol=1e-6)
            for p in result.fcf_projections
        )
