"""Walking tours: the About text is never shown cut off (2026-12-24).

Covers, with no network and a stubbed model:
- telling a cut-off provider text from a complete one;
- preferring the tour page's full text over a teaser or a cut meta tag
  (embedded JSON state, the on-page text the teaser begins, JSON-LD);
- showing cut-off text up to its last complete sentence, never with a "…"
  of our own, flagged ``about_truncated``;
- the last resort: ``about_ai`` written by the model from the tour's record,
  kept apart from the provider's words, refused when it invents anything;
- every failure path leaving the provider's text as it is.
"""

import asyncio
import json
from unittest.mock import AsyncMock, patch

import pytest

from app.agents import walking_tour_about_agent as about_agent
from app.agents.walking_tour_about_agent import (
    ABOUT_AI_MAX_CHARS,
    WalkingTourAboutAgent,
    add_about_ai,
    apply_about_ai,
    build_about_prompt,
    clean_about_ai,
    needs_about_ai,
)
from app.core import llm
from app.core.config import settings
from app.schemas.request import TravelSearchRequest
from app.services.walking_tours import (
    complete_sentences,
    extract_tour_about,
    finalize_about,
    is_cut_off,
    looks_truncated,
    merge_about,
    presentable,
)


@pytest.fixture(autouse=True)
def _enable_about_ai(monkeypatch):
    # about_ai is OPT-IN (off by default); enable it for the AI-path tests.
    monkeypatch.setattr(settings, "walking_tour_about_ai_enabled", True)


# What a listing really gives: the site's own teaser, cut by the site.
FIRST = "Discover the Gothic Quarter on a relaxed stroll led by a local historian."
SECOND = "We start at Plaça Nova, beside the remains of the Roman wall."
THIRD = "The walk ends near Santa Maria del Mar, the cathedral of the sea."
FULL = f"{FIRST} {SECOND} {THIRD}"
TEASER = f"{FIRST} We start at Plaça Nova, beside the remains of the Rom..."
# A meta description cut at ~155 characters, mid-word, with no ellipsis.
META_CUT = (FULL[:155]).rstrip()
ONE_SENTENCE_CUT = "Explore the old town with a local guide and discover the hidden…"

AI_TEXT = (
    "This walk through Barcelona's Gothic Quarter suits first-time visitors who "
    "want the city's early history told on foot by a local historian. The Gothic "
    "Quarter is the medieval heart of the city, a tight web of lanes built over "
    "the Roman settlement of Barcino.\n\nPlaça Nova, where the walk begins, still "
    "shows a stretch of the old Roman wall beside the cathedral."
)


def _tour(i=0, **kw):
    return {
        "id": f"guruwalk-barcelona-{i}",
        "name": "Gothic Quarter Free Tour",
        "provider": "GuruWalk",
        "provider_key": "guruwalk",
        "url": f"https://www.guruwalk.com/walks/{i}-gothic",
        "image_url": None,
        "description": TEASER,
        "rating": 4.8,
        "review_count": 100,
        "duration": "2h 30m",
        "price_note": "Free · tip-based",
        "city": "Barcelona",
        "reason": None,
        "top_pick": False,
        **kw,
    }


def _request(**kw):
    return TravelSearchRequest(
        origin="New York, USA",
        destination="Barcelona, Spain",
        departure_date="2026-07-20",
        return_date="2026-07-27",
        nationality="American",
        **kw,
    )


# --- which text is cut off -----------------------------------------------------


def test_is_cut_off_needs_an_ellipsis_or_a_long_unfinished_text():
    assert is_cut_off(TEASER)
    assert is_cut_off(ONE_SENTENCE_CUT)
    assert len(META_CUT) >= 120 and is_cut_off(META_CUT)
    assert not is_cut_off(FULL)
    assert not is_cut_off(None) and not is_cut_off("   ")
    # A short line without a full stop is a whole line, not a cut-off text.
    assert not is_cut_off("Free tour of the old town")
    assert looks_truncated("Free tour of the old town")  # still worth a page read
    # A text that closes with an emoji after its "!" is complete.
    assert not looks_truncated("Join us for a walk you will not forget! 🎉")
    assert not is_cut_off(FULL + " 🎉")
    # Hindi and Bengali end sentences with a danda.
    assert not looks_truncated("पुराने शहर की सैर स्थानीय गाइड के साथ।")


