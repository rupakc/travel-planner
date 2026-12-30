from datetime import date, timedelta
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from ..core.places import MAX_PLACE_LENGTH

# Longest trip we plan. Far past any real search, and every per-day loop
# (itinerary, weather, budget) stays small.
MAX_TRIP_DAYS = 366
_FIRST_DATE, _LAST_DATE = date(1900, 1, 1), date(2100, 12, 31)
MAX_STOPS = 20
MAX_TAGS = 50
MAX_TAG_LENGTH = 200
MAX_TRAVELERS = 99


def _clip_tags(value):
    """Interests, visas, permits…: at most MAX_TAGS entries of MAX_TAG_LENGTH
    characters. Cut, not refused, so an old profile never blocks a search."""
    if not isinstance(value, list):
        return value
    return [v[:MAX_TAG_LENGTH] if isinstance(v, str) else v for v in value[:MAX_TAGS]]


def _check_trip_length(start: date, end: date | None) -> None:
    if not all(_FIRST_DATE <= day <= _LAST_DATE for day in (start, end or start)):
        raise ValueError("trip dates must be between 1900 and 2100")
    if end and (end - start).days > MAX_TRIP_DAYS:
        raise ValueError(f"a trip can be at most {MAX_TRIP_DAYS} days long")


Tags = Annotated[list[str], BeforeValidator(_clip_tags)]
PlaceName = Annotated[str, StringConstraints(max_length=MAX_PLACE_LENGTH)]


def _resolve_iata(value: str) -> str:
    """If value looks like a bare IATA code, resolve it to 'City, Country'."""
    from ..db.database import lookup_iata, three_letter_code

    code = three_letter_code(value)
    if code:
        info = lookup_iata(code)
        if info:
            return f"{info['city']}, {info['country']}"
    return value


def _airport_codes(value: str) -> str | None:
    """IATA code(s) for an origin/destination: a bare code as typed, else the
    typed city's airports from the local DB (comma-joined; never the web)."""
    from ..db.database import lookup_city_iata

    return lookup_city_iata(value.strip())


class MustIncludePlace(BaseModel):
    """A place from the traveller's imported link that the plan must include."""

    name: str = Field(..., min_length=1, max_length=120)
    kind: str = Field("sight", max_length=20)
    city: str | None = Field(
        None, max_length=80, description="The trip stop it belongs to"
    )
    town: str | None = Field(
        None, max_length=80, description="Its own town when a day trip from `city`"
    )
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    note: str | None = Field(None, max_length=140)
    quote: str | None = Field(None, max_length=120)
    verified: bool = Field(False, description="Located on Google Maps at import")

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, v):
        name = " ".join(str(v or "").split())
        if not name:
            raise ValueError("a place needs a name")
        return name

    @field_validator("kind", mode="before")
    @classmethod
    def _known_kind(cls, v):
        from .link_import import PLACE_KINDS

        kind = str(v or "").strip().lower()
        return kind if kind in PLACE_KINDS else "sight"


class ImportSource(BaseModel):
    """Where an imported trip came from (shown as "Inspired by …")."""

    url: str | None = Field(None, max_length=2048)
    title: str | None = Field(None, max_length=200)

    @field_validator("url")
    @classmethod
    def _web_url(cls, v):
        if v is not None and not v.strip().lower().startswith(("http://", "https://")):
            raise ValueError("import_source.url must be an http(s) link")
        return v


def _clip(value, limit: int) -> str:
    """Whitespace-collapsed ``str(value)``, cut to ``limit`` characters."""
    return " ".join(str(value or "").split())[:limit]


# Categories of the Carbon planner sliders (C1 `carbon_targets` keys)
CARBON_TARGET_KEYS = ("flights", "stays", "transport", "activities", "food")
# Upper bound on any carbon target: far above any real trip, keeps junk out
_CARBON_KG_MAX = 1_000_000.0
MAX_OPTIMIZATIONS = 12
# Transport modes a trip may consider; "mixed" is an agent behaviour, not a mode.
TRANSPORT_MODES = ("flight", "train", "bus", "car")


