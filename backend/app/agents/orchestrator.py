import asyncio
import logging
from datetime import timedelta

from ..core.config import settings
from ..schemas.request import MAX_TRIP_DAYS, TravelSearchRequest, wants_flights
from ..services import (
    budget_fit,
    carbon_daily,
    coverage,
    emergency_verification,
    item_images,
    item_verification,
    itinerary_optimization,
    trip_checks,
)
from ..services import layover_details as layover_details_svc
from ..services.must_include import ensure_must_include
from ..services.party import party_size
from ..services.verification import attach_verification
from .activities_agent import ActivitiesAgent
from .base_agent import ToolAgent
from .emergency_card_agent import EmergencyCardAgent
from .events_agent import EventsAgent
from .flights_agent import FlightsAgent
from .forex_agent import ForexAgent
from .gastronomy_agent import GastronomyAgent
from .getting_around_agent import GettingAroundAgent
from .hotels_agent import HotelsAgent
from .insurance_agent import InsuranceAgent
from .itinerary_agent import ItineraryAgent
from .layover_details_agent import LayoverDetailsAgent
from .packing_list_agent import PackingListAgent
from .place_facts_agent import PlaceFactsAgent, crawler_section
from .places_agent import PlacesAgent
from .pricing_advisor_agent import PricingAdvisorAgent, fares_per_person, is_showable
from .shopping_agent import ShoppingAgent
from .sim_agent import SimAgent
from .stress_test_agent import StressTestAgent
from .tips_agent import TipsAgent
from .transport_agent import TransportAgent
from .travel_ease_agent import TravelEaseAgent
from .visa_agent import VisaAgent
from .walking_tours_agent import WalkingToursAgent
from .weather_agent import WeatherAgent

logger = logging.getLogger(__name__)

# Sections whose first AI yield is followed by a URL-enrichment re-yield
_ENRICH_PENDING = {"hotels", "activities", "places_to_see", "shopping", "gastronomy"}


async def _empty_flights() -> dict:
    """The already-supported "no flights" result, used to skip the flights
    agent on a ground-only search without changing the wire contract."""
    return {"results": []}


def _wants_transport(request: TravelSearchRequest) -> bool:
    """True when the search asks for a non-flight (ground) transport mode.

    The transport section is PURELY ADDITIVE: it is built, announced and
    streamed only when this is true, so a default search (no transport_modes,
    or flights only) behaves exactly as before — zero regression.
    """
    return any(m != "flight" for m in (getattr(request, "transport_modes", None) or []))


# Per-city list sections: on a multi-city trip each should cover every stop, so
# the coverage safety net (services/coverage.py) flags any stop that came back
# empty by attaching an additive `missing_cities` list. NOT insurance (one
# whole-trip policy, no per-city list) nor any non-list section.
_MULTI_CITY_LIST_SECTIONS = {
    "hotels",
    "activities",
    "places_to_see",
    "shopping",
    "gastronomy",
    "events",
    "walking_tours",
}
# Queue marker of the place-facts crawler step (Phase 0 of the facts section)
_FACTS_PHASE0 = "__facts_crawler__"


def _enrich_does_work(agent) -> bool:
    """True when the agent's enrichment actually changes data.

    The orchestrator schedules enrichment for every agent with ``enrich``;
    ``ToolAgent.enrich`` delegates to ``_enrich_urls``, whose base version
    is a no-op — so only agents overriding either one will re-yield
    improved data.
    """
    enrich = getattr(type(agent), "enrich", None)
    if enrich is None:
        return False
    if enrich is not ToolAgent.enrich:
        return True
    return type(agent)._enrich_urls is not ToolAgent._enrich_urls


def _attach_verification(
    name: str,
    data,
    request: TravelSearchRequest,
    pending: bool = False,
    source: str = "ai",
):
    """Return a NEW dict with ``verification`` attached (or ``data`` unchanged).

    Never mutates ``data``: the same dict is reused by deferred agents,
    enrichment input and the static confidence lookup.
    """
    return attach_verification(name, data, request, pending=pending, source=source)


# ── Background post-processing (images + independent verification) ──────────
# Runs after URL enrichment, off the first paint; the section re-streams once.
_IMAGE_SECTIONS = frozenset(item_images.IMAGE_SECTIONS)
_ITEM_VERIFY_SECTIONS = frozenset(
    {"flights", "activities", "places_to_see", "events", "shopping", "gastronomy"}
)
_LOGISTICS_VERIFY_SECTIONS = frozenset({"visa", "emergency_card"})


def _images_on() -> bool:
    return bool(getattr(settings, "item_images_enabled", True))


def _verification_on() -> bool:
    return bool(getattr(settings, "item_verification_enabled", True))


def _will_post_process(name: str) -> bool:
    return (_images_on() and name in _IMAGE_SECTIONS) or (
        _verification_on()
        and (name in _ITEM_VERIFY_SECTIONS or name in _LOGISTICS_VERIFY_SECTIONS)
    )


def _item_key(item) -> str:
    if not isinstance(item, dict):
        return ""
    name = item.get("name") or item.get("title") or ""
    return " ".join(str(name).lower().split())


def _merge_images(imaged: dict, verified: dict) -> dict:
    """Copy each item's ``image`` from the images pass onto the verification
    result (which may have removed or re-ordered items). Never mutates inputs."""
    images = {
        _item_key(it): it["image"]
        for it in (imaged.get("results") or [])
        if isinstance(it, dict) and it.get("image")
    }
    items = verified.get("results")
    if not images or not isinstance(items, list):
        return verified
    merged = dict(verified)
    merged["results"] = [
        {**it, "image": images[_item_key(it)]}
        if isinstance(it, dict) and not it.get("image") and _item_key(it) in images
        else it
        for it in items
    ]
    return merged


async def _post_process(
    name: str, data: dict, request, ledger: "item_images.ImageLedger | None" = None
) -> dict | None:
    """Real images + independent multi-verifier checks for one section, run in
    parallel. Returns the processed section, or None when nothing applies or
    both passes failed. Never raises (each service is itself never-raise).
    ``ledger`` (one per search run) keeps a photo from being reused across
    sections."""
    if not isinstance(data, dict) or data.get("error"):
        return None
    jobs: dict[str, object] = {}
    if _images_on() and name in _IMAGE_SECTIONS:
        jobs["images"] = item_images.quick_images(name, data, request, ledger=ledger)
    if _verification_on():
        if name in _ITEM_VERIFY_SECTIONS:
            jobs["verify"] = item_verification.verify_section(name, data, request)
        elif name == "emergency_card":
            jobs["verify"] = emergency_verification.verify_emergency(data, request)
        elif name == "visa":
            jobs["verify"] = emergency_verification.verify_visa(data, request)
    if not jobs:
        return None
    outs = await asyncio.gather(*jobs.values(), return_exceptions=True)
    got: dict[str, dict | None] = {}
    for key, out in zip(jobs, outs, strict=True):
        if isinstance(out, BaseException):
            logger.warning(f"{key} post-processing failed for {name}: {out}")
            got[key] = None
        else:
            got[key] = out if isinstance(out, dict) else None
    imaged, verified = got.get("images"), got.get("verify")
    if verified is None:
        return imaged
    if imaged is None:
        return verified
    return _merge_images(imaged, verified)


