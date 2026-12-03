"""ChargeLedgerPacked (Week 4 feedback item 3): same behaviour as ChargeLedger.vy with a hand-packed session."""
import ape
import pytest
from conftest import make, amount, VARIANTS, RATES, FEE
from test_variants import TAMPER, WH, MIN, expected_reason, register

NAMES = list(VARIANTS)
MAX_FEN = 2**48 - 1


@pytest.mark.parametrize("name", NAMES)
def test_packed_flags(deploy_variant, name):
    led = deploy_variant(name, packed=True)["led"]
    assert (led.HASH_CHECK(), led.ONE_TIME(), led.STORE_PLAIN()) == VARIANTS[name]


@pytest.mark.parametrize("name", NAMES)
def test_packed_session_decodes(deploy_variant, name):
    e = deploy_variant(name, packed=True)
    payload, ref = register(e, 1)
    hc, ot, sp = VARIANTS[name]
    s = e["led"].session(ref)
    assert s.payer == e["payer"].address and s.recipient == e["station"].address
    assert (s.rate, s.service_fee, s.discount, s.settled) == (RATES[1], FEE, 0, False)
    assert (s.record_hash != b"\0" * 32) == hc
    assert (s.energy_wh, s.start_minute) == ((WH, MIN) if sp else (0, 0))
    e["led"].pay_session(payload, amount(WH, MIN), sender=e["payer"])
    assert e["led"].session(ref).settled == ot


@pytest.mark.parametrize("name", NAMES)
def test_packed_valid_and_duplicate(deploy_variant, name):
    e = deploy_variant(name, packed=True)
    payload, ref = register(e, 3)
    amt = amount(WH, MIN)
    before = e["token"].balanceOf(e["station"])
    e["led"].pay_session(payload, amt, sender=e["payer"])
    assert e["token"].balanceOf(e["station"]) - before == amt
    if VARIANTS[name][1]:
        with ape.reverts("already settled"):
            e["led"].pay_session(payload, amt, sender=e["payer"])
        with ape.reverts("already settled"):
            e["led"].quote_payload(payload)
    else:
        e["led"].pay_session(payload, amt, sender=e["payer"])
        assert e["token"].balanceOf(e["station"]) - before == 2 * amt


@pytest.mark.parametrize("case", list(TAMPER))
@pytest.mark.parametrize("name", NAMES)
def test_packed_tamper_matrix(deploy_variant, name, case):
    """Same prediction as the unpacked contract (test_variants.expected_reason)."""
    e = deploy_variant(name, packed=True)
    payload, ref = register(e, 10)
    idx, val = TAMPER[case]
    bad = list(payload); bad[idx] = val; bad = tuple(bad)
    amt = amount(bad[4], MIN)
    reason = expected_reason(name, case)
    if reason is None:
        assert e["led"].quote_payload(bad) == amt
        e["led"].pay_session(bad, amt, sender=e["payer"])
    else:
        with ape.reverts(reason):
            e["led"].quote_payload(bad)
        with ape.reverts(reason):
            e["led"].pay_session(bad, amt, sender=e["payer"])


@pytest.mark.parametrize("wh,minute,disc", [(1, 0, 0), (1_000_000, 1439, 0), (37650, 1140, 0), (37650, 1259, 0),
                                            (5000, 479, 3), (5000, 480, 10**6), (999_999, 1260, MAX_FEN)])
def test_packed_bill_equals_unpacked(deploy_variant, wh, minute, disc):
    """Bills at tier and range boundaries equal those of ChargeLedger.vy (variant F, all fields stored)."""
    a = deploy_variant("F")
    p = deploy_variant("F", packed=True)
    payload, rec, ref = make(77, wh, minute)
    for e in (a, p):
        e["led"].register_session(ref, rec, wh, minute, e["payer"], e["station"], disc, sender=e["op"])
    assert a["led"].quote_payload(payload) == p["led"].quote_payload(payload) == amount(wh, minute, disc)
    s = p["led"].session(ref)
    assert (s.energy_wh, s.start_minute, s.discount) == (wh, minute, disc)


def test_packed_new_range_checks(deploy_variant, project, acc):
    e = deploy_variant("F2", packed=True)
    payload, rec, ref = make(5, WH, MIN)
    with ape.reverts("bad discount"):
        e["led"].register_session(ref, rec, WH, MIN, e["payer"], e["station"], MAX_FEN + 1, sender=e["op"])
    with ape.reverts("bad fee"):
        e["led"].set_tariff(RATES, MAX_FEN + 1, sender=e["owner"])
    with ape.reverts("bad fee"):
        acc[0].deploy(project.ChargeLedgerPacked, e["token"], RATES, MAX_FEN + 1, True, True, False)


def test_packed_access_rules(deploy_variant, acc):
    e = deploy_variant("F2", packed=True)
    payload, ref = register(e, 6)
    with ape.reverts("not payer"):
        e["led"].pay_session(payload, amount(WH, MIN), sender=acc[4])
    with ape.reverts("session exists"):
        register(e, 6)
    p7, rec7, ref7 = make(7, WH, MIN)
    with ape.reverts("not operator"):
        e["led"].register_session(ref7, rec7, WH, MIN, e["payer"], e["station"], 0, sender=acc[4])
    with ape.reverts("unknown session"):
        e["led"].pay_session(p7, amount(WH, MIN), sender=e["payer"])
    with ape.reverts("quote mismatch"):
        e["led"].pay_session(payload, amount(WH, MIN) + 1, sender=e["payer"])