def clean_transport_modes(v):
    """Keep only the known modes, first-seen order, deduped; empty → None.
    A non-list is an error (same posture as ``optimizations``). Shared by
    ``TravelSearchRequest`` and ``DiscoveryRequest`` so both validate alike."""
    if v is None:
        return None
    if not isinstance(v, list):
        raise ValueError("transport_modes must be a list")
    seen, clean = set(), []
    for item in v:
        if item in TRANSPORT_MODES and item not in seen:
            seen.add(item)
            clean.append(item)
    return clean or None


def wants_flights(request) -> bool:
    """Whether a search should run the flights agent.

    True for today's default (``transport_modes`` unset/empty) and for any set
    that includes ``"flight"`` (e.g. a flight+train mix) — so the flight path is
    byte-for-byte unchanged unless the traveller deselects flights. False only
    for a non-empty list of ground modes with no ``"flight"``. The validator
    normalises ``[]``/unknowns away, so a plain membership test is enough.
    """
    modes = getattr(request, "transport_modes", None)
    return not modes or "flight" in modes


class TripOptimization(BaseModel):
    """A Trip Optimization suggestion the traveller selected for a re-plan.

    Strings are collapsed and cut to their caps rather than rejected, so a
    long suggestion never turns a re-plan into a 422."""

    id: str = Field("", description="Stable id of the stress-test finding")
    title: str = Field(..., description="Short title of the suggestion")
    detail: str | None = Field(None, description="What to change (the suggestion)")
    category: str | None = Field(None, description="e.g. pacing, weather, visa")

    @field_validator("id", mode="before")
    @classmethod
    def _clip_id(cls, v):
        return _clip(v, 80)

    @field_validator("title", mode="before")
    @classmethod
    def _clip_title(cls, v):
        title = _clip(v, 200)
        if not title:
            raise ValueError("an optimization needs a title")
        return title

    @field_validator("detail", mode="before")
    @classmethod
    def _clip_detail(cls, v):
        return (_clip(v, 600) or None) if v is not None else None

    @field_validator("category", mode="before")
    @classmethod
    def _clip_category(cls, v):
        return (_clip(v, 40) or None) if v is not None else None


def allocate_city_days(
    n: int, total_days: int, destination_nights: list[int | None] | None
) -> list[int]:
    """Days per city, honouring explicit destination_nights when they fit."""
    requested: list[int | None] = [None] * n
    if destination_nights:
        for i, nights in enumerate(destination_nights[:n]):
            if isinstance(nights, int) and nights > 0:
                requested[i] = nights

    fixed = sum(d for d in requested if d)
    free_slots = sum(1 for d in requested if d is None)
    remaining = total_days - fixed
    # Requested nights must leave at least one day for every open city
    # (and not exceed the trip when everything is pinned).
    if any(requested) and remaining >= free_slots and (free_slots or remaining == 0):
        if not free_slots:
            return [d for d in requested if d]
        bounds = [round(i * remaining / free_slots) for i in range(free_slots + 1)]
        free_days = [bounds[i + 1] - bounds[i] for i in range(free_slots)]
        it = iter(free_days)
        return [d if d is not None else next(it) for d in requested]

    # Fully proportional fallback — exact date coverage for any split
    bounds = [round(i * total_days / n) for i in range(n + 1)]
    return [bounds[i + 1] - bounds[i] for i in range(n)]