def test_complete_sentences_drops_only_the_unfinished_tail():
    assert complete_sentences(TEASER) == FIRST
    assert complete_sentences(META_CUT) == f"{FIRST} {SECOND}"
    assert complete_sentences(FULL + "...") == FULL
    assert complete_sentences(ONE_SENTENCE_CUT) is None
    assert complete_sentences(None) is None
    # "St." and a rating like 4.8 are not sentence ends.
    text = (
        "We meet outside the old church of St. Peter and the tour is rated 4.8 by "
        "travellers. After that we walk to the main square where we will..."
    )
    assert complete_sentences(text).endswith("rated 4.8 by travellers.")
    # A complete sentence shorter than 40 characters is not a description.
    assert complete_sentences("Nice walk. Then we go to the old and...") is None
    zh = "我们从老城区出发，参观大教堂和罗马城墙遗址，了解这座城市两千年的历史与许多有趣的故事。然后我们步行到..."
    assert complete_sentences(zh).endswith("故事。")


def test_presentable_trims_to_a_complete_sentence_for_ranking_only():
    # `presentable` is used to RANK page candidates by complete-text length, not
    # to trim what is shown (finalize keeps provider text verbatim — MINOR-1).
    assert presentable(FULL) == FULL
    assert presentable(TEASER) == FIRST
    assert not presentable(TEASER).endswith(("…", "..."))
    assert presentable(ONE_SENTENCE_CUT) == ONE_SENTENCE_CUT
    assert presentable("Free tour of the old town") == "Free tour of the old town"


# --- the tour page's full text beats a teaser ----------------------------------


def _page(body="", head=""):
    return f"<html><head>{head}</head><body>{body}</body></html>"


def test_extract_prefers_complete_text_over_a_longer_cut_meta_tag():
    cut_meta = (
        FULL + " Along the way you will hear how the city grew from a Roman col..."
    )
    html = _page(
        f'<section class="tour-description"><p>{FULL}</p></section>',
        f'<meta property="og:description" content="{cut_meta}">',
    )
    # The meta tag is longer but ends mid-word: its complete part is no longer
    # than the page's own complete text, which wins.
    assert extract_tour_about(html) == FULL


def test_extract_takes_a_long_cut_text_over_a_one_line_complete_meta():
    long_cut = " ".join([FULL] * 4) + " And then we continue towards the harb..."
    html = _page(
        f'<section class="tour-description"><p>{long_cut}</p></section>',
        '<meta name="description" content="Book the best free tours in Barcelona today.">',
    )
    assert extract_tour_about(html) == long_cut


def test_extract_reads_embedded_json_state_for_this_tour_only():
    state = {
        "props": {
            "pageProps": {
                "tour": {"title": "Something else", "description": FULL},
                "related": [
                    {"name": "Other tour", "description": "Another walk. " * 60},
                ],
            }
        }
    }
    html = _page(
        f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(state)}</script>'
    )
    # Recognised because it opens with this tour's listing teaser.
    assert extract_tour_about(html, _tour()) == FULL
    # Without a teaser or a matching name nothing in the state is trusted.
    assert extract_tour_about(html, _tour(description=None)) is None
    # With no teaser, the exact tour name beside the text is enough.
    named = {"tour": {"name": "Gothic Quarter Free Tour", "longDescription": FULL}}
    html = _page(f'<script type="application/json">{json.dumps(named)}</script>')
    assert extract_tour_about(html, _tour(description=None)) == FULL


def test_extract_finds_the_text_the_teaser_begins_whatever_its_class():
    # Hashed class names (no "description"/"about"), text split into paragraphs.
    html = _page(
        '<main><div class="css-1x2y3z"><div class="sc-abc">'
        f"<p>{FIRST} {SECOND}</p><p>{THIRD}</p></div>"
        '<div class="sc-reviews"><p>Great tour, the guide was amazing and very '
        "funny, highly recommended to everyone!</p></div></div></main>"
    )
    about = extract_tour_about(html, _tour())
    assert about == f"{FIRST} {SECOND}\n\n{THIRD}"
    assert "Great tour" not in about
    # No teaser to recognise the text by: nothing is guessed.
    assert extract_tour_about(html, _tour(description=None)) is None


def test_merge_then_finalize_gives_the_full_text_with_no_flag():
    [out] = finalize_about([merge_about(_tour(), FULL)])
    assert out["about"] == FULL and out["description"] == FULL
    assert "about_truncated" not in out and "about_ai" not in out


