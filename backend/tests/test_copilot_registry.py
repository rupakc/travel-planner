"""Co-pilot v2 registry / offered_tools / confirm token (frozen §2, §9)."""

from app.agents.copilot import confirm
from app.agents.copilot.registry import manifest, offered_tools, registry
from app.core.config import settings


def test_every_tool_has_valid_spec():
    for name, tool in registry().items():
        assert tool.name == name
        assert tool.input_schema.get("type") == "object"
        # confirm_text is required iff side-effect
        if tool.side_effect:
            assert tool.confirm_text, name
        else:
            assert tool.confirm_text is None, name


def test_confirm_false_only_for_read_only():
    # Side-effect tools must be confirm-required; read-only never are.
    for tool in registry().values():
        if not tool.side_effect:
            assert tool.confirm_text is None


def test_anonymous_gets_only_read_only_anon_tools():
    offered = offered_tools(None, {"tools": True, "confirm": True}, settings)
    for tool in offered.values():
        assert tool.auth == "anonymous"
        assert tool.side_effect is False


def test_user_without_confirm_capability_gets_no_side_effect_tools():
    offered = offered_tools({"id": 1, "username": "u"}, {"tools": True}, settings)
    assert all(not t.side_effect for t in offered.values())


def test_user_with_confirm_gets_side_effect_tools():
    offered = offered_tools(
        {"id": 1, "username": "u"}, {"tools": True, "confirm": True}, settings
    )
    assert "add_to_plan" in offered
    assert "save_plan" in offered


def test_flag_gated_tools_hidden_when_setting_off(monkeypatch):
    monkeypatch.setattr(settings, "serpapi_key", "", raising=False)
    monkeypatch.setattr(settings, "sharing_v2_enabled", False, raising=False)
    offered = offered_tools(
        {"id": 1, "username": "u"}, {"tools": True, "confirm": True}, settings
    )
    assert "create_fare_watch" not in offered  # needs serpapi
    assert "create_share_link" not in offered  # needs sharing_v2


def test_manifest_shape():
    offered = offered_tools(None, {"tools": True}, settings)
    man = manifest(offered)
    assert man and all(
        {"name", "purpose", "side_effect", "input_schema"} <= set(m) for m in man
    )


# ── confirm token ──────────────────────────────────────────────────────────


def test_confirm_token_round_trips():
    tok = confirm.mint(42, "add_to_plan", {"ref": "F1"})
    ok, reason = confirm.verify(tok, 42, "add_to_plan", {"ref": "F1"})
    assert ok and reason == "ok"


def test_confirm_rejects_wrong_uid():
    tok = confirm.mint(42, "add_to_plan", {"ref": "F1"})
    ok, reason = confirm.verify(tok, 99, "add_to_plan", {"ref": "F1"})
    assert not ok and reason == "uid_mismatch"


def test_confirm_rejects_mutated_args():
    tok = confirm.mint(42, "add_to_plan", {"ref": "F1"})
    ok, reason = confirm.verify(tok, 42, "add_to_plan", {"ref": "H9"})
    assert not ok and reason == "args_mismatch"


def test_confirm_rejects_wrong_tool():
    tok = confirm.mint(42, "add_to_plan", {"ref": "F1"})
    ok, reason = confirm.verify(tok, 42, "delete_plan", {"ref": "F1"})
    assert not ok and reason == "tool_mismatch"


def test_confirm_rejects_forgery():
    ok, reason = confirm.verify("not.a.real.token", 42, "add_to_plan", {})
    assert not ok


def test_confirm_rejects_expired():
    tok = confirm.mint(42, "add_to_plan", {"ref": "F1"}, ttl=-1)
    ok, reason = confirm.verify(tok, 42, "add_to_plan", {"ref": "F1"})
    assert not ok and reason == "expired"


def test_confirm_rejects_tampered_signature():
    tok = confirm.mint(42, "add_to_plan", {"ref": "F1"})
    body, _sig = tok.split(".", 1)
    forged = body + ".AAAA"
    ok, _ = confirm.verify(forged, 42, "add_to_plan", {"ref": "F1"})
    assert not ok
