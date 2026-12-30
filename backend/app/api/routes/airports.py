from fastapi import APIRouter, Query, Response

from ...db.database import resolve_iata_codes, search_airports

router = APIRouter()

# Cap on codes resolved per request (origin + a handful of destinations is
# plenty; keeps the public endpoint cheap).
_MAX_RESOLVE_CODES = 25


@router.get("/airports/search")
async def airport_search(
    q: str = Query(..., min_length=1, max_length=200, description="Search query"),
    limit: int = Query(10, ge=1, le=50),
    include: str = Query(
        "",
        max_length=64,
        description="Comma list of extra row kinds; 'places' adds selectable "
        "city/town rows (kind='city') so an airport-less town is pickable.",
    ),
):
    """Search airports by IATA code, city, name, or country.

    With ``include=places`` the response also carries ``kind="city"`` rows (the
    town itself, with its mapped ``airports``), so a destination like Hoi An is
    selectable; content searches the town and only flights/transport use the
    airport. The param is opt-in, so the default response is unchanged for
    older clients."""
    want_places = "places" in {p.strip() for p in include.split(",")}
    return search_airports(q, limit=limit, include_places=want_places)


@router.get("/airports/resolve")
async def airport_resolve(
    response: Response,
    codes: str = Query(
        ...,
        min_length=1,
        max_length=256,
        description="Comma-separated IATA airport or metropolitan codes, "
        "e.g. 'NYC,TYO'",
    ),
):
    """Resolve IATA airport / metropolitan codes to real city names so clients
    never show a bare code where a city is known.

    ``GET /api/airports/resolve?codes=NYC,TYO`` →
    ``{"NYC": {"code": "NYC", "city": "New York", "country": "United States"},
    "TYO": {"code": "TYO", "city": "Tokyo", "country": "Japan"}}``.

    Unknown codes are omitted. Public, no auth, cached a day. Local data only
    (no web lookup); city / country come from the place/airport dataset, never
    invented.
    """
    response.headers["Cache-Control"] = "max-age=86400"
    wanted = [c for c in codes.split(",") if c.strip()][:_MAX_RESOLVE_CODES]
    return resolve_iata_codes(iter(wanted))
