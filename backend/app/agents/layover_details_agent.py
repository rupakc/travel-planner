import logging
from types import SimpleNamespace

from ..core.config import settings
from ..services import layover_details
from .base_agent import BaseAgent, locale_kw
from .loader import load_agent_definition
from .visa_agent import VisaAgent

logger = logging.getLogger(__name__)


class LayoverReviewerAgent(BaseAgent):
    """Independent reviewer for the layover agent's AI-knowledge sections.

    A SEPARATE model call (its own system prompt, ``.agents/layover_reviewer.md``)
    that validates and prunes the generated sections for one airport: it drops
    items implausible for this airport, internally contradictory or clearly
    wrong, may correct an inconsistency, and NEVER adds a new specific. Bounded
    to a single call; the caller treats any failure as "no review" and falls
    back to the unreviewed content."""

    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "layover_reviewer"))

    async def review(
        self,
        airport: dict,
        sections: list[dict],
        *,
        bucket: str | None = None,
        locale: str | None = None,
        trip_context=None,
    ) -> dict:
        prompt = layover_details.build_review_prompt(airport, sections, bucket=bucket)
        return await self.execute(prompt, locale=locale, trip_context=trip_context)


class LayoverDetailsAgent(BaseAgent):
    """Airport-specific layover info (v3.1) from the agent's own knowledge,
    independently reviewed, + a personalized mini-itinerary for one airport.

    Sibling of :class:`LayoverAgent` (the excursion optimizer): this one feeds
    the Layover Details modal. Per airport it makes exactly **two model calls
    and no network fetch** — a generation call (this agent writes each section's
    items from its own knowledge) and a review call (:class:`LayoverReviewerAgent`
    validates/prunes them). The authoritative transit/entry rules still come
    from the real :class:`VisaAgent` and stay sourced. Prompt building, the
    honesty guarantees and the review fold live in
    ``services/layover_details.py``; execution (core/llm, llm_usage,
    concurrency, retries, spend-cap → ai_limit, locale) goes through
    ``BaseAgent``.

    Two entry points:

    * :meth:`run` — the on-demand ``POST /api/layover/details`` endpoint
      (cache-miss / saved-results fallback). Personalization, duration bucket
      and (when the body carries a nationality) the transit rules come from the
      body.
    * :meth:`build_for_search` — the ``/api/search`` pre-fetch. Called once per
      distinct ``(airport, bucket)`` with the full ``TravelSearchRequest`` and
      the orchestrator's per-country transit cache so the visa lookup runs once
      per country and never slows the search."""

    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "layover_details"))
        self._agents_dir = agents_dir
        self._visa_agent: VisaAgent | None = None
        self._reviewer_agent: LayoverReviewerAgent | None = None

    def _visa(self) -> VisaAgent:
        if self._visa_agent is None:
            self._visa_agent = VisaAgent(agents_dir=self._agents_dir)
        return self._visa_agent

    def _reviewer(self) -> LayoverReviewerAgent:
        if self._reviewer_agent is None:
            self._reviewer_agent = LayoverReviewerAgent(agents_dir=self._agents_dir)
        return self._reviewer_agent

    async def _review_sections(
        self,
        airport: dict,
        generated: list[dict],
        *,
        bucket: str | None,
        locale: str | None,
        trip_context,
    ) -> list[dict]:
        """Independent review pass. Bounded (one call) and never raises: on any
        failure (exception, AI error/spend cap) it falls back to the unreviewed
        sections so a reviewer outage never blanks good content."""
        if not generated:
            return []
        try:
            reviewed = await self._reviewer().review(
                airport,
                generated,
                bucket=bucket,
                locale=locale,
                trip_context=trip_context,
            )
        except Exception as e:
            logger.warning("Layover reviewer failed for %s: %s", airport.get("code"), e)
            return generated
        if not isinstance(reviewed, dict) or reviewed.get("error"):
            return generated
        return layover_details.apply_review(generated, reviewed)

    async def _compute(
        self,
        airport: dict,
        body,
        *,
        bucket: str | None,
        personalization: dict | None,
        locale: str | None = None,
        trip_context=None,
        transit_base: dict | None = None,
    ) -> dict | None:
        # 1) Generation: the agent writes airport-specific items from its own
        #    knowledge (no web scrape). 2) Independent review validates/prunes.
        prompt = layover_details.build_prompt(
            airport,
            body,
            bucket=bucket,
            personalization=personalization,
        )
        result = await self.execute(prompt, locale=locale, trip_context=trip_context)
        if not isinstance(result, dict) or result.get("error"):
            return result  # error/spend-cap passthrough; skip the review call
        generated = layover_details.clean_sections(result)
        reviewed = await self._review_sections(
            airport,
            generated,
            bucket=bucket,
            locale=locale,
            trip_context=trip_context,
        )
        return layover_details.finalize(
            result,
            airport,
            body,
            sections=reviewed,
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
        transit_base: dict | None = None,
    ) -> dict | None:
        """Pre-fetch path: one ``(airport, bucket)`` tailored to ``request``.

        The representative ``minutes`` sizes the plan; the bucket is
        authoritative. ``transit_base`` (per country) is supplied by the
        orchestrator's per-run cache so the visa lookup runs once per country,
        never once per bucket. The generation + review calls run per bucket."""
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
            transit_base=transit_base,
        )

    async def transit_base_for(self, request, country: str | None) -> dict | None:
        """Country-level transit base via the visa agent (deduped per country
        by the orchestrator). ``None`` when the feature is off or nothing shows."""
        if not settings.layover_details_enabled:
            return None
        return await layover_details.build_transit_base(self._visa(), request, country)
