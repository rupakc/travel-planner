"""Trip Co-pilot v2 server package.

Context digest (``services.copilot_context``), tool registry, provider-agnostic
selection seam, dispatch (confirm/HMAC flow) and server-localized strings. All
additive and flag-gated (``COPILOT_V2_ENABLED`` + per-request
``client_capabilities``): an old client or the flag off is byte-identical to v1.

See docs/superpowers/plans/2026-12-25-copilot-overhaul.md and docs/Copilot-Tools.md.
"""

from . import confirm, dispatch, planner, registry, strings

__all__ = ["confirm", "dispatch", "planner", "registry", "strings"]
