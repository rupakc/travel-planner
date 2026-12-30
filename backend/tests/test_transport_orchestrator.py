"""Orchestrator wiring for the transport section — Phase 3 Task 5.

The overriding requirement is ZERO regression: when no ground transport mode is
selected the orchestrator behaves exactly as before and never even references
the transport agent. The section appears only when a ground mode is requested.
"""

import json

import pytest

from app.agents.orchestrator import TravelOrchestrator, _wants_transport
from tests.test_verification import _FakeAgent, _req

pytestmark = pytest.mark.anyio

_TRANSPORT = {
    "legs": [{"from": "NYC", "to": "Tokyo", "options": [{"mode": "train"}]}],
    "notes": "",
}


def _wire_core(orch):
    """Set the agents stream_run always touches (no transport agent)."""
    orch.flights = _FakeAgent({"results": [{"source": "estimate", "price_usd": 500}]})
    orch.hotels = _FakeAgent({"results": [{"name": "A"}]})
    orch.activities = _FakeAgent({"results": [{"name": "X"}]})
    orch.places = _FakeAgent({"results": [{"name": "P"}]})
    orch.shopping = _FakeAgent({"results": []})
    orch.gastronomy = _FakeAgent({"results": []})
    orch.insurance = _FakeAgent({"results": []})
    orch.visa = _FakeAgent({"requirement": {"visa_type": "e-visa"}})
    orch.emergency_card = _FakeAgent({"ok": True})
    for attr in [
        "weather",
        "walking_tours",
        "events",
        "sim",
        "tips",
        "getting_around",
        "forex",
    ]:
        setattr(orch, attr, _FakeAgent({"ok": True}))
    orch.pricing_advisor = _FakeAgent(
        {"price_status": "average", "recommendation": "wait"}
    )
    orch.itinerary = _FakeAgent({"days": [{"day": 1}]})
    orch.packing_list = _FakeAgent({"categories": []})
    orch.stress_test = _FakeAgent({"overall": "ok"})
    orch.travel_ease = _FakeAgent({"ok": True})


async def _types(orch, request):
    out = []
    async for chunk in orch.stream_run(request):
        if chunk.startswith("data: "):
            e = json.loads(chunk[6:])
            if e.get("type") not in {"agent_status", "done", "confidence"}:
                out.append(e)
    return out


def test_wants_transport_gate():
    assert _wants_transport(_req()) is False
    assert _wants_transport(_req(transport_modes=["flight"])) is False
    assert _wants_transport(_req(transport_modes=["flight", "train"])) is True
    assert _wants_transport(_req(transport_modes=["car"])) is True


async def test_transport_section_streams_when_ground_mode_selected():
    orch = TravelOrchestrator.__new__(TravelOrchestrator)
    _wire_core(orch)
    orch.transport = _FakeAgent(_TRANSPORT)
    events = await _types(orch, _req(transport_modes=["flight", "train"]))
    transport = [e for e in events if e["type"] == "transport"]
    assert transport, "transport section should stream"
    assert transport[-1]["data"]["legs"][0]["to"] == "Tokyo"
    # Derived/estimate section: no verification chip.
    assert "verification" not in transport[-1]["data"]


async def test_no_transport_section_on_default_request():
    orch = TravelOrchestrator.__new__(TravelOrchestrator)
    _wire_core(orch)
    orch.transport = _FakeAgent(_TRANSPORT)
    events = await _types(orch, _req())  # no transport_modes
    assert not [e for e in events if e["type"] == "transport"]


async def test_default_request_never_touches_transport_agent():
    # Zero-regression proof: the gate is read BEFORE self.transport, so a
    # default search runs to completion even with no transport agent wired.
    orch = TravelOrchestrator.__new__(TravelOrchestrator)
    _wire_core(orch)  # deliberately NO orch.transport
    events = await _types(orch, _req())
    assert events  # streamed normally, no AttributeError
    assert not [e for e in events if e["type"] == "transport"]