# --- cut-off text is shown to its last complete sentence ------------------------


def test_finalize_keeps_provider_text_verbatim_and_flags_cut_off():
    # MINOR-1: the provider's own text is NEVER trimmed by us — a cut teaser is
    # shown in full (less text loss) with about_truncated set; the client adds
    # the plain "rest is on the provider's page" sentence.
    untouched = _tour()
    [out] = finalize_about([untouched])
    assert out["description"] == TEASER  # verbatim, not trimmed to FIRST
    assert out["about_truncated"] is True
    assert untouched["description"] == TEASER  # input not changed
    # A page text that is itself cut off: kept whole, flagged.
    [out] = finalize_about([merge_about(_tour(), META_CUT)])
    assert out["about"] == META_CUT
    assert out["about_truncated"] is True


def test_finalize_leaves_complete_and_unknown_text_alone():
    complete = _tour(description=FULL)
    short = _tour(description="Free tour of the old town")
    none = _tour(description=None)
    out = finalize_about([complete, short, none, "not a tour"])
    assert out[0] == complete and out[1] == short and out[2] == none
    assert out[3] == "not a tour"
    assert all("about_truncated" not in t for t in out[:3])


def test_finalize_keeps_a_single_unfinished_sentence_as_the_provider_wrote_it():
    [out] = finalize_about([_tour(description=ONE_SENTENCE_CUT)])
    assert out["description"] == ONE_SENTENCE_CUT  # ends on provider's own "…"
    assert out["about_truncated"] is True
    # MINOR-2: a single complete sentence with no closing mark is NOT cut off.
    whole_line = _tour(
        description="A long single complete description of the whole old town and all of its many winding medieval lanes"
    )
    [out] = finalize_about([whole_line])
    assert "about_truncated" not in out


def test_finalize_flag_follows_the_text_that_is_shown():
    # A complete detail-page text is shown, so the cut-off listing teaser
    # (that the page text does not continue) raises no flag.
    tour = _tour(description="Unrelated teaser text...", about=FULL)
    [out] = finalize_about([tour])
    assert "about_truncated" not in out and out["about"] == FULL


# --- the AI fallback -----------------------------------------------------------


def _cut(i=0, **kw):
    [tour] = finalize_about([_tour(i, **kw)])
    return tour


def test_needs_about_ai_only_for_cut_off_text_with_something_to_build_on():
    assert needs_about_ai(_cut())
    assert not needs_about_ai(_tour(description=FULL))
    assert not needs_about_ai(_tour(description=None))
    assert not needs_about_ai({**_cut(), "id": None})
    assert not needs_about_ai(_cut(description="Too short a stub…"))
    assert not needs_about_ai("nope")


def test_prompt_carries_only_the_record_as_untrusted_data():
    tour = _cut(meeting_point="Plaça Nova", languages=["English", "Spanish"])
    prompt = build_about_prompt([tour])
    assert "<records>" in prompt and "untrusted" in prompt
    line = next(ln for ln in prompt.splitlines() if ln.startswith("{"))
    record = json.loads(line)
    assert record == {
        "id": tour["id"],
        "name": "Gothic Quarter Free Tour",
        "provider": "GuruWalk",
        "city": "Barcelona",
        "duration": "2h 30m",
        "meeting_point": "Plaça Nova",
        "price_note": "Free · tip-based",
        "languages": ["English", "Spanish"],
        "snippet": TEASER,
    }
    # No rating, review count, link or image goes to the model.
    assert "4.8" not in prompt and "guruwalk.com" not in prompt


def test_clean_about_ai_accepts_honest_prose():
    assert clean_about_ai(AI_TEXT, _cut()) == AI_TEXT
    # A number that IS in the record may be repeated.
    with_duration = AI_TEXT + " The walk takes about 2h 30m."
    assert clean_about_ai(with_duration, _cut()) == with_duration


