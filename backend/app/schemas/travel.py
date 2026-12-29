from pydantic import BaseModel, ConfigDict, Field


class FlightLeg(BaseModel):
    airline: str | None = None
    flight_number: str | None = None
    origin: str | None = None
    destination: str | None = None
    departure_date: str | None = None
    departure_time: str | None = None
    arrival_time: str | None = None
    duration_minutes: int | None = None
    stops: int | None = None


class FlightResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    # Flat fields — kept for AI agent backward compat
    airline: str | None = None
    flight_number: str | None = None
    origin: str | None = None
    destination: str | None = None
    departure_time: str | None = None
    arrival_time: str | None = None
    duration_minutes: int | None = None
    price_usd: float | None = None
    stops: int | None = None
    booking_url: str | None = None
    source_snippet: str | None = None

    # Structured fields (SerpAPI / rich AI results)
    trip_type: str | None = None
    source: str | None = None
    outbound: FlightLeg | None = None
    return_flight: FlightLeg | None = Field(
        None, alias="return"
    )  # "return" is a keyword
    carbon_emissions_grams: int | None = None
    often_delayed: bool | None = None


class FlightsResponse(BaseModel):
    results: list[FlightResult] = []


class HotelResult(BaseModel):
    name: str | None = None
    star_rating: float | None = None
    price_per_night_usd: float | None = None
    total_price_usd: float | None = None
    location: str | None = None
    amenities: list[str] = []
    booking_url: str | None = None
    review_score: float | None = None
    source_snippet: str | None = None


class HotelsResponse(BaseModel):
    results: list[HotelResult] = []


