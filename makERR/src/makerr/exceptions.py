"""Error hierarchy for the makERR pipeline."""

from __future__ import annotations


class PipelineError(Exception):
    """Base class for all makERR pipeline errors."""


class InvalidSectorError(PipelineError):
    """Raised when the supplied sector name is not recognised."""

    def __init__(self, sector: str, valid_sectors: list[str]) -> None:
        self.sector = sector
        self.valid_sectors = valid_sectors
        super().__init__(
            f"Unknown sector '{sector}'. Valid sectors: {valid_sectors}"
        )


class DataUnavailableError(PipelineError):
    """Raised when a data provider cannot supply a required field."""

    def __init__(self, ticker: str, field: str) -> None:
        self.ticker = ticker
        self.field = field
        super().__init__(
            f"Data unavailable for {ticker}.{field} from all providers"
        )


class DCFDataError(PipelineError):
    """Raised when the DCF engine lacks sufficient data to value a stock."""

    def __init__(self, ticker: str, missing_fields: list[str]) -> None:
        self.ticker = ticker
        self.missing_fields = missing_fields
        super().__init__(
            f"DCF data incomplete for {ticker}. Missing fields: {missing_fields}"
        )


class MandateParseError(PipelineError):
    """Raised when a mandate .docx document cannot be parsed."""

    def __init__(self, section: str, detail: str) -> None:
        self.section = section
        self.detail = detail
        super().__init__(
            f"Could not parse mandate document section '{section}': {detail}"
        )


class EmptyResultError(PipelineError):
    """Raised when the candidate list or shortlist is empty."""


class DataFieldError(PipelineError):
    """Raised when a raw data field cannot be coerced to its expected type."""

    def __init__(self, field: str, raw_value: object, expected_type: str) -> None:
        self.field = field
        self.raw_value = raw_value
        self.expected_type = expected_type
        super().__init__(
            f"Cannot parse field '{field}' (raw={raw_value!r}) as {expected_type}"
        )