def _with_daily_carbon(itinerary, request, flights, transport=None) -> dict:
    """Attach the deterministic per-day CO2e estimate (``day.carbon``) to an
    itinerary before it streams. ``attach_daily_carbon`` never raises.

    ``transport`` (the transport section) feeds ground CO2e onto the travel
    days only when flights are deselected; a flight-bearing trip is unchanged."""
    if isinstance(itinerary, dict) and itinerary.get("days"):
        carbon_daily.attach_daily_carbon(
            itinerary, request, flights=flights, transport=transport
        )
    return itinerary


class TravelOrchestrator:
    def __init__(self, agents_dir: str):
        self.flights = FlightsAgent(agents_dir)
        self.hotels = HotelsAgent(agents_dir)
        self.activities = ActivitiesAgent(agents_dir)
        self.visa = VisaAgent(agents_dir)
        self.sim = SimAgent(agents_dir)
        self.tips = TipsAgent(agents_dir)
        self.getting_around = GettingAroundAgent(agents_dir)
        self.transport = TransportAgent(agents_dir)
        self.forex = ForexAgent(agents_dir)
        self.places = PlacesAgent(agents_dir)
        self.shopping = ShoppingAgent(agents_dir)
        self.gastronomy = GastronomyAgent(agents_dir)
        self.insurance = InsuranceAgent(agents_dir)
        self.itinerary = ItineraryAgent(agents_dir)
        self.weather = WeatherAgent(agents_dir)
        self.emergency_card = EmergencyCardAgent(agents_dir)
        self.events = EventsAgent(agents_dir)
        self.walking_tours = WalkingToursAgent(agents_dir)
        self.packing_list = PackingListAgent(agents_dir)
        self.pricing_advisor = PricingAdvisorAgent(agents_dir)
        self.stress_test = StressTestAgent(agents_dir)
        self.place_facts = PlaceFactsAgent(agents_dir)
        self.travel_ease = TravelEaseAgent(agents_dir)
        self.layover_details = LayoverDetailsAgent(agents_dir)

    def _facts_agent(self):
        """The place facts agent when the feature is on (tests that build the
        orchestrator by hand may leave it out)."""
        if not settings.place_facts_enabled:
            return None
        return getattr(self, "place_facts", None)

    async def run(self, request: TravelSearchRequest) -> dict:
        """Run all agents: Phase 1 in parallel, Phase 2 sequential."""
        logger.info(
            f"Starting travel planning for {request.origin} -> {request.destination}"
        )

        # Flights deselected (ground-only): skip the costly flights agent and
        # substitute the already-supported empty result; the flight-dependent
        # flows behave exactly as for a flightless search.
        wants_flights_ = wants_flights(request)

        # Phase 1: Run all independent agents in parallel
        phase1_results = await asyncio.gather(
            self.flights.run(request) if wants_flights_ else _empty_flights(),
            self.hotels.run(request),
            self.activities.run(request),
            self.visa.run(request),
            self.sim.run(request),
            self.tips.run(request),
            self.getting_around.run(request),
            self.forex.run(request),
            self.places.run(request),
            self.events.run(request),
            self.walking_tours.run(request),
            self._run_facts(request),
            self.shopping.run(request),
            self.gastronomy.run(request),
            self.insurance.run(request),
            return_exceptions=True,
        )

        def safe(result, fallback):
            if isinstance(result, Exception):
                logger.error(f"Agent failed: {result}")
                return {"error": str(result)}
            return result or fallback

        flights = safe(phase1_results[0], {"results": []})
        hotels = safe(phase1_results[1], {"results": []})
        activities = safe(phase1_results[2], {"results": []})
        visa = safe(phase1_results[3], {"requirement": None})
        sim = safe(phase1_results[4], {"plans": []})
        tips = safe(phase1_results[5], {"tips": []})
        getting_around = safe(phase1_results[6], {"options": []})
        forex = safe(phase1_results[7], {"exchange_rates": []})
        places_to_see = safe(phase1_results[8], {"results": []})
        events = safe(phase1_results[9], {"results": []})
        walking_tours = safe(phase1_results[10], {"results": []})
        # The streaming path re-streams `about_ai` from `enrich`; the sync path
        # has no re-stream, so fill it inline (the orchestrator agent is per
        # request, so `run` already stashed the locale on it).
        walking_tours = (
            await self.walking_tours.enrich(walking_tours)
        ) or walking_tours
        facts = phase1_results[11]
        shopping = safe(phase1_results[12], {"results": []})
        gastronomy = safe(phase1_results[13], {"results": []})
        insurance = safe(phase1_results[14], {"results": []})

        # Phase 2: Itinerary uses activities + hotels
        itinerary = await self.itinerary.run(
            request,
            activities=activities,
            hotels=hotels,
            destinations=request.destinations,
        )

        # Phase 3: Stress-test audits the assembled plan; high findings are
        # fixed by bounded itinerary revisions (adversarial loop)
        outcome = await self._optimize_plan(
            request,
            itinerary,
            {
                "activities": activities,
                "hotels": hotels,
                "flights": flights,
                "visa": visa,
            },
        )
        itinerary, stress_test = outcome.itinerary, outcome.stress

        # Transport (additive): only when a ground mode was requested, so the
        # default search is byte-for-byte unchanged. Computed before the daily
        # carbon so a ground-only trip can feed its CO2e onto the travel days.
        transport = None
        if _wants_transport(request):
            try:
                transport = (await self.transport.run(request)) or {"legs": []}
            except Exception as e:  # noqa: BLE001 — never break the search
                logger.error(f"Transport agent failed: {e}")
                transport = {"error": str(e)}

        itinerary = _with_daily_carbon(itinerary, request, flights, transport=transport)

        out = {
            "stress_test": stress_test,
            "flights": flights,
            "hotels": hotels,
            "activities": activities,
            "places_to_see": places_to_see,
            "shopping": shopping,
            "gastronomy": gastronomy,
            "insurance": insurance,
            "walking_tours": walking_tours,
            "events": events,
            "visa": visa,
            "sim": sim,
            "tips": tips,
            "getting_around": getting_around,
            "forex": forex,
            "itinerary": itinerary,
        }
        if facts is not None:
            out["facts"] = safe(facts, {"places": []})
        if transport is not None:
            out["transport"] = transport
        # Coverage safety net (parity with the streaming path): flag multi-city
        # stops that came back empty on each per-city list section.
        for _sec in _MULTI_CITY_LIST_SECTIONS:
            coverage.attach_missing_cities(request, out.get(_sec), section=_sec)
        return out

    async def _run_facts(self, request: TravelSearchRequest):
        agent = self._facts_agent()
        return None if agent is None else await agent.run(request)

    async def _build_layover_details(
        self, request: TravelSearchRequest, flights_result: dict
    ) -> dict | None:
        """Pre-compute one LayoverDetails per distinct ``(airport, bucket)``
        across every flight layover, bounded + deduped, for the modal to open
        instantly (streamed with the search and cached with it).

        Returns the ``layover_details`` event payload's ``data`` (an ``airports``
        list) or ``None`` when there is nothing to send (feature off, no flights,
        no layovers, or every compute errored). Never raises — layover enrichment
        must never break search."""
        if not settings.layover_details_enabled:
            return None
        try:
            targets = layover_details_svc.collect_layover_targets(flights_result)
        except Exception as e:  # pragma: no cover - collect is pure
            logger.warning("Layover target collection failed: %s", e)
            return None
        if not targets:
            return None

        # Bound the work: a deterministic cap on distinct (airport, bucket)
        # computes (ordered airport then bucket so the cap is stable).
        max_targets = max(1, int(getattr(settings, "layover_prefetch_max_targets", 12)))
        targets.sort(
            key=lambda t: (
                t["airport_code"],
                layover_details_svc.BUCKET_ORDER.index(t["bucket"])
                if t["bucket"] in layover_details_svc.BUCKET_ORDER
                else 99,
            )
        )
        targets = targets[:max_targets]

        concurrency = max(1, int(getattr(settings, "layover_prefetch_concurrency", 3)))
        sem = asyncio.Semaphore(concurrency)

        # Per-run cache so the heavy work runs ONCE, never per bucket: the
        # authoritative transit rules (visa agent + crawler) are per country,
        # memoized by a shared awaitable Task so concurrent buckets of the same
        # country await the same single computation. The AI generation + review
        # calls run per (airport, bucket); there is NO network fetch (v3.1).
        transit_cache: dict[str, asyncio.Task] = {}
        resolved_cache: dict[str, dict] = {}

        def _airport(code: str, city: str | None) -> dict:
            if code not in resolved_cache:
                resolved_cache[code] = layover_details_svc.resolve_airport(
                    code, None, city, None
                )
            return resolved_cache[code]

        def _transit(country: str | None) -> asyncio.Task | None:
            if not country:
                return None
            key = country.strip().lower()
            if key not in transit_cache:
                transit_cache[key] = asyncio.create_task(
                    layover_details_svc.build_transit_base(self.visa, request, country)
                )
            return transit_cache[key]

        async def one(target: dict) -> dict | None:
            async with sem:
                try:
                    airport = _airport(target["airport_code"], target.get("city"))
                    transit_task = _transit(airport.get("country"))
                    transit_base = await transit_task if transit_task else None
                    details = await self.layover_details.build_for_search(
                        request,
                        airport_code=target["airport_code"],
                        bucket=target["bucket"],
                        minutes=target.get("minutes"),
                        city=target.get("city"),
                        transit_base=transit_base,
                    )
                except Exception as e:
                    logger.warning(
                        "Layover details compute failed for %s/%s: %s",
                        target["airport_code"],
                        target["bucket"],
                        e,
                    )
                    return None
                # An AI error (spend cap etc.) or a nothing-to-show (None) is
                # skipped, not shown.
                if not isinstance(details, dict) or details.get("error"):
                    return None
                return {"target": target, "details": details}

        computed = await asyncio.gather(*(one(t) for t in targets))

        # Group by airport, keyed by bucket.
        airports: dict[str, dict] = {}
        for item in computed:
            if not item:
                continue
            target, details = item["target"], item["details"]
            code = target["airport_code"]
            ap = details.get("airport") or {}
            entry = airports.setdefault(
                code,
                {
                    "airport_code": code,
                    "city": ap.get("city") or target.get("city"),
                    "country": ap.get("country"),
                    "buckets": {},
                },
            )
            # Prefer the most complete airport labels seen across buckets.
            entry["city"] = entry["city"] or ap.get("city")
            entry["country"] = entry["country"] or ap.get("country")
            entry["buckets"][target["bucket"]] = details

        airports_list = [a for a in airports.values() if a["buckets"]]
        if not airports_list:
            return None
        return {"airports": airports_list}

    async def _optimize_plan(
        self,
        request: TravelSearchRequest,
        itinerary: dict | None,
        results: dict,
        on_progress=None,
    ) -> "itinerary_optimization.OptimizationOutcome":
        """Stress-test ``itinerary``; while it has HIGH findings the plan can
        fix, let the itinerary agent revise it with them as must-fix
        constraints and re-check (``services/itinerary_optimization.py``:
        until none is left, at most ``ITINERARY_MAX_REVISIONS`` rounds within
        ``ITINERARY_REVIEW_BUDGET_S``; a clean plan costs one stress-test
        call). ``on_progress`` hears about every round."""

        async def run_stress(itin: dict, prior: list[dict] | None):
            kw = {
                "itinerary": itin,
                "flights": results.get("flights"),
                "visa": results.get("visa"),
                "weather": results.get("weather"),
                "hotels": results.get("hotels"),
            }
            if prior:
                kw["prior_findings"] = prior
            return await self.stress_test.run(request, **kw)

        async def run_revision(itin: dict, must_fix: list[dict]):
            return await self.itinerary.run(
                request,
                activities=results.get("activities") or {},
                hotels=results.get("hotels") or {},
                destinations=request.destinations,
                must_fix=must_fix,
                previous_itinerary=itin,
            )

        return await itinerary_optimization.optimize(
            itinerary,
            run_stress,
            run_revision,
            check=trip_checks.for_search(request, results),
            on_progress=on_progress,
        )

    async def stream_run(self, request: TravelSearchRequest):
        """Stream results with a static-first, AI-enhanced pattern.

        Phase 0 (instant, < 1s):
            Yield static/pre-computed results for visa, SIM, and tips from
            Python lookup tables.  These appear on the UI immediately.

        Phase 1 (parallel AI agents):
            Launch all 7 specialist agents concurrently.  As each completes,
            yield its result.  For visa/sim/tips this replaces the static
            version.  Itinerary starts as soon as activities + hotels arrive.

        Phase 2 (itinerary):
            Wait for the itinerary agent with keepalive pings; fall back to
            the template builder after 60 s. The itinerary streams at once;
            the stress test then audits it, and HIGH findings the plan can
            fix trigger revision rounds until none is left
            (``services/itinerary_optimization.py``, bounded by
            ``ITINERARY_MAX_REVISIONS`` and ``ITINERARY_REVIEW_BUDGET_S``).
            Every round is announced with an ``agent_status`` event for
            ``stress_test`` (``phase``, ``round``, ``max_rounds``, ``high``).
            A revised plan re-streams as ``itinerary`` right before the final
            ``stress_test`` (medium/low findings, advisories, open issues,
            ``mitigated``, ``iterations``, ``rounds``, ``resolved``).
        """
        import json

        from .static_results import (
            get_confidence_score,
            get_static_emergency_card,
            get_static_forex,
            get_static_getting_around,
            get_static_sim,
            get_static_tips,
            get_static_transport,
            get_static_visa,
        )

        wants_transport = _wants_transport(request)
        wants_flights_ = wants_flights(request)

        # ── Phase 0: Instant static results ──────────────────────────────
        static_visa = get_static_visa(request)
        static_sim = get_static_sim(request)
        static_tips = get_static_tips(request)
        static_getting_around = get_static_getting_around(request)
        static_forex = get_static_forex(request)

        if static_visa:
            yield f"data: {json.dumps({'type': 'visa', 'data': _attach_verification('visa', static_visa, request, pending=_verification_on(), source='static'), 'source': 'static'})}\n\n"
        if static_sim:
            yield f"data: {json.dumps({'type': 'sim', 'data': _attach_verification('sim', static_sim, request, source='static'), 'source': 'static'})}\n\n"
        if static_tips:
            yield f"data: {json.dumps({'type': 'tips', 'data': _attach_verification('tips', static_tips, request, source='static'), 'source': 'static'})}\n\n"
        if static_getting_around:
            yield f"data: {json.dumps({'type': 'getting_around', 'data': _attach_verification('getting_around', static_getting_around, request, source='static'), 'source': 'static'})}\n\n"
        if static_forex:
            yield f"data: {json.dumps({'type': 'forex', 'data': _attach_verification('forex', static_forex, request, source='static'), 'source': 'static'})}\n\n"
        # Transport (additive): instant station-level skeleton, ground modes only.
        # No verification chip (derived/estimate data — honest-label rules).
        if wants_transport:
            yield f"data: {json.dumps({'type': 'transport', 'data': get_static_transport(request), 'source': 'static'})}\n\n"

        confidence = get_confidence_score(request)
        if confidence:
            yield f"data: {json.dumps({'type': 'confidence', 'data': confidence, 'source': 'static'})}\n\n"

        static_emergency = get_static_emergency_card(request)
        if static_emergency:
            yield f"data: {json.dumps({'type': 'emergency_card', 'data': _attach_verification('emergency_card', static_emergency, request, pending=_verification_on(), source='static'), 'source': 'static'})}\n\n"

        logger.info(
            "Static results yielded for visa/sim/tips/getting_around/forex/confidence/emergency_card"
        )

        # Notify frontend that AI agents are starting
        for name in (
            [
                "flights",
                "weather",
                "hotels",
                "activities",
                "places_to_see",
                "shopping",
                "gastronomy",
                "insurance",
                "walking_tours",
                "events",
                "visa",
                "sim",
                "tips",
                "emergency_card",
                "getting_around",
                "forex",
                "packing_list",
                "pricing_advisor",
            ]
            + (["facts"] if self._facts_agent() is not None else [])
            + (["transport"] if wants_transport else [])
        ):
            yield f"data: {json.dumps({'type': 'agent_status', 'agent': name, 'status': 'searching'})}\n\n"

        # ── Phase 1: Parallel AI agents (fast — no web searches) ────────
        results = {}
        # One image ledger for the whole search run: no photo (illustrative or
        # the item's own) is shown twice within a section or across sections.
        image_ledger = item_images.ImageLedger()
        queue: asyncio.Queue = asyncio.Queue()
        itinerary_task = None
        packing_list_task = None
        pricing_advisor_task = None
        travel_ease_task = None
        stress_test_task = None
        stress_started_at = None
        # Layover Details v2: pre-fetch per (airport, bucket) once flights are in
        layover_task = None

        async def run_agent(name: str, coro):
            try:
                # Generous ceiling (covers semaphore queueing) — a hung agent
                # must never stall the stream or hold its section in limbo
                result = await asyncio.wait_for(coro, timeout=240)
            except TimeoutError:
                logger.error(f"Agent {name} timed out after 240s")
                result = {"error": "timed out"}
            except Exception as e:
                logger.error(f"Agent {name} failed: {e}")
                result = {"error": str(e)}
            await queue.put((name, result))

        phase1_agents = {
            "flights": self.flights,
            "weather": self.weather,
            "hotels": self.hotels,
            "activities": self.activities,
            "places_to_see": self.places,
            "shopping": self.shopping,
            "gastronomy": self.gastronomy,
            "insurance": self.insurance,
            "walking_tours": self.walking_tours,
            "events": self.events,
            "visa": self.visa,
            "sim": self.sim,
            "tips": self.tips,
            "emergency_card": self.emergency_card,
            "getting_around": self.getting_around,
            "forex": self.forex,
        }
        # Transport (additive): joins the Phase-1 fan-out only when a ground
        # mode was requested, so the default agent set is unchanged.
        if wants_transport:
            phase1_agents["transport"] = self.transport

        # Flights deselected (ground-only): skip the costly flights agent but
        # keep the wire contract identical — an empty flights result streams as
        # the `flights` section, exactly the already-supported "no flights"
        # state (so an older SPA that still shows a flights card is unaffected).
        # The flight-dependent flows (pricing-advisor ≥3 gate, layover, daily
        # carbon, trip cost, stress-test) see the empty result as today.
        def _coro_for(name, agent):
            if name == "flights" and not wants_flights_:
                return _empty_flights()
            return agent.run(request)

        phase1_tasks = [
            asyncio.create_task(run_agent(name, _coro_for(name, agent)))
            for name, agent in phase1_agents.items()
        ]

        # Place facts: the crawler's facts stream as soon as they arrive
        # (Phase 0, `source: crawler`); the agent awaits the same fetch and
        # fills only the groups the crawler left empty (docs/Place-Facts.md)
        facts_agent = self._facts_agent()
        if facts_agent is not None:
            crawler_task = asyncio.create_task(crawler_section(request))
            phase0_queued = asyncio.Event()

            async def facts_phase0():
                try:
                    section = await asyncio.shield(crawler_task)
                except Exception as e:
                    logger.warning(f"Place facts crawler step failed: {e}")
                    section = None
                await queue.put((_FACTS_PHASE0, section))
                phase0_queued.set()

            async def facts_ai():
                result = await facts_agent.run(
                    request, crawler=asyncio.shield(crawler_task)
                )
                # The crawler yield always goes first, even when the agent
                # answers at once (no gaps, or an instant error)
                await phase0_queued.wait()
                return result

            phase1_tasks.append(asyncio.create_task(facts_phase0()))
            phase1_tasks.append(asyncio.create_task(run_agent("facts", facts_ai())))

        _STATIC_BACKED = {
            "visa",
            "sim",
            "tips",
            "getting_around",
            "forex",
            "emergency_card",
            # Transport carries a Phase-0 station skeleton; retain it if the AI
            # errors. Only ever in the agent set when a ground mode is wanted.
            "transport",
        }

        # Sections whose earlier yield (crawler facts) survives an AI error
        retained: set[str] = set()

        # Enrichment starts per-agent as soon as each Phase 1 result arrives
        enrich_queue: asyncio.Queue = asyncio.Queue()
        enrich_tasks = []
        # Sections yielded with verification.pending=True awaiting a re-yield
        awaiting_enrichment: set[str] = set()
        images_finished: set[str] = set()  # second image pass started
        # Source label for a re-yield ("static" when the retained Phase-0 data
        # of a static-backed section is what got verified)
        enrich_source: dict[str, str] = {}

        async def enrich_agent(name: str, agent, data: dict):
            """URL enrichment, then images + independent verification; puts
            exactly ONE item on the queue (the drain counts one per task)."""
            import copy

            out = None
            try:
                if agent is not None and hasattr(agent, "enrich"):
                    out = await agent.enrich(copy.deepcopy(data))
            except Exception as e:
                logger.warning(f"URL enrichment failed for {name}: {e}")
                out = None
            try:
                processed = await _post_process(
                    name, out if out is not None else data, request, ledger=image_ledger
                )
                if processed is not None:
                    out = processed
            except Exception as e:  # pragma: no cover - services never raise
                logger.warning(f"Post-processing failed for {name}: {e}")
            await enrich_queue.put((name, out))

        async def finish_images(name: str, data: dict):
            """The slow half of the images (web search, vision check): the
            section re-streams once more when every item has one."""
            out = await item_images.complete_images(
                name, data, request, ledger=image_ledger
            )
            await enrich_queue.put((name, out if out is not data else None))

        for _ in range(len(phase1_tasks)):
            name, result = await queue.get()
            if name == _FACTS_PHASE0:
                from ..services.place_facts import has_facts, public

                if has_facts(result) and "facts" not in results:
                    section = _attach_verification(
                        "facts", public(result), request, source="crawler"
                    )
                    yield f"data: {json.dumps({'type': 'facts', 'data': section, 'source': 'crawler'})}\n\n"
                    # From here an AI error must not replace the crawler facts
                    retained.add("facts")
                continue
            results[name] = result
            # Coverage safety net: flag any multi-city stop that came back with
            # no items (attached before first paint so the enrichment deep-copy
            # carries it to the re-yield too).
            if name in _MULTI_CITY_LIST_SECTIONS:
                coverage.attach_missing_cities(request, result, section=name)

            if (name in _STATIC_BACKED or name in retained) and result.get("error"):
                logger.info(f"Agent {name} errored, retaining Phase 0 static data")
                # The retained static visa / emergency card is still shown, so
                # it still gets independently verified in the background.
                static_shown = {
                    "visa": static_visa,
                    "emergency_card": static_emergency,
                }.get(name)
                if (
                    static_shown
                    and name in _LOGISTICS_VERIFY_SECTIONS
                    and _verification_on()
                ):
                    enrich_source[name] = "static"
                    enrich_tasks.append(
                        asyncio.create_task(enrich_agent(name, None, static_shown))
                    )
            elif name == "facts" and result.get("error"):
                # Optional section: an error is never sent (the card stays
                # hidden) so it can neither replace crawler facts nor make the
                # whole run uncacheable
                logger.info(
                    "Place facts unavailable (%s); section not sent",
                    result.get("error_code") or "error",
                )
            else:
                pending = not result.get("error") and (
                    (
                        name in _ENRICH_PENDING
                        and _enrich_does_work(phase1_agents.get(name))
                    )
                    or (
                        _verification_on()
                        and (
                            name in _ITEM_VERIFY_SECTIONS
                            or name in _LOGISTICS_VERIFY_SECTIONS
                        )
                    )
                )
                if pending:
                    awaiting_enrichment.add(name)
                first_paint = result
                if pending and _verification_on() and name in _ITEM_VERIFY_SECTIONS:
                    # Per-item "Checking…" chips until the verifiers report
                    first_paint = item_verification.mark_pending(name, result, request)
                section = _attach_verification(
                    name, first_paint, request, pending=pending
                )
                yield f"data: {json.dumps({'type': name, 'data': section, 'source': 'ai'})}\n\n"

            # Start enrichment immediately for this agent
            if not result.get("error"):
                agent = phase1_agents.get(name)
                if agent:
                    enrich_tasks.append(
                        asyncio.create_task(enrich_agent(name, agent, result))
                    )

            if (
                itinerary_task is None
                and "activities" in results
                and "hotels" in results
            ):
                logger.info("Starting itinerary agent (activities+hotels ready)")
                itinerary_task = asyncio.create_task(
                    self.itinerary.run(
                        request,
                        activities=results["activities"],
                        hotels=results["hotels"],
                        destinations=request.destinations,
                    )
                )

            # Deferred: packing_list starts when activities ready AND weather done
            if (
                packing_list_task is None
                and "activities" in results
                and (
                    "weather" in results
                    or (results.get("weather", {}) or {}).get("error")
                )
            ):
                logger.info("Starting packing_list agent")
                packing_list_task = asyncio.create_task(
                    self.packing_list.run(
                        request,
                        weather=results.get("weather"),
                        activities=results.get("activities"),
                        flights=results.get("flights"),
                    )
                )

            # Deferred: travel_ease (agentic Travel Ease) starts once the visa
            # specialist has answered, so its visa_ease is grounded in real
            # entry rules. An AI error keeps the Phase-0 static score.
            if travel_ease_task is None and "visa" in results:
                logger.info("Starting travel_ease agent (visa ready)")
                travel_ease_task = asyncio.create_task(
                    self.travel_ease.run(request, visa=results.get("visa"))
                )

            # Deferred: pricing_advisor starts when flights ready (with valid results)
            flights_result = results.get("flights", {})
            if (
                pricing_advisor_task is None
                and "flights" in results
                and not flights_result.get("error")
                and len(flights_result.get("results", [])) >= 3
                # No priced fare, no advisor: it would have nothing to judge.
                # The agent works out the per-person average itself.
                and fares_per_person(flights_result, party_size(request))
            ):
                logger.info("Starting pricing_advisor agent")
                pricing_advisor_task = asyncio.create_task(
                    self.pricing_advisor.run(request, flights=flights_result)
                )

            # Layover Details v2: once flights are known, pre-compute every
            # distinct (airport, bucket) layover in the background and stream it
            # with the search (cached with the run) so the modal opens instantly.
            # Layovers are stable from the first flights result (URL enrichment
            # only adds booking links), so start as soon as flights arrive.
            if (
                layover_task is None
                and name == "flights"
                and not result.get("error")
                and settings.layover_details_enabled
            ):
                layover_task = asyncio.create_task(
                    self._build_layover_details(request, result)
                )

        # ── Phase 2: Drain remaining enrichments + itinerary + deferred ─────────────
        if itinerary_task is None:
            itinerary_task = asyncio.create_task(
                self.itinerary.run(
                    request,
                    activities=results.get("activities", {}),
                    hotels=results.get("hotels", {}),
                    destinations=request.destinations,
                )
            )

        if packing_list_task is None:
            packing_list_task = asyncio.create_task(
                self.packing_list.run(
                    request,
                    weather=results.get("weather"),
                    activities=results.get("activities", {}),
                    flights=results.get("flights"),
                )
            )

        if pricing_advisor_task is None and fares_per_person(
            results.get("flights"), party_size(request)
        ):
            pricing_advisor_task = asyncio.create_task(
                self.pricing_advisor.run(request, flights=results.get("flights"))
            )

        if travel_ease_task is None:
            travel_ease_task = asyncio.create_task(
                self.travel_ease.run(request, visa=results.get("visa"))
            )

        enriched_count = 0
        itinerary_done = False
        stress_done = False
        travel_ease_done = travel_ease_task is None
        packing_done = packing_list_task is None
        pricing_done = pricing_advisor_task is None
        # The layover pre-fetch is best-effort and MUST NOT hold the search
        # stream: it streams opportunistically from the loop below the instant it
        # is ready, and if it is not ready by the time the real search work is
        # done it gets only a short grace (below) before the stream finishes
        # without it — the modal then falls back to the on-demand endpoint. It is
        # deliberately NOT part of the while-loop exit condition, so a slow
        # pre-fetch can never keep the connection open long enough for the
        # gateway to 502 or leave the client with partial results.
        layover_done = layover_task is None
        layover_grace = max(0, int(getattr(settings, "layover_prefetch_grace_s", 6)))
        # Deferred agents share the LLM concurrency semaphore with ~12
        # enrichment calls, so under contention they can sit queued for a
        # while before their first token — deadlines must absorb that.
        itinerary_timeout = 60
        deferred_timeout = 120
        # travel_ease makes two serial model calls (draft + self-critique), so it
        # gets a slightly larger budget than the single-call deferred agents.
        travel_ease_timeout = 150
        # The stress test runs the adversarial review loop (stress test →
        # revise on high findings → re-check, until none is left), which
        # bounds each call itself (90 s stress, 60 s revision) and the whole
        # review (ITINERARY_REVIEW_BUDGET_S); this outer deadline is only a
        # safety net.
        stress_timeout = itinerary_optimization.outer_deadline()
        timer_start = asyncio.get_event_loop().time()
        # What the review loop is doing, for the traveller: one agent_status
        # event per model call of a round (drained by the loop below).
        review_progress: list[dict] = []

        def start_stress_test(itinerary_data: dict):
            nonlocal stress_test_task, stress_started_at
            stress_test_task = asyncio.create_task(
                self._optimize_plan(
                    request, itinerary_data, results, review_progress.append
                )
            )
            stress_started_at = asyncio.get_event_loop().time()

        while (
            enriched_count < len(enrich_tasks)
            or not itinerary_done
            or not packing_done
            or not pricing_done
            or not travel_ease_done
            or not stress_done
        ):
            now = asyncio.get_event_loop().time()
            elapsed = now - timer_start

            # Layover Details pre-fetch: stream the event as soon as it is ready,
            # WITHOUT gating the loop (not in the while condition above), so it
            # never holds the search stream open. If it is still running when the
            # real work finishes, the post-loop grace below waits briefly and
            # then lets the stream finish without it (the modal falls back to the
            # on-demand endpoint).
            if not layover_done and layover_task is not None and layover_task.done():
                try:
                    layover_data = layover_task.result()
                except Exception as e:
                    logger.warning("Layover details pre-fetch failed: %s", e)
                    layover_data = None
                if layover_data:
                    yield f"data: {json.dumps({'type': 'layover_details', 'data': layover_data})}\n\n"
                layover_done = True

            while review_progress and not stress_done:
                step = review_progress.pop(0)
                # A snapshot rides the progress step as an additive, backward-
                # compatible preview: older SPAs ignore the unknown type, the
                # final `stress_test` emit below is unchanged. Pull it out so
                # the `agent_status` event stays byte-for-byte as before.
                snapshot = step.pop("snapshot", None)
                yield f"data: {json.dumps({'type': 'agent_status', 'agent': 'stress_test', 'status': 'searching', **step})}\n\n"
                if snapshot is not None:
                    yield f"data: {json.dumps({'type': 'stress_test_partial', 'data': snapshot})}\n\n"

            if not itinerary_done and elapsed > itinerary_timeout:
                itinerary_task.cancel()
                logger.warning("Itinerary agent timed out after %ds", itinerary_timeout)
                itinerary = self._build_fallback_itinerary(
                    request, results.get("activities", {}), results.get("hotels", {})
                )
                yield f"data: {json.dumps({'type': 'itinerary', 'data': _attach_verification('itinerary', _with_daily_carbon(itinerary, request, results.get('flights'), transport=results.get('transport')), request)})}\n\n"
                itinerary_done = True
                yield f"data: {json.dumps({'type': 'agent_status', 'agent': 'stress_test', 'status': 'searching'})}\n\n"
                start_stress_test(itinerary)
                continue

            if not packing_done and elapsed > deferred_timeout:
                if packing_list_task:
                    packing_list_task.cancel()
                logger.warning(
                    "Packing list agent timed out after %ds — using template fallback",
                    deferred_timeout,
                )
                fallback_packing = self._build_fallback_packing_list(request)
                yield f"data: {json.dumps({'type': 'packing_list', 'data': _attach_verification('packing_list', fallback_packing, request, source='static'), 'source': 'static'})}\n\n"
                packing_done = True
                continue

            if not pricing_done and elapsed > deferred_timeout:
                if pricing_advisor_task:
                    pricing_advisor_task.cancel()
                logger.warning(
                    "Pricing advisor agent timed out after %ds", deferred_timeout
                )
                pricing_done = True
                continue

            if not travel_ease_done and elapsed > travel_ease_timeout:
                if travel_ease_task:
                    travel_ease_task.cancel()
                logger.warning(
                    "Travel ease agent timed out after %ds — keeping static score",
                    travel_ease_timeout,
                )
                travel_ease_done = True
                continue

            if not itinerary_done and itinerary_task.done():
                try:
                    itinerary = itinerary_task.result()
                    if not itinerary or not itinerary.get("days"):
                        raise ValueError("Empty itinerary result")
                except Exception as e:
                    logger.warning(
                        f"Itinerary agent returned bad result ({e}), using fallback"
                    )
                    itinerary = self._build_fallback_itinerary(
                        request,
                        results.get("activities", {}),
                        results.get("hotels", {}),
                    )
                yield f"data: {json.dumps({'type': 'itinerary', 'data': _attach_verification('itinerary', _with_daily_carbon(itinerary, request, results.get('flights'), transport=results.get('transport')), request)})}\n\n"
                itinerary_done = True
                yield f"data: {json.dumps({'type': 'agent_status', 'agent': 'stress_test', 'status': 'searching'})}\n\n"
                start_stress_test(itinerary)
                continue

            if not stress_done and stress_test_task and stress_test_task.done():
                try:
                    outcome = stress_test_task.result()
                    stress_result = outcome.stress
                    if outcome.revised and outcome.itinerary:
                        # The plan was revised to fix high-risk findings: the
                        # improved itinerary replaces the first one (same
                        # event type; the UI swaps it in) before its audit.
                        yield f"data: {json.dumps({'type': 'itinerary', 'data': _attach_verification('itinerary', _with_daily_carbon(outcome.itinerary, request, results.get('flights'), transport=results.get('transport')), request)})}\n\n"
                except Exception as e:
                    logger.warning(f"Stress test agent failed: {e}")
                    stress_result = {"error": str(e)}
                if not isinstance(stress_result, dict):
                    stress_result = {"error": "Invalid stress-test result"}
                # Errors are sent as section data too — the UI renders its
                # graceful "health check unavailable" state instead of a
                # section that never resolves.
                yield f"data: {json.dumps({'type': 'stress_test', 'data': _attach_verification('stress_test', stress_result, request), 'source': 'ai'})}\n\n"
                if stress_result.get("error"):
                    yield f"data: {json.dumps({'type': 'agent_status', 'agent': 'stress_test', 'status': 'done'})}\n\n"
                stress_done = True
                continue

            if (
                not stress_done
                and stress_started_at is not None
                and asyncio.get_event_loop().time() - stress_started_at > stress_timeout
            ):
                if stress_test_task:
                    stress_test_task.cancel()
                logger.warning("Stress test agent timed out after %ds", stress_timeout)
                yield f"data: {json.dumps({'type': 'stress_test', 'data': {'error': 'timed out'}, 'source': 'ai'})}\n\n"
                yield f"data: {json.dumps({'type': 'agent_status', 'agent': 'stress_test', 'status': 'done'})}\n\n"
                stress_done = True
                continue

            if not packing_done and packing_list_task and packing_list_task.done():
                try:
                    packing_result = packing_list_task.result()
                except Exception as e:
                    logger.warning(f"Packing list agent failed: {e}")
                    packing_result = {"error": str(e)}
                if not packing_result.get("error"):
                    yield f"data: {json.dumps({'type': 'packing_list', 'data': _attach_verification('packing_list', packing_result, request), 'source': 'ai'})}\n\n"
                else:
                    # Never leave the section empty — a template list beats silence.
                    fallback_packing = self._build_fallback_packing_list(request)
                    yield f"data: {json.dumps({'type': 'packing_list', 'data': _attach_verification('packing_list', fallback_packing, request, source='static'), 'source': 'static'})}\n\n"
                packing_done = True
                continue

            if (
                not pricing_done
                and pricing_advisor_task
                and pricing_advisor_task.done()
            ):
                try:
                    pricing_result = pricing_advisor_task.result()
                except Exception as e:
                    logger.warning(f"Pricing advisor agent failed: {e}")
                    pricing_result = {"error": str(e)}
                # Sent only with both verdicts known (is_showable): the web app
                # from before this rule draws a status and a tip whatever
                # it is sent
                if is_showable(pricing_result):
                    yield f"data: {json.dumps({'type': 'pricing_advisor', 'data': _attach_verification('pricing_advisor', pricing_result, request), 'source': 'ai'})}\n\n"
                pricing_done = True
                continue

            if not travel_ease_done and travel_ease_task and travel_ease_task.done():
                try:
                    ease_result = travel_ease_task.result()
                except Exception as e:
                    logger.warning(f"Travel ease agent failed: {e}")
                    ease_result = {"error": str(e)}
                # Static-first: an AI error keeps the Phase-0 static score
                # (the frontend already shows it), so nothing is sent on error.
                if not ease_result.get("error"):
                    yield f"data: {json.dumps({'type': 'confidence', 'data': ease_result, 'source': 'ai'})}\n\n"
                travel_ease_done = True
                continue

            try:
                name, enriched = await asyncio.wait_for(enrich_queue.get(), timeout=3)
                enriched_count += 1
                if enriched is not None:
                    src = enrich_source.get(name, "ai")
                    # Verification may have dropped a contradicted item (e.g. a
                    # permanently-closed attraction). Keep results[name] in step
                    # so a later consumer — the fallback itinerary, deferred
                    # agents not yet started — never schedules a removed item.
                    if name in _ITEM_VERIFY_SECTIONS and not enriched.get("error"):
                        results[name] = enriched
                    section = _attach_verification(name, enriched, request, source=src)
                    yield f"data: {json.dumps({'type': name, 'data': section, 'source': src})}\n\n"
                    logger.info(f"Streamed enriched/verified section {name} ({src})")
                elif name in awaiting_enrichment:
                    # Enrichment failed — resolve the pending label on the
                    # unenriched data rather than leaving "Checking…" forever.
                    section = _attach_verification(name, results[name], request)
                    yield f"data: {json.dumps({'type': name, 'data': section, 'source': 'ai'})}\n\n"
                awaiting_enrichment.discard(name)
                shown = enriched if enriched is not None else results.get(name)
                if (
                    _images_on()
                    and name in _IMAGE_SECTIONS
                    and name not in images_finished
                ):
                    images_finished.add(name)
                    if item_images.missing_images(name, shown):
                        enrich_tasks.append(
                            asyncio.create_task(finish_images(name, shown))
                        )
            except TimeoutError:
                yield ": keepalive\n\n"

        # The real search work is done. Give the best-effort layover pre-fetch a
        # SHORT grace to land (it has usually finished during Phase 2 already);
        # if it is not ready in time, finish the stream without it rather than
        # holding the connection open — the modal falls back to the on-demand
        # endpoint. Never raises; always cancels a still-running task so it does
        # not leak past the stream.
        if not layover_done and layover_task is not None:
            # Wait at most ``layover_grace`` for it; ``asyncio.wait`` does not
            # cancel on timeout, so we cancel explicitly below — a not-ready
            # pre-fetch is abandoned (the modal uses the on-demand fallback)
            # rather than holding the stream open.
            finished, _ = await asyncio.wait({layover_task}, timeout=layover_grace)
            if layover_task in finished:
                try:
                    layover_data = layover_task.result()
                    if layover_data:
                        yield f"data: {json.dumps({'type': 'layover_details', 'data': layover_data})}\n\n"
                except Exception as e:  # never let enrichment break the stream
                    logger.warning("Layover details pre-fetch failed: %s", e)
            else:
                logger.info(
                    "Layover details pre-fetch not ready within %ds grace — "
                    "finishing search; modal will use on-demand fallback",
                    layover_grace,
                )
            if not layover_task.done():
                layover_task.cancel()

        yield f"data: {json.dumps({'type': 'done'})}\n\n"

    # ------------------------------------------------------------------
    @staticmethod
    def _build_fallback_packing_list(request: TravelSearchRequest) -> dict:
        """Template packing list — no AI call, used when the agent fails.

        Matches the packing_list agent's schema (categories → items with
        essential/note flags) so the UI renders it identically.
        """
        interests = [i.lower() for i in (request.interests or [])]

        def item(name: str, essential: bool = False, note: str | None = None) -> dict:
            return {"item": name, "essential": essential, "note": note}

        activity_gear = [item("Comfortable walking shoes", essential=True)]
        if any(i in interests for i in ("adventure", "hiking", "nature")):
            activity_gear += [item("Hiking layers"), item("Reusable water bottle")]
        if any(i in interests for i in ("beach", "swimming")):
            activity_gear += [item("Swimwear"), item("Sunscreen SPF 50")]
        if any(i in interests for i in ("food", "nightlife")):
            activity_gear.append(item("One smart-casual outfit"))

        categories = [
            {
                "name": "Documents",
                "icon": "📄",
                "items": [
                    item(
                        "Passport",
                        essential=True,
                        note="Valid 6+ months beyond return date",
                    ),
                    item("Visa / entry confirmations", essential=True),
                    item("Travel insurance details", essential=True),
                    item("Flight and hotel confirmations", essential=True),
                    item("Payment cards + some cash", essential=True),
                ],
            },
            {
                "name": "Clothing",
                "icon": "👕",
                "items": [
                    item(
                        "Outfits for each day",
                        essential=True,
                        note="Check the Weather section for conditions per city",
                    ),
                    item("Light rain jacket"),
                    item("Sleepwear and underwear", essential=True),
                ],
            },
            {
                "name": "Electronics",
                "icon": "🔌",
                "items": [
                    item("Phone + charger", essential=True),
                    item("Universal power adapter", essential=True),
                    item("Power bank"),
                ],
            },
            {
                "name": "Medications & Health",
                "icon": "💊",
                "items": [
                    item(
                        "Personal prescriptions",
                        essential=True,
                        note="Carry in original packaging",
                    ),
                    item("Basic first-aid / painkillers"),
                    item("Hand sanitiser"),
                ],
            },
            {"name": "Activity Gear", "icon": "🎒", "items": activity_gear},
            {
                "name": "Destination-Specific",
                "icon": "📍",
                "items": [
                    item("Offline maps for each city"),
                    item("Local SIM / eSIM plan", note="See the SIM Cards section"),
                ],
            },
        ]
        return {
            "categories": categories,
            "luggage_note": "Check your airline's baggage allowance before packing.",
            "total_items": sum(len(c["items"]) for c in categories),
        }

    # ------------------------------------------------------------------
    def _build_fallback_itinerary(
        self,
        request: TravelSearchRequest,
        activities: dict,
        hotels: dict,
    ) -> dict:
        """Template-based itinerary — no AI call, instant, used as fallback."""
        nights = (
            (request.return_date - request.departure_date).days
            if request.return_date
            else 7
        )
        nights = min(nights, MAX_TRIP_DAYS)
        # Like the itinerary agent: nothing that alone costs more than the
        # whole budget is scheduled (no-op without a budget)
        activity_list = [
            a
            for a in budget_fit.affordable(activities.get("results") or [])
            if not a.get("error")
        ]
        hotel_name = (
            budget_fit.cheapest_first_if_all_over(hotels["results"])[0].get(
                "name", "your hotel"
            )
            if hotels.get("results")
            else "your hotel"
        )

        themes = [
            "Arrival & First Impressions",
            *[f"Day {i + 2} — Exploration" for i in range(max(0, nights - 2))],
            "Last Day & Departure",
        ]

        days = []
        act_idx = 0
        total_cost = 0.0

        for day_num in range(1, nights + 2):
            date_str = (
                request.departure_date + timedelta(days=day_num - 1)
            ).isoformat()
            is_first = day_num == 1
            is_last = day_num == nights + 1
            theme = themes[min(day_num - 1, len(themes) - 1)]

            slots = []
            if is_first:
                slots = [
                    {
                        "time_of_day": "morning",
                        "activity": f"Arrive at {request.destination}, transfer to {hotel_name}",
                        "location": request.destination,
                        "duration_hours": 3.0,
                        "notes": "Check transport options from the airport in advance",
                        "estimated_cost_usd": 30.0,
                    },
                    {
                        "time_of_day": "afternoon",
                        "activity": f"Check in to {hotel_name}, freshen up, explore the neighbourhood",
                        "location": request.destination,
                        "duration_hours": 3.0,
                        "notes": "Pick up a local SIM or eSIM if not done already",
                        "estimated_cost_usd": 20.0,
                    },
                    {
                        "time_of_day": "evening",
                        "activity": "Welcome dinner — try a local restaurant recommended by the hotel",
                        "location": request.destination,
                        "duration_hours": 2.0,
                        "notes": "Ask hotel staff for their favourite spots",
                        "estimated_cost_usd": 40.0,
                    },
                ]
            elif is_last:
                slots = [
                    {
                        "time_of_day": "morning",
                        "activity": "Final breakfast, last-minute souvenir shopping",
                        "location": request.destination,
                        "duration_hours": 2.0,
                        "notes": "Pack the night before",
                        "estimated_cost_usd": 30.0,
                    },
                    {
                        "time_of_day": "afternoon",
                        "activity": f"Check out of {hotel_name}, head to airport",
                        "location": request.destination,
                        "duration_hours": 3.0,
                        "notes": "Allow extra time for check-in queues",
                        "estimated_cost_usd": 30.0,
                    },
                    {
                        "time_of_day": "evening",
                        "activity": "Departure flight",
                        "location": "Airport",
                        "duration_hours": 3.0,
                        "notes": "Safe travels!",
                        "estimated_cost_usd": 0.0,
                    },
                ]
            else:
                day_slots = []
                for tod in ("morning", "afternoon", "evening"):
                    if act_idx < len(activity_list):
                        a = activity_list[act_idx]
                        act_idx += 1
                        day_slots.append(
                            {
                                "time_of_day": tod,
                                "activity": a.get("name", "Local exploration"),
                                "location": a.get("location", request.destination),
                                "duration_hours": a.get("duration_hours", 2.0),
                                "notes": a.get("description", ""),
                                "estimated_cost_usd": float(a.get("price_usd") or 25),
                            }
                        )
                    else:
                        day_slots.append(
                            {
                                "time_of_day": tod,
                                "activity": f"Free time — explore {request.destination} at your own pace",
                                "location": request.destination,
                                "duration_hours": 3.0,
                                "notes": "Great opportunity for spontaneous discoveries",
                                "estimated_cost_usd": 30.0,
                            }
                        )
                slots = day_slots

            daily_cost = sum(s["estimated_cost_usd"] for s in slots)
            total_cost += daily_cost
            days.append(
                {
                    "day_number": day_num,
                    "date": date_str,
                    "theme": theme,
                    "slots": slots,
                    "daily_estimated_cost_usd": daily_cost,
                }
            )

        # The slot costs here are fixed placeholders, not prices for this
        # trip: "price_basis" tells the money ledger not to count them.
        itinerary = {
            "days": days,
            "total_estimated_cost_usd": round(total_cost, 2),
            "price_basis": "placeholder",
        }
        return ensure_must_include(itinerary, request)
