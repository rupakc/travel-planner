"""Insurance agent — ranked, personalized travel-insurance recommendations,
LLM-synthesised.

Mirrors the shopping/getting-around pattern: the model proposes real plans and
providers from its own knowledge and ranks them to the traveller; the server
NEVER trusts AI-written ratings, reviews or links. Ratings/review counts stay
null (no grounded source here), booking URLs are always null from the model and
are resolved to real provider pages in :meth:`_enrich_urls` (background, off the
critical path), and ungrounded source URLs / contact phone & email are dropped
by :meth:`_verify_provenance` (pure, no network).

``run()`` makes exactly ONE model call and NO network/web calls, so the section
adds zero latency to the critical path; all link resolution happens later in the
background enrichment pass.
"""

from __future__ import annotations

import logging

from ..schemas.request import TravelSearchRequest
from ..services import grounding
from .base_agent import ToolAgent, _URLSearchMixin, locale_kw, strip_link_verified
from .loader import load_agent_definition

logger = logging.getLogger(__name__)


class InsuranceAgent(ToolAgent, _URLSearchMixin):
    def __init__(self, agents_dir: str) -> None:
        super().__init__(load_agent_definition(agents_dir, "insurance"))

    async def run(self, request: TravelSearchRequest) -> dict:
        destination = request.destination
        cities = request.destinations if request.is_multi_city else [destination]
        interests_str = (
            ", ".join(request.interests)
            if request.interests
            else "general travel protection"
        )
        nights = (
            (request.return_date - request.departure_date).days
            if request.return_date and request.departure_date
            else 7
        )
        ground = grounding.grounding_line(request)
        # Stash the destination on the agent (never in the wire data, which is
        # strictly {results, notes}) for parity with the getting-around pattern.
        self._destination = destination
        prompt = (
            f"Recommend the most relevant travel-insurance plans for a trip to "
            f"{destination} — matched to this traveller's itinerary, destination, "
            "preferences and personalized taste.\n"
            + (f"{ground}\n" if ground else "")
            + f"Traveler interests: {interests_str}. Trip duration: {nights} nights.\n"
            f"Traveler profile: {request.traveler_context}\n"
            f"Nationality: {request.nationality or 'unspecified'}.\n\n"
            "Fetch comprehensively the coverage, deductibles, inclusions, exclusions "
            "and insurer reputation for each plan. Rank the plans best-match-FIRST by "
            "personalized relevance_score (the most pertinent, personalized plans "
            "first). Return 6-10 plans. Use LABELLED price estimates, never a fake "
            "precise quote. booking_url MUST be null — real links are added later by "
            "enrichment. JSON only."
        )
        if request.multi_city_context:
            prompt += (
                f"\n{request.multi_city_context}\n"
                f"MANDATORY COVERAGE: consider insurance that covers ALL "
                f"{len(cities)} destinations ({', '.join(cities)}) — multi-trip or "
                "worldwide plans where relevant."
            )
        if request.serendipity_context:
            prompt += f"\n{request.serendipity_context}"
        if request.taste_context:
            prompt += (
                f"\n{request.taste_context}\n"
                "Bias the ranking toward this profile (e.g. budget-conscious vs. "
                "comprehensive, adventure, family or senior needs)."
            )

        # The model synthesises recommendations → structured JSON. Strip any
        # model-written link-verified flags before trusting the output.
        result = strip_link_verified(await self.execute(prompt, **locale_kw(request)))
        if result.get("error"):
            return result

        for item in result.get("results", []):
            if not isinstance(item, dict):
                continue
            # NEVER invent data: ratings/reviews only from a grounded source
            # (we have none here); booking AND info links are resolved
            # server-side only — a model-written URL is never trusted, so both
            # start null and only a real search hit survives enrichment.
            item["rating"] = None
            item["review_count"] = None
            item["booking_url"] = None
            item["info_url"] = None

        # Provenance (sources[].url + contact.website) is kept only when the URL
        # passes the same cleanliness bar as booking_url; ungrounded phone/email
        # is dropped. This is pure (no network), so the single /insurance route
        # and the pre-enrichment first paint are honest too — never an unverified
        # model URL or a fabricated contact number surfaces.
        self._verify_provenance(result)

        # Ranked best-match-first by the model's personalized relevance score.
        results = result.get("results")
        if isinstance(results, list):
            results.sort(
                key=lambda it: _relevance(it) if isinstance(it, dict) else 0.0,
                reverse=True,
            )

        return result

    # ── Provenance (pure, no network) ───────────────────────────────────────

    @classmethod
    def _verify_provenance(cls, data: dict) -> None:
        """Keep only clean ``sources[].url`` and ``contact.website``; drop
        ungrounded ``contact.phone``/``email``.

        Modeled on ``GettingAroundAgent._verify_transfer_provenance``:
        - ``sources[].url`` survives only if it passes ``_is_clean_url`` (same
          bar as ``booking_url``).
        - ``contact.website`` survives only if clean, else null.
        - ``contact.phone``/``email`` survive ONLY when the value itself is
          traceable to a surviving source (its title/url/publisher) or the
          verified website — never on the mere presence of an unrelated clean
          source. We cannot fetch page content here, so anything we cannot
          trace is dropped. Never fabricated.
        """
        if not isinstance(data, dict):
            return
        for item in data.get("results") or []:
            if not isinstance(item, dict):
                continue
            raw_sources = item.get("sources")
            clean_sources = []
            if isinstance(raw_sources, list):
                for src in raw_sources:
                    if not isinstance(src, dict):
                        continue
                    url = (src.get("url") or "").strip()
                    if url and _URLSearchMixin._is_clean_url(url):
                        clean_sources.append(src)
            if "sources" in item or clean_sources:
                item["sources"] = clean_sources
            contact = item.get("contact")
            if isinstance(contact, dict):
                website = (contact.get("website") or "").strip()
                if not (website and _URLSearchMixin._is_clean_url(website)):
                    contact["website"] = None
                text_hay, digit_hay = cls._contact_haystacks(
                    clean_sources, contact.get("website")
                )
                phone_digits = cls._digits(contact.get("phone") or "")
                if not (len(phone_digits) >= 5 and phone_digits in digit_hay):
                    contact["phone"] = None
                email = (contact.get("email") or "").strip().lower()
                if not (email and email in text_hay):
                    contact["email"] = None

    @staticmethod
    def _digits(value: str) -> str:
        return "".join(ch for ch in value if ch.isdigit())

    @classmethod
    def _contact_haystacks(cls, clean_sources: list, website) -> tuple[str, str]:
        """Return (lowercased text, digits-only) built from the surviving
        sources' title/url/publisher plus the verified website, for tracing a
        contact value back to grounded provenance."""
        parts: list[str] = []
        for src in clean_sources:
            if isinstance(src, dict):
                parts.append(src.get("title") or "")
                parts.append(src.get("url") or "")
                parts.append(src.get("publisher") or "")
        if website:
            parts.append(str(website))
        text = " ".join(parts).lower()
        return text, cls._digits(text)

    # ── Background URL enrichment (off the critical path) ────────────────────

    _MAX_ENRICH = 10

    async def _enrich_urls(self, data: dict) -> dict:
        """Resolve each plan's booking URL from a real web search only; never
        trust a model-written URL. A plan with no clean match keeps
        ``booking_url: null``. Bounded by ``_MAX_ENRICH`` so enrichment never
        runs unbounded web lookups."""
        items = data.get("results")
        if not isinstance(items, list):
            return data
        for item in items[: self._MAX_ENRICH]:
            if not isinstance(item, dict):
                continue
            item["booking_url"] = None  # never trust a model-written URL
            provider = (item.get("provider") or "").strip()
            name = (item.get("name") or "").strip()
            if not provider:
                continue
            url = await self._search_url(
                f"{provider} {name} travel insurance official".strip(),
                match_name=provider,
            )
            if url:
                item["booking_url"] = url
                logger.info(f"Insurance URL: {provider} {name} -> {url}")
        # Plans beyond the enrichment budget still never keep a model URL.
        for item in items[self._MAX_ENRICH :]:
            if isinstance(item, dict):
                item["booking_url"] = None
        # Re-verify provenance after enrichment (idempotent): sources[].url and
        # contact.website stay clean; ungrounded phone/email stay dropped.
        self._verify_provenance(data)
        return data


def _relevance(item: dict) -> float:
    """The model's personalized relevance score as a float in [0, 1]; 0 when
    absent or unparseable, so unscored plans sort last."""
    value = item.get("relevance_score")
    try:
        score = float(value)
    except (TypeError, ValueError):
        return 0.0
    if score < 0:
        return 0.0
    return min(score, 1.0)
