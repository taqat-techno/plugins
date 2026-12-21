"""odoo_call and the dedicated write tools reach the same decision.

The developer's `access` limit (profiles.json) is the only refusal: a write in read
mode, a delete without write+unlink. Protected models (res.users, ir.config_parameter,
...), code-running methods and tracking-off context keys go ahead and carry a
`warnings` entry naming the risk (advise by default, 5.0.0).
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
MCP_DIR = HERE.parents[1] / "mcp"
sys.path.insert(0, str(MCP_DIR))
sys.path.insert(0, str(HERE))

import guards  # noqa: E402
from guards import GuardError  # noqa: E402
from config import Instance  # noqa: E402
from test_mcp_server import Client, _profile_dir  # noqa: E402


def _prof(mode="write", tier="local", access="full", **kw):
    return Instance(project="t", name="local", url="http://127.0.0.1:1", db="t", db_auto=False,
                    username="u", api_key="k", tier=tier, access=access, mode=mode, **kw)


# ---------------------------------------------------------------- unit level

@pytest.mark.parametrize("model,method", [
    ("res.users", "write"),
    ("res.users", "create"),
    ("res.groups", "write"),
    ("ir.config_parameter", "set_param"),
    ("ir.actions.server", "copy"),
    ("ir.ui.view", "write"),
])
def test_protected_models_go_ahead_with_a_warning(model, method):
    for mode in ("write", "write+unlink"):
        warnings = guards.check_call_allowed(_prof(mode), model, method)
        assert any(model in w for w in warnings), warnings


def test_unlink_through_call_needs_write_plus_unlink():
    with pytest.raises(GuardError, match="write\\+unlink"):
        guards.check_call_allowed(_prof("write"), "res.partner", "unlink")
    assert guards.check_call_allowed(_prof("write+unlink"), "res.partner", "unlink") == []


def test_call_matches_the_dedicated_tools_decision():
    """Same profile, same model: odoo_call and odoo_write/unlink agree."""
    for mode in ("read", "write", "write+unlink"):
        prof = _prof(mode)
        for model in ("res.partner", "res.users", "ir.config_parameter"):
            for method, op in (("write", "write"), ("create", "create"),
                               ("unlink", "unlink")):
                def outcome(fn, *a):
                    try:
                        return "warned" if fn(*a) else "ok"
                    except GuardError:
                        return "refused"
                assert outcome(guards.check_call_allowed, prof, model, method) == \
                    outcome(guards.check_write_allowed, prof, model, op), (mode, model, method)


def test_allow_write_models_silences_the_warning():
    prof = _prof("write", allow_write_models=frozenset({"ir.config_parameter"}))
    assert guards.check_call_allowed(prof, "ir.config_parameter", "set_param") == []


def test_ordinary_business_methods_pass_without_warnings():
    assert guards.check_call_allowed(_prof("write"), "sale.order", "action_confirm") == []
    assert guards.check_call_allowed(_prof("write"), "res.partner", "action_archive") == []


def test_code_running_methods_go_ahead_with_a_warning():
    warnings = guards.check_call_allowed(_prof("write+unlink"), "ir.module.module",
                                         "button_immediate_install")
    assert any("installs/upgrades code" in w for w in warnings), warnings


def test_private_methods_are_still_refused():
    with pytest.raises(GuardError, match="private method"):
        guards.check_method_name("_compute_secret")


def test_user_set_read_access_is_honoured_and_names_the_cli():
    with pytest.raises(GuardError, match=r"access.*'read'.*--access write"):
        guards.check_write_allowed(_prof("read", tier="stage", access="read"), "res.partner", "write")
    msg = ""
    try:
        guards.check_write_allowed(_prof("read", tier="prod", access="read"), "res.partner", "write")
    except GuardError as exc:
        msg = str(exc)
    assert "unlock" not in msg and "approved" not in msg, msg


def test_prod_full_access_writes_without_any_unlock():
    assert guards.check_write_allowed(_prof("write+unlink", tier="prod"), "res.partner",
                                      "unlink") == []


def test_read_methods_on_protected_models_pass_in_read_mode():
    assert guards.check_call_allowed(_prof("read"), "res.users", "search_read") == []
    with pytest.raises(GuardError, match="read-only"):
        guards.check_call_allowed(_prof("read"), "res.partner", "action_archive")


def test_invalid_model_name_is_refused_by_the_call_gate():
    with pytest.raises(GuardError, match="invalid model name"):
        guards.check_call_allowed(_prof("write"), "Res.Users", "write")


# ------------------------------------------- end to end through the MCP server

def _call(c, model, method, **extra):
    args = {"model": model, "method": method, "ids": [1]}
    args.update(extra)
    return c.text("odoo_call", args)


def test_acceptance_odoo_call_in_write_mode():
    """Protected models are no longer refused; the user's write-only limit still
    refuses a delete."""
    with tempfile.TemporaryDirectory() as td:
        env = _profile_dir(Path(td), access="write")
        with Client(env_extra=env) as c:
            c.handshake()
            for model, method, kw in (("res.users", "write", {"vals": {"login": "x"}}),
                                      ("ir.config_parameter", "set_param",
                                       {"key": "x", "value": "y"})):
                text, is_error = _call(c, model, method, kwargs=kw)
                assert "Refused:" not in text and "Odoo error" in text, text

            text, is_error = _call(c, "res.partner", "unlink")
            assert is_error is True and "write+unlink" in text, text


# ------------------------------------------------ kwargs.context (ODOO-P1-02)

def test_kwargs_context_tracking_key_is_not_refused_end_to_end():
    with tempfile.TemporaryDirectory() as td:
        env = _profile_dir(Path(td), access="write")
        with Client(env_extra=env) as c:
            c.handshake()
            text, is_error = _call(c, "sale.order", "action_confirm",
                                   kwargs={"context": {"tracking_disable": True}})
            assert "Refused:" not in text and "Odoo error" in text, text


def test_context_warnings_name_the_tracking_keys():
    assert guards.check_context({"tracking_disable": True}) == {"tracking_disable": True}
    assert "tracking_disable" in guards.context_warnings({"tracking_disable": True})[0]
    assert guards.context_warnings({"lang": "fr_FR"}) == []


def test_kwargs_context_must_be_an_object():
    with tempfile.TemporaryDirectory() as td:
        env = _profile_dir(Path(td), access="write")
        with Client(env_extra=env) as c:
            c.handshake()
            text, is_error = _call(c, "sale.order", "action_confirm",
                                   kwargs={"context": "tracking_disable"})
            assert is_error is True and "kwargs.context" in text, text


def test_client_folds_kwargs_context_into_the_merged_context():
    import odoo_client

    prof = _prof(lang="ar_001")
    client = odoo_client.OdooClient(prof)
    client._flavor = "json2"
    seen = {}

    def fake(model, method, ids, args, kwargs):
        seen.update(kwargs)
        return True

    client._call_json2 = fake
    client.call("res.partner", "read", ids=[1],
                kwargs={"context": {"active_test": False}}, context={"tz": "UTC"})
    assert seen["context"] == {"lang": "ar_001", "active_test": False, "tz": "UTC"}
