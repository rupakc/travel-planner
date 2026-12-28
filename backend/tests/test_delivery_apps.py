"""Food-delivery app links are built server-side, never fabricated.

Major apps resolve to their official website (a stable, well-known fact) plus
honest store *search* URLs; an unknown app falls back to a web search. The
model only names which apps operate in a destination — the server attaches
every link.
"""

from app.services import delivery_apps


class TestAppLinks:
    def test_known_app_resolves_official_website_and_store_searches(self):
        links = delivery_apps.app_links("Uber Eats", "Helsinki, Finland")
        assert links["website_url"] == "https://www.ubereats.com"
        # Android link is a real Play Store *search* (no fabricated package id).
        assert links["android_url"].startswith(
            "https://play.google.com/store/search?"
        )
        assert "Uber" in links["android_url"].replace("+", " ") or "Uber+Eats" in links[
            "android_url"
        ]
        # iOS link is an honest App Store / web search, never an invented app id.
        assert links["ios_url"].startswith("http")

    def test_known_app_is_case_and_space_insensitive(self):
        a = delivery_apps.app_links("wolt", "Helsinki")
        b = delivery_apps.app_links("  WOLT ", "Helsinki")
        assert a["website_url"] == b["website_url"] == "https://www.wolt.com"

    def test_subdomain_host_is_not_prefixed_with_www(self):
        # A registry host that is already a sub-domain must not become
        # https://www.<subdomain> (which would not resolve).
        links = delivery_apps.app_links("LINE MAN", "Bangkok")
        assert links["website_url"] == "https://lineman.line.me"

    def test_unknown_app_gets_web_search_fallback_no_fake_website(self):
        links = delivery_apps.app_links("Totally Made Up Eats", "Nowhere City")
        assert links["website_url"] is None
        assert links["info_url"].startswith("https://www.google.com/search?")
        assert "Totally" in links["info_url"].replace("+", " ")


class TestAttach:
    def test_attach_fills_links_in_place_and_preserves_name_desc(self):
        apps = [
            {"name": "Wolt", "description": "Nordic delivery"},
            {"name": "Unknown Local App"},
        ]
        out = delivery_apps.attach_delivery_links(apps, "Helsinki, Finland")
        assert out[0]["name"] == "Wolt"
        assert out[0]["description"] == "Nordic delivery"
        assert out[0]["website_url"] == "https://www.wolt.com"
        assert out[1]["website_url"] is None
        assert out[1]["info_url"].startswith("https://www.google.com/search?")

    def test_attach_tolerates_non_dicts_and_blank_names(self):
        out = delivery_apps.attach_delivery_links(
            ["nope", {"name": ""}, {"no_name": 1}], "X"
        )
        # Non-dicts dropped; dict entries kept, blank names get only a search.
        assert all(isinstance(a, dict) for a in out)
        assert out[0]["name"] == ""

    def test_attach_handles_none(self):
        assert delivery_apps.attach_delivery_links(None, "X") == []
