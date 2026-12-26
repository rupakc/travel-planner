from types import SimpleNamespace

from ..core.config import settings
from ..services import layover_details
from .base_agent import BaseAgent, locale_kw
from .loader import load_agent_definition
from .visa_agent import VisaAgent


class LayoverDetailsAgent(BaseAgent):
    """Airport-specific, source-grounded layover info (v3) + a personalized
    mini-itinerary for one airport layover.

    Sibling of :class:`LayoverAgent` (the excursion optimizer): this one feeds
    the Layover Details modal. Deep retrieval and the honesty guarantees live
    in ``services/layover_details.py``; the authoritative transit/entry rules
    come from the real :class:`VisaAgent`. This agent builds the prompt, parses
    the model's JSON through ``BaseAgent`` (core/llm, llm_usage, concurrency,
    retries, spend-cap → ai_limit, locale) and assembles the response.

    Two entry points:

    * :meth:`run` — the on-demand ``POST /api/layover/details`` endpoint
      (cache-miss / saved-results fallback). Personalization, duration bucket
      and (when the body carries a nationality) the transit rules come from the
      body.
    * :meth:`build_for_search` — the ``/api/search`` pre-fetch. Called once per
      distinct ``(airport, bucket)`` with the full ``TravelSearchRequest`` and
      the orchestrator's per-run retrieval/transit caches so heavy work is done
      once and never slows the search."""

    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "layover_details"))
        self._agents_dir = agents_dir
        self._visa_agent: VisaAgent | None = None

    def _visa(self) -> VisaAgent:
        if self._visa_agent is None:
            self._visa_agent = VisaAgent(agents_dir=self._agents_dir)
        return self._visa_agent

    async def _compute(
        self,
        airport: dict,
        body,
        *,
        bucket: str | None,
        personalization: dict | None,
        locale: str | None = None,
        trip_context=None,
        retrieval: tuple[list[dict], str] | None = None,
        transit_base: dict | None = None,
    ) -> dict | None:
        # Deep retrieval first (best-effort, never raises); the agent only ever
        # emits airport-specific items that cite these sources, and the sources
        # the modal shows are assembled from this, never from the model.
        if retrieval is None:
            retrieval = await layover_details.gather_sources(airport)
        sources, reference_text = retrieval
        prompt = layover_details.build_prompt(
            airport,
            body,
            reference_text,
            bucket=bucket,
            personalization=personalization,
        )
        result = await self.execute(prompt, locale=locale, trip_context=trip_context)
        return layover_details.finalize(
            result,
            airport,
            body,
            sources,
            reference_text,
            bucket=bucket,
            personalization=personalization,
            transit_base=transit_base,
        )

    async def run(self, body) -> dict | None:
        """On-demand path: one airport from a client body (optional context).

        If the body carries a nationality, the transit rules are fetched from
        the visa agent for the airport's country (the cache-miss fallback still
        shows the authoritative transit layer)."""
        airport = layover_details.resolve_airport(
            body.airport_code,
            getattr(body, "airport_name", None),
            getattr(body, "city", None),
            getattr(body, "country", None),
        )
        bucket = layover_details.bucket_for_minutes(
            getattr(body, "layover_minutes", None)
        )
        personalization = layover_details.personalization_context(body)
        locale = getattr(body, "locale", None)
        transit_base = None
        if getattr(body, "nationality", None) and airport.get("country"):
            transit_req = SimpleNamespace(
                origin=getattr(body, "origin_city", None) or "Unknown",
                destination=airport["country"],
                departure_date=getattr(body, "departure_date", None),
                return_date=getattr(body, "return_date", None),
                nationality=body.nationality,
                residence_permits=list(getattr(body, "residence_permits", None) or []),
                existing_visas=list(getattr(body, "existing_visas", None) or []),
                locale=locale,
            )
            transit_base = await layover_details.build_transit_base(
                self._visa(), transit_req, airport["country"]
            )
        details = await self._compute(
            airport,
            body,
            bucket=bucket,
            personalization=personalization,
            locale=locale,
            transit_base=transit_base,
        )
        if details is None:
            # Nothing airport-specific could be sourced: return an honest
            # minimal object (no sections) so the modal still shows the transit
            # rules, the plan and the official-site search link.
            return layover_details.minimal_details(
                airport,
                body,
                bucket=bucket,
                personalization=personalization,
                transit_base=transit_base,
            )
        return details

    async def build_for_search(
        self,
        request,
        *,
        airport_code: str,
        bucket: str,
        minutes: int | None = None,
        city: str | None = None,
        country: str | None = None,
        retrieval: tuple[list[dict], str] | None = None,
        transit_base: dict | None = None,
    ) -> dict | None:
        """Pre-fetch path: one ``(airport, bucket)`` tailored to ``request``.

        The representative ``minutes`` sizes the plan; the bucket is
        authoritative. ``retrieval`` (per-airport) and ``transit_base`` (per
        country) are supplied by the orchestrator's per-run caches so the deep
        web fetch and the visa lookup run once per airport/country, never once
        per bucket."""
        airport = layover_details.resolve_airport(airport_code, None, city, country)
        body = SimpleNamespace(layover_minutes=minutes, bucket=bucket)
        personalization = layover_details.personalization_context(request)
        kw = locale_kw(request)
        return await self._compute(
            airport,
            body,
            bucket=bucket,
            personalization=personalization,
            locale=kw.get("locale"),
            trip_context=kw.get("trip_context"),
            retrieval=retrieval,
            transit_base=transit_base,
        )

    async def transit_base_for(self, request, country: str | None) -> dict | None:
        """Country-level transit base via the visa agent (deduped per country
        by the orchestrator). ``None`` when the feature is off or nothing shows."""
        if not settings.layover_details_enabled:
            return None
        return await layover_details.build_transit_base(self._visa(), request, country)

    async def retrieval_for(self, airport: dict) -> tuple[list[dict], str]:
        """Per-airport deep retrieval (deduped per airport by the orchestrator)."""
        return await layover_details.gather_sources(airport)
