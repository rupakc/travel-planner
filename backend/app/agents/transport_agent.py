import logging

from ..core.config import settings
from ..schemas.request import TravelSearchRequest
from ..services import serp_transit
from ..services.party import budget_line
from ..services.serp_flights import SerpAPIError
from .base_agent import ToolAgent, _URLSearchMixin, locale_kw
from .loader import load_agent_definition

logger = logging.getLogger(__name__)

# Flight is excluded here — flights have their own section. "mixed" is an
# option the model builds by combining these, never a stored mode.
GROUND_MODES = ("train", "bus", "car")


def ground_modes(request: TravelSearchRequest) -> list[str]:
    """The selected ground modes (flight dropped), in the request's order."""
    return [m for m in (request.transport_modes or []) if m != "flight"]


class TransportAgent(ToolAgent, _URLSearchMixin):
    """Intercity "How to get there" comparison across ground modes.

    Estimate-first: the model returns labelled estimates; a live SerpAPI path
    (Task 2) overlays real options where available. The model never writes a
    booking URL — real links come from enrichment on the /search path.
    """

    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "transport"))

    @staticmethod
    def _legs(request: TravelSearchRequest) -> list[tuple[str, str]]:
        """Consecutive (from, to) hops over [origin, *stops, destination]."""
        if getattr(request, "is_multi_city", False) and request.destinations:
            points = [request.origin, *request.destinations]
        else:
            points = [request.origin, request.destination]
        points = [p for p in points if p]
        return [(points[i], points[i + 1]) for i in range(len(points) - 1)]

    async def run(self, request: TravelSearchRequest) -> dict:
        modes = ground_modes(request)
        legs = self._legs(request)
        legs_desc = "; ".join(f"{a} -> {b}" for a, b in legs) or (
            f"{request.origin} -> {request.destination}"
        )
        prompt = (
            f"Plan intercity GROUND travel for these legs: {legs_desc}.\n"
            f"Requested modes: {', '.join(modes) or 'train, bus'}.\n"
            f"Travelers: {request.traveler_context}\n"
            f"Budget: {budget_line(request)}\n"
            "Return a 'legs' array — one entry per leg above, same from/to — each "
            "with 2-5 realistic options across the requested modes. Use mode 'mixed' "
            "with a populated 'segments' array when the best journey combines modes. "
            "Every price is an honest estimate (price.basis='estimate'), per person; "
            "booking_url is null for every option. Do NOT include flights."
        )
        self._destination = request.destination
        data = await self.execute(prompt, **locale_kw(request))
        data = self._normalize(data, modes)
        await self._overlay_live(data, request, modes)
        return data

    @staticmethod
    async def _overlay_live(
        data: dict, request: TravelSearchRequest, modes: list[str]
    ) -> None:
        """Best-effort: overlay real SerpAPI options onto matching legs. Inert
        without a key; a SerpAPI error leaves the estimates untouched."""
        if not settings.serpapi_key or not isinstance(data.get("legs"), list):
            return
        try:
            live = await serp_transit.search(settings.serpapi_key, request, modes)
        except SerpAPIError as exc:
            logger.warning("SerpAPI transit failed (%s); keeping estimates", exc)
            return
        for entry in live or []:
            opt = entry.get("option")
            if not isinstance(opt, dict):
                continue
            opt["booking_url"] = None  # never a model/third-party URL at source
            for leg in data["legs"]:
                if leg.get("from") == entry.get("from") and leg.get("to") == entry.get(
                    "to"
                ):
                    leg.setdefault("options", []).insert(0, opt)  # live leads
                    break

    @staticmethod
    def _normalize(data: dict, modes: list[str]) -> dict:
        """Stamp modes/source, strip model URLs, and ensure every option carries
        an honest price basis. Tolerant of a malformed model payload."""
        if not isinstance(data, dict):
            data = {}
        if data.get("error"):
            return data
        data["modes"] = modes
        data["source"] = "ai"
        legs = data.get("legs")
        if not isinstance(legs, list):
            legs = []
            data["legs"] = legs
        for leg in legs:
            if not isinstance(leg, dict):
                continue
            opts = leg.get("options")
            if not isinstance(opts, list):
                leg["options"] = []
                opts = []
            for opt in opts:
                if not isinstance(opt, dict):
                    continue
                opt["booking_url"] = None  # never a model-written URL
                price = opt.get("price")
                if not isinstance(price, dict):
                    price = {"amount": None, "currency": "USD", "per": "person"}
                    opt["price"] = price
                if price.get("basis") not in ("estimate", "live"):
                    price["basis"] = "estimate"
                if price.get("per") not in ("person", "party"):
                    price["per"] = "person"
                if opt.get("source") not in ("estimate", "live", "static"):
                    opt["source"] = "live" if price["basis"] == "live" else "estimate"
            leg.setdefault("access_points", {})
        data.setdefault("notes", "")
        return data

    _MAX_ENRICH = 12

    async def _enrich_urls(self, data: dict) -> dict:
        """Real 'More info' links by operator/summary; never trust a model URL."""
        legs = data.get("legs") if isinstance(data, dict) else None
        if not isinstance(legs, list):
            return data
        budget = self._MAX_ENRICH
        for leg in legs:
            if not isinstance(leg, dict):
                continue
            for opt in leg.get("options") or []:
                if not isinstance(opt, dict) or budget <= 0:
                    continue
                name = (
                    " ".join(opt.get("operators") or []).strip()
                    or (opt.get("summary") or "").strip()
                )
                if not name:
                    continue
                budget -= 1
                url = await self._search_url(
                    f"{name} tickets official", match_name=name
                )
                if url:
                    opt["booking_url"] = url
                    logger.info("Transport URL: %s -> %s", name, url)
        return data
