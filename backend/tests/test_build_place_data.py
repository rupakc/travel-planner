"""Tests for the offline place-data generator (backend/scripts/build_place_data.py)
on small inline fixtures, plus spot checks of the committed data files."""

import csv
import functools
import gzip
import importlib.util
import io
from pathlib import Path

import pytest

from app.core.places import fold_place

_BACKEND = Path(__file__).resolve().parents[1]
_DATA = _BACKEND / "app" / "db" / "data"


@functools.cache
def _gen():
    path = _BACKEND / "scripts" / "build_place_data.py"
    spec = importlib.util.spec_from_file_location("build_place_data", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ── Folding ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "folded"),
    [
        ("St. Louis", "st louis"),
        ("Winston-Salem", "winston salem"),
        ("Washington D.C.", "washington d c"),
        ("  Saint-Étienne ", "saint etienne"),
        ("Bad Homburg vor der Höhe", "bad homburg vor der hohe"),
        ("MÜNCHEN", "munchen"),
        ("Łódź", "lodz"),
        ("Xi’an", "xian"),
        ("St. John's", "st johns"),
        ("Nuku‘alofa", "nukualofa"),
        ("Hawaiʻi", "hawaii"),
        ("Ma`ale", "maale"),
        ("Taʼizz", "taizz"),
        ("Tverʹ", "tver"),
        ("“Quoted”", "quoted"),
        ("Ban\u200cdar", "bandar"),  # ZWNJ dropped
        ("\u200eAswan", "aswan"),  # LRM dropped
        ("Port–Louis", "port louis"),  # en dash
        ("Kraków—Nowa Huta", "krakow nowa huta"),  # em dash
        ("Sant·Joan", "sant joan"),
        ("Gəncə", "gence"),
        ("Ɛkpɛ", "ekpe"),
        ("Ħamrun", "hamrun"),
        ("Ƶarnowiec", "zarnowiec"),
    ],
)
def test_fold_place_punctuation_and_accents(text, folded):
    assert fold_place(text) == folded


def test_generator_uses_the_shared_fold():
    assert _gen().fold_place is fold_place


# ── Municipality cleaning ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("Ferno (VA)", "Ferno"),
        ("Sydney (Mascot)", "Sydney"),
        ("Paris (Roissy-en-France, Val-d'Oise)", "Paris"),
        ("Zaventem", "Zaventem"),
        ("Kona, Hawaii", "Kona"),
        ("Bastia/Poretta", "Bastia"),
        ("  Maiquetía ", "Maiquetía"),
        ("", ""),
    ],
)
def test_clean_municipality(raw, clean):
    assert _gen().clean_municipality(raw) == clean


# ── Score ──────────────────────────────────────────────────────────────────


def test_notability_score():
    score = _gen().notability_score
    assert score(1000, 2, "PPL") == 1000 * 9
    assert score(1000, 2, "PPLC") == 1000 * 9 * 3
    assert score(1000, 0, "PPLA") == 1000
    assert score(0, 50, "PPL") == 0


def test_notability_beats_population_for_famous_namesakes():
    score = _gen().notability_score
    # A small famous town with many names vs a bigger obscure namesake.
    famous = score(5_000, 60, "PPL")
    obscure = score(20_000, 5, "PPL")
    assert famous >= 3 * obscure
    # Two well-known cities of similar fame stay within 3x (ambiguous).
    a, b = score(800_000, 120, "PPLA"), score(1_500_000, 70, "PPLA")
    assert max(a, b) < 3 * min(a, b)


# ── Alt names ──────────────────────────────────────────────────────────────


def test_filter_alt_names():
    raw = ",".join(
        [
            "Milano",
            "Mailand",
            "MIL",  # code
            "Milan",  # own name
            "MILAN",  # folds to own name
            "Милан",  # Cyrillic
            "米兰",  # Han
            "Milán",  # folds to own name
            "http://en.wikipedia.org/wiki/Milan",
            "x" * 41,  # too long
            "Mediolanum",
            "Milano",  # duplicate
            "Mi-lano",  # folds to "mi lano"
            "Milano (2)",  # brackets and digits
            "Mil=ano",
            "Mi[lano]",
            "Mi*lano",
            "Mi_lano",
            "Mi/lano",
            "Mi:lano",
            "Mi&lano",
            "Mi?lano",
            "ミ・ラノ",
            "",
        ]
    )
    assert _gen().filter_alt_names(raw, "milan") == [
        "mailand",
        "mediolanum",
        "mi lano",
        "milano",
    ]


def test_is_latin():
    is_latin = _gen().is_latin
    assert is_latin("São Paulo")
    assert is_latin("Kraków-Płaszów")
    assert is_latin("Saint-Jean d’Angély")
    assert not is_latin("Kraków 2")
    assert not is_latin("saqqez (2)")
    assert not is_latin("asu=suwaida")
    assert not is_latin("aru・maruji")
    assert not is_latin("Tai Hang Estate (East & West)")
    assert is_latin("Đà Nẵng")
    assert not is_latin("Москва")
    assert not is_latin("Αθήνα")
    assert not is_latin("Tokyo 東京")


# ── Fixture builder ────────────────────────────────────────────────────────

_OA_HEADER = (
    "id,ident,type,name,latitude_deg,longitude_deg,elevation_ft,continent,"
    "iso_country,iso_region,municipality,scheduled_service,icao_code,iata_code,"
    "gps_code,local_code,home_link,wikipedia_link,keywords"
).split(",")

_KM_PER_DEG = 6371.0088 * 3.141592653589793 / 180  # ≈ 111.195 km per degree


def _north(lat, km):
    """Latitude ``km`` due north of ``lat`` (same longitude)."""
    return round(lat + km / _KM_PER_DEG, 6)


def _oa(
    iata,
    lat,
    lng,
    kind="large_airport",
    scheduled="yes",
    municipality="Town",
    cc="XA",
    region="XA-01",
    name=None,
    icao=None,
):
    return {
        "id": str(sum(ord(c) for c in iata)),
        "ident": icao or "X" + iata,
        "type": kind,
        "name": name or f"{iata} Airport",
        "latitude_deg": str(lat),
        "longitude_deg": str(lng),
        "iso_country": cc,
        "iso_region": region,
        "municipality": municipality,
        "scheduled_service": scheduled,
        "icao_code": icao or "X" + iata,
        "iata_code": iata,
    }


def _city(
    gid,
    name,
    lat,
    lng,
    pop,
    cc="XA",
    admin1="01",
    fcode="PPL",
    alts="",
    ascii_name=None,
):
    return [
        str(gid),
        name,
        ascii_name or name,
        alts,
        str(lat),
        str(lng),
        "P",
        fcode,
        cc,
        "",
        admin1,
        "",
        "",
        "",
        str(pop),
        "",
        "10",
        "Etc/UTC",
        "2026-01-01",
    ]


