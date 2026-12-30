import logging

from ..core.config import settings
from ..db import places_db
from ..schemas.request import TravelSearchRequest
from ..services import serp_transit
from ..services.party import budget_line
from ..services.serp_flights import SerpAPIError
from ..services.transport_carbon import option_carbon_kg
from ..services.transport_legs import leg_points
from ..utils.geo import haversine_km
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

    async def run(self, request: TravelSearchRequest) -> dict:
        modes = ground_modes(request)
        legs = leg_points(request)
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
        self._set_carbon(data, request)
        return data

    @staticmethod
    def _coords(text: str):
        """(lat, lng, country_code) for a place, or None — never raises."""
        try:
            p = places_db.resolve_place(text)
            if p and p.lat is not None and p.lng is not None:
                return (p.lat, p.lng, p.country_code)
        except Exception:  # noqa: BLE001 — carbon is best-effort, never fatal
            pass
        return None

    @classmethod
    def _set_carbon(cls, data: dict, request: TravelSearchRequest) -> None:
        """Label each option with a per-leg CO2e estimate from DESNZ factors
        (party total). Leaves an option's own carbon untouched if already set."""
        legs = data.get("legs") if isinstance(data, dict) else None
        if not isinstance(legs, list):
            return
        travelers = getattr(request, "num_travelers", 1) or 1
        for leg in legs:
            if not isinstance(leg, dict):
                continue
            a, b = cls._coords(leg.get("from")), cls._coords(leg.get("to"))
            dist = haversine_km(a[0], a[1], b[0], b[1]) if a and b else None
            intl = bool(a and b and a[2] and b[2] and a[2] != b[2])
            for opt in leg.get("options") or []:
                if not isinstance(opt, dict) or opt.get("carbon_kg") is not None:
                    continue
                kg, basis = option_carbon_kg(
                    opt.get("mode"), dist, travelers, international=intl
                )
                opt["carbon_kg"] = kg
                opt["carbon_basis"] = basis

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