class TravelSearchRequest(BaseModel):
    origin: PlaceName = Field(
        ..., description="Origin airport or city code (e.g. NYC, LHR)"
    )
    destination: PlaceName = Field(
        ..., description="Destination airport or city (e.g. Tokyo, Paris)"
    )
    departure_date: date = Field(..., description="Departure date")
    return_date: date | None = Field(None, description="Return date for round trips")
    interests: Tags = Field(
        default_factory=list,
        description="Traveler interests e.g. food, history, adventure",
    )
    nationality: PlaceName = Field(
        ..., description="Traveler's nationality/citizenship (e.g. American, Indian)"
    )
    residence_permits: Tags = Field(
        default_factory=list,
        description="Any residence permits held (e.g. Schengen, UK, UAE)",
    )
    existing_visas: Tags = Field(
        default_factory=list,
        description="Any existing visas held (e.g. US, Japan, Canada)",
    )
    budget_usd: float | None = Field(
        None,
        allow_inf_nan=False,
        description="Trip budget in USD for the whole party (all travellers)",
    )
    num_travelers: int = Field(1, ge=1, le=20, description="Number of travelers")
    adults: int = Field(
        default=1, ge=0, le=MAX_TRAVELERS, description="Number of adults (18-64)"
    )
    children: int = Field(
        default=0, ge=0, le=MAX_TRAVELERS, description="Number of children (5-17)"
    )
    seniors: int = Field(
        default=0, ge=0, le=MAX_TRAVELERS, description="Number of seniors (65+)"
    )
    infants: int = Field(
        default=0, ge=0, le=MAX_TRAVELERS, description="Number of infants (0-4)"
    )
    accessibility_needs: Tags = Field(
        default_factory=list,
        description="Accessibility requirements e.g. wheelchair, visual_impairment, hearing_impairment, cognitive_disability",
    )
    destinations: list[PlaceName] | None = Field(
        None,
        max_length=MAX_STOPS,
        description="Ordered journey list for multi-city trips, e.g. "
        "['Paris', 'Rome', 'Barcelona']. Intermediate stops come first and the "
        "FINAL destination (the 'To' field, i.e. `destination` above) is last.",
    )
    destination_nights: list[int | None] | None = Field(
        None,
        max_length=MAX_STOPS,
        description="Optional nights per city, aligned with `destinations`. "
        "None entries (and any leftover days) are split automatically. "
        "Ignored for single-city trips.",
    )
    locale: Literal["en", "es", "de", "fr", "hi", "zh", "bn"] | None = Field(
        None,
        description="UI language; AI-written text is returned in it. "
        "Absent or 'en' = English.",
    )
    pace: str = Field(
        "balanced",
        pattern=r"^(relaxed|balanced|packed)$",
        description="Trip pacing: relaxed (fewer activities, downtime), balanced, "
        "or packed (maximise sightseeing)",
    )
    serendipity: float = Field(
        0.5,
        ge=0.0,
        le=1.0,
        description="0 = famous classics only, 0.5 = balanced mix, "
        "1 = hidden gems and local favourites",
    )
    trip_type: Literal["round_trip", "one_way"] = Field(
        "round_trip",
        description="round_trip (default) or one_way. One-way: no return flight "
        "is searched, priced or booked; `return_date`, when given, is still the "
        "trip end used for stays, the itinerary and packing.",
    )
    carbon_appetite: float = Field(
        0.5,
        ge=0.0,
        le=1.0,
        allow_inf_nan=False,
        description="Carbon footprint dial: 0 = minimise emissions, 0.5 = "
        "balanced, 1 = flexible (bands: <0.34 low, <0.67 balanced, else flexible)",
    )
    carbon_target_kg: float | None = Field(
        None,
        ge=0.0,
        le=_CARBON_KG_MAX,
        allow_inf_nan=False,
        description="Whole-trip CO2e target in kg (Carbon planner re-plan)",
    )
    carbon_targets: dict[str, float] | None = Field(
        None,
        description="Per-category CO2e targets in kg from the Carbon planner; "
        "keys any of flights, stays, transport, activities, food (others dropped)",
    )
    optimizations: list[TripOptimization] | None = Field(
        None,
        description="Trip Optimization suggestions selected for a re-plan "
        f"(at most {MAX_OPTIMIZATIONS}; extras are dropped)",
    )

    @field_validator("carbon_targets", mode="before")
    @classmethod
    def _known_carbon_targets(cls, v):
        """Keep only known categories with a finite, non-negative number;
        an empty result is ``None`` (no targets)."""
        if v is None:
            return None
        if not isinstance(v, dict):
            raise ValueError("carbon_targets must be an object")
        clean: dict[str, float] = {}
        for key in CARBON_TARGET_KEYS:
            raw = v.get(key)
            if isinstance(raw, bool) or raw is None:
                continue
            try:
                kg = float(raw)
            except (TypeError, ValueError):
                continue
            if kg == kg and 0.0 <= kg <= _CARBON_KG_MAX:  # kg == kg: not NaN
                clean[key] = kg
        return clean or None

    @field_validator("optimizations", mode="before")
    @classmethod
    def _cap_optimizations(cls, v):
        if v is None:
            return None
        if not isinstance(v, list):
            raise ValueError("optimizations must be a list")
        return v[:MAX_OPTIMIZATIONS] or None

    @field_validator("optimizations")
    @classmethod
    def _unique_optimizations(cls, v):
        """Drop repeats (same id, else same title); empty becomes ``None``."""
        if not v:
            return None
        seen, unique = set(), []
        for opt in v:
            key = opt.id or opt.title.lower()
            if key not in seen:
                seen.add(key)
                unique.append(opt)
        return unique

    transport_modes: list[Literal["flight", "train", "bus", "car"]] | None = Field(
        None,
        description="Transport modes to consider (flight/train/bus/car). "
        "None/empty = flights (today's behaviour). Deduped, first-seen order; "
        "unknown values dropped. 'mixed' is never a stored mode.",
    )

    @field_validator("transport_modes", mode="before")
    @classmethod
    def _clean_transport_modes(cls, v):
        return clean_transport_modes(v)

    must_include: list[MustIncludePlace] | None = Field(
        None,
        max_length=25,
        description="Places from an imported link: merged into activities and "
        "scheduled in the itinerary",
    )

    @field_validator("must_include")
    @classmethod
    def _unique_places(cls, v):
        if not v:
            return v
        from ..core.places import fold_place

        seen, unique = set(), []
        for place in v:
            key = (fold_place(place.name), fold_place(place.city or ""))
            if key not in seen:
                seen.add(key)
                unique.append(place)
        return unique

    import_source: ImportSource | None = Field(
        None, description="The link or text the trip was imported from"
    )

    # Server-set from the authenticated user's saved Preferences (never
    # client input): the spending style, a hint and never an amount. Only
    # "low" or "high", and only when the request has no budget_usd
    # (services/party.apply_spending_style).
    spending_style: Literal["low", "high"] | None = Field(
        None,
        description="Saved spending style (a hint, not a budget). Set "
        "server-side by /search and chat from the caller's Preferences when "
        "no budget_usd is given (a client's value is overwritten there); any "
        "value other than low or high is dropped.",
    )

    @field_validator("spending_style", mode="before")
    @classmethod
    def _known_spending_style(cls, v):
        return v if v in ("low", "high") else None

    # Server-set from the authenticated user's Taste Graph (never client input).
    # Included in serialisation so cached search results are per-profile.
    taste_context: str | None = Field(
        None,
        max_length=8000,
        description="Learned taste profile summary injected into agent prompts. "
        "Overwritten server-side; client-supplied values are ignored.",
    )

    # Auto-set by validator — not in the request body, not serialised to JSON
    origin_iata: str | None = Field(None, exclude=True)
    destination_iata: str | None = Field(None, exclude=True)

    @property
    def serendipity_context(self) -> str | None:
        """Prompt snippet mapping the serendipity dial to result style, or None."""
        if self.serendipity < 0.33:
            return (
                "SERENDIPITY DIAL — CLASSICS: The traveler wants the famous, "
                "iconic, can't-miss options. Prioritise world-renowned "
                "attractions and top-rated mainstream picks. Set "
                '"hidden_gem": false on every result.'
            )
        if self.serendipity > 0.66:
            return (
                "SERENDIPITY DIAL — HIDDEN GEMS: The traveler wants to go off "
                "the beaten path. Prioritise lesser-known local favourites, "
                "neighbourhood spots, and under-the-radar experiences over "
                "famous attractions (include at most 2-3 iconic must-sees). "
                'Mark each off-the-beaten-path result with "hidden_gem": true '
                "and famous ones with false."
            )
        return (
            "SERENDIPITY DIAL — BALANCED: Mix famous must-see attractions "
            "with a few lesser-known local favourites. Mark the "
            'off-the-beaten-path results with "hidden_gem": true.'
        )

    @property
    def is_one_way(self) -> bool:
        """No return flight: ``return_date`` (if any) is only the trip end."""
        return self.trip_type == "one_way"

    @property
    def carbon_band(self) -> Literal["low", "balanced", "flexible"]:
        """The Carbon footprint dial as a band (UI: Low-carbon · Balanced ·
        Flexible)."""
        if self.carbon_appetite < 0.34:
            return "low"
        if self.carbon_appetite < 0.67:
            return "balanced"
        return "flexible"

    @property
    def is_multi_city(self) -> bool:
        return bool(self.destinations and len(self.destinations) > 1)

    @property
    def destination_label(self) -> str:
        """'Paris → Rome → Barcelona' for multi-city, else the destination."""
        if self.is_multi_city:
            return " → ".join(self.destinations)
        return self.destination

    @property
    def city_stays(self) -> list[dict] | None:
        """Allocation of trip days across cities for multi-city trips.

        Cities with an explicit entry in `destination_nights` get exactly
        those days; the remaining days are split proportionally across the
        rest. Falls back to a fully proportional split when the requested
        nights don't fit the trip length. Returns [{"city", "start_date",
        "end_date", "nights"}] where end_date is the day the traveler moves
        on (= next city's start_date). The last city's end_date is the
        return date. None for single-city trips.
        """
        if not self.is_multi_city:
            return None
        n = len(self.destinations)
        total_days = (
            (self.return_date - self.departure_date).days if self.return_date else 2 * n
        )
        total_days = max(total_days, n)  # at least one day per city
        allocation = self._allocate_days(n, total_days)
        stays = []
        cursor = self.departure_date
        for city, days in zip(self.destinations, allocation):
            end = cursor + timedelta(days=days)
            stays.append(
                {
                    "city": city,
                    "start_date": cursor,
                    "end_date": end,
                    "nights": days,
                }
            )
            cursor = end
        return stays

    def _allocate_days(self, n: int, total_days: int) -> list[int]:
        """Days per city, honouring explicit destination_nights when they fit."""
        return allocate_city_days(n, total_days, self.destination_nights)

    @property
    def flight_legs(self) -> list[dict] | None:
        """Every flight leg of a multi-city journey, with dates.

        origin → city1 on the departure date, then each inter-city hop on the
        day the traveler moves on, then last city → origin on the return date
        (round trips only: a one-way trip ends in the last city, and its
        ``return_date`` only sets how long the stays are).
        None for single-city trips.
        """
        stays = self.city_stays
        if not stays:
            return None
        legs = [
            {
                "from": self.origin,
                "to": stays[0]["city"],
                "date": self.departure_date,
            }
        ]
        for prev, nxt in zip(stays, stays[1:]):
            legs.append(
                {"from": prev["city"], "to": nxt["city"], "date": nxt["start_date"]}
            )
        if self.return_date and not self.is_one_way:
            legs.append(
                {
                    "from": stays[-1]["city"],
                    "to": self.origin,
                    "date": self.return_date,
                }
            )
        return legs

    @property
    def multi_city_context(self) -> str | None:
        """Prompt snippet describing the multi-city scope, or None."""
        if not self.is_multi_city:
            return None
        return (
            f"This is a MULTI-CITY trip covering, in order: "
            f"{', '.join(self.destinations)}. "
            "Cover ALL of these cities in the results and add a 'city' field "
            "to every result so it can be grouped by city."
        )

    @property
    def traveler_context(self) -> str:
        parts = []
        if self.adults:
            parts.append(f"{self.adults} adult{'s' if self.adults != 1 else ''}")
        if self.children:
            parts.append(
                f"{self.children} child{'ren' if self.children != 1 else ''} (5-17)"
            )
        if self.seniors:
            parts.append(
                f"{self.seniors} senior{'s' if self.seniors != 1 else ''} (65+)"
            )
        if self.infants:
            parts.append(
                f"{self.infants} infant{'s' if self.infants != 1 else ''} (0-4)"
            )
        base = ", ".join(parts) if parts else f"{self.num_travelers} traveler(s)"
        if self.accessibility_needs:
            return f"{base}. Accessibility needs: {', '.join(self.accessibility_needs)}"
        return base

    @model_validator(mode="after")
    def resolve_iata_codes(self) -> "TravelSearchRequest":
        _check_trip_length(self.departure_date, self.return_date)
        # Codes for live flight search: typed codes as-is, typed cities
        # ("Berlin", "BER — Berlin, Germany") via the local airports DB
        self.origin_iata = _airport_codes(self.origin)
        self.origin = _resolve_iata(self.origin)

        self.destination_iata = _airport_codes(self.destination)
        self.destination = _resolve_iata(self.destination)

        # Multi-city stops are entered as bare IATA codes too ("AMS", "JFK") —
        # resolve them so prompts, stay labels, and city tags use real names
        if self.destinations:
            self.destinations = [_resolve_iata(d) for d in self.destinations]

        return self


