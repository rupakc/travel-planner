import logging

from ..schemas.request import TravelSearchRequest
from .base_agent import ToolAgent, _URLSearchMixin, locale_kw
from .loader import load_agent_definition
from .static_results import _static_portable_wifi, _static_starlink

logger = logging.getLogger(__name__)


class SimAgent(ToolAgent, _URLSearchMixin):
    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "sim"))

    async def run(self, request: TravelSearchRequest) -> dict:
        nights = (
            (request.return_date - request.departure_date).days
            if request.return_date
            else 7
        )
        prompt = (
            f"Recommend SIM card and eSIM options for traveling to {request.destination} (identify the country and use the full location, e.g. 'Tokyo, Japan').\n"
            f"Trip duration: {nights} days\n"
            f"Number of travelers: {request.num_travelers}\n"
            f"Return 6-10 options including both local SIM and international eSIM options sorted by price_usd ascending.\n"
            f"Always include 2-3 global eSIM fallback options (Airalo, Holafly, Nomad, etc.).\n"
            f"IMPORTANT: For every plan, include a network_quality object with speed (e.g. '5G', '4G LTE'), "
            f"coverage_rating ('excellent'/'good'/'moderate'/'limited'), and coverage_description "
            f"(one sentence about real-world coverage at {request.destination}). "
            f"For global eSIMs, assess the partner network quality at {request.destination}."
            "\n\nALSO return two additive blocks for the destination country:\n"
            "1. portable_wifi — real pocket-WiFi / portable-router options a traveller "
            "can actually rent or buy for this destination (providers genuinely present, "
            "where to collect them — airport counters / online / hotel delivery — a daily "
            "price band as a LABELLED estimate, coverage, and device specs). Include global "
            "cloud-SIM routers (e.g. GlocalMe, Solis) as a fallback. Set booking_url to null "
            "unless you are certain of the provider's real site. Each item carries a "
            "`locations` array of precise place labels (country/region) where it applies.\n"
            "2. starlink — whether Starlink is usable at the destination. This is a CHECKABLE "
            "fact: state it accurately for the destination country. If Starlink (Roam or fixed) "
            "is available, set available:true, name the `service` (e.g. Roam), and list precise "
            "`locations`. If it is not available, set available:false. If you are NOT sure, set "
            "available:null — NEVER guess a definite yes/no. ALWAYS set `as_of` to the year your "
            "knowledge reflects (coverage changes). Note that Starlink needs a dish + subscription "
            "and is not a substitute for a local SIM in cities."
        )
        if request.is_multi_city:
            prompt += (
                f"\nThis is a MULTI-CITY trip covering: {request.destination_label}. "
                "If the cities span multiple countries, prioritise regional/global "
                "eSIMs that cover ALL of them, and state per-country coverage in "
                "coverage_description. Add a 'city' field listing the covered "
                "cities for any country-specific SIM."
            )
        self._destination = request.destination
        result = await self.execute(prompt, **locale_kw(request))
        self._backfill_connectivity(result, request.destination)
        self._verify_sim_provenance(result)
        return result

    @classmethod
    def _verify_sim_provenance(cls, data: dict) -> None:
        """Keep only clean ``sources[].url`` on each portable-WiFi item and the
        Starlink block — same bar as ``booking_url`` (http, not a junk/ad/social/
        PDF domain). Pure, no network. Absent ``sources`` is tolerated; never
        fabricated. Mirrors getting-around's ``_verify_transfer_provenance``.
        """
        if not isinstance(data, dict) or data.get("error"):
            return
        blocks: list[dict] = []
        pw = data.get("portable_wifi")
        if isinstance(pw, dict) and isinstance(pw.get("items"), list):
            blocks.extend(it for it in pw["items"] if isinstance(it, dict))
        sl = data.get("starlink")
        if isinstance(sl, dict):
            blocks.append(sl)
        for block in blocks:
            raw_sources = block.get("sources")
            if not isinstance(raw_sources, list):
                continue
            clean = [
                src
                for src in raw_sources
                if isinstance(src, dict)
                and (src.get("url") or "").strip()
                and cls._is_clean_url((src.get("url") or "").strip())
            ]
            block["sources"] = clean

    def _backfill_connectivity(self, result: dict, destination: str) -> None:
        """Guarantee the additive portable_wifi/starlink blocks are present.

        The AI replaces the static Phase-0 data wholesale, so if the model
        omitted (or malformed) a block we fall back to the curated static seed
        — which is accurate and always carries starlink.as_of. We never let a
        model invent a definite Starlink yes/no: an unparseable or missing
        ``available`` becomes the honest static value (often null).
        """
        if not isinstance(result, dict) or result.get("error"):
            return
        pw = result.get("portable_wifi")
        if not isinstance(pw, dict) or not isinstance(pw.get("items"), list):
            result["portable_wifi"] = _static_portable_wifi(destination)
        else:
            # Model-written booking links are never trusted — enrichment fills them.
            for it in pw["items"]:
                if isinstance(it, dict):
                    url = it.get("booking_url")
                    if not (isinstance(url, str) and self._is_clean_url(url)):
                        it["booking_url"] = None
        sl = result.get("starlink")
        if not isinstance(sl, dict) or sl.get("available", "missing") == "missing":
            result["starlink"] = _static_starlink(destination)
        else:
            # as_of must always be present and the availability must be a real
            # tri-state (true / false / null) — coerce anything else honestly.
            if not sl.get("as_of"):
                sl["as_of"] = _static_starlink(destination)["as_of"]
            if sl.get("available") not in (True, False, None):
                sl["available"] = None
            if not isinstance(sl.get("locations"), list):
                sl["locations"] = []
            # Never let the model override our curated, verified coverage table:
            # for a country we actually know, trust the static value (replacing
            # the block wholesale so notes/locations stay consistent); for a
            # country we don't know, never surface a guessed "available: true"
            # — fall back to the honest static (null/unconfirmed) block. This
            # closes the one path a hallucinated "Available" could reach the UI.
            curated = _static_starlink(destination)
            cur_av = curated.get("available")
            if cur_av in (True, False):
                if sl.get("available") != cur_av:
                    result["starlink"] = curated
            elif sl.get("available") is True:
                result["starlink"] = curated

    async def _enrich_urls(self, data: dict) -> dict:
        items = data.get("results", data.get("plans", []))
        if not items:
            return data

        seen_providers = set()
        for item in items:
            provider = item.get("provider", "") or item.get("name", "")
            if not provider or provider in seen_providers:
                continue
            seen_providers.add(provider)
            if item.get("url") and self._is_clean_url(item["url"]):
                continue
            url = await self._search_url(
                f"{provider} eSIM SIM card {self._destination} buy", match_name=provider
            )
            if url:
                for it in items:
                    p = it.get("provider", "") or it.get("name", "")
                    if p == provider and not (
                        it.get("url") and self._is_clean_url(it["url"])
                    ):
                        it["url"] = url
                logger.info(f"SIM URL: {provider} -> {url}")

        await self._enrich_portable_wifi(data)
        # Keep provenance honest on the enriched payload too (the single `/sim`
        # route and the pre-enrichment first paint both pass through here).
        self._verify_sim_provenance(data)
        return data

    async def _enrich_portable_wifi(self, data: dict) -> None:
        """Fill portable-WiFi booking URLs from a real web search only.

        A booking_url is set only when enrichment returns a clean, real URL
        that matches the provider name — never a model-written or guessed link.
        """
        pw = data.get("portable_wifi")
        if not isinstance(pw, dict):
            return
        items = pw.get("items")
        if not isinstance(items, list):
            return
        for item in items:
            if not isinstance(item, dict):
                continue
            name = item.get("name", "")
            existing = item.get("booking_url")
            if not name or (existing and self._is_clean_url(existing)):
                continue
            url = await self._search_url(
                f"{name} portable WiFi pocket router {self._destination} rent buy",
                match_name=name,
            )
            item["booking_url"] = url if url else None