class ActivityResult(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    duration_hours: float | None = None
    price_usd: float | None = None
    location: str | None = None
    booking_url: str | None = None
    similarity_score: float | None = None
    source: str | None = None
    accessibility_features: list[str] = []
    family_friendly: bool | None = None
    age_suitability: str | None = None
    day_trip: bool | None = None
    cross_border: bool | None = None


class ActivitiesResponse(BaseModel):
    results: list[ActivityResult] = []


class VisaRequirement(BaseModel):
    visa_type: str | None = None
    max_stay_days: int | None = None
    requirements: list[str] = []
    processing_time: str | None = None
    fee_usd: float | None = None
    official_url: str | None = None
    confidence: str | None = None
    notes: str | None = None


class VisaResponse(BaseModel):
    requirement: VisaRequirement | None = None


class NetworkQuality(BaseModel):
    speed: str | None = None
    coverage_rating: str | None = None
    coverage_description: str | None = None


class SimPlan(BaseModel):
    provider: str | None = None
    plan_name: str | None = None
    data_gb: float | None = None
    validity_days: int | None = None
    price_usd: float | None = None
    purchase_location: str | None = None
    url: str | None = None
    snippet: str | None = None
    network_quality: NetworkQuality | None = None


class SimSource(BaseModel):
    """Grounded provenance for a connectivity item (portable WiFi / Starlink).

    Mirrors ``TransferSource`` ({title, url, publisher, as_of}). Additive and
    optional: an older payload omits it (default []), an older client ignores it.
    """

    title: str | None = None
    url: str | None = None
    publisher: str | None = None
    as_of: str | None = None


class PortableWifiItem(BaseModel):
    """A pocket-WiFi / portable-router option. Decode scaffolding only — the sim
    agent emits plain dicts; this documents the (additive) ``sources`` shape."""

    name: str | None = None
    type: str | None = None
    provider_location: str | None = None
    price_info: str | None = None
    coverage: str | None = None
    device: str | None = None
    booking_url: str | None = None
    tips: str | None = None
    locations: list[str] = []
    sources: list[SimSource] = []


class PortableWifi(BaseModel):
    available: bool | None = None
    items: list[PortableWifiItem] = []
    notes: str | None = None


class Starlink(BaseModel):
    available: bool | None = None
    service: str | None = None
    locations: list[str] = []
    notes: str | None = None
    as_of: str | None = None
    sources: list[SimSource] = []


class SimResponse(BaseModel):
    plans: list[SimPlan] = []
    # Additive, optional SIM v2 keys. `plans` is unchanged; an old payload that
    # omits these decodes fine (defaults), and an old client ignores them.
    portable_wifi: PortableWifi | None = None
    starlink: Starlink | None = None


class Tip(BaseModel):
    category: str | None = None
    title: str | None = None
    body: str | None = None
    severity: str | None = None
    source_url: str | None = None


class TipsResponse(BaseModel):
    tips: list[Tip] = []


class ItinerarySlot(BaseModel):
    time_of_day: str
    activity: str
    location: str | None = None
    duration_hours: float | None = None
    notes: str | None = None
    estimated_cost_usd: float | None = None
    city: str | None = None
    lat: float | None = None
    lng: float | None = None


class ItineraryDay(BaseModel):
    day_number: int
    date: str | None = None
    theme: str | None = None
    city: str | None = None
    slots: list[ItinerarySlot] = []
    daily_estimated_cost_usd: float | None = None


class ItineraryResponse(BaseModel):
    days: list[ItineraryDay] = []
    total_estimated_cost_usd: float | None = None


class TransportOption(BaseModel):
    name: str | None = None
    type: str | None = None
    scope: str | None = None
    description: str | None = None
    coverage: str | None = None
    price_info: str | None = None
    operating_hours: str | None = None
    tips: str | None = None
    booking_url: str | None = None
    tourist_pass: str | None = None


class RentalCarItem(BaseModel):
    name: str | None = None
    location: str | None = None
    price_info: str | None = None
    requirements: str | None = None
    booking_url: str | None = None
    tips: str | None = None


class RentalCars(BaseModel):
    available: bool | None = None
    items: list[RentalCarItem] = []
    notes: str | None = None


class TransferSource(BaseModel):
    """Grounded provenance for a transfer option's availability/schedule claim.

    Mirrors the layover source object shape ({title, url, publisher, as_of}).
    """

    title: str | None = None
    url: str | None = None
    publisher: str | None = None
    as_of: str | None = None


class TransferContact(BaseModel):
    """Grounded-only contact info for an airport-transfer operator.

    ``website`` is the operator's official site (verified like ``booking_url``);
    ``phone``/``email`` are null unless grounded from a cited source — never
    fabricated by the model.
    """

    website: str | None = None
    phone: str | None = None
    email: str | None = None


class TransferOption(BaseModel):
    mode: str | None = None
    name: str | None = None
    duration: str | None = None
    price_info: str | None = None
    frequency: str | None = None
    hours: str | None = None
    how_to: str | None = None
    booking_url: str | None = None
    sources: list[TransferSource] = []
    contact: TransferContact | None = None


class AirportTransfer(BaseModel):
    airport: str | None = None
    airport_name: str | None = None
    options: list[TransferOption] = []
    notes: str | None = None


class GettingAroundResponse(BaseModel):
    options: list[TransportOption] = []
    # Additive, optional v2/v2.1 keys. `options` is unchanged; an old payload
    # that omits these decodes fine (defaults), and an old client ignores them.
    rental_cars: RentalCars | None = None
    airport_transfers: list[AirportTransfer] = []


class ExchangeRate(BaseModel):
    from_currency: str | None = None
    to_currency: str | None = None
    rate: float | None = None
    description: str | None = None
    trend: str | None = None


class ExchangeLocation(BaseModel):
    type: str | None = None
    name: str | None = None
    description: str | None = None
    rating: str | None = None
    fees: str | None = None
    tip: str | None = None


class CardAcceptance(BaseModel):
    visa_mastercard: str | None = None
    amex: str | None = None
    contactless: str | None = None
    digital_wallets: str | None = None
    surcharges: str | None = None


class CashAdvice(BaseModel):
    cash_dependency: str | None = None
    recommendation: str | None = None
    denominations: str | None = None
    bring_usd_eur: str | None = None


class AtmInfo(BaseModel):
    availability: str | None = None
    networks: str | None = None
    withdrawal_limit: str | None = None
    fees: str | None = None
    best_option: str | None = None


class TippingInfo(BaseModel):
    expected: bool | None = None
    description: str | None = None


class MoneyTip(BaseModel):
    title: str | None = None
    body: str | None = None


class LocalCurrency(BaseModel):
    name: str | None = None
    code: str | None = None
    symbol: str | None = None


class ForexResponse(BaseModel):
    local_currency: LocalCurrency | None = None
    exchange_rates: list[ExchangeRate] = []
    exchange_locations: list[ExchangeLocation] = []
    card_acceptance: CardAcceptance | None = None
    cash_advice: CashAdvice | None = None
    atm_info: AtmInfo | None = None
    tipping: TippingInfo | None = None
    money_tips: list[MoneyTip] = []
    source_urls: list[str] = []


class PlaceResult(BaseModel):
    name: str | None = None
    category: str | None = None
    description: str | None = None
    neighbourhood: str | None = None
    address: str | None = None
    rating: float | None = None
    review_count: int | None = None
    visit_duration_hours: float | None = None
    best_time_to_visit: str | None = None
    admission_fee_usd: float | None = None
    highlights: list[str] = []
    info_url: str | None = None
    source: str | None = None
    accessibility_features: list[str] = []
    wheelchair_accessible: bool | None = None
    family_friendly: bool | None = None
    day_trip: bool | None = None
    cross_border: bool | None = None


class PlacesResponse(BaseModel):
    results: list[PlaceResult] = []


class WalkingTour(BaseModel):
    id: str
    name: str
    provider: str
    provider_key: str
    url: str
    image_url: str | None = None
    # Complete provider text, never truncated (cleaned of HTML).
    description: str | None = None
    # Full text from the tour's own detail page, when it says more.
    about: str | None = None
    # True when the provider's own text (about, else description) reached us
    # cut off: it is shown up to its last complete sentence.
    about_truncated: bool = False
    # A fuller text written by the model from this record only, for a cut-off
    # provider text. Never the provider's words: clients label it as AI.
    about_ai: str | None = None
    rating: float | None = None
    review_count: int | None = None
    duration: str | None = None
    price_note: str
    city: str
    reason: str | None = None
    top_pick: bool = False


class WalkingTourSource(BaseModel):
    provider: str
    provider_key: str
    city: str
    url: str
    count: int = 0
    status: str  # "ok" | "none" | "error"


class WalkingToursResponse(BaseModel):
    results: list[WalkingTour] = []
    sources: list[WalkingTourSource] = []


class WeatherDay(BaseModel):
    date: str
    description: str = ""
    weather_code: int = 0
    temp_high_c: float | None = None
    temp_low_c: float | None = None
    precipitation_mm: float | None = None
    wind_kmh: float | None = None
    is_poor: bool = False


class WeatherResponse(BaseModel):
    days: list[WeatherDay] = []
    poor_weather_day_count: int = 0
    source: str = "unknown"


class TravelSearchResponse(BaseModel):
    flights: dict = {}
    hotels: dict = {}
    activities: dict = {}
    places_to_see: dict = {}
    shopping: dict = {}
    gastronomy: dict = {}
    walking_tours: dict = {}
    visa: dict = {}
    sim: dict = {}
    tips: dict = {}
    getting_around: dict = {}
    forex: dict = {}
    itinerary: dict = {}
    weather: dict = {}
