"""ChargeLedgerF3 (DEVIATIONS row 27, plan docs/F3_PLAN.md): F2 with the record hashed on chain at registration."""
import ape
import pytest
from conftest import make, amount, tier, RATES, FEE
from test_variants import TAMPER, WH, MIN

MAX_WH = 1_000_000


@pytest.fixture()
def f3(project, acc):
    owner, op, payer, station, thief = acc[0], acc[1], acc[2], acc[3], acc[4]
    token = owner.deploy(project.CLTToken)
    led = owner.deploy(project.ChargeLedgerF3, token, RATES, FEE)
    led.set_operator(op, True, sender=owner)
    token.mint(payer, 10_000_000, sender=owner)
    token.approve(led, 2**255, sender=payer)
    return dict(owner=owner, op=op, payer=payer, station=station, thief=thief, token=token, led=led)


def reg(e, payload, disc=0):
    return e["led"].register_session(payload, e["payer"], e["station"], disc, sender=e["op"])


def test_register_stores_hash_of_record(f3):
    payload, rec, ref = make(1, WH, MIN, post=1234, gross=1500, paid=1400)
    tx = reg(f3, payload)
    s = f3["led"].sessions(ref)
    assert s.record_hash == rec                       # on-chain SHA-256 equals the off-chain one
    assert (s.energy_wh, s.start_minute) == (0, 0)    # no plain fields, as in F2
    assert (s.payer, s.recipient) == (f3["payer"].address, f3["station"].address)
    assert (s.rate, s.service_fee, s.discount, s.settled) == (tier(MIN), FEE, 0, False)
    ev = tx.events[0]
    assert (ev.ref, ev.energy_wh, ev.rate, ev.record_hash) == (ref, WH, tier(MIN), rec)


@pytest.mark.parametrize("minute", [0, 479, 480, 659, 660, 779, 780, 1139, 1140, 1259, 1260, 1319, 1320, 1439])
def test_tier_comes_from_record(f3, minute):
    payload, rec, ref = make(10 + minute, WH, minute)
    reg(f3, payload)
    assert f3["led"].sessions(ref).rate == tier(minute)
    assert f3["led"].quote_payload(payload) == amount(WH, minute)


def test_valid_pay_and_duplicate(f3):
    payload, rec, ref = make(2, WH, MIN)
    reg(f3, payload)
    amt = amount(WH, MIN)
    before = f3["token"].balanceOf(f3["station"])
    f3["led"].pay_session(payload, amt, sender=f3["payer"])
    assert f3["token"].balanceOf(f3["station"]) - before == amt
    assert f3["led"].sessions(ref).settled
    with ape.reverts("already settled"):
        f3["led"].pay_session(payload, amt, sender=f3["payer"])
    with ape.reverts("already settled"):
        f3["led"].quote_payload(payload)


@pytest.mark.parametrize("case", list(TAMPER))
def test_tamper_matrix(f3, case):
    payload, rec, ref = make(3, WH, MIN)
    reg(f3, payload)
    idx, val = TAMPER[case]
    bad = list(payload); bad[idx] = val; bad = tuple(bad)
    with ape.reverts("hash mismatch"):
        f3["led"].quote_payload(bad)
    with ape.reverts("hash mismatch"):
        f3["led"].pay_session(bad, amount(bad[4], MIN), sender=f3["payer"])


def test_register_checks(f3):
    payload, rec, ref = make(4, WH, MIN)
    led, op = f3["led"], f3["op"]
    with ape.reverts("not operator"):
        led.register_session(payload, f3["payer"], f3["station"], 0, sender=f3["thief"])
    with ape.reverts("bad energy"):
        reg(f3, make(4, 0, MIN)[0])
    with ape.reverts("bad energy"):
        reg(f3, make(4, MAX_WH + 1, MIN)[0])
    with ape.reverts("bad start"):
        reg(f3, make(4, WH, 1440)[0])
    with ape.reverts("zero address"):
        led.register_session(payload, "0x" + "00" * 20, f3["station"], 0, sender=op)
    with ape.reverts("payer is recipient"):
        led.register_session(payload, f3["payer"], f3["payer"], 0, sender=op)
    reg(f3, make(4, MAX_WH, 1439)[0])                 # bounds accepted
    with ape.reverts("session exists"):
        reg(f3, payload)                              # same (file hash, row) = same session


def test_pay_checks(f3):
    payload, rec, ref = make(5, WH, MIN)
    with ape.reverts("unknown session"):
        f3["led"].pay_session(payload, amount(WH, MIN), sender=f3["payer"])
    reg(f3, payload)
    with ape.reverts("not payer"):
        f3["led"].pay_session(payload, amount(WH, MIN), sender=f3["thief"])
    with ape.reverts("quote mismatch"):
        f3["led"].pay_session(payload, amount(WH, MIN) + 1, sender=f3["payer"])


@pytest.mark.parametrize("wh,minute,disc", [(1, 0, 0), (1_000_000, 1439, 0), (37650, 1140, 0), (37650, 1259, 0),
                                            (5000, 479, 3), (5000, 480, 10**6)])
def test_bill_equals_f(deploy_variant, f3, wh, minute, disc):
    full = deploy_variant("F")
    payload, rec, ref = make(77, wh, minute)
    full["led"].register_session(ref, rec, wh, minute, full["payer"], full["station"], disc, sender=full["op"])
    reg(f3, payload, disc)
    assert full["led"].quote_payload(payload) == f3["led"].quote_payload(payload) == amount(wh, minute, disc)


# The F2 gap. The operator registers the true record hash but passes a start minute in a cheaper tier.
SHARP = 1150                                           # 19:10, sharp tier
CHEAP = 180                                            # 03:00, off-peak


def test_gap_open_in_f2(deploy_variant):
    e = deploy_variant("F2")
    payload, rec, ref = make(6, WH, SHARP)
    e["led"].register_session(ref, rec, WH, CHEAP, e["payer"], e["station"], 0, sender=e["op"])
    assert e["led"].quote_payload(payload) == amount(WH, CHEAP) != amount(WH, SHARP)
    e["led"].pay_session(payload, amount(WH, CHEAP), sender=e["payer"])     # true record paid at the wrong tier


def test_gap_closed_in_f(deploy_variant):
    e = deploy_variant("F")
    payload, rec, ref = make(6, WH, SHARP)
    e["led"].register_session(ref, rec, WH, CHEAP, e["payer"], e["station"], 0, sender=e["op"])
    with ape.reverts("start mismatch"):
        e["led"].pay_session(payload, amount(WH, CHEAP), sender=e["payer"])


def test_gap_closed_in_f3(f3):
    payload, rec, ref = make(6, WH, SHARP)
    wrong = list(payload); wrong[5] = CHEAP; wrong = tuple(wrong)
    reg(f3, wrong)                                     # the only way to pass another start: inside the record
    assert f3["led"].sessions(ref).record_hash != rec
    with ape.reverts("hash mismatch"):
        f3["led"].quote_payload(payload)
    with ape.reverts("hash mismatch"):
        f3["led"].pay_session(payload, amount(WH, CHEAP), sender=f3["payer"])