async def test_sync_run_includes_transport_only_when_wanted(monkeypatch):
    class _Outcome:
        itinerary = {"days": []}
        stress = {"overall": "ok"}

    def _build(request):
        orch = TravelOrchestrator.__new__(TravelOrchestrator)
        _wire_core(orch)
        orch.transport = _FakeAgent(_TRANSPORT)
        orch._run_facts = lambda req: _none()
        orch._optimize_plan = lambda *a, **k: _outcome()
        return orch

    async def _none():
        return None

    async def _outcome():
        return _Outcome()

    orch = _build(None)
    out_default = await orch.run(_req())
    assert "transport" not in out_default

    orch = _build(None)
    out_ground = await orch.run(_req(transport_modes=["flight", "train"]))
    assert "transport" in out_ground
    assert out_ground["transport"]["legs"][0]["to"] == "Tokyo"


# ── Phase 4a: skip the flights agent when flights are deselected ──────────────


async def _collect(orch, request):
    """Return (sections, announced_agents) from a full stream."""
    sections, announced = [], set()
    async for chunk in orch.stream_run(request):
        if not chunk.startswith("data: "):
            continue
        e = json.loads(chunk[6:])
        if e.get("type") == "agent_status":
            announced.add(e.get("agent"))
        elif e.get("type") not in {"done", "confidence"}:
            sections.append(e)
    return sections, announced


async def test_ground_only_emits_empty_flights_without_running_agent():
    # Wire contract is UNCHANGED for older SPAs: flights is still announced and
    # a flights section still streams — but the costly agent is bypassed, so the
    # section is the empty "no flights" result (not the wired agent's data).
    orch = TravelOrchestrator.__new__(TravelOrchestrator)
    _wire_core(orch)  # orch.flights returns a NON-empty result
    orch.transport = _FakeAgent(_TRANSPORT)
    sections, announced = await _collect(orch, _req(transport_modes=["train"]))
    assert "flights" in announced
    flights = [e for e in sections if e["type"] == "flights"]
    assert flights, "flights section still streams (older-SPA compatibility)"
    # proves the real agent was skipped: its canned result never appears
    assert flights[-1]["data"].get("results") == []
    assert [e for e in sections if e["type"] == "transport"]


async def test_flight_included_streams_flights():
    orch = TravelOrchestrator.__new__(TravelOrchestrator)
    _wire_core(orch)
    orch.transport = _FakeAgent(_TRANSPORT)
    sections, announced = await _collect(
        orch, _req(transport_modes=["flight", "train"])
    )
    assert "flights" in announced
    assert [e for e in sections if e["type"] == "flights"]
    assert [e for e in sections if e["type"] == "transport"]


async def test_default_streams_flights_and_pricing_advisor():
    orch = TravelOrchestrator.__new__(TravelOrchestrator)
    _wire_core(orch)
    orch.transport = _FakeAgent(_TRANSPORT)
    sections, announced = await _collect(orch, _req())
    assert "flights" in announced
    assert "pricing_advisor" in announced
    assert [e for e in sections if e["type"] == "flights"]


async def test_sync_run_ground_only_empty_flights(monkeypatch):
    class _Outcome:
        itinerary = {"days": []}
        stress = {"overall": "ok"}

    async def _none():
        return None

    async def _outcome():
        return _Outcome()

    orch = TravelOrchestrator.__new__(TravelOrchestrator)
    _wire_core(orch)  # orch.flights returns a NON-empty result
    orch.transport = _FakeAgent(_TRANSPORT)
    orch._run_facts = lambda req: _none()
    orch._optimize_plan = lambda *a, **k: _outcome()
    out = await orch.run(_req(transport_modes=["train"]))
    # flights key is still present (older-SPA compatibility) but empty — the
    # agent was bypassed, so its canned non-empty result never appears.
    assert out["flights"] == {"results": []}
    assert "transport" in out
