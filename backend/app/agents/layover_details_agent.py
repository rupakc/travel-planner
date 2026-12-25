from types import SimpleNamespace

from ..services import layover_details
from .base_agent import BaseAgent, locale_kw
from .loader import load_agent_definition


class LayoverDetailsAgent(BaseAgent):
    """Honest, source-grounded guidance + a personalized mini-itinerary for one
    airport layover.

    Sibling of :class:`LayoverAgent` (the excursion optimizer): this one feeds
    the Layover Details modal. Retrieval and the honesty guarantees live in
    ``services/layover_details.py``; this agent only builds the prompt and
    parses the model's JSON through ``BaseAgent`` (core/llm, llm_usage,
    concurrency, retries, spend-cap → ai_limit, locale).

    Two entry points:

    * :meth:`run` — the on-demand ``POST /api/layover/details`` endpoint
      (cache-miss / saved-results fallback). Personalization + duration bucket
      come from whatever context the client sent on the body.
    * :meth:`build_for_search` — the ``/api/search`` pre-fetch. Called once per
      distinct ``(airport, bucket)`` with the full ``TravelSearchRequest`` so
      the plan is tailored to the traveller's taste/trip, and locale/trip
      context flow through ``BaseAgent`` exactly as for every other agent."""

    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "layover_details"))

    async def _compute(
        self,
        airport: dict,
        body,
        *,
        bucket: str | None,
        personalization: dict | None,
        locale: str | None = None,
        trip_context=None,
    ) -> dict:
        # Real retrieval first (best-effort, never raises); the agent only ever
        # states airport-specific facts that appear here, and the sources the
        # modal shows are assembled from this, never from the model.
        sources, reference_text = await layover_details.gather_sources(airport)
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
        )

    async def run(self, body) -> dict:
        """On-demand path: one airport from a client body (optional context)."""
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
        return await self._compute(
            airport,
            body,
            bucket=bucket,
            personalization=personalization,
            locale=locale,
        )

    async def build_for_search(
        self,
        request,
        *,
        airport_code: str,
        bucket: str,
        minutes: int | None = None,
        city: str | None = None,
        country: str | None = None,
    ) -> dict:
        """Pre-fetch path: one ``(airport, bucket)`` tailored to ``request``.

        The representative ``minutes`` sizes the plan; the bucket is
        authoritative. Personalization and locale/trip context come from the
        full search request, so the plan reflects the traveller's taste."""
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
        )