class FlightFilteredSearchRequest(TravelSearchRequest):
    """Flight search with additional filters for stops, price, and times."""

    max_stops: int | None = Field(
        None, ge=0, le=2, description="Maximum stops (0=non-stop)"
    )
    max_price_usd: float | None = Field(
        None, ge=0, allow_inf_nan=False, description="Maximum price per person in USD"
    )
    departure_time_earliest: str | None = Field(
        None, pattern=r"^\d{2}:\d{2}$", description="Earliest departure time HH:MM"
    )
    departure_time_latest: str | None = Field(
        None, pattern=r"^\d{2}:\d{2}$", description="Latest departure time HH:MM"
    )
    arrival_time_earliest: str | None = Field(
        None, pattern=r"^\d{2}:\d{2}$", description="Earliest arrival time HH:MM"
    )
    arrival_time_latest: str | None = Field(
        None, pattern=r"^\d{2}:\d{2}$", description="Latest arrival time HH:MM"
    )


class HotelFilteredSearchRequest(TravelSearchRequest):
    """Hotel search with additional room and amenity filters."""

    num_beds: int | None = Field(None, ge=1, le=4, description="Number of beds in room")
    max_price_per_night_usd: float | None = Field(
        None, ge=0, allow_inf_nan=False, description="Maximum price per night in USD"
    )
    wifi_quality: str | None = Field(
        None, pattern=r"^(basic|good|excellent)$", description="Minimum WiFi quality"
    )
    max_distance_from_center_km: float | None = Field(
        None,
        ge=0,
        allow_inf_nan=False,
        description="Maximum distance from city center in km",
    )
    private_washroom: bool | None = Field(
        None, description="Require private washroom/bathroom"
    )


