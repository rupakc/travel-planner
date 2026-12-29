import logging

from ..schemas.request import TravelSearchRequest
from ..services.party import budget_line
from ..services.rental_links import rental_search_url
from .base_agent import ToolAgent, _URLSearchMixin, locale_kw
from .loader import load_agent_definition

logger = logging.getLogger(__name__)


class GettingAroundAgent(ToolAgent, _URLSearchMixin):
    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "getting-around"))

    async def run(self, request: TravelSearchRequest) -> dict:
        nights = (
            (request.return_date - request.departure_date).days
            if request.return_date
            else 7
        )
        prompt = (
            f"Find all public and private transportation options for getting around {request.destination} (identify the country and use the full location, e.g. 'Tokyo, Japan').\n"
            f"Trip duration: {nights} nights\n"
            f"Travelers: {request.traveler_context}\n"
            f"Budget: {budget_line(request)}\n"
            f"If the group includes children, infants, seniors or accessibility needs, note child fares, stroller/wheelchair access and elevator availability in the relevant options' tips.\n"
            f"Cover both intra-city transit AND inter-city travel within {request.destination}'s country.\n"
            f"Return 10-18 transportation options (aim for 14 or more when the destination has them). Include intra-city first, then inter-city.\n"
            f"Every option must have ALL of these keys: name, type, scope, description, coverage, price_info, operating_hours, tips, booking_url, tourist_pass.\n"
            f"tourist_pass: ALWAYS include the key — the visitor/day/multi-day pass or travel card covering this option (name, durations, price when known), or null when none applies. Never omit it.\n"
            f"IMPORTANT: booking_url must be a SINGLE URL, not multiple URLs.\n"
            f"ALSO return two additive top-level keys alongside 'options' (never change 'options'):\n"
            f"- 'rental_cars': {{available, items:[{{name, location, price_info, requirements, booking_url, tips}}], notes}} — "
            f"the major rental providers actually present at {request.destination} and WHERE (airport desk vs city office), "
            f"a labelled typical daily price band (prefix estimates with '\u2248' or 'from \u2248' or 'typical'), licence/IDP/age/deposit requirements, "
            f"and notes on driving side, tolls, parking, fuel and seasonal rules. Set available=false with items=[] when renting is impractical.\n"
            f"- 'airport_transfers': a list with ONE entry per airport serving {request.destination}{self._airport_hint(request)}, each "
            f"{{airport, airport_name, options:[{{mode, name, duration, price_info, frequency, hours, how_to, booking_url, sources, contact}}], notes}}. "
            f"Cover every realistic mode (train/metro/bus/shuttle/taxi/rideshare/ferry) with labelled duration/price estimates, frequency, hours and a concrete how-to. "
            f"The notes MUST say the same options run city\u2192airport in reverse, plus any asymmetry (e.g. flat-rate taxi only from the airport).\n"
            f"For EVERY airport_transfers option also return:\n"
            f"  - 'sources': a list of grounded provenance for the availability/schedule claim, each {{title, url, publisher, as_of}} "
            f"(the operator's or transit authority's own page; as_of is the year you know the info from). Use [] when you have no real source — never invent one.\n"
            f"  - 'contact': {{website, phone, email}} — website is the operator's OFFICIAL site; phone and email MUST be null UNLESS they appear on a cited source — NEVER fabricate a phone number or email.\n"
            f"booking_url MUST be null for every rental_cars item and every airport_transfers option — never write a URL yourself; real links are added later by enrichment."
        )
        if request.is_multi_city:
            hops = " \u2192 ".join(request.destinations)
            prompt += (
                f"\nThis is a MULTI-CITY trip: {hops}. Cover intra-city transit "
                "options for EACH city (2-4 per city) AND the inter-city "
                "connections between consecutive cities (train/bus/flight with "
                "realistic durations and prices). Add a 'city' field to every "
                "option — the city it serves, or 'City A \u2192 City B' for "
                "inter-city connections."
            )
        self._destination = request.destination
        data = await self.execute(prompt, **locale_kw(request))
        # The model must never supply a booking URL for the new subsections —
        # strip them at the source so no model link ever surfaces (the single
        # /getting-around route and the pre-enrichment first paint included).
        # Real links are added later by URL enrichment on the /search path.
        self._strip_new_booking_urls(data)
        # Every rental-car card MUST carry a working "More Info" link. Give each
        # one a deterministic search link now (tier 1) so the single
        # /getting-around route and the pre-enrichment first paint are never
        # link-less; /search then upgrades it to the provider's real official
        # site when verified URL enrichment finds one.
        self._ensure_rental_links(data, self._destination)
        # Provenance (sources[].url + contact.website) is kept only when the URL
        # passes the same cleanliness bar as booking_url; ungrounded phone/email
        # is dropped. This is pure (no network), so the single /getting-around
        # route and the pre-enrichment first paint are honest too — never an
        # unverified model URL or a fabricated contact number surfaces.
        self._verify_transfer_provenance(data)
        return data

    @classmethod
    def _verify_transfer_provenance(cls, data: dict) -> None:
        """Keep only clean source/contact-website URLs; drop ungrounded contacts.

        - ``sources[].url`` survives only if it passes ``_is_clean_url`` (http,
          not a junk/ad/social/PDF domain) — same bar as ``booking_url``.
        - ``contact.website`` survives only if clean, else null.
        - ``contact.phone``/``email`` survive ONLY when the value itself is
          traceable to a surviving source (its title/url/publisher) or the
          verified website — not merely because some unrelated clean source
          exists. We cannot fetch page content here, so a contact value we
          cannot trace is dropped. Never fabricated.
        """
        if not isinstance(data, dict):
            return
        transfers = data.get("airport_transfers")
        if not isinstance(transfers, list):
            return
        for entry in transfers:
            if not isinstance(entry, dict):
                continue
            for opt in entry.get("options") or []:
                if not isinstance(opt, dict):
                    continue
                raw_sources = opt.get("sources")
                clean_sources = []
                if isinstance(raw_sources, list):
                    for src in raw_sources:
                        if not isinstance(src, dict):
                            continue
                        url = (src.get("url") or "").strip()
                        if url and _URLSearchMixin._is_clean_url(url):
                            clean_sources.append(src)
                if "sources" in opt or clean_sources:
                    opt["sources"] = clean_sources
                contact = opt.get("contact")
                if isinstance(contact, dict):
                    website = (contact.get("website") or "").strip()
                    if not (website and _URLSearchMixin._is_clean_url(website)):
                        contact["website"] = None
                    # phone/email survive only when the value is traceable to a
                    # surviving source or the verified website — never on the
                    # mere presence of an unrelated clean source.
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

    @staticmethod
    def _ensure_rental_links(data: dict, destination: str) -> None:
        """Give every rental-car item a deterministic "More Info" search link.

        Pure (no network): a ``<provider> car rental <destination>`` Google
        search, the same honest, model-free affordance as flights/activities.
        Enrichment may later replace a value with the provider's real official
        site, but after this no rental card is ever left without a link."""
        rental = data.get("rental_cars") if isinstance(data, dict) else None
        if not isinstance(rental, dict):
            return
        for item in rental.get("items") or []:
            if isinstance(item, dict):
                item["booking_url"] = rental_search_url(
                    (item.get("name") or "").strip(), destination
                )

    @staticmethod
    def _strip_new_booking_urls(data: dict) -> None:
        if not isinstance(data, dict):
            return
        rental = data.get("rental_cars")
        if isinstance(rental, dict):
            for item in rental.get("items") or []:
                if isinstance(item, dict):
                    item["booking_url"] = None
        transfers = data.get("airport_transfers")
        if isinstance(transfers, list):
            for entry in transfers:
                if isinstance(entry, dict):
                    for opt in entry.get("options") or []:
                        if isinstance(opt, dict):
                            opt["booking_url"] = None

    @staticmethod
    def _airport_hint(request: TravelSearchRequest) -> str:
        """Comma-joined destination airport codes, for the airport_transfers prompt."""
        codes = request.destination_iata or ""
        codes = ", ".join(c.strip() for c in codes.split(",") if c.strip())
        return f" (airports: {codes})" if codes else ""

    _MAX_ENRICH = 12
    _MAX_ENRICH_RENTAL = 6
    _MAX_ENRICH_TRANSFER = 8

    @staticmethod
    def _clean_multi_url(url: str) -> str:
        """Extract the first URL if the model returned multiple joined by | or space."""
        if not url:
            return url
        for sep in (" | ", " |", "| ", "|"):
            if sep in url:
                return url.split(sep)[0].strip()
        return url

    async def _enrich_urls(self, data: dict) -> dict:
        items = data.get("results", data.get("options", []))

        for item in items[: self._MAX_ENRICH]:
            # First, clean up any multi-URL values from the model
            raw_url = item.get("booking_url", "")
            if raw_url and "|" in raw_url:
                item["booking_url"] = self._clean_multi_url(raw_url)

            name = item.get("name", "") or item.get("type", "")
            if not name:
                continue
            if item.get("booking_url") and self._is_clean_url(item["booking_url"]):
                continue

            url = await self._search_url(
                f"{name} {self._destination} official website", match_name=name
            )
            if url:
                item["booking_url"] = url
                logger.info(f"Transport URL: {name} -> {url}")

        await self._enrich_rental_cars(data)
        await self._enrich_airport_transfers(data)
        return data

    async def _enrich_rental_cars(self, data: dict) -> None:
        """Fill rental-car booking URLs from real search; never trust a
        model-written URL. A provider with no clean match keeps a deterministic
        ``<provider> car rental <destination>`` search link (never ``null``), so
        EVERY rental card always has a working "More Info" link."""
        rental = data.get("rental_cars")
        if not isinstance(rental, dict):
            return
        items = rental.get("items") or []
        if not isinstance(items, list):
            return
        for item in items[: self._MAX_ENRICH_RENTAL]:
            if not isinstance(item, dict):
                continue
            name = (item.get("name") or "").strip()
            url = None
            if name:
                url = await self._search_url(
                    f"{name} car rental {self._destination}", match_name=name
                )
            # Provider's real official site when found, else the search link.
            item["booking_url"] = url or rental_search_url(name, self._destination)
            if url:
                logger.info(f"Rental car URL: {name} -> {url}")
        # Items beyond the enrichment budget lose any model URL but still keep a
        # deterministic search link.
        for item in items[self._MAX_ENRICH_RENTAL :]:
            if isinstance(item, dict):
                item["booking_url"] = rental_search_url(
                    (item.get("name") or "").strip(), self._destination
                )

    async def _enrich_airport_transfers(self, data: dict) -> None:
        """Fill airport-transfer booking URLs from real search only; drop any
        the model wrote. An option with no clean match keeps ``booking_url: null``."""
        transfers = data.get("airport_transfers")
        if not isinstance(transfers, list):
            return
        budget = self._MAX_ENRICH_TRANSFER
        for entry in transfers:
            if not isinstance(entry, dict):
                continue
            for opt in entry.get("options") or []:
                if not isinstance(opt, dict):
                    continue
                opt["booking_url"] = None  # never trust a model-written URL
                if budget <= 0:
                    continue
                name = (opt.get("name") or "").strip()
                if not name:
                    continue
                budget -= 1
                url = await self._search_url(
                    f"{name} {self._destination} airport transfer official",
                    match_name=name,
                )
                if url:
                    opt["booking_url"] = url
                    logger.info(f"Airport transfer URL: {name} -> {url}")
        # Re-verify provenance after enrichment (idempotent): sources[].url and
        # contact.website must stay clean; ungrounded phone/email stay dropped.
        self._verify_transfer_provenance(data)
