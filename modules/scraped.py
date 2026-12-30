"""Helpers for data harvested from a profile (-H)."""


def scraped_fields(result):
    """Return only the scraped fields that actually have a non-empty value."""
    data = result.get("data") or {}
    return {name: value for name, value in data.items() if value}
