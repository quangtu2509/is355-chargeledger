"""T3 (Table 2) and T4 (Table 3) cases of the Week 4 test plan that the first 14 tests did not cover.

Test names start with the registered scenario ID (test_T3_05_..., test_T4_04_...), so the JUnit report
(results/raw/T3_T4_tests.xml) maps to scenarios without a hand-made list; see scripts/aggregate_t3_t4.py.
Variant F (env fixture) unless a test says otherwise. The bulk 200-attempt parts of T4-01 and T4-02 are the
T1-03 runs (results/raw/T1-03_attempts.csv); T4-07 is off-chain and is not part of this file.
"""
import itertools
import random

import ape
import pytest
from eth_utils import to_checksum_address
from hypothesis import HealthCheck, given, settings, strategies as st
from web3.exceptions import ContractLogicError

from conftest import make, amount, RATES, FEE, VARIANTS

WH, MIN = 37650, 1287
BOUNDARY_MINUTES = [0, 479, 480, 659, 660, 779, 780, 1139, 1140, 1259, 1260, 1319, 1320, 1439]
BOUNDARY_ENERGIES = [1, 3780, 6250, 1_000_000]
_rows = itertools.count(10_000)


def reg(e, wh=WH, minute=MIN, disc=0, payer=None, row=None, sender=None):
    payload, rec, ref = make(next(_rows) if row is None else row, wh, minute)
    e["led"].register_session(ref, rec, wh, minute, payer or e["payer"], e["station"], disc, sender=sender or e["op"])
    return payload, ref


# ------------------------------------------------------------------ T3: functional (Table 2)
def test_T3_02_register_edge_values_accepted(env):
    payload, ref = reg(env, wh=1_000_000, minute=1439)
    assert env["led"].quote(ref, 1_000_000) == amount(1_000_000, 1439)


def test_T3_03_discount_above_bill_gives_zero(env):
    payload, ref = reg(env, disc=10**9)
    assert env["led"].quote(ref, WH) == 0
    assert env["led"].quote_payload(payload) == 0


def test_T3_03_energy_over_max_reverts(env):
    payload, rec, ref = make(next(_rows), 1_000_001, MIN)
    with ape.reverts("bad energy"):
        env["led"].register_session(ref, rec, 1_000_001, MIN, env["payer"], env["station"], 0, sender=env["op"])


def test_T3_04_payer_is_recipient_reverts(env):
    payload, rec, ref = make(next(_rows), WH, MIN)
    with ape.reverts("payer is recipient"):
        env["led"].register_session(ref, rec, WH, MIN, env["payer"], env["payer"], 0, sender=env["op"])


@pytest.mark.parametrize("who", ["payer", "recipient"])
def test_T3_04_zero_address_reverts(env, who):
    payload, rec, ref = make(next(_rows), WH, MIN)
    zero = "0x" + "00" * 20
    payer, rcpt = (zero, env["station"]) if who == "payer" else (env["payer"], zero)
    with ape.reverts("zero address"):
        env["led"].register_session(ref, rec, WH, MIN, payer, rcpt, 0, sender=env["op"])


def test_T3_05_quote_unknown_ref_reverts(env):
    payload, rec, ref = make(next(_rows), WH, MIN)
    with ape.reverts("unknown session"):
        env["led"].quote(ref, WH)


def test_T3_05_quote_other_energy_reverts(env):
    payload, ref = reg(env)
    with ape.reverts("energy mismatch"):
        env["led"].quote(ref, WH + 1)


def test_T3_07_zero_amount_settles_without_token_call(env, acc):
    payer = acc[5]                                  # no tokens, no allowance: any token call would fail
    payload, ref = reg(env, disc=10**9, payer=payer)
    tx = env["led"].pay_session(payload, 0, sender=payer)
    assert env["led"].sessions(ref).settled
    assert list(tx.decode_logs(env["token"].Transfer)) == []
    assert list(tx.decode_logs(env["led"].SessionSettled))[0].amount == 0