def _write_sources(tmp_path, airports, cities, admin1=None, countries=None):
    src = tmp_path / "src"
    oa = src / "oa"
    oa.mkdir(parents=True)
    with open(oa / "airports.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=_OA_HEADER, quoting=csv.QUOTE_NONNUMERIC)
        w.writeheader()
        for row in airports:
            w.writerow({k: row.get(k, "") for k in _OA_HEADER})
    with open(oa / "countries.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "code", "name", "continent", "wikipedia_link", "keywords"])
        for code, name in (countries or {"XA": "Xland", "XB": "Yland"}).items():
            w.writerow(["1", code, name, "EU", "", ""])
    cities_path = src / "cities.txt"
    cities_path.write_text(
        "".join("\t".join(c) + "\n" for c in cities), encoding="utf-8"
    )
    admin1_path = src / "admin1.txt"
    admin1_path.write_text(
        "".join(
            "\t".join(r) + "\n"
            for r in (admin1 or [("XA.01", "Nörth Prövince", "North Province", "9")])
        ),
        encoding="utf-8",
    )
    return oa, cities_path, admin1_path


def _build(tmp_path, airports, cities, curated=(), **kw):
    oa, cities_path, admin1_path = _write_sources(tmp_path, airports, cities, **kw)
    return _gen().build(oa, cities_path, admin1_path, list(curated))


def _links(result, gid):
    return result.places[str(gid)]["airports"]


# ── Linking ────────────────────────────────────────────────────────────────

_LAT, _LNG = 10.0, 20.0


def test_large_reach_is_80km_for_normal_places(tmp_path):
    r = _build(
        tmp_path,
        [_oa("AAA", _north(_LAT, 75), _LNG), _oa("BBB", _north(_LAT, 90), _LNG)],
        [_city(1, "Smallville", _LAT, _LNG, 50_000)],
    )
    assert _links(r, 1) == ["AAA"]


def test_large_reach_is_100km_for_million_cities_without_close_large(tmp_path):
    airports = [
        _oa("FAR", _north(_LAT, 90), _LNG),  # 90/100 = 0.9 of its reach
        _oa("MED", _north(_LAT, 40), _LNG, kind="medium_airport"),  # 40/50 = 0.8
    ]
    r = _build(tmp_path, airports, [_city(1, "Bigville", _LAT, _LNG, 2_000_000)])
    # A large airport counts at 0.3 of its distance (27 < 40, final review).
    assert _links(r, 1) == ["FAR", "MED"]


def test_million_city_reaches_100km_even_with_a_close_large(tmp_path):
    # Kyoto / KIX: ITM is close, KIX 81 km away still links.
    airports = [
        _oa("FAR", _north(_LAT, 90), _LNG),  # 0.9
        _oa("NEA", _north(_LAT, 30), _LNG),  # 0.3
        _oa("MED", _north(_LAT, 40), _LNG, kind="medium_airport"),  # 0.8
        _oa("OUT", _north(_LAT, -105), _LNG),
    ]
    r = _build(tmp_path, airports, [_city(1, "Bigville", _LAT, _LNG, 2_000_000)])
    assert _links(r, 1) == ["NEA", "FAR", "MED"]  # 9, 27, 40
    r = _build(tmp_path / "small", airports, [_city(1, "Town", _LAT, _LNG, 999_999)])
    assert _links(r, 1) == ["NEA", "MED"]


def test_small_town_with_only_far_large_falls_back(tmp_path):
    # 90 km large is out of the 80 km reach for a non-million place, so the
    # fallback picks it up instead.
    airports = [
        _oa("FAR", _north(_LAT, 90), _LNG),
        _oa("SML", _north(_LAT, 40), _LNG, kind="small_airport"),
    ]
    r = _build(tmp_path, airports, [_city(1, "Village", _LAT, _LNG, 5_000)])
    assert _links(r, 1) == ["FAR"]


def test_medium_and_small_reach(tmp_path):
    airports = [
        _oa("MIN", _north(_LAT, 45), _LNG, kind="medium_airport"),
        _oa("MOT", _north(_LAT, 55), _LNG, kind="medium_airport"),
        _oa("SIN", _north(_LAT, -25), _LNG, kind="small_airport"),
        _oa("SOT", _north(_LAT, -35), _LNG, kind="small_airport"),
    ]
    r = _build(tmp_path, airports, [_city(1, "Village", _LAT, _LNG, 5_000)])
    # Small airports rank after medium / large ones (final review).
    assert _links(r, 1) == ["MIN", "SIN"]


def test_links_keep_at_most_three_ranked_by_distance_over_reach(tmp_path):
    airports = [
        _oa("SM1", _north(_LAT, 5), _LNG, kind="small_airport"),  # 0.17
        _oa("ME1", _north(_LAT, 10), _LNG, kind="medium_airport"),  # 0.20
        _oa("LA2", _north(_LAT, 60), _LNG),  # 0.75
        _oa("LA1", _north(_LAT, 20), _LNG),  # 0.25
        _oa("ME2", _north(_LAT, -12), _LNG, kind="medium_airport"),  # 0.24
    ]
    r = _build(tmp_path, airports, [_city(1, "Village", _LAT, _LNG, 5_000)])
    # SM1, ME1 and ME2 lie within 15 km, so the village is their display
    # city: they are named for it and lead; among them small ranks last
    # (final review).
    assert _links(r, 1) == ["ME1", "ME2", "SM1"]


def test_curated_airports_win_only_a_tie(tmp_path):
    # Final review link key: (foreign, not own, small, distance / reach),
    # curated only as the last tie-break.
    airports = [
        _oa("NON", _north(_LAT, 40), _LNG),
        _oa("CUR", _north(_LAT, -40), _LNG),
    ]
    curated = [("CUR", "XCUR", "Cur", "Bigcity", "Xland", "XA", 0.0, 0.0)]
    r = _build(
        tmp_path, airports, [_city(1, "Village", _LAT, _LNG, 5_000)], curated=curated
    )
    assert _links(r, 1) == ["CUR", "NON"]


def test_the_places_own_airport_ranks_before_curated_ones(tmp_path):
    airports = [
        _oa("OWN", _north(_LAT, 30), _LNG, name="Fortville International Airport"),
        _oa("CUR", _north(_LAT, -26), _LNG),
    ]
    curated = [("CUR", "XCUR", "Cur", "Bigcity", "Xland", "XA", 0.0, 0.0)]
    r = _build(
        tmp_path, airports, [_city(1, "Fortville", _LAT, _LNG, 50_000)], curated=curated
    )
    assert _links(r, 1) == ["OWN", "CUR"]


def test_foreign_airports_rank_after_own_country_ones(tmp_path):
    airports = [
        _oa("FOR", _north(_LAT, 10), _LNG, cc="XB"),
        _oa("HOM", _north(_LAT, -40), _LNG, kind="medium_airport"),
    ]
    r = _build(tmp_path, airports, [_city(1, "Village", _LAT, _LNG, 5_000)])
    assert _links(r, 1) == ["HOM", "FOR"]


def test_foreign_airport_named_for_the_place_counts_as_its_own(tmp_path):
    # Basel / BSL: the airport is across the border but carries the name.
    airports = [
        _oa("BSL", _north(_LAT, 8), _LNG, cc="XB", name="EuroAirport Basel Mulhouse"),
        _oa("ZRH", _north(_LAT, -70), _LNG),
    ]
    curated = [("ZRH", "XZRH", "Z", "Zurich", "Xland", "XA", 0.0, 0.0)]
    r = _build(
        tmp_path, airports, [_city(1, "Basel", _LAT, _LNG, 170_000)], curated=curated
    )
    assert _links(r, 1) == ["BSL", "ZRH"]


def test_foreign_airport_whose_curated_city_is_the_place_counts_as_its_own(tmp_path):
    airports = [
        _oa("BSL", _north(_LAT, 8), _LNG, cc="XB", name="EuroAirport"),
        _oa("HOM", _north(_LAT, -30), _LNG, kind="medium_airport"),
    ]
    curated = [("BSL", "XBSL", "E", "Basel", "Yland", "XB", 0.0, 0.0)]
    r = _build(
        tmp_path, airports, [_city(1, "Basel", _LAT, _LNG, 170_000)], curated=curated
    )
    assert _links(r, 1) == ["BSL", "HOM"]


def test_air_bases_are_not_linked_when_a_civil_airport_is_in_reach(tmp_path):
    airports = [
        _oa("MIL", _north(_LAT, 5), _LNG, name="Xyz Air Base"),
        _oa("AFS", _north(_LAT, 6), _LNG, name="Hindon Air Force Station"),
        _oa("JNT", _north(_LAT, 7), _LNG, name="Xyz Airport/Xyz Air Base"),
        _oa("CUR", _north(_LAT, 8), _LNG, name="Big Air Station"),
    ]
    curated = [("CUR", "XCUR", "Big", "Village", "Xland", "XA", 0.0, 0.0)]
    r = _build(
        tmp_path, airports, [_city(1, "Village", _LAT, _LNG, 5_000)], curated=curated
    )
    assert sorted(_links(r, 1)) == ["CUR", "JNT"]
    # Excluded from linking only: the rows stay in airports.csv.
    assert r.airports["MIL"]["scheduled"] == 1


def test_air_base_is_linked_when_no_civil_airport_is_in_reach(tmp_path):
    # Bareilly / BEK: the only airport in reach is an air force station; the
    # civil airports are fallback distance away.
    airports = [
        _oa("BEK", _north(_LAT, 5), _LNG, kind="medium_airport",
            name="Bareilly Air Force Station"),
        _oa("MZS", _north(_LAT, 60), _LNG, kind="medium_airport"),
    ]  # fmt: skip
    r = _build(tmp_path, airports, [_city(1, "Bareilly", _LAT, _LNG, 900_000)])
    assert _links(r, 1) == ["BEK"]


@pytest.mark.parametrize(
    ("b_km", "expected"), [(45, ["BBB", "AAA"]), (55, ["AAA", "BBB"])]
)
def test_near_equal_airports_prefer_the_places_admin1(tmp_path, b_km, expected):
    # AAA sits by a place in admin1 02, BBB is nearest to Home (admin1 01).
    airports = [
        _oa("AAA", _north(_LAT, 40), _LNG),
        _oa("BBB", _north(_LAT, -b_km), _LNG),
    ]
    cities = [
        _city(1, "Home", _LAT, _LNG, 50_000, admin1="01"),
        _city(2, "Other", _north(_LAT, 40), _LNG, 2_000, admin1="02"),
    ]
    r = _build(tmp_path, airports, cities)
    assert _links(r, 1) == expected


def test_fallback_ranks_own_country_first_then_by_distance(tmp_path):
    airports = [
        _oa("SMA", _north(_LAT, 100), _LNG, kind="small_airport"),
        _oa("MED", _north(_LAT, 120), _LNG, kind="medium_airport"),
        _oa("FOR", _north(_LAT, 110), _LNG, cc="XB"),
        _oa("LAR", _north(_LAT, -190), _LNG),
        _oa("LA3", _north(_LAT, 195), _LNG),
        _oa("OUT", _north(_LAT, -210), _LNG),
    ]
    r = _build(tmp_path, airports, [_city(1, "Remote", _LAT, _LNG, 5_000)])
    # Own country within 200 km by distance, a large one at 3/4 of it
    # (190 × 0.75 = 142 > MED's 120); small airports never.
    assert _links(r, 1) == ["MED", "LAR"]


def test_fallback_uses_foreign_airports_within_150km(tmp_path):
    airports = [
        _oa("SMA", _north(_LAT, 100), _LNG, kind="small_airport", cc="XB"),
        _oa("MED", _north(_LAT, 120), _LNG, kind="medium_airport", cc="XB"),
        _oa("LAR", _north(_LAT, -140), _LNG, cc="XB"),
        _oa("LA3", _north(_LAT, 145), _LNG, cc="XB"),
        _oa("FAR", _north(_LAT, -160), _LNG, cc="XB"),
    ]
    r = _build(tmp_path, airports, [_city(1, "Remote", _LAT, _LNG, 5_000)])
    assert _links(r, 1) == ["LAR", "LA3"]  # (foreign, type_rank, distance)


def test_own_country_fallback_beats_a_nearer_foreign_one(tmp_path):
    airports = [
        _oa("FOR", _north(_LAT, 100), _LNG, cc="XB"),
        _oa("HOM", _north(_LAT, -180), _LNG),
    ]
    r = _build(tmp_path, airports, [_city(1, "Remote", _LAT, _LNG, 5_000)])
    assert _links(r, 1) == ["HOM", "FOR"]


def test_nothing_in_fallback_range_links_nothing(tmp_path):
    r = _build(
        tmp_path,
        [
            _oa("OWN", _north(_LAT, 210), _LNG),
            _oa("FOR", _north(_LAT, -160), _LNG, cc="XB"),
        ],
        [_city(1, "Remote", _LAT, _LNG, 5_000)],
    )
    assert _links(r, 1) == []


def test_unscheduled_and_non_airport_types_never_link(tmp_path):
    airports = [
        _oa("UNS", _north(_LAT, 5), _LNG, scheduled="no"),
        _oa("HEL", _north(_LAT, 5), _LNG, kind="heliport"),
        _oa("SEA", _north(_LAT, 5), _LNG, kind="seaplane_base"),
    ]
    r = _build(tmp_path, airports, [_city(1, "Village", _LAT, _LNG, 5_000)])
    assert _links(r, 1) == []
    assert set(r.airports) == set()  # none qualifies, none curated


def test_linking_works_across_the_antimeridian_and_at_high_latitude(tmp_path):
    airports = [
        _oa("EST", -16.0, 179.9),
        _oa("NOR", 78.2, 15.5),
    ]
    cities = [
        _city(1, "West", -16.0, -179.9, 5_000),
        _city(2, "Arctic", 78.2, 19.5, 5_000),  # ~91 km east at 78°N
    ]
    r = _build(tmp_path, airports, cities)
    assert _links(r, 1) == ["EST"]
    assert _links(r, 2) == ["NOR"]


# ── Places ─────────────────────────────────────────────────────────────────


def test_historical_and_section_places_are_excluded(tmp_path):
    cities = [
        _city(1, "Keep", _LAT, _LNG, 5_000, fcode="PPLA"),
        _city(2, "Section", _LAT, _LNG, 5_000, fcode="PPLX"),
        _city(3, "Historic", _LAT, _LNG, 5_000, fcode="PPLH"),
        _city(4, "Abandoned", _LAT, _LNG, 5_000, fcode="PPLQ"),
        _city(5, "Destroyed", _LAT, _LNG, 5_000, fcode="PPLW"),
        _city(6, "Seat", _LAT, _LNG, 5_000, fcode="PPLCH"),
        _city(7, "Capital", _LAT, _LNG, 5_000, fcode="PPLC"),
    ]
    r = _build(tmp_path, [], cities)
    assert sorted(r.places) == ["1", "7"]


def test_place_row_fields(tmp_path):
    cities = [
        _city(
            7,
            "Grand Ville",
            _LAT,
            _LNG,
            20_000,
            fcode="PPLC",
            alts="Gross Stadt,GV,Великий,Grand-Ville,Grande Ville",
        ),
        _city(8, "Tiny", _LAT, _LNG, 14_999, alts="Tinyburg,Petit"),
    ]
    r = _build(tmp_path, [_oa("AAA", _LAT, _LNG)], cities)
    big = r.places["7"]
    assert big["name"] == "Grand Ville"
    assert big["country_code"] == "XA"
    assert big["admin1"] == "01"
    assert big["population"] == 20_000
    # 5 raw alternate names (Cyrillic and the code count for notability).
    assert big["score"] == 20_000 * 36 * 3
    assert big["alt_names"] == ["grande ville", "gross stadt"]
    # Alternate names are kept only for places with population ≥ 15,000.
    assert r.places["8"]["alt_names"] == []
    assert r.places["8"]["score"] == 14_999 * 9


def test_ascii_spelling_stored_at_any_population(tmp_path):
    cities = [
        _city(1, "Zürich", _LAT, _LNG, 2_000, ascii_name="Zuerich"),
        _city(2, "Xi’an", _LAT, _LNG, 2_000, ascii_name="Xi'an"),
        _city(
            3,
            "Big Zürich",
            _LAT,
            _LNG,
            50_000,
            ascii_name="Big Zuerich",
            alts="Big Zuerich,Grosszurich",
        ),
    ]
    r = _build(tmp_path, [], cities)
    # The ASCII spelling has its own column at any population (loaded as a
    # primary name) and is not repeated among the alternate names.
    assert [r.places[g]["ascii"] for g in "123"] == ["Zuerich", "Xi'an", "Big Zuerich"]
    assert r.places["1"]["alt_names"] == []
    assert r.places["2"]["alt_names"] == []
    assert r.places["3"]["alt_names"] == ["grosszurich"]


# ── Airports ───────────────────────────────────────────────────────────────


def _place(gid, name, pop, cc="XA", ascii_name=None, score=None):
    gen = _gen()
    return gen.Place(
        geonameid=str(gid),
        name=name,
        ascii_name=ascii_name or name,
        country_code=cc,
        admin1="01",
        population=pop,
        score=pop if score is None else score,
        lat=0.0,
        lng=0.0,
        folded=fold_place(name),
    )


def _chain(name, near, first=(), municipality="", cc="XA"):
    a = {"name": name, "country_code": cc}
    return _gen()._computed_city(a, near, {str(g) for g in first}, municipality)


def test_display_chain_name_match_within_40km_wins():
    trento, verona = _place(1, "Trento", 900_000), _place(2, "Verona", 250_000)
    near = [(10, trento), (35, verona)]
    assert _chain("Verona Villafranca Airport", near, first=[1]) == (
        "Verona",
        "name",
    )
    # Beyond 40 km the name match does not count.
    assert _chain("Verona Villafranca Airport", [(10, trento), (45, verona)], [1]) == (
        "Trento",
        "first-link",
    )


def test_display_chain_name_match_ignores_generic_words_and_partial_words():
    near = [(5, _place(1, "International", 9_000)), (6, _place(2, "Bur", 9_000))]
    city, rule = _chain("Burbank International Airport", near, municipality="Burbank")
    assert rule == "nearest"


def test_display_chain_first_link_within_40km_then_nearest_within_15km():
    big, near_town = _place(1, "Bigtown", 900_000), _place(2, "Hamlet", 1_500)
    # Highest score among first-link places within 40 km.
    assert _chain("Xyz Airport", [(12, near_town), (30, big)], first=[1, 2]) == (
        "Bigtown",
        "first-link",
    )
    # A first-link place beyond 40 km does not count → nearest within 15 km.
    assert _chain("Xyz Airport", [(12, near_town), (45, big)], first=[1]) == (
        "Hamlet",
        "nearest",
    )


def test_display_chain_municipality_then_airport_name_never_empty():
    far = [(20, _place(1, "Hamlet", 1_500))]
    assert _chain("Xyz Airport", far, municipality="Farm (X), Y") == (
        "Farm",
        "municipality",
    )
    assert _chain("Boulia Airport", far) == ("Boulia", "airport-name")
    assert _chain("International Airport", []) == (
        "International Airport",
        "airport-name",
    )


def test_display_chain_only_uses_places_in_the_airports_country():
    famous = _place(1, "Famous", 2_000_000, cc="XB")
    assert _chain("Famous Airport", [(5, famous)], first=[1], municipality="Mun") == (
        "Mun",
        "municipality",
    )


@pytest.mark.parametrize(
    ("name", "ascii_name", "shown"),
    [
        ("Marsá Maţrūḩ", "Marsa Matruh", "Marsa Matruh"),
        ("Kolhāpur", "Kolhapur", "Kolhāpur"),  # Latin Extended-A is kept
        (
            "Del Carmen, Surigao del Norte",
            "Del Carmen, Surigao del Norte",
            "Del Carmen",
        ),
        ("Zürich", "Zurich", "Zürich"),
        ("Cheongju-si", "Cheongju-si", "Cheongju"),
        ("Tottori-shi", "Tottori-shi", "Tottori"),
        ("Yangyang-gun", "Yangyang-gun", "Yangyang"),
        ("Chūō-ku", "Chuo-ku", "Chūō"),
        ("Shiraoi-cho", "Shiraoi-cho", "Shiraoi"),
        ("Oki-machi", "Oki-machi", "Oki"),
        ("Kami-mura", "Kami-mura", "Kami"),
        ("Hamburg-Nord", "Hamburg-Nord", "Hamburg-Nord"),
    ],
)
def test_display_names_prefer_ascii_for_scholarly_transliterations(
    name, ascii_name, shown
):
    assert _gen().display_name(name, ascii_name) == shown
    place = _place(1, name, 5_000, ascii_name=ascii_name)
    assert _chain("Xyz Airport", [(5, place)])[0] == shown


def test_display_city_ignores_famous_places_in_other_countries(tmp_path):
    # A border airport in XB next to a famous XA city that links it first.
    airports = [_oa("BRD", _LAT, _LNG, cc="XB", municipality="Bordertown")]
    cities = [
        _city(1, "Famous", _north(_LAT, 10), _LNG, 2_000_000, alts="A,B,C,D"),
        _city(2, "Village", _north(_LAT, -5), _LNG, 1_500, cc="XB"),
    ]
    r = _build(tmp_path, airports, cities)
    assert r.airports["BRD"]["city"] == "Village"


def test_display_city_prefers_places_whose_first_airport_it_is(tmp_path):
    # Bigtown links MAIN first and SIDE second; Sidetown (25 km past SIDE)
    # links SIDE first.
    airports = [
        _oa("MAIN", _LAT, _LNG),
        _oa("SIDE", _north(_LAT, 25), _LNG),
    ]
    cities = [
        _city(1, "Bigtown", _LAT, _LNG, 900_000, alts="A,B,C"),
        _city(2, "Sidetown", _north(_LAT, 50), _LNG, 3_000),
    ]
    r = _build(tmp_path, airports, cities)
    assert _links(r, 2)[0] == "SIDE"
    assert r.airports["SIDE"]["city"] == "Sidetown"


def test_large_airport_without_a_place_falls_back_and_is_reported(tmp_path):
    airports = [
        _oa("RMT", 40.0, 40.0, municipality="Far Town (Ward 3), Hills"),
        _oa("NOM", 50.0, 50.0, municipality="", name="Boulia Airport"),
    ]
    r = _build(tmp_path, airports, [])
    assert r.airports["RMT"]["city"] == "Far Town"
    assert r.airports["NOM"]["city"] == "Boulia"
    report = "\n".join(r.report)
    assert "RMT" in report and "NOM" in report


def test_curated_display_city_wins_over_computed(tmp_path):
    airports = [_oa("MXP", _north(_LAT, 40), _LNG, municipality="Ferno (VA)")]
    cities = [_city(1, "Ferno", _north(_LAT, 40), _LNG, 7_000)]
    curated = [
        ("MXP", "LIMC", "Malpensa", "Milan", "Xland Curated", "XA", 1.0, 1.0),
    ]
    r = _build(tmp_path, airports, cities, curated=curated)
    row = r.airports["MXP"]
    assert row["city"] == "Milan"
    # OA stays authoritative for name and coordinates.
    assert row["name"] == "MXP Airport"
    assert row["lat"] == pytest.approx(_north(_LAT, 40))
    # Curated country spelling is kept for the curated country's airports.
    assert row["country"] == "Xland Curated"


def test_curated_country_spelling_applies_to_the_whole_country(tmp_path):
    airports = [_oa("AAA", _LAT, _LNG), _oa("BBB", 30.0, 30.0, cc="XB")]
    curated = [("AAA", "XAAA", "A", "Acity", "Xland Curated", "XA", _LAT, _LNG)]
    r = _build(tmp_path, airports, [], curated=curated)
    assert r.airports["AAA"]["country"] == "Xland Curated"
    assert r.airports["BBB"]["country"] == "Yland"


def test_curated_codes_unscheduled_in_oa_kept_with_scheduled_0(tmp_path):
    airports = [
        _oa("OLD", _north(_LAT, 5), _LNG, scheduled="no", name="Old Intl"),
        _oa("NEW", _north(_LAT, 30), _LNG),
    ]
    curated = [
        ("OLD", "XOLD", "Old", "Oldcity", "Xland", "XA", 0.0, 0.0),
        ("GON", "XGON", "Gone Intl", "Gonecity", "Xland", "XA", 11.0, 21.0),
    ]
    cities = [_city(1, "Oldcity", _LAT, _LNG, 50_000)]
    r = _build(tmp_path, airports, cities, curated=curated)
    old = r.airports["OLD"]
    assert old["scheduled"] == 0
    assert old["name"] == "Old Intl"
    assert old["city"] == "Oldcity"
    gone = r.airports["GON"]
    assert gone["scheduled"] == 0
    assert gone["type_rank"] == 9
    assert (gone["name"], gone["city"], gone["lat"]) == ("Gone Intl", "Gonecity", 11.0)
    assert r.airports["NEW"]["scheduled"] == 1
    # Unscheduled airports are never linked.
    assert _links(r, 1) == ["NEW"]
    report = "\n".join(r.report)
    assert "OLD" in report and "GON" in report


def test_airport_row_fields(tmp_path):
    airports = [_oa("MED", _LAT, _LNG, kind="medium_airport", region="XA-07")]
    r = _build(tmp_path, airports, [])
    row = r.airports["MED"]
    assert row["type_rank"] == 1
    assert row["region"] == "XA-07"
    assert row["icao"] == "XMED"
    assert row["country"] == "Xland"
    assert row["country_code"] == "XA"


# ── Admin1 + outputs ───────────────────────────────────────────────────────


def test_admin1_rows(tmp_path):
    r = _build(tmp_path, [], [])
    assert r.admin1 == [("XA.01", "Nörth Prövince", "north province")]


def _sample_sources(tmp_path):
    airports = [
        _oa("AAA", _north(_LAT, 20), _LNG, municipality="Suburb (XY)"),
        _oa("BBB", _north(_LAT, -45), _LNG, kind="medium_airport"),
    ]
    cities = [
        _city(1, "Bigtown", _LAT, _LNG, 900_000, alts="Big Town,Grossstadt,BT"),
        _city(2, "Smalltown", _north(_LAT, -40), _LNG, 2_000),
    ]
    curated = [("BBB", "XBBB", "B", "Bee", "Xland", "XA", 0.0, 0.0)]
    return _write_sources(tmp_path, airports, cities), curated


def test_outputs_are_deterministic(tmp_path):
    gen = _gen()
    (oa, cities, admin1), curated = _sample_sources(tmp_path)
    outs = []
    for name in ("one", "two"):
        out = tmp_path / name
        gen.write_outputs(gen.build(oa, cities, admin1, curated), out)
        outs.append(out)
    for fname in ("airports.csv", "places.csv.gz", "admin1.csv"):
        assert (outs[0] / fname).read_bytes() == (outs[1] / fname).read_bytes()
    raw = (outs[0] / "places.csv.gz").read_bytes()
    assert raw[4:8] == b"\0\0\0\0"  # gzip mtime = 0


def test_output_file_format(tmp_path):
    gen = _gen()
    (oa, cities, admin1), curated = _sample_sources(tmp_path)
    out = tmp_path / "out"
    gen.write_outputs(gen.build(oa, cities, admin1, curated), out)
    with open(out / "airports.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0]) == [
        "iata",
        "icao",
        "name",
        "city",
        "country",
        "country_code",
        "region",
        "type_rank",
        "scheduled",
        "lat",
        "lng",
    ]
    assert [r["iata"] for r in rows] == ["AAA", "BBB"]
    # AAA (large, 20 × 0.3) leads BBB (medium, 45): Bigtown links it first.
    assert rows[0]["city"] == "Bigtown" and rows[1]["city"] == "Bee"
    with gzip.open(out / "places.csv.gz", "rt", encoding="utf-8", newline="") as f:
        places = list(csv.DictReader(f))
    assert list(places[0]) == [
        "geonameid",
        "name",
        "country_code",
        "admin1",
        "population",
        "score",
        "lat",
        "lng",
        "airports",
        "alt_names",
        "ascii",
        "satellite",
    ]
    big = places[0]
    assert big["airports"] == "AAA BBB"  # curated counts only among named
    assert big["alt_names"] == "big town|grossstadt"
    with open(out / "admin1.csv", encoding="utf-8", newline="") as f:
        assert list(csv.reader(f))[0] == ["code", "name", "folded_name"]


# ── Spot checks of the committed data ──────────────────────────────────────


@functools.cache
def _committed_airports() -> dict[str, dict]:
    with open(_DATA / "airports.csv", encoding="utf-8", newline="") as f:
        return {r["iata"]: r for r in csv.DictReader(f)}


@functools.cache
def _committed_places() -> list[dict]:
    raw = (_DATA / "places.csv.gz").read_bytes()
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _places(name, cc, admin1=None):
    return [
        p
        for p in _committed_places()
        if p["name"] == name
        and p["country_code"] == cc
        and (admin1 is None or p["admin1"] == admin1)
    ]


def _top_score(name, cc, admin1=None):
    return max(int(p["score"]) for p in _places(name, cc, admin1))


_COMMITTED_FILES = (
    "airports.csv",
    "places.csv.gz",
    "admin1.csv",
    "countries.csv",
    "features.csv.gz",
)


def test_committed_data_size_within_budget():
    total = sum((_DATA / f).stat().st_size for f in _COMMITTED_FILES)
    assert total <= 9 * 1024 * 1024
    assert (_DATA / "features.csv.gz").stat().st_size <= 3 * 1024 * 1024


@pytest.mark.parametrize(
    ("iata", "city"),
    [
        ("MXP", "Milan"),
        ("BRU", "Brussels"),
        ("CCS", "Caracas"),
        ("JMK", "Mykonos"),
        ("RUN", "Saint-Denis"),
        ("DJT", "West Palm Beach"),
    ],
)
def test_committed_display_cities(iata, city):
    assert _committed_airports()[iata]["city"] == city


@pytest.mark.parametrize("iata", ["KTI", "SAI", "BSZ", "RMO", "UBN", "DSS", "FNA"])
def test_committed_replacement_codes_are_scheduled(iata):
    assert _committed_airports()[iata]["scheduled"] == "1"


@pytest.mark.parametrize("iata", ["PNH", "REP", "FRU", "PBI", "KIV", "ULN", "DKR"])
def test_committed_obsolete_codes_are_not_scheduled(iata):
    # Dropped from the curated list, so absent (or unscheduled if OA lists it).
    assert _committed_airports().get(iata, {}).get("scheduled") != "1"


@pytest.mark.parametrize("iata", ["GIB", "BTS", "BTH", "AQJ", "DJT"])
def test_committed_display_city_is_in_the_airports_own_country(iata):
    airport = _committed_airports()[iata]
    assert _places(airport["city"], airport["country_code"]), airport


def test_committed_milan_links_mxp_and_lin():
    (milan,) = _places("Milan", "IT")
    assert {"MXP", "LIN"} <= set(milan["airports"].split())


def test_committed_zermatt_links_swiss_airports():
    (zermatt,) = _places("Zermatt", "CH")
    codes = zermatt["airports"].split()
    assert codes
    assert all(_committed_airports()[c]["country_code"] == "CH" for c in codes)


def test_committed_scores_rank_namesakes():
    assert _top_score("Portland", "US", "OR") >= 3 * _top_score("Portland", "US", "ME")
    assert _top_score("Interlaken", "CH") > _top_score("Interlaken", "US")
    es, ve = _top_score("Valencia", "ES"), _top_score("Valencia", "VE")
    assert max(es, ve) < 3 * min(es, ve)


def test_committed_places_link_only_scheduled_airports():
    airports = _committed_airports()
    scheduled = {code for code, a in airports.items() if a["scheduled"] == "1"}
    linked = {c for p in _committed_places() for c in p["airports"].split()}
    assert linked <= scheduled


@pytest.mark.parametrize(
    ("iata", "city"),
    [
        ("VRN", "Verona"),
        ("FLL", "Fort Lauderdale"),
        ("CZM", "Cozumel"),
        ("TSF", "Treviso"),
        ("BES", "Brest"),
        ("ZTH", "Zakynthos"),
        ("KIS", "Kisumu"),
        ("YIW", "Yiwu"),
        ("NAV", "Nevşehir"),
        ("BUR", "Burbank"),
        ("ONT", "Ontario"),
        ("CJJ", "Cheongju"),
        ("TTJ", "Tottori"),
        # Curated served-city overrides (fix round 3).
        ("WSI", "Sydney"),
        ("AVV", "Melbourne"),
        ("THR", "Tehran"),
        ("NLU", "Mexico City"),
        ("DXN", "Noida"),
        ("DJE", "Djerba"),
        ("GSM", "Qeshm"),
        ("LXA", "Lhasa"),
        ("RKZ", "Shigatse"),
        ("YNT", "Yantai"),
        ("UIH", "Qui Nhon"),
    ],
)
def test_committed_large_airport_display_cities(iata, city):
    assert _committed_airports()[iata]["city"] == city


def test_committed_display_cities_never_empty_or_comma():
    for a in _committed_airports().values():
        assert a["city"].strip() and "," not in a["city"], a


# ── Golden set (data level) ────────────────────────────────────────────────
# tests/data/golden_places.csv: query, expected_airports, match, expected_country
# (ISO alpha-2), scope, display_city. Rows with scope "data" are checked here
# against the committed files: the highest-scoring place whose folded name is
# the query in that country, and its linked airports — exact (same list),
# subset (all expected present) or first (the first link is one of them) —
# plus, when given, the display city of the first expected airport. Rows with
# scope "task3" (lookup_city_iata) and "autocomplete" (search_airports) are
# checked at runtime by tests/test_golden_places_runtime.py.

_GOLDEN = _BACKEND / "tests" / "data" / "golden_places.csv"


def _golden_rows(scope):
    with open(_GOLDEN, encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader(f) if r["scope"] == scope]


@functools.cache
def _places_by_name() -> dict[tuple[str, str], dict]:
    best: dict[tuple[str, str], dict] = {}
    for p in _committed_places():
        key = (fold_place(p["name"]), p["country_code"])
        if key not in best or int(p["score"]) > int(best[key]["score"]):
            best[key] = p
    return best


def test_golden_set_shape():
    with open(_GOLDEN, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) >= 200
    assert {r["match"] for r in rows} <= {"exact", "subset", "first", "none"}
    assert {r["scope"] for r in rows} == {"data", "task3", "autocomplete"}
    airports = _committed_airports()
    for r in rows:
        for code in r["expected_airports"].split():
            assert airports[code]["scheduled"] == "1" or r["match"] == "none", r


@pytest.mark.parametrize(
    "row", _golden_rows("data"), ids=lambda r: f"{r['query']}-{r['expected_country']}"
)
def test_golden_place_links(row):
    place = _places_by_name().get((fold_place(row["query"]), row["expected_country"]))
    assert place, f"no place {row['query']!r} in {row['expected_country']}"
    links = place["airports"].split()
    expected = row["expected_airports"].split()
    if row["match"] == "exact":
        assert links == expected
    elif row["match"] == "subset":
        assert set(expected) <= set(links), links
    else:
        assert links and links[0] in expected, links
    if row["display_city"]:
        city = _committed_airports()[expected[0]]["city"]
        assert fold_place(city) == fold_place(row["display_city"])


# ── Final review fixes: own airports, fallback, link order, display ────────


def test_foreign_only_in_reach_takes_the_same_country_fallback_first(tmp_path):
    # Kingston, Ontario / ART (Watertown NY, 45 km) or Hof / KLV (CZ, 72 km):
    # with no same-country airport in reach, the same-country fallback comes
    # first.
    airports = [
        _oa("FOR", _north(_LAT, 45), _LNG, cc="XB"),
        _oa("HOM", _north(_LAT, -120), _LNG, kind="medium_airport"),
    ]
    r = _build(tmp_path, airports, [_city(1, "Kingston", _LAT, _LNG, 120_000)])
    assert _links(r, 1) == ["HOM", "FOR"]


def test_foreign_own_airport_in_reach_needs_no_fallback(tmp_path):
    airports = [
        _oa("BSL", _north(_LAT, 8), _LNG, cc="XB", name="EuroAirport Basel"),
        _oa("HOM", _north(_LAT, -120), _LNG, kind="medium_airport"),
    ]
    r = _build(tmp_path, airports, [_city(1, "Basel", _LAT, _LNG, 170_000)])
    assert _links(r, 1) == ["BSL"]


def test_curated_airport_leads_a_nearer_unnamed_field(tmp_path):
    # Cincinnati: Lunken is nearer, CVG is curated; neither is named for the
    # place in this fixture, so curated leads; FAR (30 km) comes last.
    airports = [
        _oa("LUK", _north(_LAT, 8), _LNG, kind="medium_airport"),
        _oa("CVG", _north(_LAT, 20), _LNG),
        _oa("FAR", _north(_LAT, -30), _LNG, kind="medium_airport"),
    ]
    curated = [("CVG", "XCVG", "C", "Cincinnati", "Xland", "XA", 0.0, 0.0)]
    r = _build(
        tmp_path,
        airports,
        [_city(1, "Cincinnati", _LAT, _LNG, 300_000)],
        curated=curated,
    )
    assert _links(r, 1) == ["CVG", "LUK", "FAR"]


def test_foreign_airport_within_25km_is_not_own(tmp_path):
    airports = [
        _oa("FOR", _north(_LAT, 10), _LNG, cc="XB"),
        _oa("HOM", _north(_LAT, -40), _LNG, kind="medium_airport"),
    ]
    r = _build(tmp_path, airports, [_city(1, "Aqaba", _LAT, _LNG, 100_000)])
    assert _links(r, 1) == ["HOM", "FOR"]


def test_small_airports_rank_last(tmp_path):
    # Destin: the executive field (small, 28 km) after VPS (medium, 45 km).
    airports = [
        _oa("SML", _north(_LAT, 28), _LNG, kind="small_airport"),
        _oa("MED", _north(_LAT, 45), _LNG, kind="medium_airport"),
    ]
    r = _build(tmp_path, airports, [_city(1, "Destin", _LAT, _LNG, 13_000)])
    assert _links(r, 1) == ["MED", "SML"]


def test_fallback_large_airport_counts_at_three_quarters_distance(tmp_path):
    airports = [
        _oa("MED", _north(_LAT, 90), _LNG, kind="medium_airport"),
        _oa("LAR", _north(_LAT, -115), _LNG),  # 115 × 0.75 = 86 < 90
        _oa("FOR", _north(_LAT, 140), _LNG, cc="XB"),
    ]
    r = _build(tmp_path, airports, [_city(1, "Resort", _LAT, _LNG, 5_000)])
    assert _links(r, 1) == ["LAR", "MED"]


def test_never_linked_airports_are_skipped(tmp_path):
    from app.core.places import NEVER_LINK

    assert "ECN" in NEVER_LINK  # Ercan: reachable only via Turkey
    airports = [
        _oa("ECN", _north(_LAT, 10), _LNG),
        _oa("LCA", _north(_LAT, -45), _LNG),
    ]
    r = _build(tmp_path, airports, [_city(1, "Nicosia", _LAT, _LNG, 200_000)])
    assert _links(r, 1) == ["LCA"]
    assert r.airports["ECN"]["scheduled"] == 1  # still a known code


def test_display_ignores_a_county_named_in_the_airport_name(tmp_path):
    # MSN "Dane County Regional": the hamlet Dane is only the county's name;
    # Madison links MSN first.
    airports = [_oa("MSN", _LAT, _LNG, kind="medium_airport",
                    name="Dane County Regional Airport")]  # fmt: skip
    cities = [
        _city(1, "Dane", _north(_LAT, 12), _LNG, 1_000),
        _city(2, "Madison", _north(_LAT, -8), _LNG, 250_000, alts="A,B,C"),
    ]
    r = _build(tmp_path, airports, cities)
    assert r.airports["MSN"]["city"] == "Madison"


def test_display_name_match_kept_when_comparable(tmp_path):
    airports = [_oa("VRN", _LAT, _LNG, name="Verona Villafranca Airport")]
    cities = [
        _city(1, "Verona", _north(_LAT, 10), _LNG, 250_000),
        _city(2, "Villafranca", _north(_LAT, -2), _LNG, 30_000),
    ]
    r = _build(tmp_path, airports, cities)
    assert r.airports["VRN"]["city"] == "Verona"


def test_own_airport_definition_is_shared():
    from app.core.places import OWN_AIRPORT_KM, is_own_airport

    assert OWN_AIRPORT_KM == 25
    assert is_own_airport("basel", "mulhouse", "euroairport basel mulhouse", False, 8)
    assert is_own_airport("hue", "huong tra", "phu bai international", True, 15)
    assert not is_own_airport("aqaba", "eilat", "ramon", False, 10)
    assert not is_own_airport("hue", "da nang", "da nang international", True, 80)


def test_display_prefers_a_bigger_place_linking_the_airport_anywhere(tmp_path):
    # HLP: Jakarta links CGK first and HLP second; the suburb Bekasi links HLP
    # first. The display city is the highest-score place linking it at any
    # position.
    airports = [
        _oa("HUB", _north(_LAT, 20), _LNG),
        _oa("SEC", _north(_LAT, 10), _LNG, kind="medium_airport"),
    ]
    curated = [("HUB", "XHUB", "Hub", "Bigcity", "Xland", "XA", 0.0, 0.0)]
    cities = [
        _city(1, "Bigcity", _LAT, _LNG, 9_000_000, alts="A,B,C,D,E"),
        _city(2, "Suburb", _north(_LAT, 16), _LNG, 900_000),
    ]
    r = _build(tmp_path, airports, cities, curated=curated)
    assert _links(r, 1)[0] == "HUB" and "SEC" in _links(r, 1)
    assert r.airports["SEC"]["city"] == "Bigcity"


def test_air_force_bases_never_link_with_a_civil_airport_in_fallback_range(tmp_path):
    # Cape May / DOV (Dover AFB, 60 km) vs ACY (civil, 120 km): ACY only.
    airports = [
        _oa("DOV", _north(_LAT, 60), _LNG, name="Dover Air Force Base"),
        _oa("ACY", _north(_LAT, -120), _LNG, kind="medium_airport"),
    ]
    r = _build(tmp_path, airports, [_city(1, "Cape May", _LAT, _LNG, 3_000)])
    assert _links(r, 1) == ["ACY"]
    assert _gen().is_military("dover afb")


def test_outputs_include_every_country(tmp_path):
    # countries with no airport (Andorra) are known to the resolver too
    gen = _gen()
    (oa, cities, admin1), curated = _sample_sources(tmp_path)
    out = tmp_path / "out"
    gen.write_outputs(gen.build(oa, cities, admin1, curated), out)
    with open(out / "countries.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0]) == ["code", "name", "names", "qualifier_names"]
    assert {r["code"] for r in rows} == {"XA", "XB"}


def test_committed_country_list_has_airportless_countries():
    path = _BACKEND / "app" / "db" / "data" / "countries.csv"
    with open(path, encoding="utf-8", newline="") as f:
        codes = {r["code"] for r in csv.DictReader(f)}
    assert {"AD", "LI", "SM", "VA", "MC"} <= codes


# ── allCountries: country names, satellites, non-town features ─────────────


def _geo(
    gid, name, lat, lng, fcode, cc="XA", alts="", fclass="T", pop=0, ascii_name=None
):
    """One GeoNames allCountries row (same 19 columns as cities1000)."""
    return [
        str(gid), name, ascii_name or name, alts, str(lat), str(lng), fclass,
        fcode, cc, "", "01", "", "", "", str(pop), "", "10", "Etc/UTC",
        "2026-01-01",
    ]  # fmt: skip


def _all_file(tmp_path, rows, name="allCountries.txt"):
    path = tmp_path / name
    path.write_text("".join("\t".join(r) + "\n" for r in rows), encoding="utf-8")
    return path


def _build_all(tmp_path, airports, cities, all_rows, curated=(), **kw):
    oa, cities_path, admin1_path = _write_sources(tmp_path, airports, cities, **kw)
    all_path = _all_file(tmp_path, all_rows)
    return _gen().build(oa, cities_path, admin1_path, list(curated), all_path)


def _alts(n, stem="Alt"):
    return ",".join(f"{stem}{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(n))


def _names(result, code):
    return {row[0]: row[2] for row in result.countries}[code]


def _qualifier_names(result, code):
    return {row[0]: row[3] for row in result.countries}[code]


def test_country_names_from_political_entities(tmp_path):
    rows = [
        _geo(1, "Republic of Xland", 0, 0, "PCLI", fclass="A",
             alts="Xlandia,Ksenland,Xländ,XLD,XL,Ксландия,http://x.example,"
                  "Bigtown,Yland,Shared,Zz,Xlan,Xlndr"),
        _geo(2, "Yland", 1, 1, "PCLI", cc="XB", fclass="A", alts="Shared,Ylandia"),
        _geo(3, "Xland Island", 2, 2, "ISL", alts="Not A Country Name"),
    ]  # fmt: skip
    cities = [_city(9, "Bigtown", _LAT, _LNG, 20_000)]
    r = _build_all(tmp_path, [], cities, rows)
    # name, ascii and Latin alternates, folded; not the codes, scripts, URLs,
    # names under 5 letters or without a vowel, another country's name,
    # names two countries share, or a 15k+ place's own name ("Bigtown")
    assert _names(r, "XA") == ["ksenland", "republic of xland", "xlandia"]
    assert _names(r, "XB") == ["ylandia"]
    assert any("bigtown" in line for line in r.report)


def test_country_names_leave_codes_and_known_names_to_the_aliases(tmp_path):
    from app.core.places import COUNTRY_ALIASES

    # all-caps codes never come from GeoNames; the curated alias covers DPRK
    assert COUNTRY_ALIASES["dprk"] == "KP"
    rows = [
        _geo(1, "North Korea", 0, 0, "PCLI", cc="KP", fclass="A",
             alts="DPRK,NKOR,Choson"),
    ]  # fmt: skip
    r = _build_all(tmp_path, [], [], rows, countries={"KP": "North Korea"})
    assert _names(r, "KP") == ["choson"]


def test_country_names_empty_without_allcountries(tmp_path):
    r = _build(tmp_path, [], [])
    assert [row[2:] for row in r.countries] == [([], []), ([], [])]


def test_allcountries_zip_is_streamed(tmp_path):
    import zipfile

    rows = [_geo(1, "Xland", 0, 0, "PCLI", fclass="A", alts="Xlandia")]
    txt = _all_file(tmp_path, rows)
    zpath = tmp_path / "allCountries.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        z.write(txt, "allCountries.txt")
    oa, cities_path, admin1_path = _write_sources(tmp_path, [], [])
    r = _gen().build(oa, cities_path, admin1_path, [], zpath)
    assert _names(r, "XA") == ["xlandia"]


def test_satellite_places_fly_from_a_bigger_places_own_airport(tmp_path):
    airports = [
        _oa("BIG", _LAT, _LNG, name="Bigcity International Airport"),
        _oa("OWN", _north(_LAT, -150), _LNG, kind="medium_airport",
            name="Owntown Airport"),
    ]  # fmt: skip
    cities = [
        _city(1, "Bigcity", _LAT, _LNG, 1_500_000, alts="A,B,C"),
        _city(2, "Suburb", _north(_LAT, 40), _LNG, 200_000),  # BIG, 40 km
        _city(3, "Owntown", _north(_LAT, -150), _LNG, 100_000),  # its own
        _city(4, "Village", _north(_LAT, 1000), _LNG, 2_000),  # no airport
        _city(5, "Outer", _north(_LAT, 75), _LNG, 50_000),  # owner 75 km away
    ]
    r = _build(tmp_path, airports, cities)
    sat = {g: r.places[g]["satellite"] for g in "12345"}
    # Bigcity scores 120× Suburb: a deep suburb (2)
    assert sat == {"1": 0, "2": 2, "3": 0, "4": 0, "5": 0}


def test_satellite_of_a_modestly_bigger_owner_is_an_ordinary_one(tmp_path):
    # Pontevedra, Spain and Santiago's SCQ: 10–100× is satellite 1
    airports = [_oa("SCQ", _LAT, _LNG, name="Santiago Airport")]
    cities = [
        _city(1, "Santiago", _LAT, _LNG, 300_000, alts="A,B"),  # 2.7M
        _city(2, "Pontevedra", _north(_LAT, 50), _LNG, 90_000),  # 30×
    ]
    r = _build(tmp_path, airports, cities)
    assert r.places["2"]["satellite"] == 1


def test_satellite_needs_an_owner_scoring_ten_times_more(tmp_path):
    # Concord, NH flies from Manchester's MHT: a peer town, not a suburb
    airports = [_oa("MHT", _LAT, _LNG, name="Manchester Airport")]
    cities = [
        _city(1, "Manchester", _LAT, _LNG, 110_000, alts="A"),  # score 440k
        _city(2, "Concord", _north(_LAT, 30), _LNG, 60_000),
    ]
    r = _build(tmp_path, airports, cities)
    assert r.places["2"]["satellite"] == 0


def test_satellite_needs_the_owner_to_score_higher(tmp_path):
    # the airport is named for the smaller town; the big neighbour flying
    # from it is not a satellite of the smaller town
    airports = [_oa("SMT", _LAT, _LNG, name="Smalltown Airport")]
    cities = [
        _city(1, "Smalltown", _LAT, _LNG, 20_000),
        _city(2, "Bigcity", _north(_LAT, 40), _LNG, 900_000, alts="A,B"),
    ]
    r = _build(tmp_path, airports, cities)
    assert r.places["2"]["satellite"] == 0


def test_features_keep_notable_ones_with_an_airport_in_reach(tmp_path):
    airports = [
        _oa("LRG", _north(_LAT, 200), _LNG),
        _oa("MED", _north(_LAT, 30), _LNG, kind="medium_airport"),
        _oa("FOR", _north(_LAT, -50), _LNG, cc="XB"),
        _oa("SML", _north(_LAT, 20), _LNG, kind="small_airport"),
    ]
    rows = [
        _geo(10, "Great Park", _LAT, _LNG, "PRK", alts=_alts(15) + ",Grand Parc"),
        _geo(11, "Dull Hill", _LAT, _LNG, "MT", alts=_alts(9)),  # not notable
        _geo(12, "Far Peak", _north(_LAT, 2000), _LNG, "PK", alts=_alts(30)),
        _geo(13, "Big Stream", _LAT, _LNG, "STM", alts=_alts(30)),  # not listed
    ]
    r = _build_all(tmp_path, airports, [], rows)
    assert set(r.features) == {"10"}
    park = r.features["10"]
    # same country first, then effective distance (large at × 0.5: LRG
    # 200 → 100 km, after MED at 30 km; large / medium only)
    assert park["airports"] == ["MED", "LRG", "FOR"]
    assert park["notability"] == 16
    assert park["feature_code"] == "PRK"
    assert "grand parc" in park["alt_names"] and "great park" not in park["alt_names"]


def test_island_airports_on_the_island_come_first(tmp_path):
    airports = [
        _oa("HUB", _north(_LAT, 120), _LNG),
        _oa("ISA", _north(_LAT, 10), _LNG, kind="small_airport"),  # on the island
        _oa("NBR", _north(_LAT, 45), _LNG, kind="medium_airport"),  # near Islet
    ]
    rows = [
        _geo(20, "Bigisle", _LAT, _LNG, "ISL", alts=_alts(12)),
        _geo(21, "Otherisle", _north(_LAT, 44), _LNG, "ISL", alts=_alts(11)),
        _geo(22, "Rock", _north(_LAT, 9), _LNG, "ISL"),  # not notable: no claim
    ]
    r = _build_all(tmp_path, airports, [], rows)
    assert r.features["20"]["airports"] == ["ISA", "NBR", "HUB"]  # 45 < 120 × 0.5
    assert r.features["21"]["airports"] == ["NBR", "HUB"]


def test_feature_alternates_that_name_other_rows_are_dropped(tmp_path):
    airports = [_oa("AAA", _LAT, _LNG)]
    rows = [
        _geo(30, "Abajo Range", _LAT, _LNG, "MTS",
             alts=_alts(12) + ",Blue Hills,Sierra Abajo"),
        _geo(31, "Blue Hills", _north(_LAT, 3000), _LNG, "MTS"),  # not notable
        _geo(32, "Sierra Abajo", 0, 0, "STM"),  # a stream: not a listed code
    ]  # fmt: skip
    r = _build_all(tmp_path, airports, [], rows)
    alts = r.features["30"]["alt_names"]
    assert "blue hills" not in alts and "sierra abajo" in alts
    assert any("another row's own name, dropped (1)" in line for line in r.report)


def test_feature_output_format_and_determinism(tmp_path):
    gen = _gen()
    airports = [_oa("AAA", _LAT, _LNG)]
    rows = [_geo(10, "Great Park", _LAT, _LNG, "PRK", alts=_alts(12))]
    oa, cities_path, admin1_path = _write_sources(tmp_path, airports, [])
    all_path = _all_file(tmp_path, rows)
    outs = []
    for name in ("one", "two"):
        out = tmp_path / name
        gen.write_outputs(gen.build(oa, cities_path, admin1_path, [], all_path), out)
        outs.append(out)
    for fname in ("features.csv.gz", "countries.csv", "places.csv.gz"):
        assert (outs[0] / fname).read_bytes() == (outs[1] / fname).read_bytes()
    raw = (outs[0] / "features.csv.gz").read_bytes()
    assert raw[4:8] == b"\0\0\0\0"
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8", newline="") as f:
        rows_out = list(csv.DictReader(f))
    assert list(rows_out[0]) == [
        "geonameid", "name", "ascii", "country_code", "admin1", "feature_code",
        "notability", "lat", "lng", "airports", "alt_names", "population",
        "contested",
    ]  # fmt: skip
    assert rows_out[0]["airports"] == "AAA"


# ── Stations (rail + bus) ──────────────────────────────────────────────────


def _stations_by_id(result):
    return {s["station_id"]: s for s in result.stations}


def test_stations_kept_only_within_reach_of_a_populated_place(tmp_path):
    cities = [_city(1, "Townville", _LAT, _LNG, 20_000)]
    rows = [
        _geo(40, "Townville Hauptbahnhof", _north(_LAT, 5), _LNG, "RSTN", fclass="S"),
        _geo(41, "Townville Bus Terminal", _north(_LAT, 3), _LNG, "BUSTN", fclass="S"),
        _geo(42, "Remote Halt", _north(_LAT, 500), _LNG, "RSTN", fclass="S"),  # far
        _geo(43, "Scenic Peak", _LAT, _LNG, "PK", alts=_alts(30)),  # not a station
    ]
    r = _build_all(tmp_path, [], cities, rows)
    st = _stations_by_id(r)
    assert set(st) == {"40", "41"}
    assert st["40"]["kind"] == "rail"
    assert st["41"]["kind"] == "bus"
    assert st["40"]["source"] == "geonames"
    assert st["40"]["country_code"] == "XA"
    assert st["40"]["admin1"] == "01"


def test_stations_empty_without_allcountries(tmp_path):
    r = _build(tmp_path, [], [_city(1, "Townville", _LAT, _LNG, 20_000)])
    assert r.stations == []


def test_station_output_format_and_determinism(tmp_path):
    gen = _gen()
    cities = [_city(1, "Townville", _LAT, _LNG, 20_000)]
    rows = [
        _geo(40, "Townville Hbf", _LAT, _LNG, "RSTN", fclass="S",
             ascii_name="Townville Hbf"),
        _geo(41, "Townville Busbahnhof", _north(_LAT, 2), _LNG, "BUSTN", fclass="S"),
    ]  # fmt: skip
    oa, cities_path, admin1_path = _write_sources(tmp_path, [], cities)
    all_path = _all_file(tmp_path, rows)
    outs = []
    for name in ("one", "two"):
        out = tmp_path / name
        gen.write_outputs(gen.build(oa, cities_path, admin1_path, [], all_path), out)
        outs.append(out)
    assert (outs[0] / "stations.csv.gz").read_bytes() == (
        outs[1] / "stations.csv.gz"
    ).read_bytes()
    raw = (outs[0] / "stations.csv.gz").read_bytes()
    assert raw[4:8] == b"\0\0\0\0"  # gzip mtime 0
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8", newline="") as f:
        rows_out = list(csv.DictReader(f))
    assert list(rows_out[0]) == [
        "station_id", "source", "kind", "name", "ascii",
        "country_code", "admin1", "lat", "lng",
    ]  # fmt: skip
    assert {r["station_id"] for r in rows_out} == {"40", "41"}


def test_build_stations_only_reuses_an_existing_places_file(tmp_path):
    gen = _gen()
    places_path = tmp_path / "places.csv.gz"
    with gzip.open(places_path, "wt", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(gen.PLACE_COLUMNS)
        w.writerow(
            ["1", "Townville", "XA", "01", "20000", "180000",
             str(_LAT), str(_LNG), "", "", "Townville", "0"]
        )  # fmt: skip
    rows = [
        _geo(40, "Townville Hbf", _north(_LAT, 5), _LNG, "RSTN", fclass="S"),
        _geo(42, "Remote Halt", _north(_LAT, 500), _LNG, "RSTN", fclass="S"),
    ]
    all_path = _all_file(tmp_path, rows)
    stations = gen.build_stations_only(all_path, places_path)
    assert {s["station_id"] for s in stations} == {"40"}
    assert stations[0]["kind"] == "rail"
    out = tmp_path / "out"
    out.mkdir()
    gen.write_stations_file(stations, out)
    raw = (out / "stations.csv.gz").read_bytes()
    assert raw[4:8] == b"\0\0\0\0"  # deterministic gzip
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8", newline="") as f:
        out_rows = list(csv.DictReader(f))
    assert list(out_rows[0]) == [
        "station_id", "source", "kind", "name", "ascii",
        "country_code", "admin1", "lat", "lng",
    ]  # fmt: skip
    assert [r["station_id"] for r in out_rows] == ["40"]


# ── Committed allCountries-derived data ────────────────────────────────────


@functools.cache
def _committed_countries() -> dict[str, list[str]]:
    with open(_DATA / "countries.csv", encoding="utf-8", newline="") as f:
        return {r["code"]: r["names"].split("|") for r in csv.DictReader(f)}


@functools.cache
def _committed_features() -> list[dict]:
    raw = (_DATA / "features.csv.gz").read_bytes()
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _committed_stations() -> list[dict]:
    raw = (_DATA / "stations.csv.gz").read_bytes()
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_committed_stations_within_budget_and_nonempty():
    raw = (_DATA / "stations.csv.gz").read_bytes()
    assert len(raw) <= 1_500_000, f"stations.csv.gz is {len(raw)} bytes (> 1.5 MB)"
    rows = _committed_stations()
    assert rows, "committed stations.csv.gz has no station rows"
    assert list(rows[0]) == [
        "station_id", "source", "kind", "name", "ascii",
        "country_code", "admin1", "lat", "lng",
    ]  # fmt: skip
    kinds = {r["kind"] for r in rows}
    assert kinds <= {"rail", "bus"} and "rail" in kinds
    assert all(r["source"] == "geonames" for r in rows)
    # Station ids are unique and rows are sorted ascending by id (determinism).
    ids = [int(r["station_id"]) for r in rows]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)


def test_committed_place_data_within_total_budget():
    # Budget raised from 9 MB to 10 MB when the ~1.48 MB station layer landed:
    # the five pre-existing files already sum to ~8.02 MB, so a <= 9 MB total
    # is infeasible alongside the <= 1.5 MB stations file. 10 MB stays lean and
    # is the deliberate review point for future snapshot refreshes.
    total = sum(p.stat().st_size for p in _DATA.iterdir() if p.is_file())
    assert total <= 10_000_000, f"committed place data is {total} bytes (> 10 MB)"


@pytest.mark.parametrize(
    ("code", "name"),
    [
        ("DE", "deutschland"),
        ("BR", "brasil"),
        ("ES", "espana"),
        ("JP", "nippon"),
        ("IT", "italia"),
        ("FI", "suomi"),
        ("GR", "ellada"),
        ("GR", "hellas"),
        ("TR", "tuerkiye"),
    ],
)
def test_committed_country_names(code, name):
    from app.core.places import COUNTRY_ALIASES

    # native names are curated aliases (they beat any town); the rest are
    # GeoNames names in countries.csv
    assert name in _committed_countries()[code] or COUNTRY_ALIASES[name] == code


def test_committed_country_names_are_unique_and_not_big_place_names():
    seen = {}
    for code, names in _committed_countries().items():
        for name in filter(None, names):
            assert seen.setdefault(name, code) == code, name
    assert "brasilia" not in seen  # Brasília's own name


@pytest.mark.parametrize(
    ("name", "cc", "admin1", "satellite"),
    [
        ("Peoria", "US", "AZ", "1"),  # PHX is Phoenix's (10–100×)
        ("Peoria", "US", "IL", "0"),  # PIA is its own
        ("Glendale", "US", "AZ", "1"),  # PHX is near, but Phoenix's
        ("Phoenix", "US", "AZ", "0"),
    ],
)
def test_committed_satellites(name, cc, admin1, satellite):
    (place,) = [p for p in _places(name, cc, admin1) if int(p["population"]) > 50_000]
    assert place["satellite"] == satellite


@pytest.mark.parametrize(
    ("name", "cc", "airport"),
    [
        ("Kakadu National Park", "AU", "DRW"),
        ("Mount Everest", "NP", "KTM"),
        ("Arches National Park", "US", "GJT"),
        ("Sylt", "DE", "GWT"),
    ],
)
def test_committed_features(name, cc, airport):
    rows = [
        f
        for f in _committed_features()
        if f["name"] == name and f["country_code"] == cc
    ]
    assert rows, name
    assert airport in rows[0]["airports"].split()


def test_feature_large_airport_counts_at_half_distance(tmp_path):
    airports = [
        _oa("MED", _north(_LAT, 100), _LNG, kind="medium_airport"),
        _oa("LRG", _north(_LAT, -190), _LNG),  # 190 × 0.5 = 95 < 100
        _oa("FAR", _north(_LAT, 210), _LNG),  # 105 > 100
    ]
    rows = [_geo(40, "Big Lake", _LAT, _LNG, "LK", alts=_alts(12))]
    r = _build_all(tmp_path, airports, [], rows)
    assert r.features["40"]["airports"] == ["LRG", "MED", "FAR"]


@pytest.mark.parametrize(
    ("name", "cc", "airport", "within"),
    [
        ("Florida Keys", "US", "EYW", 1),
        ("Mont Saint-Michel", "FR", "RNS", 2),
        ("Arches National Park", "US", "CNY", 1),
    ],
)
def test_committed_feature_airports_rank_near_ones_first(name, cc, airport, within):
    (row,) = [
        f
        for f in _committed_features()
        if f["name"] == name and f["country_code"] == cc
    ]
    assert airport in row["airports"].split()[:within], row["airports"]


# ── Final-check round: I1 own-by-name, I2 qualifier names, I3 coverage ────


def test_country_names_that_name_a_town_are_qualifiers_only(tmp_path):
    # Eretria (GR, 4k) is also an alternate name of Eritrea: as a qualifier
    # it is the country ("Asmara, Eretria"), alone it stays the town
    rows = [
        _geo(1, "Xland", 0, 0, "PCLI", fclass="A", alts="Xlandia,Smallton"),
    ]
    cities = [_city(9, "Smallton", _LAT, _LNG, 4_000)]
    r = _build_all(tmp_path, [], cities, rows)
    assert _names(r, "XA") == ["xlandia"]
    assert _qualifier_names(r, "XA") == ["smallton"]


def test_suburb_within_25km_of_a_hub_is_a_satellite(tmp_path):
    # Pontevedra, Buenos Aires: EZE is near but not named for it
    airports = [_oa("HUB", _LAT, _LNG, name="Bigcity International Airport")]
    cities = [
        _city(1, "Bigcity", _LAT, _LNG, 3_000_000, alts="A,B,C"),
        _city(2, "Nearburb", _north(_LAT, 15), _LNG, 100_000),
    ]
    r = _build(tmp_path, airports, cities)
    assert r.places["2"]["satellite"] == 2


def test_satellite_owner_is_decided_by_name_not_distance(tmp_path):
    # the airport is 10 km from a big town not named in it: that town is no
    # owner, so the small town using it is no satellite
    airports = [_oa("FLD", _LAT, _LNG, name="Fieldton Airport")]
    cities = [
        _city(1, "Bigtown", _north(_LAT, 10), _LNG, 2_000_000, alts="A,B"),
        _city(2, "Fieldton", _north(_LAT, -30), _LNG, 20_000),
        _city(3, "Other", _north(_LAT, 20), _LNG, 10_000),
    ]
    r = _build(tmp_path, airports, cities)
    assert r.airports["FLD"]["city"] == "Fieldton"
    assert r.places["3"]["satellite"] == 0  # FLD is Fieldton's, not Bigtown's
    assert r.places["1"]["satellite"] == 0


@pytest.mark.parametrize(
    ("fcode", "alts", "kept"),
    [
        ("PRK", 6, True),  # parks, reserves, resorts: from 5
        ("GLCR", 5, True),
        ("CAPE", 6, True),
        ("FJD", 6, True),
        ("CAVE", 6, True),
        ("RSRT", 5, True),
        ("ISL", 6, True),  # islands and deserts: from 5
        ("ATOL", 5, True),
        ("ISLS", 5, True),
        ("DSRT", 5, True),
        ("MT", 6, False),  # other classes: from 10
        ("PRK", 4, False),
    ],
)
def test_per_class_notability_thresholds(tmp_path, fcode, alts, kept):
    rows = [_geo(50, "Thing", _LAT, _LNG, fcode, alts=_alts(alts))]
    r = _build_all(tmp_path, [_oa("AAA", _LAT, _LNG)], [], rows)
    assert ("50" in r.features) == kept


def test_famous_districts_take_their_parent_citys_airports(tmp_path):
    airports = [
        _oa("CTY", _north(_LAT, 12), _LNG, name="Bigcity Airport"),
        _oa("NEAR", _north(_LAT, -5), _LNG, kind="small_airport"),
    ]
    cities = [_city(1, "Bigcity", _north(_LAT, 8), _LNG, 4_000_000, alts="A,B,C")]
    rows = [
        _geo(60, "Beachside", _LAT, _LNG, "PPLX", fclass="P", alts=_alts(12)),
        _geo(61, "Quiet Quarter", _LAT, _LNG, "PPLX", fclass="P", alts=_alts(3)),
    ]
    r = _build_all(tmp_path, airports, cities, rows)
    district = r.features["60"]
    assert district["feature_code"] == "PPLX"
    assert district["airports"] == r.places["1"]["airports"]  # Bigcity's links
    assert "61" not in r.features


def test_weak_islands_with_a_shared_name_are_dropped(tmp_path):
    # Sugarloaf Island (6 alternate names) among the Sugarloaf mountains
    airports = [_oa("AAA", _LAT, _LNG)]
    rows = [
        _geo(70, "Sugartop Island", _LAT, _LNG, "ISL", alts=_alts(6)),
        _geo(71, "Sugartop", _north(_LAT, 900), _LNG, "MT"),  # not notable
        _geo(72, "Lonely Island", _LAT, _LNG, "ISL", alts=_alts(6)),
        _geo(73, "Famous Island", _LAT, _LNG, "ISL", alts=_alts(12)),
        _geo(74, "Famous", _north(_LAT, 900), _LNG, "MT"),
    ]
    r = _build_all(tmp_path, airports, [], rows)
    assert "70" not in r.features  # weak, and "sugartop" is another row's
    assert "72" in r.features
    assert "73" in r.features  # notable at 10: kept


def _district(gid, name, lat, alts=0, pop=20_000, fcode="PPLX"):
    return _geo(gid, name, lat, _LNG, fcode, fclass="P", alts=_alts(alts), pop=pop)


def test_contested_district_names(tmp_path):
    # k namesake districts (other PPLX rows > 50 km away, merged within
    # 20 km), b their best notability, t the district's own
    airports = [_oa("CTY", _LAT, _LNG, name="Bigcity Airport")]
    cities = [_city(1, "Bigcity", _LAT, _LNG, 4_000_000, alts="A,B,C")]
    far = [_north(_LAT, 1000 * i) for i in range(1, 6)]
    rows = [
        _district(80, "Centro", _LAT, alts=2),  # 4 equal namesakes: contested
        *[_district(800 + i, "Centro", lat, alts=2) for i, lat in enumerate(far[:4])],
        _district(81, "Uniquetown", _LAT),  # k = 0: kept
        _district(82, "Oldtown", _LAT, alts=40),  # famous: t ≥ 30 and ≥ 2b
        *[_district(820 + i, "Oldtown", lat, alts=3) for i, lat in enumerate(far)],
        _district(83, "Twinpark", _LAT, alts=4),  # k = 1, t > b: kept
        _district(830, "Twinpark", far[0], alts=1),
        _district(84, "Nearby", _LAT, alts=1),  # namesake within 50 km: none
        _district(840, "Nearby", _north(_LAT, 30), alts=5),
    ]
    r = _build_all(tmp_path, airports, cities, rows)
    contested = {g: r.features[g]["contested"] for g in ("80", "81", "82", "83", "84")}
    assert contested == {
        "80": ["centro"],
        "81": [],
        "82": [],
        "83": [],
        "84": [],
    }
