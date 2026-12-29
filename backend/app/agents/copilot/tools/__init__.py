"""Co-pilot tool handlers, grouped by domain.

Each handler reuses an EXISTING service/route (never a parallel code path) and
is registered in ``registry.py``. Grouped by domain rather than one file per
tool for readability; the registry remains the single source of truth.
"""