def test_T3_08_sessions_are_independent(env, acc):
    other = acc[5]
    env["token"].mint(other, 10_000_000, sender=env["owner"])
    env["token"].approve(env["led"], 2**255, sender=other)
    p1, r1 = reg(env)
    p2, r2 = reg(env, payer=other)
    env["led"].pay_session(p1, amount(WH, MIN), sender=env["payer"])
    assert not env["led"].sessions(r2).settled
    env["led"].pay_session(p2, amount(WH, MIN), sender=other)
    assert env["led"].sessions(r2).settled


def test_T3_09_set_operator_add_and_remove(env, acc):
    new_op = acc[5]
    tx = env["led"].set_operator(new_op, True, sender=env["owner"])
    assert list(tx.decode_logs(env["led"].OperatorSet))[0].allowed
    reg(env, sender=new_op)
    env["led"].set_operator(new_op, False, sender=env["owner"])
    with ape.reverts("not operator"):
        reg(env, sender=new_op)


def test_T3_09_set_operator_not_owner_reverts(env):
    with ape.reverts("not owner"):
        env["led"].set_operator(env["thief"], True, sender=env["thief"])


def test_T3_10_registered_sessions_keep_their_tariff(env):
    p_old, r_old = reg(env)
    env["led"].set_tariff([4000, 9500, 13000], 30, sender=env["owner"])
    p_new, r_new = reg(env)
    gross_old = (WH * 9014 + 50_000) // 100_000 + FEE
    gross_new = (WH * 9500 + 50_000) // 100_000 + 30
    assert env["led"].quote(r_old, WH) == gross_old
    assert env["led"].quote(r_new, WH) == gross_new


@pytest.mark.parametrize("bad", [[0, 9014, 12064], [3784, 100_001, 12064]])
def test_T3_10_bad_rate_reverts(env, bad):
    with ape.reverts("bad rate"):
        env["led"].set_tariff(bad, FEE, sender=env["owner"])


def test_T3_11_token_mint_and_transfer(env, acc):
    t, holder, to = env["token"], env["payer"], acc[5]
    t.mint(to, 7, sender=env["owner"])
    with ape.reverts("not owner"):
        t.mint(to, 1, sender=env["thief"])
    b = t.balanceOf(holder)
    t.transfer(to, 100, sender=holder)
    assert t.balanceOf(holder) == b - 100 and t.balanceOf(to) == 107
    with ape.reverts("insufficient balance"):
        t.transfer(holder, 10**9, sender=to)


def test_T3_12_token_approve_and_transfer_from(env, acc):
    t, holder, spender, to = env["token"], env["payer"], acc[5], acc[6]
    t.approve(spender, 500, sender=holder)
    t.transferFrom(holder, to, 200, sender=spender)
    assert t.allowance(holder, spender) == 300 and t.balanceOf(to) == 200
    with ape.reverts("insufficient allowance"):
        t.transferFrom(holder, to, 301, sender=spender)


# ------------------------------------------------------------------ T4: security and abuse (Table 3)
def test_T4_01_duplicate_from_payer_and_second_account(env):
    payload, ref = reg(env)
    amt = amount(WH, MIN)
    env["led"].pay_session(payload, amt, sender=env["payer"])
    bal = env["token"].balanceOf(env["payer"])
    with ape.reverts("not payer"):
        env["led"].pay_session(payload, amt, sender=env["thief"])
    with ape.reverts("already settled"):
        env["led"].pay_session(payload, amt, sender=env["payer"])
    assert env["token"].balanceOf(env["payer"]) == bal


@pytest.mark.parametrize("name", list(VARIANTS))
def test_T4_02_changed_source_row_is_unknown_session(deploy_variant, name):
    e = deploy_variant(name)
    payload, ref = reg(e)
    bad = list(payload); bad[2] += 1                       # source row is part of ref
    with ape.reverts("unknown session"):
        e["led"].pay_session(tuple(bad), amount(WH, MIN), sender=e["payer"])


def test_T4_03_operator_cannot_pay(env):
    payload, ref = reg(env)
    with ape.reverts("not payer"):
        env["led"].pay_session(payload, amount(WH, MIN), sender=env["op"])