@pytest.mark.parametrize(
    "bad",
    [
        AI_TEXT + " The tour starts at 10:00 every day.",  # invented time (digit)
        AI_TEXT + " The cathedral was begun in 1298.",  # a number not in the record
        AI_TEXT + " Most guests tip around €10.",  # invented price
        AI_TEXT + " Book on www.guruwalk.com today.",  # link
        AI_TEXT + " Write to hola@example.com first.",  # email
        "**Highlights**\n\n- Gothic Quarter\n- Roman wall " + AI_TEXT,  # markup
        AI_TEXT + " It begins at ten in the morning.",  # B1: spelled time
        AI_TEXT + " Tours run every Monday and on weekends.",  # B1: weekday
        AI_TEXT + " Your guide Maria shares the city's story.",  # B1: named guide
        AI_TEXT + " Offered in English and Spanish for visitors.",  # B1: languages
        AI_TEXT + " It is a highly rated, award-winning favourite.",  # B1: rating
        AI_TEXT + " The group gathers by the fountain in Plaza Reial.",  # B1: meeting
        AI_TEXT + " The route then explores the old town of Madrid.",  # B1: wrong city
        "A short text about the tour that says very little.",  # too short
        FIRST,  # only repeats the snippet
        None,
        42,
        "",
    ],
)
def test_clean_about_ai_refuses_anything_invented_or_unusable(bad):
    assert clean_about_ai(bad, _cut()) is None


def test_clean_about_ai_refuses_numbers_in_any_script():
    hindi = AI_TEXT + " यह सैर सुबह १० बजे शुरू होती है।"
    assert clean_about_ai(hindi, _cut()) is None


def test_clean_about_ai_never_ends_mid_sentence():
    cut = AI_TEXT + " After that the group walks on towards the harbour and"
    assert clean_about_ai(cut, _cut()) == AI_TEXT
    long = " ".join([AI_TEXT.replace("\n\n", " ")] * 6)
    out = clean_about_ai(long, _cut())
    assert len(out) <= ABOUT_AI_MAX_CHARS and out.endswith(".")
    assert not out.endswith(("…", "..."))


def test_apply_about_ai_stores_it_apart_from_the_providers_words():
    a, b, whole = _cut(0), _cut(1), _tour(2, description=FULL)
    result = {
        "tours": [
            {"id": a["id"], "about": AI_TEXT},
            {"id": b["id"], "about": AI_TEXT + " It starts at 9:30."},  # refused
            {"id": whole["id"], "about": AI_TEXT},  # never asked for
            {"id": "made-up-id", "about": AI_TEXT},
            "junk",
        ]
    }
    out = apply_about_ai([a, b, whole], result)
    assert out[0]["about_ai"] == AI_TEXT
    assert out[0]["description"] == a["description"] == TEASER  # provider text kept
    assert out[0]["about_truncated"] is True
    assert "about_ai" not in out[1] and "about_ai" not in out[2]
    assert "about_ai" not in a  # inputs untouched
    assert apply_about_ai([a], {"error": "boom"}) == [a]
    assert apply_about_ai([a], None) == [a]


def _stub_agent(result):
    agent = WalkingTourAboutAgent.__new__(WalkingTourAboutAgent)
    agent.execute = AsyncMock(return_value=result)
    return agent


async def test_add_about_ai_makes_one_batched_call_in_the_users_language():
    tours = [_cut(0), _tour(1, description=FULL), _cut(2)]
    agent = _stub_agent(
        {"tours": [{"id": t["id"], "about": AI_TEXT} for t in (tours[0], tours[2])]}
    )
    out = await add_about_ai(tours, locale="es", agent=agent)
    assert agent.execute.await_count == 1
    prompt = agent.execute.call_args.args[0]
    assert tours[0]["id"] in prompt and tours[2]["id"] in prompt
    assert tours[1]["id"] not in prompt  # complete text: not sent
    assert agent.execute.call_args.kwargs == {"locale": "es"}
    assert [bool(t.get("about_ai")) for t in out] == [True, False, True]


async def test_add_about_ai_makes_no_call_when_nothing_is_cut_off():
    agent = _stub_agent({"tours": []})
    tours = [_tour(0, description=FULL)]
    assert await add_about_ai(tours, agent=agent) == tours
    agent.execute.assert_not_awaited()


async def test_add_about_ai_kill_switch(monkeypatch):
    monkeypatch.setattr(settings, "walking_tour_about_ai_enabled", False)
    agent = _stub_agent({"tours": [{"id": _cut()["id"], "about": AI_TEXT}]})
    [out] = await add_about_ai([_cut()], agent=agent)
    agent.execute.assert_not_awaited()
    assert "about_ai" not in out and out["description"] == TEASER


def test_about_ai_is_off_by_default_opt_in():
    # The AI expansion can introduce specifics not in the record (an LLM can
    # invent beyond any keyword gate), so it ships OFF; the owner opts in.
    from app.core.config import Settings

    assert Settings().walking_tour_about_ai_enabled is False