class ActivityFilteredSearchRequest(TravelSearchRequest):
    """Activity search with additional filters for interests, price, dates, and rating."""

    filter_interests: Tags = Field(
        default_factory=list, description="Interest categories to focus on"
    )
    max_price_usd: float | None = Field(
        None,
        ge=0,
        allow_inf_nan=False,
        description="Maximum activity price per person in USD",
    )
    available_from: date | None = Field(None, description="Earliest availability date")
    available_to: date | None = Field(None, description="Latest availability date")
    min_rating: float | None = Field(
        None, ge=0, le=5, description="Minimum star rating (0-5)"
    )


class DiscoveryRequest(BaseModel):
    """Request for destination discovery used when user uses the surprise me mode in Search tab ('Surprise Me' mode)."""

    origin: PlaceName = Field(..., description="Departure city or airport")
    budget_usd: float | None = Field(
        None,
        ge=0,
        allow_inf_nan=False,
        description="Budget in USD for the whole party (all travellers)",
    )
    departure_date: date = Field(..., description="Departure date")
    return_date: date | None = Field(None, description="Return date")
    nationality: PlaceName = Field(..., description="Traveler nationality")
    interests: Tags = Field(default_factory=list)
    locale: Literal["en", "es", "de", "fr", "hi", "zh", "bn"] | None = None
    # 0 adults is a valid party (two seniors), as on TravelSearchRequest; the
    # party as a whole must have someone (checked below).
    adults: int = Field(default=1, ge=0, le=MAX_TRAVELERS)
    children: int = Field(default=0, ge=0, le=MAX_TRAVELERS)
    seniors: int = Field(default=0, ge=0, le=MAX_TRAVELERS)
    infants: int = Field(default=0, ge=0, le=MAX_TRAVELERS)
    transport_modes: list[Literal["flight", "train", "bus", "car"]] | None = Field(
        None,
        description="Transport modes to consider (flight/train/bus/car). "
        "None/empty = flights (today's behaviour). Deduped, first-seen order; "
        "unknown values dropped. Ground-only suggestions reach overland "
        "destinations and price ground travel, not flights.",
    )

    @field_validator("transport_modes", mode="before")
    @classmethod
    def _clean_transport_modes(cls, v):
        return clean_transport_modes(v)

    @property
    def num_travelers(self) -> int:
        """Everyone travelling. The budget is for all of them
        (``services.party.budget_line`` reads this name)."""
        return self.adults + self.children + self.seniors + self.infants

    @model_validator(mode="after")
    def resolve_origin_iata(self) -> "DiscoveryRequest":
        if self.adults + self.children + self.seniors + self.infants < 1:
            raise ValueError("At least one traveller is required")
        _check_trip_length(self.departure_date, self.return_date)
        self.origin = _resolve_iata(self.origin)
        return self
