"""MandateParser — reads a .docx mandate document and produces a MandateCriteria."""

from __future__ import annotations

import dataclasses
import re
import string
from typing import Any

import docx

from makerr.exceptions import MandateParseError
from makerr.models import MandateCriteria

# ---------------------------------------------------------------------------
# Key normalisation
# ---------------------------------------------------------------------------

_PUNCT_RE = re.compile(r"[^\w\s]")  # strip punctuation except word chars / spaces


def _normalise_key(raw: str) -> str:
    """Lowercase, strip punctuation and extra whitespace."""
    lowered = raw.lower()
    no_punct = _PUNCT_RE.sub(" ", lowered)
    return " ".join(no_punct.split())


# ---------------------------------------------------------------------------
# Alias → field mapping
# ---------------------------------------------------------------------------

# Maps normalised alias → (field_name, type_hint)
# type_hint: "float", "float_pct", "int", "bool"
# "float_pct" means the value may be expressed as a percentage (e.g. "15%") or
# a decimal (e.g. "0.15"); we normalise to a fraction.

_ALIAS_MAP: dict[str, tuple[str, str]] = {
    # market cap
    "min market cap":       ("min_market_cap_bn", "float"),
    "minimum market cap":   ("min_market_cap_bn", "float"),
    "min market cap bn":    ("min_market_cap_bn", "float"),
    "min_market_cap_bn":    ("min_market_cap_bn", "float"),
    "max market cap":       ("max_market_cap_bn", "float"),
    "maximum market cap":   ("max_market_cap_bn", "float"),
    "max market cap bn":    ("max_market_cap_bn", "float"),
    "max_market_cap_bn":    ("max_market_cap_bn", "float"),
    # ebitda margin
    "ebitda margin":        ("min_ebitda_margin", "float_pct"),
    "min ebitda margin":    ("min_ebitda_margin", "float_pct"),
    "min_ebitda_margin":    ("min_ebitda_margin", "float_pct"),
    # ev/revenue
    "ev revenue":           ("max_ev_revenue", "float"),
    "ev/revenue":           ("max_ev_revenue", "float"),
    "max ev/revenue":       ("max_ev_revenue", "float"),
    "max ev revenue":       ("max_ev_revenue", "float"),
    "max_ev_revenue":       ("max_ev_revenue", "float"),
    # debt/ebitda
    "debt ebitda":          ("max_debt_ebitda", "float"),
    "total debt/ebitda":    ("max_debt_ebitda", "float"),
    "total debt ebitda":    ("max_debt_ebitda", "float"),
    "max debt ebitda":      ("max_debt_ebitda", "float"),
    "max_debt_ebitda":      ("max_debt_ebitda", "float"),
    # interest coverage
    "interest coverage":    ("min_interest_coverage", "float"),
    "min interest coverage":("min_interest_coverage", "float"),
    "min_interest_coverage":("min_interest_coverage", "float"),
    # revenue cagr
    "revenue cagr":         ("min_revenue_cagr_2y", "float_pct"),
    "revenue cagr 2y":      ("min_revenue_cagr_2y", "float_pct"),
    "min revenue cagr 2y":  ("min_revenue_cagr_2y", "float_pct"),
    "min_revenue_cagr_2y":  ("min_revenue_cagr_2y", "float_pct"),
    # history years
    "history years":        ("min_history_years", "int"),
    "min history years":    ("min_history_years", "int"),
    "min_history_years":    ("min_history_years", "int"),
    # customer concentration
    "customer concentration":     ("max_customer_concentration", "float_pct"),
    "max customer concentration": ("max_customer_concentration", "float_pct"),
    "max_customer_concentration": ("max_customer_concentration", "float_pct"),
    # us revenue
    "us revenue":           ("min_us_revenue_pct", "float_pct"),
    "us revenue pct":       ("min_us_revenue_pct", "float_pct"),
    "min us revenue pct":   ("min_us_revenue_pct", "float_pct"),
    "min_us_revenue_pct":   ("min_us_revenue_pct", "float_pct"),
    # nyse/nasdaq
    "nyse nasdaq":          ("require_nyse_nasdaq", "bool"),
    "require nyse nasdaq":  ("require_nyse_nasdaq", "bool"),
    "require_nyse_nasdaq":  ("require_nyse_nasdaq", "bool"),
    # exclude reits
    "exclude reits":        ("exclude_reits", "bool"),
    "no reits":             ("exclude_reits", "bool"),
    "exclude_reits":        ("exclude_reits", "bool"),
    # fraud check
    "fraud check":          ("require_fraud_check", "bool"),
    "require fraud check":  ("require_fraud_check", "bool"),
    "require_fraud_check":  ("require_fraud_check", "bool"),
}