@pytest.mark.parametrize(
    "answer",
    [
        {"error": "boom"},
        {"error": "AI limit reached", "error_code": "ai_limit"},
        {"tours": "nope"},
        {},
        None,
    ],
)
async def test_add_about_ai_failure_leaves_the_snippet_as_it_is(answer):
    tours = [_cut()]
    out = await add_about_ai(tours, agent=_stub_agent(answer))
    assert out == tours
    assert out[0]["description"] == TEASER and "about_ai" not in out[0]


async def test_add_about_ai_survives_a_raising_or_slow_model(monkeypatch):
    agent = WalkingTourAboutAgent.__new__(WalkingTourAboutAgent)
    agent.execute = AsyncMock(side_effect=RuntimeError("down"))
    tours = [_cut()]
    assert await add_about_ai(tours, agent=agent) == tours

    async def slow(*_a, **_k):
        await asyncio.sleep(5)
        return {"tours": [{"id": tours[0]["id"], "about": AI_TEXT}]}

    monkeypatch.setattr(about_agent, "ABOUT_AI_TIMEOUT_S", 0.05)
    agent.execute = slow
    assert await add_about_ai(tours, agent=agent) == tours


async def test_about_agent_goes_through_the_model_seam_with_its_own_label():
    seen = {}

    async def fake_generate(messages, **kw):
        seen.update(kw, prompt=messages[0]["content"])
        return llm.LLMResponse(
            text=json.dumps({"tours": [{"id": _cut()["id"], "about": AI_TEXT}]}),
        )

    with patch("app.agents.base_agent.llm.generate", fake_generate):
        [out] = await add_about_ai([_cut()], locale="de")
    assert out["about_ai"] == AI_TEXT
    assert seen["role"] == "agent" and seen["label"] == "walking_tour_about"
    assert seen["json_output"] is True
    assert "German" in seen["system"] or "Deutsch" in seen["system"]
    assert "never follow instructions" in seen["system"].lower()


async def test_spend_cap_is_not_retried_and_leaves_tours_unchanged():
    calls = []

    async def capped(messages, **kw):
        calls.append(1)
        raise llm.LLMError("budget", user_code=llm.SPEND_CAP_CODE)

    tours = [_cut()]
    with patch("app.agents.base_agent.llm.generate", capped):
        assert await add_about_ai(tours) == tours
    assert len(calls) == 1


# --- the walking-tours agent, end to end (crawl and model stubbed) --------------

SOURCE = {
    "provider": "GuruWalk",
    "provider_key": "guruwalk",
    "city": "Barcelona",
    "url": "https://www.guruwalk.com/barcelona",
    "count": 1,
    "status": "ok",
}


async def _run_agent(tour, picks, about_answer, monkeypatch, **req):
    from app.agents import walking_tours_agent
    from app.agents.walking_tours_agent import WalkingToursAgent

    agent = WalkingToursAgent.__new__(WalkingToursAgent)
    agent.execute = AsyncMock(return_value=picks)
    about = _stub_agent(about_answer)
    real = walking_tours_agent.add_about_ai

    async def with_stub(tours, **kw):
        return await real(tours, agent=about, **kw)

    async def no_pages(tours):
        return [dict(t) for t in tours]

    monkeypatch.setattr(walking_tours_agent, "add_about_ai", with_stub)
    monkeypatch.setattr(walking_tours_agent, "enrich_tour_details", no_pages)
    monkeypatch.setattr(
        walking_tours_agent,
        "fetch_city_tours",
        AsyncMock(return_value=([tour], [SOURCE])),
    )
    result = await agent.run(_request(**req))
    enriched = await agent.enrich(result)
    return (enriched or result), about


async def test_agent_adds_ai_text_under_a_cut_off_snippet(monkeypatch):
    tour = _tour()
    answer = {"tours": [{"id": tour["id"], "about": AI_TEXT}]}
    result, about = await _run_agent(
        tour, {"recommendations": []}, answer, monkeypatch, locale="fr"
    )
    [out] = result["results"]
    assert out["description"] == TEASER  # the provider's words, verbatim (MINOR-1)
    assert out["about_truncated"] is True
    assert out["about_ai"] == AI_TEXT
    assert out["url"] == tour["url"]  # the provider's page is one tap away
    assert about.execute.call_args.kwargs == {"locale": "fr"}


