import ape
import pytest
from conftest import make, amount, RATES, FEE


def reg(env, row, wh=37650, minute=1287, disc=0, payer=None):
    payload, rec, ref = make(row, wh, minute)
    env["led"].register_session(ref, rec, wh, minute, payer or env["payer"], env["station"], disc, sender=env["op"])
    return payload, ref


def test_register_valid_emits_event(env):
    payload, rec, ref = make(1, 37650, 1287)
    tx = env["led"].register_session(ref, rec, 37650, 1287, env["payer"], env["station"], 0, sender=env["op"])
    ev = list(tx.decode_logs(env["led"].SessionRegistered))[0]
    assert ev.rate == 9014 and ev.energy_wh == 37650
    print("GAS register", tx.gas_used)


def test_register_not_operator_reverts(env):
    payload, rec, ref = make(2, 1000, 600)
    with ape.reverts("not operator"):
        env["led"].register_session(ref, rec, 1000, 600, env["payer"], env["station"], 0, sender=env["thief"])


def test_register_duplicate_reverts(env):
    reg(env, 3)
    with ape.reverts("session exists"):
        reg(env, 3)


@pytest.mark.parametrize("wh,minute,rate", [(3780, 100, 3784), (3780, 1300, 9014), (3780, 1200, 12064), (6250, 0, 3784)])
def test_quote_matches_reference(env, wh, minute, rate):
    payload, ref = reg(env, 10 + wh + minute, wh, minute)
    assert env["led"].quote(ref, wh) == amount(wh, minute)


def test_pay_valid_moves_tokens_and_emits(env):
    payload, ref = reg(env, 4)
    amt = amount(37650, 1287)
    before = env["token"].balanceOf(env["station"])
    tx = env["led"].pay_session(payload, amt, sender=env["payer"])
    assert env["token"].balanceOf(env["station"]) - before == amt
    ev = list(tx.decode_logs(env["led"].SessionSettled))[0]
    assert ev.amount == amt
    print("GAS pay", tx.gas_used)


def test_pay_twice_reverts_and_balance_unchanged(env):
    payload, ref = reg(env, 5)
    amt = amount(37650, 1287)
    env["led"].pay_session(payload, amt, sender=env["payer"])
    bal = env["token"].balanceOf(env["payer"])
    with ape.reverts("already settled"):
        env["led"].pay_session(payload, amt, sender=env["payer"])
    assert env["token"].balanceOf(env["payer"]) == bal


def test_pay_tampered_energy_reverts(env):
    payload, ref = reg(env, 6)
    bad = list(payload); bad[4] -= 1000
    with ape.reverts("hash mismatch"):
        env["led"].pay_session(tuple(bad), amount(bad[4], 1287), sender=env["payer"])


def test_pay_wrong_payer_reverts(env):
    payload, ref = reg(env, 7)
    with ape.reverts("not payer"):
        env["led"].pay_session(payload, amount(37650, 1287), sender=env["thief"])


def test_pay_wrong_quote_reverts(env):
    payload, ref = reg(env, 8)
    with ape.reverts("quote mismatch"):
        env["led"].pay_session(payload, amount(37650, 1287) + 1, sender=env["payer"])


def test_set_tariff_only_owner(env):
    with ape.reverts("not owner"):
        env["led"].set_tariff([1, 2, 3], 0, sender=env["thief"])
    env["led"].set_tariff([4000, 9000, 12000], 20, sender=env["owner"])
    assert env["led"].rates(0) == 4000


def test_boundary_inputs_revert(env):
    payload, rec, ref = make(9, 1000, 600)
    with ape.reverts("bad energy"):
        env["led"].register_session(ref, rec, 0, 600, env["payer"], env["station"], 0, sender=env["op"])
    with ape.reverts("bad start"):
        env["led"].register_session(ref, rec, 1000, 1440, env["payer"], env["station"], 0, sender=env["op"])
