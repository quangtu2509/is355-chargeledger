"""Six contract variants (Week 4 feedback items 1 and 2): flags, storage, valid flow and tamper matrix."""
import ape
import pytest
from conftest import make, amount, VARIANTS

WH, MIN = 37650, 1287          # normal tier
NAMES = list(VARIANTS)

# Tamper cases on a registered, unsettled session: payload index -> new value.
# energy changes the bill; the others leave the bill unchanged (rate is snapshotted at registration).
TAMPER = {
    "energy": (4, WH - 1000),
    "start": (5, (MIN + 180) % 1440),
    "post_id": (3, 9999),
    "hist_gross": (6, 123),
    "hist_paid": (7, 456),
    "schema_tag": (0, b"ChargeLedger.v2".ljust(32, b"\0")),
}


def expected_reason(variant, case):
    """Predicted revert reason, or None if the variant is predicted to accept the tampered payload."""
    hc, ot, sp = VARIANTS[variant]
    if hc:
        return "hash mismatch"
    if sp and case == "energy":
        return "energy mismatch"
    if sp and case == "start":
        return "start mismatch"
    return None


def register(e, row):
    payload, rec, ref = make(row, WH, MIN)
    e["led"].register_session(ref, rec, WH, MIN, e["payer"], e["station"], 0, sender=e["op"])
    return payload, ref


@pytest.mark.parametrize("name", NAMES)
def test_flags(deploy_variant, name):
    led = deploy_variant(name)["led"]
    assert (led.HASH_CHECK(), led.ONE_TIME(), led.STORE_PLAIN()) == VARIANTS[name]


@pytest.mark.parametrize("name", NAMES)
def test_storage_follows_flags(deploy_variant, name):
    e = deploy_variant(name)
    payload, ref = register(e, 1)
    s = e["led"].sessions(ref)
    hc, ot, sp = VARIANTS[name]
    assert (s.record_hash != b"\0" * 32) == hc
    assert s.energy_wh == (WH if sp else 0)
    assert s.start_minute == (MIN if sp else 0)


@pytest.mark.parametrize("name", NAMES)
def test_valid_register_and_pay(deploy_variant, name):
    e = deploy_variant(name)
    payload, ref = register(e, 2)
    amt = amount(WH, MIN)
    before = e["token"].balanceOf(e["station"])
    e["led"].pay_session(payload, amt, sender=e["payer"])
    assert e["token"].balanceOf(e["station"]) - before == amt


@pytest.mark.parametrize("name", NAMES)
def test_duplicate_settlement(deploy_variant, name):
    e = deploy_variant(name)
    payload, ref = register(e, 3)
    amt = amount(WH, MIN)
    e["led"].pay_session(payload, amt, sender=e["payer"])
    if VARIANTS[name][1]:
        with ape.reverts("already settled"):
            e["led"].pay_session(payload, amt, sender=e["payer"])
    else:
        bal = e["token"].balanceOf(e["payer"])
        e["led"].pay_session(payload, amt, sender=e["payer"])
        assert bal - e["token"].balanceOf(e["payer"]) == amt      # double debit


@pytest.mark.parametrize("case", list(TAMPER))
@pytest.mark.parametrize("name", NAMES)
def test_tamper_matrix(deploy_variant, name, case):
    e = deploy_variant(name)
    payload, ref = register(e, 10)
    idx, val = TAMPER[case]
    bad = list(payload); bad[idx] = val
    bill = amount(bad[4], MIN)                 # rate comes from the registered start
    reason = expected_reason(name, case)
    if reason:
        with ape.reverts(reason):
            e["led"].pay_session(tuple(bad), bill, sender=e["payer"])
    else:
        e["led"].pay_session(tuple(bad), bill, sender=e["payer"])
        assert e["token"].balanceOf(e["station"]) == bill


def test_f2_quote_is_calculator(deploy_variant):
    e = deploy_variant("F2")
    payload, ref = register(e, 20)
    # no plain energy stored, so quote accepts any energy; the binding check is in pay_session
    assert e["led"].quote(ref, WH - 1000) == amount(WH - 1000, MIN)
    with ape.reverts("hash mismatch"):
        bad = list(payload); bad[4] = WH - 1000
        e["led"].pay_session(tuple(bad), amount(WH - 1000, MIN), sender=e["payer"])


@pytest.mark.parametrize("name", NAMES)
def test_quote_payload_matches_pay(deploy_variant, name):
    e = deploy_variant(name)
    payload, ref = register(e, 30)
    assert e["led"].quote_payload(payload) == amount(WH, MIN)


@pytest.mark.parametrize("case", list(TAMPER))
@pytest.mark.parametrize("name", NAMES)
def test_quote_payload_tamper(deploy_variant, name, case):
    """quote_payload rejects exactly what pay_session rejects, before any transaction is sent."""
    e = deploy_variant(name)
    payload, ref = register(e, 31)
    idx, val = TAMPER[case]
    bad = list(payload); bad[idx] = val
    reason = expected_reason(name, case)
    if reason:
        with ape.reverts(reason):
            e["led"].quote_payload(tuple(bad))
    else:
        assert e["led"].quote_payload(tuple(bad)) == amount(bad[4], MIN)


@pytest.mark.parametrize("name", NAMES)
def test_quote_payload_after_settlement(deploy_variant, name):
    e = deploy_variant(name)
    payload, ref = register(e, 32)
    e["led"].pay_session(payload, amount(WH, MIN), sender=e["payer"])
    if VARIANTS[name][1]:
        with ape.reverts("already settled"):
            e["led"].quote_payload(payload)
    else:
        assert e["led"].quote_payload(payload) == amount(WH, MIN)


def test_quote_payload_unknown_session(deploy_variant):
    e = deploy_variant("F2")
    payload, rec, ref = make(99, WH, MIN)
    with ape.reverts("unknown session"):
        e["led"].quote_payload(payload)