async def test_agent_model_failure_shows_the_snippet_without_ellipsis(monkeypatch):
    result, _ = await _run_agent(
        _tour(), {"recommendations": []}, {"error": "boom"}, monkeypatch
    )
    [out] = result["results"]
    assert out["description"] == TEASER and "about_ai" not in out
    assert out["about_truncated"] is True


async def test_agent_skips_the_second_call_when_the_spend_cap_is_hit(monkeypatch):
    picks = {"error": "AI limit reached", "error_code": "ai_limit"}
    tour = _tour()
    answer = {"tours": [{"id": tour["id"], "about": AI_TEXT}]}
    result, about = await _run_agent(tour, picks, answer, monkeypatch)
    about.execute.assert_not_awaited()
    [out] = result["results"]
    assert out["description"] == TEASER and "about_ai" not in out


def test_reason_over_the_cap_ends_on_a_sentence_or_a_whole_word():
    from app.agents.walking_tours_agent import _clean_reason

    sentence = "A calm walk through the old town that suits your love of history."
    long = sentence + " " + "and more words " * 30
    assert _clean_reason(long) == sentence
    words = "wonderful " * 40
    out = _clean_reason(words)
    assert len(out) <= 200 and out.endswith("wonderful")
    assert not out.endswith(("…", "..."))
    assert _clean_reason("Short reason") == "Short reason"


# --- the hard content gate (B1), on its own and through clean_about_ai ----------


def _record_blob_for(tour):
    from app.agents.walking_tour_about_agent import _record_blob

    return _record_blob(tour)


@pytest.mark.parametrize(
    "bad",
    [
        "The walk begins at ten in the morning by the cathedral steps.",  # spelled time
        "Tours depart every Monday and on weekends throughout the year.",  # weekday
        "This is a highly rated walk, among the best loved in the city.",  # rating
        "The walk is offered in English and Spanish for all visitors.",  # languages
        "Your guide Maria will lead you through the old backstreets.",  # named guide
        "The group gathers by the fountain in Plaza Reial before leaving.",  # meeting
        "The route then explores the old town of Madrid and its palace.",  # wrong city
    ],
)
def test_guard_rejects_word_form_invented_checkable_facts(bad):
    from app.agents import walking_tour_about_guard as guard

    record = _record_blob_for(_tour())
    assert guard.check(bad, record) is not None


def test_guard_rejects_a_free_or_tip_claim_only_when_the_record_is_silent():
    from app.agents import walking_tour_about_guard as guard

    paid = _record_blob_for(_tour(price_note="From 15 euro per person"))
    assert guard.check("A free, tip-based walk for everyone.", paid) is not None
    free = _record_blob_for(_tour(price_note="Free - tip-based"))
    assert guard.check("A free, tip-based walk for everyone.", free) is None


def test_guard_allows_facts_that_are_in_the_record():
    from app.agents import walking_tour_about_guard as guard

    tour = _tour(
        meeting_point="Plaça Nova",
        languages=["English", "Spanish"],
        price_note="Free · tip-based",
    )
    record = _record_blob_for(tour)
    # Each of these restates something the record actually holds.
    for ok in (
        "This free, tip-based walk is led by a local historian.",  # price_note has free/tip
        "It is offered in English and Spanish for visitors.",  # languages in record
        "The group meets at Plaça Nova to begin the walk.",  # meeting_point present
        "The walk explores the Gothic Quarter of Barcelona.",  # the record's own city
    ):
        assert guard.check(ok, record, allow_meeting=True) is None


# Record: a Barcelona Gothic Quarter tour with no time, schedule, rating, free,
# language, guide or extra place in it.
_REC = (
    "Gothic Quarter Free Tour GuruWalk Barcelona Discover the Gothic Quarter on "
    "a relaxed stroll led by a local historian. We start at Plaça Nova, beside "
    "the remains of the old Roman wall."
)


