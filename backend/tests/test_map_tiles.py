"""`map` block of GET /api/config (services/map_tiles.py, docs/Map-Tiles.md)."""

import re

import pytest

from app.core.config import settings
from app.services import map_tiles

OSM_BLOCK = {
    "provider": "osm",
    "tile_url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    "attribution": '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    "subdomains": [],
    "max_zoom": 19,
    "tile_size": 256,
    "zoom_offset": 0,
    "labels": "local",
}
OSM_BLOCK["url"] = OSM_BLOCK["tile_url"]


@pytest.fixture(autouse=True)
def _defaults(monkeypatch):
    for name, value in {
        "map_tile_provider": "auto",
        "map_tile_url": "",
        "map_tile_attribution": "",
        "map_tile_subdomains": "",
        "map_tile_max_zoom": 0,
        "map_tile_api_key": "",
        "map_tile_style": "arcgis/navigation",
        "map_tile_size": 256,
        "map_tile_labels": "",
    }.items():
        monkeypatch.setattr(settings, name, value)


def _placeholders(url):
    return re.findall(r"\{([^{}]*)\}", url)


def test_default_without_key_is_osm(client):
    body = client.get("/api/config").json()
    assert body["map"] == OSM_BLOCK
    # the other blocks are untouched
    assert "features" in body and "alerts" in body


def test_auto_with_key_is_esri_english(client, monkeypatch):
    monkeypatch.setattr(settings, "map_tile_api_key", "AAPK test/key+1")
    m = client.get("/api/config").json()["map"]
    assert m["provider"] == "esri"
    assert m["labels"] == "en"
    assert m["tile_url"] == (
        "https://static-map-tiles-api.arcgis.com/arcgis/rest/services/static-basemap-tiles-service/v1/"
        "arcgis/navigation/static/tile/{z}/{y}/{x}?token=AAPK%20test%2Fkey%2B1&language=en"
    )
    # {z}/{y}/{x} order kept literal; only client placeholders remain
    assert _placeholders(m["tile_url"]) == ["z", "y", "x"]
    assert m["tile_size"] == 512 and m["zoom_offset"] == -1
    assert m["subdomains"] == []
    assert m["max_zoom"] == 20
    assert m["url"] == m["tile_url"]
    assert m["attribution"].startswith(
        'Powered by <a href="https://www.esri.com">Esri</a>'
    )
    assert "OpenStreetMap" in m["attribution"]


def test_esri_style_and_overrides(monkeypatch):
    monkeypatch.setattr(settings, "map_tile_api_key", "k")
    monkeypatch.setattr(settings, "map_tile_style", "arcgis/streets")
    monkeypatch.setattr(settings, "map_tile_attribution", "Powered by Esri | Custom")
    monkeypatch.setattr(settings, "map_tile_max_zoom", 18)
    m = map_tiles.map_block()
    assert "/arcgis/streets/static/tile/" in m["tile_url"]
    assert m["attribution"] == "Powered by Esri | Custom"
    assert m["max_zoom"] == 18


@pytest.mark.parametrize(
    "style", ["../x", "arcgis navigation", "arcgis/{z}", "Arcgis/nav"]
)
def test_esri_bad_style_falls_back(monkeypatch, style):
    monkeypatch.setattr(settings, "map_tile_api_key", "k")
    monkeypatch.setattr(settings, "map_tile_style", style)
    assert map_tiles.map_block() == OSM_BLOCK


def test_esri_without_key_falls_back(monkeypatch):
    monkeypatch.setattr(settings, "map_tile_provider", "esri")
    assert map_tiles.map_block() == OSM_BLOCK


def test_osm_forced_even_with_key(monkeypatch):
    monkeypatch.setattr(settings, "map_tile_provider", "osm")
    monkeypatch.setattr(settings, "map_tile_api_key", "k")
    monkeypatch.setattr(settings, "map_tile_max_zoom", 17)
    assert map_tiles.map_block() == {**OSM_BLOCK, "max_zoom": 17}


def test_custom_template_key_injected(monkeypatch):
    monkeypatch.setattr(settings, "map_tile_provider", "maptiler")
    monkeypatch.setattr(
        settings,
        "map_tile_url",
        "https://{s}.tiles.example.com/{z}/{x}/{y}{r}.png?key={api_key}",
    )
    monkeypatch.setattr(settings, "map_tile_api_key", "se cret")
    monkeypatch.setattr(settings, "map_tile_attribution", "&copy; Example")
    monkeypatch.setattr(settings, "map_tile_subdomains", "a,b")
    monkeypatch.setattr(settings, "map_tile_size", 512)
    m = map_tiles.map_block()
    assert m == {
        "provider": "maptiler",
        "tile_url": "https://{s}.tiles.example.com/{z}/{x}/{y}{r}.png?key=se%20cret",
        "attribution": "&copy; Example",
        "subdomains": ["a", "b"],
        "max_zoom": 19,
        "tile_size": 512,
        "zoom_offset": -1,
        "labels": "en",
        "url": "https://{s}.tiles.example.com/{z}/{x}/{y}{r}.png?key=se%20cret",
    }


def test_custom_auto_name_and_letters_subdomains(monkeypatch):
    monkeypatch.setattr(
        settings, "map_tile_url", "https://{s}.t.example/{z}/{y}/{x}.png"
    )
    monkeypatch.setattr(settings, "map_tile_attribution", "Example")
    monkeypatch.setattr(settings, "map_tile_subdomains", "abc")
    monkeypatch.setattr(settings, "map_tile_labels", "en")
    m = map_tiles.map_block()
    assert m["provider"] == "custom"
    assert m["subdomains"] == ["a", "b", "c"]
    assert m["tile_size"] == 256 and m["zoom_offset"] == 0


@pytest.mark.parametrize(
    "url,key,attribution",
    [
        ("https://t.example/{z}/{x}/{y}.png?key={api_key}", "", "A"),  # key missing
        ("http://t.example/{z}/{x}/{y}.png", "", "A"),  # not https
        ("https://t.example/{z}/{x}.png", "", "A"),  # no {y}
        (
            "https://t.example/{z}/{x}/{y}.png?k={apikey}",
            "k",
            "A",
        ),  # unknown placeholder
        ("https://t.example/{z}/{x}/{y.png", "", "A"),  # unbalanced
        ('https://t.example/{z}/{x}/{y}.png"onerror', "", "A"),  # quote
        ("https://t.example/{z}/{x}/{y}.png", "", ""),  # no attribution
    ],
)
def test_custom_invalid_falls_back(monkeypatch, url, key, attribution):
    monkeypatch.setattr(settings, "map_tile_url", url)
    monkeypatch.setattr(settings, "map_tile_api_key", key)
    monkeypatch.setattr(settings, "map_tile_attribution", attribution)
    assert map_tiles.map_block() == OSM_BLOCK


def test_unknown_provider_without_url_is_osm(monkeypatch):
    monkeypatch.setattr(settings, "map_tile_provider", "google")
    monkeypatch.setattr(settings, "map_tile_api_key", "k")
    assert map_tiles.map_block() == OSM_BLOCK


def test_never_raises(monkeypatch):
    monkeypatch.setattr(settings, "map_tile_max_zoom", "nope")
    assert map_tiles.map_block()["provider"] == "osm"
