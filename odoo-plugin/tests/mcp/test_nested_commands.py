"""x2many command tuples are walked at every nesting level.

RA-ODOO-01: a write on res.partner can reach res.users through
`{"user_ids": [[1, uid, {"groups_id": [[4, gid]]}]]}` and delete records through
`{"child_ids": [[2, id]]}`. Since 5.0.0 (advise by default) a command that reaches a
protected model is not refused: it returns a warning naming the model. A delete is
refused only when the developer's own access limit excludes deletes. Unresolvable
comodels and too-deep nesting are still refused as invalid input. These tests drive
the check directly and through the tool handlers with a fake client (no live Odoo).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
MCP_DIR = HERE.parents[1] / "mcp"
sys.path.insert(0, str(MCP_DIR))

import guards  # noqa: E402
import tools  # noqa: E402
from guards import GuardError  # noqa: E402
from config import Instance  # noqa: E402

META = {
    "res.partner": {
        "name": {"type": "char"},
        "user_ids": {"type": "one2many", "relation": "res.users"},
        "child_ids": {"type": "one2many", "relation": "res.partner"},
        "category_id": {"type": "many2many", "relation": "res.partner.category"},
        "bank_ids": {"type": "one2many", "relation": "res.partner.bank"},
        "properties": {"type": "properties"},
    },
    "res.partner.bank": {
        "acc_number": {"type": "char"},
        "allowed_group_ids": {"type": "many2many", "relation": "res.groups"},
    },
    "res.partner.category": {"name": {"type": "char"}},
    "sale.order": {
        "order_line": {"type": "one2many", "relation": "sale.order.line"},
        "tag_ids": {"type": "many2many", "relation": "crm.tag"},
    },
    "sale.order.line": {"name": {"type": "char"}},
    "res.users": {"groups_id": {"type": "many2many", "relation": "res.groups"}},
}


def fields_of(model):
    if model not in META:
        raise RuntimeError("fields_get failed for %s" % model)
    return META[model]


def _prof(mode="write", tier="local", access="full", **kw):
    return Instance(project="t", name="local", url="http://127.0.0.1:1", db="t", db_auto=False,
                    username="u", api_key="k", tier=tier, access=access, mode=mode, **kw)


def check(values, model="res.partner", op="write", mode="write", **kw):
    return guards.check_nested_values(_prof(mode, **kw), model, values, op, fields_of)


# ------------------------------------------------------------ protected comodels warn

@pytest.mark.parametrize("mode", ["write", "write+unlink"])
def test_update_through_o2m_to_res_users_warns(mode):
    warnings = check({"user_ids": [[1, 7, {"groups_id": [[4, 2]]}]]}, mode=mode)
    assert any("res.users" in w for w in warnings) and any("res.groups" in w for w in warnings)


@pytest.mark.parametrize("cmd", [
    [0, 0, {"login": "x"}], [1, 7, {"name": "x"}], [3, 7], [4, 7], [5, 0, 0], [6, 0, [7]],
])
def test_every_command_on_a_protected_comodel_warns(cmd):
    assert any("res.users" in w for w in check({"user_ids": [cmd]}, mode="write+unlink"))


def test_plain_id_list_is_set_and_warns_on_protected_comodel():
    assert any("res.groups" in w for w in check({"allowed_group_ids": [1, 2]},
                                                 model="res.partner.bank"))


def test_warning_is_found_in_deeply_nested_values():
    vals = {"bank_ids": [[0, 0, {"acc_number": "1", "allowed_group_ids": [[4, 1]]}]]}
    warnings = check(vals, op="create")
    assert any("res.partner.bank.allowed_group_ids" in w and "res.groups" in w
               for w in warnings), warnings


def test_allow_write_models_silences_nested_warnings():
    assert check({"user_ids": [[1, 7, {"name": "x"}]]},
                 allow_write_models=frozenset({"res.users"})) == []


def test_create_vals_list_is_walked():
    warnings = check([{"name": "ok"}, {"user_ids": [[0, 0, {"login": "x"}]]}], op="create")
    assert any("res.users" in w for w in warnings)


def test_nesting_deeper_than_the_limit_is_refused():
    vals = {"name": "leaf"}
    for _ in range(guards.MAX_NESTING + 2):
        vals = {"child_ids": [[0, 0, vals]]}
    with pytest.raises(GuardError, match="nested deeper"):
        check(vals, op="create", mode="write+unlink")


# ------------------------------------------------------------ the developer's access limit
# (refusals below only happen when profiles.json sets "access": "write" itself)

def test_delete_command_needs_write_plus_unlink():
    with pytest.raises(GuardError, match="write\\+unlink"):
        check({"child_ids": [[2, 5]]})
    check({"child_ids": [[2, 5]]}, mode="write+unlink")


def test_delete_command_on_m2m_needs_write_plus_unlink():
    with pytest.raises(GuardError, match="write\\+unlink"):
        check({"category_id": [[2, 5]]})


@pytest.mark.parametrize("cmd", [[3, 5], [5, 0, 0], [6, 0, [1]]])
def test_o2m_unlink_clear_set_on_existing_record_need_write_plus_unlink(cmd):
    with pytest.raises(GuardError, match="write\\+unlink"):
        check({"order_line": [cmd]}, model="sale.order")
    check({"order_line": [cmd]}, model="sale.order", mode="write+unlink")


def test_m2m_unlink_clear_set_are_ordinary_writes():
    for cmd in ([3, 5], [4, 5], [5, 0, 0], [6, 0, [1, 2]]):
        check({"tag_ids": [cmd]}, model="sale.order")
    check({"tag_ids": [1, 2]}, model="sale.order")


def test_delete_nested_inside_update_is_found():
    with pytest.raises(GuardError, match="write\\+unlink"):
        check({"child_ids": [[1, 3, {"child_ids": [[2, 9]]}]]})


# ------------------------------------------------------------ normal use / fail closed

def test_ordinary_nested_create_passes():
    check({"order_line": [[0, 0, {"name": "line"}], [0, 0, {"name": "line 2"}]]},
          model="sale.order", op="create")
    check({"name": "x", "properties": [{"name": "p", "value": 1}]})


def test_unresolvable_comodel_refuses_commands():
    with pytest.raises(GuardError, match="could not be resolved"):
        check({"mystery_ids": [[4, 1]]})
    with pytest.raises(GuardError, match="could not be resolved"):
        check({"order_line": [[0, 0, {"x": 1}]]}, model="unknown.model")


def test_failed_fields_get_refuses_plain_id_lists_too():
    with pytest.raises(GuardError, match="could not be resolved"):
        check({"group_ids": [1, 2]}, model="unknown.model")


def test_values_without_lists_never_call_fields_get():
    def boom(model):
        raise AssertionError("fields_get should not be needed")
    assert guards.check_nested_values(_prof(), "res.partner", {"name": "x", "active": True},
                                      "write", boom) == []


# ------------------------------------------------------------ tool handlers (fake client)

class FakeClient:
    def __init__(self):
        self.sent = []
        self.fields_calls = []

    def fields_get(self, model, attributes=None, context=None):
        self.fields_calls.append(model)
        return fields_of(model)

    def create(self, model, values, context=None):
        self.sent.append(("create", model, values))
        return [1]

    def write(self, model, ids, values, context=None):
        self.sent.append(("write", model, values))
        return True

    def call(self, model, method, ids=None, kwargs=None, context=None):
        self.sent.append((method, model, kwargs))
        return True


class FakeSession:
    """The slice of session.Session the handlers use: resolve -> effective -> client."""

    def __init__(self, mode="write"):
        self.prof = _prof(mode)
        self.c = FakeClient()
        self.current = None

    def resolve(self, ref):
        return self.prof

    def effective(self, inst):
        return inst

    def client(self, inst):
        return self.c


def test_odoo_write_sends_with_warnings_and_honours_the_access_limit():
    sess = FakeSession()
    out = tools._write(sess, {"model": "res.partner", "ids": [1],
                              "values": {"user_ids": [[1, 7, {"groups_id": [[4, 2]]}]]}})
    assert '"warnings"' in out and "res.users" in out and len(sess.c.sent) == 1
    with pytest.raises(GuardError, match="write\\+unlink"):
        tools._write(sess, {"model": "res.partner", "ids": [1],
                            "values": {"child_ids": [[2, 5]]}})
    assert len(sess.c.sent) == 1


def test_odoo_create_walks_values():
    sess = FakeSession()
    out = tools._create(sess, {"model": "res.partner",
                               "values": {"user_ids": [[0, 0, {"login": "x"}]]}})
    assert "res.users" in out and len(sess.c.sent) == 1
    out = tools._create(sess, {"model": "sale.order",
                               "values": {"order_line": [[0, 0, {"name": "l"}]]}})
    assert '"warnings"' not in out and sess.c.fields_calls.count("sale.order") == 1


def test_odoo_call_walks_kwargs():
    sess = FakeSession()
    out = tools._call(sess, {"model": "res.partner", "method": "write", "ids": [1],
                             "kwargs": {"vals": {"user_ids": [[4, 7]]}}})
    assert "res.users" in out and len(sess.c.sent) == 1
    with pytest.raises(GuardError, match="write\\+unlink"):
        tools._call(sess, {"model": "res.partner", "method": "create",
                           "kwargs": {"vals_list": [{"child_ids": [[2, 5]]}]}})
    assert len(sess.c.sent) == 1


def test_odoo_call_read_methods_are_not_walked():
    sess = FakeSession(mode="read")
    tools._call(sess, {"model": "res.partner", "method": "search_read",
                       "kwargs": {"domain": [["user_ids", "in", [1, 2]]]}})
    assert sess.c.fields_calls == []


@pytest.mark.parametrize("model", ["website.page", "base.module.upgrade",
                                   "res.config.settings", "change.password.wizard"])
def test_inherits_and_wizard_models_are_protected_and_warn(model):
    warnings = guards.check_write_allowed(_prof("write+unlink"), model, "create")
    assert any(model in w for w in warnings), warnings