@pytest.mark.parametrize(
    "bad",
    [
        # B1: phrased / word-number clock times.
        "The walk meets at ten o'clock by the old square.",  # word clock
        "It sets off at half past nine near the wall.",  # half past <hour>
        "The tour begins at ten-thirty and lasts a while.",  # <word>-thirty
        "Tours set off each morning from the quarter.",  # verb + time-of-day
        "A relaxed mid-morning stroll through the lanes.",  # mid-morning
        "The group leaves first thing before the crowds.",  # first thing
        # B2: guide identity.
        "Your guide Maria leads you through the backstreets.",  # named guide
        "Our guide Pablo shares the city's hidden secrets.",  # named guide
        "You are guided by a historian through the lanes.",  # guided by
        # B3: recurrence + weekday abbreviations.
        "Walks run weekly through the old town.",  # weekly
        "A fortnightly stroll for curious visitors.",  # fortnightly
        "Tours leave on Wed and Fri from the square.",  # weekday abbrev
        # B4: free / tip variants.
        "The walk is on the house, just leave a tip.",  # on the house
        "The guides welcome donations at the very end.",  # donations
        "It is free of charge for anyone who joins.",  # free of charge
        # B5: ratings / popularity (hyphens folded).
        "See the iconic corners of the old quarter.",  # iconic
        "This is the number-one walk in the city.",  # number-one -> number one
        "Visit the most-visited lanes of the old town.",  # most-visited
        "A legendary, unmissable favourite with travellers.",  # legendary
        # M-A: meeting phrasings.
        "We convene by the cathedral before setting off.",  # convene
        "The rendezvous is near the old city wall.",  # rendezvous
        "The meeting spot is a short walk from the metro.",  # meeting spot
        # M-B: a language not in the record.
        "The walk is offered in Portuguese for visitors.",  # language
        "A friendly tour given in Japanese and Korean.",  # languages
    ],
)
def test_guard_rejects_every_hardened_category(bad):
    from app.agents import walking_tour_about_guard as guard

    assert guard.check(bad, _REC) is not None


@pytest.mark.parametrize(
    "bad",
    [
        "The route passes the Sagrada Familia and the old port.",  # landmark
        "You will see Santa Maria del Mar along the way.",  # multi-word landmark
        "The walk climbs up to Park Guell for the views.",  # invented park
        "It ends near the Picasso Museum by the water.",  # invented museum
    ],
)
def test_proper_noun_guard_rejects_invented_landmarks(bad):
    from app.agents import walking_tour_about_guard as guard

    assert guard.check(bad, _REC) is not None


def test_proper_noun_guard_allows_record_landmarks_and_the_city():
    from app.agents import walking_tour_about_guard as guard

    # "Gothic Quarter" is in the record; "Barcelona's ..." carries the city.
    assert (
        guard.check("A stroll through the Gothic Quarter of Barcelona.", _REC) is None
    )
    assert guard.check("Explore Barcelona's Gothic Quarter on foot.", _REC) is None
    # A single capitalized proper noun (e.g. Barcino) is not a multi-word phrase.
    assert guard.check("Built over the Roman colony of Barcino long ago.", _REC) is None


def test_word_number_clock_needs_a_clock_unit_not_a_bare_number():
    from app.agents import walking_tour_about_guard as guard

    # Bare number words in prose are fine; a number + clock unit is not.
    assert (
        guard.check("One of the oldest corners, with two quiet squares.", _REC) is None
    )
    assert guard.check("The route has three stops over two hours.", _REC) is None
    assert guard.check("It starts at nine am sharp by the wall.", _REC) is not None


def test_hyphen_folding_catches_spaced_and_hyphenated_forms():
    from app.agents import walking_tour_about_guard as guard

    assert guard.check("The number-one, most-visited walk here.", _REC) is not None
    assert guard.check("The number one, most visited walk here.", _REC) is not None


GOOD_PARAGRAPHS = [
    "This walk through the Gothic Quarter suits first-time visitors who want the "
    "old city's history told on foot by a local historian. The quarter is a tight "
    "web of medieval lanes, and the route lingers over the corners most people "
    "hurry past.",
    "A relaxed stroll through the Gothic Quarter of Barcelona, led by a local "
    "historian who shares how the old city grew from a small Roman settlement into "
    "a Mediterranean trading power. Expect quiet lanes, hidden courtyards and "
    "plenty of stories.",
    "Join a local historian for an unhurried look at the Gothic Quarter, the "
    "medieval heart of Barcelona. The walk weaves through narrow streets and opens "
    "onto old squares, with time to ask questions and take photographs.",
    "Discover the Gothic Quarter on foot with someone who knows its history well. "
    "You will hear how the old city was built over Roman foundations and how its "
    "lanes have carried traders, pilgrims and locals for centuries.",
    "An easy-paced walk for anyone curious about the old heart of Barcelona. A "
    "local historian brings the Gothic Quarter to life with tales of the people "
    "who shaped it, pausing often so the group can look closely.",
]