def test_T4_03_200_random_callers(env, chain):
    """200 random addresses (seed 4003) call each privileged function; every call must revert with its reason."""
    payload, ref = reg(env)
    led, w3 = env["led"], chain.provider.web3
    known = {str(a) for a in (env["owner"], env["op"], env["payer"])}
    rng = random.Random(4003)
    checked = 0
    for _ in range(200):
        caller = to_checksum_address(bytes(rng.getrandbits(8) for _ in range(20)))
        assert caller not in known
        p_new, rec_new, ref_new = make(next(_rows), WH, MIN)
        calls = [
            (led.register_session.encode_input(ref_new, rec_new, WH, MIN, env["payer"], env["station"], 0), "not operator"),
            (led.pay_session.encode_input(payload, amount(WH, MIN)), "not payer"),
            (led.set_tariff.encode_input(RATES, FEE), "not owner"),
            (led.set_operator.encode_input(caller, True), "not owner"),
        ]
        for data, reason in calls:
            with pytest.raises(ContractLogicError) as ex:
                w3.eth.call({"from": caller, "to": led.address, "data": data})
            assert reason in str(ex.value), (caller, reason, str(ex.value))
            checked += 1
    assert checked == 800
    assert not led.operators(caller) and led.rates(0) == RATES[0]


@pytest.mark.parametrize("minute", BOUNDARY_MINUTES)
@pytest.mark.parametrize("wh", BOUNDARY_ENERGIES)
def test_T4_04_boundary_bill_equals_reference(env, wh, minute):
    """56 fixed cases: 14 minutes next to a tariff change x 4 energies (incl. the half-fen case and the cap)."""
    payload, ref = reg(env, wh=wh, minute=minute)
    ref_bill = amount(wh, minute)
    assert env["led"].quote_payload(payload) == ref_bill
    b = env["token"].balanceOf(env["payer"])
    env["led"].pay_session(payload, ref_bill, sender=env["payer"])
    assert b - env["token"].balanceOf(env["payer"]) == ref_bill


def test_T4_04_hypothesis_bill_equals_reference(env):
    """200 Hypothesis examples (derandomized): energy 1..10^6 Wh, any start minute."""
    seen = []

    @settings(max_examples=200, derandomize=True, deadline=None, database=None,
              suppress_health_check=list(HealthCheck))
    @given(wh=st.integers(1, 1_000_000), minute=st.integers(0, 1439))
    def check(wh, minute):
        payload, ref = reg(env, wh=wh, minute=minute)
        assert env["led"].quote_payload(payload) == amount(wh, minute)
        seen.append((wh, minute))

    check()
    print("T4-04 hypothesis examples:", len(seen))
    assert len(seen) >= 200


@pytest.mark.parametrize("name", ["F", "B"])
def test_T4_05_reentrancy_through_token_is_blocked(project, acc, name):
    owner, op, payer, station = acc[0], acc[1], acc[2], acc[3]
    evil = owner.deploy(project.ReentrantToken)
    led = owner.deploy(project.ChargeLedger, evil, RATES, FEE, *VARIANTS[name])
    led.set_operator(op, True, sender=owner)
    evil.mint(payer, 10_000_000, sender=owner)
    evil.approve(led, 2**255, sender=payer)
    e = dict(led=led, op=op, payer=payer, station=station)
    payload, ref = reg(e)
    amt = amount(WH, MIN)
    evil.arm(led, payload, amt, sender=owner)
    b = evil.balanceOf(payer)
    tx = led.pay_session(payload, amt, sender=payer)
    assert evil.reentry_attempted() and not evil.reentry_succeeded()
    assert evil.reentry_revert_len() == 0              # bare revert of the lock, not a "not payer" reason string
    assert b - evil.balanceOf(payer) == amt           # one debit
    assert len(list(tx.decode_logs(led.SessionSettled))) == 1


def test_T4_06_operator_false_data_is_accepted(env):
    """Outside the design: the hash proves the record did not change after commitment, not that it is true."""
    true_wh, false_wh = WH, WH - 7650
    payload, ref = reg(env, wh=false_wh)               # operator commits a lowered energy with a matching hash
    false_bill = amount(false_wh, MIN)
    env["led"].pay_session(payload, false_bill, sender=env["payer"])
    assert env["led"].sessions(ref).settled
    assert false_bill < amount(true_wh, MIN)