# ---------------------------------------------------------------------------
# Value coercion helpers
# ---------------------------------------------------------------------------

def _coerce_float(raw: str) -> float:
    return float(raw.strip())


def _coerce_float_pct(raw: str) -> float:
    """Accept '15%' → 0.15 or '0.15' → 0.15."""
    raw = raw.strip()
    if raw.endswith("%"):
        return float(raw[:-1]) / 100.0
    val = float(raw)
    # If the value looks like a whole-number percentage (e.g. 15.0 meaning 15%)
    # we keep it as-is; the caller is responsible for knowing the convention.
    # Per the design, values are stored as fractions (0.15 not 15).
    # If val > 1 we assume it was given as a percentage.
    if val > 1.0:
        return val / 100.0
    return val


def _coerce_int(raw: str) -> int:
    return int(float(raw.strip()))


def _coerce_bool(raw: str) -> bool:
    return raw.strip().lower() in ("yes", "true", "1")


_COERCERS = {
    "float":     _coerce_float,
    "float_pct": _coerce_float_pct,
    "int":       _coerce_int,
    "bool":      _coerce_bool,
}

# ---------------------------------------------------------------------------
# MandateParser
# ---------------------------------------------------------------------------

class MandateParser:
    """Parse a .docx mandate document into a MandateCriteria object."""

    # paragraph pattern: "Key: Value" (colon separator)
    _PARA_RE = re.compile(r"^(.+?)\s*:\s*(.+)$")

    def parse(self, path: str) -> MandateCriteria:
        """Open *path* (.docx) and extract MandateCriteria.

        Raises MandateParseError if unrecognised keys are found.
        """
        doc = docx.Document(path)
        pairs: list[tuple[str, str]] = []

        # 1. Scan tables first (two-column key/value rows)
        for table in doc.tables:
            for row in table.rows:
                cells = row.cells
                if len(cells) >= 2:
                    key_raw = cells[0].text.strip()
                    val_raw = cells[1].text.strip()
                    if key_raw and val_raw:
                        pairs.append((key_raw, val_raw))

        # 2. Scan paragraphs for "KEY: VALUE" pattern
        for para in doc.paragraphs:
            text = para.text.strip()
            m = self._PARA_RE.match(text)
            if m:
                pairs.append((m.group(1).strip(), m.group(2).strip()))

        # 3. Map to MandateCriteria fields
        field_values: dict[str, Any] = {}
        unrecognised: list[str] = []

        for key_raw, val_raw in pairs:
            norm = _normalise_key(key_raw)
            if norm in _ALIAS_MAP:
                field_name, type_hint = _ALIAS_MAP[norm]
                coercer = _COERCERS[type_hint]
                field_values[field_name] = coercer(val_raw)
            else:
                unrecognised.append(key_raw)

        if unrecognised:
            raise MandateParseError(
                section="key mapping",
                detail=f"Unrecognised keys: {unrecognised}",
            )

        return MandateCriteria(**field_values)

    def serialise(self, criteria: MandateCriteria) -> dict:
        """Return a plain dict representation of *criteria*."""
        return dataclasses.asdict(criteria)

    def deserialise(self, data: dict) -> MandateCriteria:
        """Reconstruct a MandateCriteria from a plain dict.

        Handles None values and typed field assignment correctly.
        """
        fields = {f.name: f for f in dataclasses.fields(MandateCriteria)}
        kwargs: dict[str, Any] = {}
        for name, field in fields.items():
            raw = data.get(name)
            if raw is None:
                kwargs[name] = None
                continue
            # Determine the underlying type from the field's default or type hint
            origin = field.type  # e.g. "Optional[float]"
            if "int" in str(origin):
                kwargs[name] = int(raw)
            elif "float" in str(origin):
                kwargs[name] = float(raw)
            elif "bool" in str(origin):
                kwargs[name] = bool(raw)
            else:
                kwargs[name] = raw
        return MandateCriteria(**kwargs)