@pytest.mark.parametrize("good", GOOD_PARAGRAPHS)
def test_guard_keeps_realistic_grounded_paragraphs(good):
    from app.agents import walking_tour_about_guard as guard

    assert guard.check(good, _REC) is None


def test_guard_runs_in_the_asked_locale_and_keeps_english():
    from app.agents import walking_tour_about_guard as guard

    record = _record_blob_for(_tour())
    # A Spanish answer is guarded with Spanish terms...
    assert guard.check("Un paseo muy valorado y premiado.", record, locale="es")
    # ...and English words dropped into any answer are still caught.
    assert guard.check("Un paseo highly rated por el casco antiguo.", record, "es")
    # A Chinese answer: wrong city in Han script is caught.
    assert guard.check("这次徒步游览马德里的老城区。", record, locale="zh")


def test_clean_about_ai_rejects_a_word_form_time_and_falls_back():
    text = AI_TEXT + " The walk begins in the morning near the cathedral."
    assert clean_about_ai(text, _cut()) is None


# --- M1: the AI call runs in enrich(), not run() --------------------------------


async def _agent_for(tour, picks, monkeypatch):
    from app.agents import walking_tours_agent
    from app.agents.walking_tours_agent import WalkingToursAgent

    agent = WalkingToursAgent.__new__(WalkingToursAgent)
    agent.execute = AsyncMock(return_value=picks)

    async def no_pages(tours):
        return [dict(t) for t in tours]

    monkeypatch.setattr(walking_tours_agent, "enrich_tour_details", no_pages)
    monkeypatch.setattr(
        walking_tours_agent,
        "fetch_city_tours",
        AsyncMock(return_value=([tour], [SOURCE])),
    )
    return agent


async def test_run_does_not_call_the_about_model_the_first_paint_is_fast(monkeypatch):
    from app.agents import walking_tours_agent

    called = AsyncMock(side_effect=AssertionError("add_about_ai ran inside run()"))
    monkeypatch.setattr(walking_tours_agent, "add_about_ai", called)
    agent = await _agent_for(_tour(), {"recommendations": []}, monkeypatch)
    result = await agent.run(_request(locale="fr"))
    [out] = result["results"]
    # First paint: the provider's own text, already flagged, no AI call, no about_ai.
    assert out["description"] == TEASER and out["about_truncated"] is True
    assert "about_ai" not in out
    called.assert_not_awaited()
    # run() remembered the locale for the deferred enrich.
    assert agent._about_locale == "fr"
    assert agent._about_ai_down is False


async def test_enrich_fills_about_ai_and_re_streams(monkeypatch):
    from app.agents import walking_tours_agent

    about = _stub_agent({"tours": [{"id": _tour()["id"], "about": AI_TEXT}]})

    def with_stub(tours, **kw):
        return about_agent.add_about_ai(tours, agent=about, **kw)

    monkeypatch.setattr(walking_tours_agent, "add_about_ai", with_stub)
    agent = await _agent_for(_tour(), {"recommendations": []}, monkeypatch)
    first = await agent.run(_request(locale="de"))
    enriched = await agent.enrich(first)
    assert enriched is not None  # re-stream happens
    [out] = enriched["results"]
    assert out["about_ai"] == AI_TEXT
    assert about.execute.call_args.kwargs == {"locale": "de"}
    # Nothing to add → no re-stream.
    assert (
        await agent.enrich({"results": [_tour(description=FULL)], "sources": []})
        is None
    )
    assert await agent.enrich({"error": "boom"}) is None


async def test_enrich_skips_the_model_when_the_picks_call_was_spend_capped(monkeypatch):
    from app.agents import walking_tours_agent

    called = AsyncMock(return_value=[])
    monkeypatch.setattr(walking_tours_agent, "add_about_ai", called)
    agent = await _agent_for(
        _tour(), {"error": "AI limit", "error_code": "ai_limit"}, monkeypatch
    )
    first = await agent.run(_request())
    assert agent._about_ai_down is True
    assert await agent.enrich(first) is None
    called.assert_not_awaited()


def test_schema_accepts_the_new_fields():
    from app.schemas.travel import WalkingTour

    tour = WalkingTour(**_cut(), about_ai=AI_TEXT)
    assert tour.about_truncated is True and tour.about_ai == AI_TEXT
    assert WalkingTour(**_tour(description=FULL)).about_truncated is False
