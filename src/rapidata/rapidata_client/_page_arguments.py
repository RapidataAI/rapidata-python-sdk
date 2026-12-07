from __future__ import annotations


def check_page_arguments(amount: int, page: int) -> None:
    """Reject a page below 1 or a negative amount, which most list endpoints answer with a 500."""
    if page < 1:
        raise ValueError(f"page must be at least 1, got {page}")
    if amount < 0:
        raise ValueError(f"amount must not be negative, got {amount}")
