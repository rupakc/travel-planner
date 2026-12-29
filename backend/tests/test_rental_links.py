"""Deterministic rental-car "More Info" search links (services/rental_links.py).

Pure, no network, no LLM — a search for THIS provider at THIS destination, the
same blessed pattern as flights (services/flight_links.py) and activities
(_build_search_url). Guarantees every rental-car card keeps a working link."""

from urllib.parse import unquote_plus

from app.services.rental_links import rental_search_url


def test_builds_google_search_for_provider_and_destination():
    url = rental_search_url("Hertz", "Berlin, Germany")
    assert url.startswith("https://www.google.com/search?q=")
    q = unquote_plus(url.split("q=", 1)[1])
    assert "Hertz" in q
    assert "car rental" in q
    assert "Berlin" in q  # city token, country trimmed


def test_always_returns_an_http_link_even_with_empty_inputs():
    for name, dest in [("", ""), ("Avis", ""), ("", "Tokyo"), (None, None)]:
        url = rental_search_url(name, dest)
        assert url.startswith("https://")
        # there is always something to search for
        assert "car" in unquote_plus(url).lower()


def test_sanitizes_accents_and_punctuation():
    url = rental_search_url("Sixt & Co.", "Málaga, España")
    q = unquote_plus(url.split("q=", 1)[1])
    # accents stripped, punctuation gone — safe plain query
    assert "Malaga" in q
    assert "&" not in q
    assert "." not in q


def test_is_deterministic():
    assert rental_search_url("Europcar", "Paris") == rental_search_url(
        "Europcar", "Paris"
    )
