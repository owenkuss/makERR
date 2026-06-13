# makERR

**Make Equity Research Report** — accepts a sector as input and returns all stocks generating 12%+ IRR.

## Overview

makERR screens all publicly traded stocks in a given sector against a configurable investment mandate, runs a mini DCF valuation on each qualifying stock, and surfaces those whose Internal Rate of Return (IRR) exceeds 12%. Output is a structured equity research report in PDF or text format.

## Pipeline

```
Sector + Mandate → Screener → DCF Engine → IRR Filter (>12%) → Report (PDF/Text)
```

1. **Screener** — retrieves the stock universe for a sector and applies mandate filters
2. **DCF Engine** — projects free cash flows (≥5 years), computes terminal value, solves for IRR via `scipy.optimize.brentq`
3. **IRR Filter** — keeps only stocks with IRR > 12%, ranked descending
4. **Report Generator** — produces a PDF (`reportlab`) or formatted text report

## Data Providers

- **Yahoo Finance** (default) — via `yfinance`; sector universe is sourced from the S&P 500 Wikipedia constituent table; FCF projections are extrapolated from trailing 3-year historical CAGR
- **Bloomberg** (optional, custom integration) — pass a `BloombergProvider` (or a `FallbackDataProvider` wrapping both) via the `provider` argument to `run_pipeline()` when Bloomberg access is available

## Mandate Input

Criteria can be supplied via UI controls or by uploading a `.docx` file (parsed with `python-docx`). Document values override UI values when both are provided.

Default quantitative thresholds: market cap $1B–$75B, EBITDA margin > 0%, EV/Revenue ≤ 6x, Debt/EBITDA < 5x, interest coverage ≥ 1.2x, revenue CAGR ≥ 0%, ≥5 years history, customer concentration < 30%, US revenue > 50%.

## Installation

```bash
# Core dependencies
pip install -e .

# With dev/test dependencies
pip install -e ".[dev]"
```

### Core Dependencies

| Package | Purpose |
|---|---|
| `yfinance` | Yahoo Finance fallback data provider |
| `requests` | HTTP fetch for S&P 500 Wikipedia constituent table |
| `python-docx` | Mandate `.docx` document parsing |
| `reportlab` | PDF report generation |
| `scipy` | IRR solving via `brentq` |

## Usage

```bash
python -m makerr.ui --sector "Information Technology" --format text
python -m makerr.ui --sector "Energy" --docx mandate.docx --format pdf --output report.pdf
```

## Testing

```bash
pytest tests/           # all tests
pytest tests/unit/      # unit tests
pytest tests/property/  # property-based tests (hypothesis)
```

## Project Structure

```
src/makerr/
├── ui.py                    # pipeline entry point + CLI
├── screener.py              # universe retrieval + mandate filtering
├── dcf_engine.py            # DCF model + IRR solver (brentq)
├── irr_filter.py            # filter_and_rank pure function
├── mandate_parser.py        # .docx mandate parser
├── report_generator.py      # report assembly + renderer dispatch
├── models.py                # dataclasses and enums
├── exceptions.py            # PipelineError hierarchy
├── data/
│   ├── base.py              # DataProvider Protocol
│   ├── yfinance_provider.py # Yahoo Finance provider (default)
│   └── fallback.py          # FallbackDataProvider (optional, for Bloomberg+YFinance)
└── renderers/
    ├── pdf_renderer.py      # reportlab PDF output
    └── text_renderer.py     # box-drawing text output
```
