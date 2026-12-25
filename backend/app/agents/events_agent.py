import re
from datetime import timedelta

from ..schemas.request import TravelSearchRequest
from ..services import budget_fit, crawler_client, crawler_facts, grounding
from ..services.item_images import strip_model_images
from .base_agent import BaseAgent, locale_kw
from .loader import load_agent_definition

ABOUT_MAX_CHARS = 1200
# The about text must say clearly more than the card's description.
_ABOUT_MIN_EXTRA_CHARS = 40
_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\((?:[^()\s]|\([^()\s]*\))*\)")
_URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>()\[\]\"']+", re.I)
_BARE_DOMAIN_RE = re.compile(
    r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|net|info|io|co|gov|edu|eu|uk|jp|de|fr)"
    r"(?:/[^\s]*)?\b",
    re.I,
)
_EMPTY_PARENS_RE = re.compile(r"\(\s*[,;:]?\s*\)")
_SPACE_RE = re.compile(r"[^\S\n]+")
_SENTENCE_END_RE = re.compile(r"[.!?。！？](?=\s|$)")


def _squash(text: str) -> str:
    return " ".join(text.split()).casefold()


def clean_about(about: object, description: object = None) -> str | None:
    """The event's longer "About" text, or None when unusable.

    URLs (and markdown links) are removed — links come only from ``url``;
    whitespace is normalised; text over ``ABOUT_MAX_CHARS`` ends at the last
    full sentence that fits (None when no sentence does; "…" is never added).
    Dropped when it merely repeats the card's ``description`` or says no more
    than it.
    """
    if not isinstance(about, str):
        return None
    text = _MD_LINK_RE.sub(r"\1", about)
    text = _URL_RE.sub("", text)
    text = _BARE_DOMAIN_RE.sub("", text)
    text = _EMPTY_PARENS_RE.sub("", text)
    lines = [_SPACE_RE.sub(" ", line).strip() for line in text.splitlines()]
    text = "\n".join(line for line in lines if line)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text).strip()
    if len(text) > ABOUT_MAX_CHARS:
        head = text[:ABOUT_MAX_CHARS]
        ends = [m.end() for m in _SENTENCE_END_RE.finditer(head)]
        # Never a text cut mid-sentence and never an ellipsis of our own:
        # without a complete sentence inside the cap there is no About, and
        # the event's full `description` is shown instead.
        text = head[: ends[-1]].rstrip() if ends else ""
    if not text:
        return None
    if isinstance(description, str) and description.strip():
        desc = _squash(description)
        if (
            _squash(text) == desc
            or len(_squash(text)) < len(desc) + _ABOUT_MIN_EXTRA_CHARS
        ):
            return None
    return text


def normalize_events(result: object) -> object:
    """Keep each event's ``about`` only in its cleaned form (see ``clean_about``)."""
    if not isinstance(result, dict) or not isinstance(result.get("results"), list):
        return result
    events = []
    for ev in result["results"]:
        if isinstance(ev, dict) and "about" in ev:
            ev = dict(ev)
            about = clean_about(ev.pop("about"), ev.get("description"))
            if about:
                ev["about"] = about
        events.append(ev)
    return {**result, "results": events}


class EventsAgent(BaseAgent):
    """Finds festivals, concerts, exhibitions and seasonal happenings during the trip."""

    def __init__(self, agents_dir: str):
        super().__init__(load_agent_definition(agents_dir, "events"))

    async def run(self, request: TravelSearchRequest) -> dict:
        dep = request.departure_date
        ret = request.return_date or (dep + timedelta(days=7))
        interests_str = (
            ", ".join(request.interests) if request.interests else "general travel"
        )

        ground = grounding.grounding_line(request)
        prompt = (
            f"Find local events in {request.destination_label}"
            + (f". {ground}\n" if ground else " (identify the country).\n")
            + f"Trip dates: {dep} ({dep.strftime('%A')}) to {ret} ({ret.strftime('%A')})"
            f" — month: {dep.strftime('%B')}\n"
            f"Traveler interests: {interests_str}\n"
            f"Travelers: {request.traveler_context}\n"
        )
        if request.multi_city_context:
            prompt += (
                f"{request.multi_city_context}\n"
                f"MANDATORY COVERAGE: 2-4 events for EACH city "
                f"({', '.join(request.destinations)}) — never skip a city; "
                "match each city's events to the dates the traveler is there.\n"
            )
        prompt += (
            "Return festivals, concerts, exhibitions, sports, markets and "
            "seasonal happenings overlapping these dates, plus any disruptions "
            "worth planning around."
        )
        prompt += budget_fit.events_rule(request)
        if not crawler_client.configured():
            return budget_fit.mark_section(
                "events",
                grounding.filter_section(
                    "events",
                    normalize_events(
                        strip_model_images(
                            await self.execute(prompt, **locale_kw(request))
                        )
                    ),
                    request,
                ),
                request,
            )
        # Public holidays during the trip from the crawler: their own
        # attributed list (docs/Crawler-Data.md); only open-licence ones are
        # also given to the model as context
        holidays = await crawler_facts.trip_holidays(request)
        if holidays:
            prompt += crawler_facts.holidays_prompt(holidays)
        result = grounding.filter_section(
            "events",
            normalize_events(
                strip_model_images(await self.execute(prompt, **locale_kw(request)))
            ),
            request,
        )
        return budget_fit.mark_section(
            "events", crawler_facts.apply_holidays(result, holidays), request
        )
