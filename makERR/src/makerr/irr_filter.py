"""IRR filtering and ranking for DCF results."""

from makerr.models import DCFResult


def filter_and_rank(results: list[DCFResult], threshold: float = 0.12) -> list[DCFResult]:
    """Filter results above the IRR threshold and sort descending by IRR.

    Args:
        results: List of DCFResult objects to filter.
        threshold: Minimum IRR required (default 12%).

    Returns:
        Filtered and sorted list, descending by IRR. Empty list if none pass.
    """
    return sorted(
        [r for r in results if r.irr > threshold],
        key=lambda r: r.irr,
        reverse=True,
    )
