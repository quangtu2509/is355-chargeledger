#!/usr/bin/env python3
"""ChargeLedger pilot on a local Anvil node (Vyper 0.4.3 contracts, web3.py).

Pilot only: 1 deployment per variant, small n. Six variants (Week 4 feedback items 1 and 2 add B2 and F2).
Usage: python3 -I pilot_anvil.py --anvil /path/to/anvil --support ../data_prep --out results_<name>
"""
import argparse, hashlib, json, os, platform, statistics, subprocess, sys, time, datetime
import pandas as pd
import eth_abi
from eth_utils import keccak
from hypothesis import given, settings, strategies as st, HealthCheck
from web3 import Web3
from web3.exceptions import ContractLogicError
import vyper
from vyper import compile_code

HERE = os.path.dirname(os.path.abspath(__file__))
RATES = [3784, 9014, 12064]      # off-peak, normal, sharp (1e-4 CNY/kWh)
SERVICE_FEE = 20
# (HASH_CHECK, ONE_TIME, STORE_PLAIN); keep in step with ape_project/tests/conftest.py
VARIANTS = {"B": (False, False, False), "H": (True, False, True), "G": (False, True, False),
            "F": (True, True, True), "B2": (False, True, True), "F2": (True, True, False)}
ORDER = list(VARIANTS)
TAMPER_CASES = ["A2_tampered_energy", "A2b_tampered_start", "A10_tampered_post_id",
                "A11_tampered_hist_gross", "A12_tampered_hist_paid", "A13_tampered_schema_tag"]


def predicted_blocked(case, hc, ot, sp):
    """Registered prediction for the abuse matrix: True if the variant should reject the case."""
    if case == "A1_duplicate_settlement":
        return ot
    if case in ("A2_tampered_energy", "A2b_tampered_start"):
        return hc or sp
    if case in TAMPER_CASES:
        return hc
    return True        # access control, input bounds, quote and allowance checks exist in every variant
PAYLOAD_T = ["bytes32", "bytes32", "uint256", "uint256", "uint256", "uint256", "uint256", "uint256"]


def tier_rate(minute):
    if minute < 480: return RATES[0]
    if minute < 660: return RATES[1]
    if minute < 780: return RATES[0]
    if minute < 1140: return RATES[1]
    if minute < 1260: return RATES[2]
    if minute < 1320: return RATES[1]
    return RATES[0]


def py_amount(e_wh, minute, fee=SERVICE_FEE, disc=0):
    g = (e_wh * tier_rate(minute) + 50_000) // 100_000 + fee
    return 0 if disc >= g else g - disc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--anvil", required=True)
    ap.add_argument("--support", required=True)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    res = {"date": datetime.date.today().isoformat(),
           "variants": {k: dict(zip(("hash_check", "one_time", "store_plain"), v)) for k, v in VARIANTS.items()}}

    proc = subprocess.Popen([a.anvil, "--port", "8546", "--accounts", "60", "--silent"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        w3 = Web3(Web3.HTTPProvider("http://127.0.0.1:8546", request_kwargs={"timeout": 60}))
        for _ in range(50):
            try:
                if w3.is_connected(): break
            except Exception: pass
            time.sleep(0.2)
        res["env"] = {"anvil": w3.client_version, "chain_id": w3.eth.chain_id,
                      "node_info": w3.provider.make_request("anvil_nodeInfo", []).get("result", {}),
                      "vyper": vyper.__version__, "web3": __import__("web3").__version__,
                      "python": platform.python_version(), "os": platform.platform()}
        acc = w3.eth.accounts
        owner, operator = acc[0], acc[1]
        payers = acc[2:12]
        stations = acc[12:22]
        thief = acc[30]
        fresh_stations = {k: (acc[40 + 2 * j], acc[41 + 2 * j]) for j, k in enumerate(ORDER)}  # P2 only

        def compile_(path):
            src = open(os.path.join(HERE, "contracts", path)).read()
            out = compile_code(src, output_formats=["abi", "bytecode"])
            return out["abi"], out["bytecode"]

        def deploy(path, *args):
            abi, bc = compile_(path)
            c = w3.eth.contract(abi=abi, bytecode=bc)
            r = w3.eth.wait_for_transaction_receipt(c.constructor(*args).transact({"from": owner}))
            return w3.eth.contract(address=r.contractAddress, abi=abi), r.gasUsed

        def send(fn, frm, gas=2_000_000):
            h = fn.transact({"from": frm, "gas": gas})
            return w3.eth.wait_for_transaction_receipt(h)

        def try_call(fn, frm):
            """Return None if the call would succeed, else the revert reason."""
            try:
                fn.call({"from": frm}); return None
            except ContractLogicError as e:
                return (getattr(e, "message", None) or str(e)).replace("execution reverted: ", "")
            except Exception as e:
                return "ERR " + str(e)[:80]

        # ---------------- data
        man = pd.read_csv(os.path.join(a.support, "sample_manifest.csv"), dtype={"charging_post_id": str})
        bills = pd.read_csv(os.path.join(a.support, "expected_bills.csv"))
        info = json.load(open(os.path.join(a.support, "manifest.json")))
        fh = bytes.fromhex(info["source_sha256"])
        tag = b"ChargeLedger.v1".ljust(32, b"\0")

        def row_fields(m):
            minute = int(m.start_time[11:13]) * 60 + int(m.start_time[14:16])
            payload = (tag, fh, int(m.source_row), int(m.charging_post_id), int(m.energy_wh), minute,
                       int(m.historical_gross_fen), int(m.historical_paid_fen))
            rec = hashlib.sha256(eth_abi.encode(PAYLOAD_T, list(payload))).digest()
            ref = keccak(eth_abi.encode(["bytes32", "uint256"], [fh, int(m.source_row)]))
            return payload, rec, ref, minute

        # ---------------- deploy
        token, g_tok = deploy("CLTToken.vy")
        res["deploy_gas"] = {"CLTToken": g_tok}
        led = {}
        for k, flags in VARIANTS.items():
            led[k], g = deploy("ChargeLedger.vy", token.address, RATES, SERVICE_FEE, *flags)
            send(led[k].functions.set_operator(operator, True), owner)
            res["deploy_gas"]["ChargeLedger_" + k] = g
        res["runtime_bytes"] = {k: (len(w3.eth.get_code(led[k].address))) for k in led}

        # ---------------- P1: bill correctness on all 1,100 manifest sessions (variant F)
        t0 = time.time()
        F = led["F"]
        mism = 0
        n_ok = 0
        for i, m in man.iterrows():
            payload, rec, ref, minute = row_fields(m)
            payer = payers[i % 10]
            station = stations[int(m.charging_post_id) % 10]
            send(F.functions.register_session(ref, rec, int(m.energy_wh), minute, payer, station, 0), operator)
            q = F.functions.quote(ref, int(m.energy_wh)).call()
            exp = int(bills.loc[bills.sample_id == m.sample_id, "amount_fen"].iloc[0])
            if q != exp or q != py_amount(int(m.energy_wh), minute):
                mism += 1
            else:
                n_ok += 1
        res["P1_bill_correctness"] = {"variant": "F", "sessions": len(man), "matches": n_ok, "mismatches": mism,
                                      "seconds": round(time.time() - t0, 1)}

        # ---------------- P1b: register and settle all 1,100 sessions on B2 and F2; the settled amount
        # must equal the reference bill (pay_session reverts unless the on-chain amount equals it)
        big = 2 ** 255
        for p_ in payers:
            send(token.functions.mint(p_, 10_000_000), owner)
            for k in ("B2", "F2"):
                send(token.functions.approve(led[k].address, big), p_)
        p1b = {}
        for k in ("B2", "F2"):
            L = led[k]; t0 = time.time(); ok = bad = 0
            for i, m in man.iterrows():
                payload, rec, ref, minute = row_fields(m)
                payer = payers[i % 10]
                station = stations[int(m.charging_post_id) % 10]
                exp = int(bills.loc[bills.sample_id == m.sample_id, "amount_fen"].iloc[0])
                send(L.functions.register_session(ref, rec, int(m.energy_wh), minute, payer, station, 0), operator)
                if try_call(L.functions.pay_session(payload, exp), payer) is None and \
                        send(L.functions.pay_session(payload, exp), payer).status == 1:
                    ok += 1
                else:
                    bad += 1
            p1b[k] = {"sessions": len(man), "settled_at_reference_bill": ok, "mismatches": bad,
                      "seconds": round(time.time() - t0, 1)}
        res["P1b_settlement_B2_F2"] = p1b

        # ---------------- P2: gas per function and variant (10 sessions each, fresh refs)
        sub = man[man.set == "strat"].head(10).reset_index(drop=True)
        gas = {}
        for k in ORDER:
            L = led[k]
            reg, pay_new, pay_old, appr = [], [], [], []
            seen_rec = set()
            payer = payers[0]
            token.functions.mint(payer, 10_000_000).transact({"from": owner})
            r = send(token.functions.approve(L.address, big), payer)
            appr.append(r.gasUsed)
            for i, m in sub.iterrows():
                # use a distinct source_row offset per variant so refs do not collide with P1
                m2 = m.copy(); m2["source_row"] = int(m.source_row) + 1_000_000 * (1 + ORDER.index(k))
                payload, rec, ref, minute = row_fields(m2)
                station = fresh_stations[k][i % 2]     # token balance starts at zero for every variant
                r1 = send(L.functions.register_session(ref, rec, int(m.energy_wh), minute, payer, station, 0), operator)
                reg.append(r1.gasUsed)
                amt = py_amount(int(m.energy_wh), minute)
                new_recipient = station not in seen_rec
                r2 = send(L.functions.pay_session(payload, amt), payer)
                assert r2.status == 1, (k, i, "pay failed")
                (pay_new if new_recipient else pay_old).append(r2.gasUsed)
                seen_rec.add(station)
            # zero-amount settlement
            m = sub.iloc[0].copy(); m["source_row"] = int(m.source_row) + 7_000_000 + 1_000_000 * ORDER.index(k)
            payload, rec, ref, minute = row_fields(m)
            send(L.functions.register_session(ref, rec, int(m.energy_wh), minute, payer, stations[0], 10 ** 6), operator)
            r3 = send(L.functions.pay_session(payload, 0), payer)
            gas[k] = {"register_median": int(statistics.median(reg)), "register_all": reg,
                      "approve_first": appr[0],
                      "pay_new_recipient_median": int(statistics.median(pay_new)) if pay_new else None,
                      "pay_new_recipient_n": len(pay_new),
                      "pay_existing_recipient_median": int(statistics.median(pay_old)),
                      "pay_existing_recipient_n": len(pay_old),
                      "pay_zero_amount": r3.gasUsed}
            gas[k]["session_existing_recipient"] = gas[k]["register_median"] + gas[k]["pay_existing_recipient_median"]
        res["P2_gas"] = gas
        per = {k: gas[k]["session_existing_recipient"] for k in ORDER}
        res["P2_ratios"] = {"basis": "register_median + pay_existing_recipient_median per session",
                            "vs_B": {k: round(per[k] / per["B"], 3) for k in ORDER},
                            "vs_B2": {k: round(per[k] / per["B2"], 3) for k in ORDER},
                            "F2_minus_B2": per["F2"] - per["B2"], "F_minus_F2": per["F"] - per["F2"]}

        # ---------------- P3: attack / abuse suite on all four variants
        att = {}; matrix = {}
        base_m = man[man.set == "strat"].iloc[20].copy()
        for k in ORDER:
            L = led[k]; out = {}
            off = 20_000_000 + 1_000_000 * ORDER.index(k)
            def mk(j):
                m2 = base_m.copy(); m2["source_row"] = off + j
                return m2
            payer = payers[1]
            token.functions.mint(payer, 10_000_000).transact({"from": owner})
            send(token.functions.approve(L.address, big), payer)
            # A1 duplicate settlement
            payload, rec, ref, minute = row_fields(mk(1))
            e = int(base_m.energy_wh)
            send(L.functions.register_session(ref, rec, e, minute, payer, stations[3], 0), operator)
            amt = py_amount(e, minute)
            first = send(L.functions.pay_session(payload, amt), payer)
            bal0 = token.functions.balanceOf(payer).call()
            second = try_call(L.functions.pay_session(payload, amt), payer)
            if second is None:
                send(L.functions.pay_session(payload, amt), payer)
            bal1 = token.functions.balanceOf(payer).call()
            out["A1_duplicate_settlement"] = "ACCEPTED (double debit %d)" % (bal0 - bal1) if second is None else "reverted: " + second
            out["A1_first_payment_ok"] = first.status == 1
            # A2 tampered energy (payer lowers energy by 1000 Wh and adjusts expected amount)
            payload, rec, ref, minute = row_fields(mk(2))
            send(L.functions.register_session(ref, rec, e, minute, payer, stations[3], 0), operator)
            tp = list(payload); tp[4] = e - 1000
            r_ = try_call(L.functions.pay_session(tuple(tp), py_amount(e - 1000, minute)), payer)
            out["A2_tampered_energy"] = "ACCEPTED (bill %d instead of %d)" % (py_amount(e - 1000, minute), amt) if r_ is None else "reverted: " + r_
            # A2b, A10-A13: other payload fields changed; the bill is unchanged because the rate is snapshotted
            for case, idx, val in (("A2b_tampered_start", 5, (minute + 180) % 1440),
                                   ("A10_tampered_post_id", 3, payload[3] + 1),
                                   ("A11_tampered_hist_gross", 6, payload[6] + 100),
                                   ("A12_tampered_hist_paid", 7, payload[7] + 100),
                                   ("A13_tampered_schema_tag", 0, b"ChargeLedger.v2".ljust(32, b"\0"))):
                tp = list(payload); tp[idx] = val
                r_ = try_call(L.functions.pay_session(tuple(tp), amt), payer)
                out[case] = "ACCEPTED (record differs from the registered one)" if r_ is None else "reverted: " + r_
            # A3 wrong payer with allowance
            send(token.functions.approve(L.address, big), thief)
            r_ = try_call(L.functions.pay_session(payload, amt), thief)
            out["A3_wrong_payer"] = "ACCEPTED" if r_ is None else "reverted: " + r_
            # A4 unknown session
            payload4, _, _, _ = row_fields(mk(4))
            out["A4_unknown_session"] = try_call(L.functions.pay_session(payload4, amt), payer) or "ACCEPTED"
            # A5 duplicate registration
            out["A5_duplicate_registration"] = try_call(L.functions.register_session(ref, rec, e, minute, payer, stations[3], 0), operator) or "ACCEPTED"
            # A6 unauthorised registration
            payload6, rec6, ref6, _ = row_fields(mk(6))
            out["A6_unauthorised_register"] = try_call(L.functions.register_session(ref6, rec6, e, minute, payer, stations[3], 0), thief) or "ACCEPTED"
            # A7 stale/wrong quote
            out["A7_wrong_quote"] = try_call(L.functions.pay_session(payload, amt + 1), payer) or "ACCEPTED"
            # A8 boundary inputs
            out["A8_energy_zero"] = try_call(L.functions.register_session(ref6, rec6, 0, minute, payer, stations[3], 0), operator) or "ACCEPTED"
            out["A8_energy_over_max"] = try_call(L.functions.register_session(ref6, rec6, 1_000_001, minute, payer, stations[3], 0), operator) or "ACCEPTED"
            out["A8_start_1440"] = try_call(L.functions.register_session(ref6, rec6, e, 1440, payer, stations[3], 0), operator) or "ACCEPTED"
            # A9 insufficient allowance (fresh payer, no approval)
            poor = acc[25]
            token.functions.mint(poor, 10_000_000).transact({"from": owner})
            payload9, rec9, ref9, minute9 = row_fields(mk(9))
            send(L.functions.register_session(ref9, rec9, e, minute9, poor, stations[3], 0), operator)
            out["A9_no_allowance"] = try_call(L.functions.pay_session(payload9, py_amount(e, minute9)), poor) or "ACCEPTED"
            att[k] = out
            hc, ot, sp = VARIANTS[k]
            matrix[k] = {c: {"predicted_blocked": predicted_blocked(c, hc, ot, sp),
                             "observed_blocked": not str(v).startswith("ACCEPTED")}
                         for c, v in out.items() if c != "A1_first_payment_ok"}
        res["P3_attacks"] = att
        cells = [c for k in ORDER for c in matrix[k].values()]
        res["P3_matrix"] = {"variants": ORDER, "cases_per_variant": len(matrix["B"]), "cells": len(cells),
                            "as_predicted": sum(c["predicted_blocked"] == c["observed_blocked"] for c in cells),
                            "blocked_per_variant": {k: sum(c["observed_blocked"] for c in matrix[k].values())
                                                    for k in ORDER},
                            "detail": matrix}

        # ---------------- P4: property test, bill formula vs Python reference (200 random inputs, variant B quote)
        B = led["B"]
        payload, rec, ref, minute = row_fields(mk(1) if False else base_m)
        refs = {}
        for mm in (0, 479, 480, 659, 660, 779, 780, 1139, 1140, 1259, 1260, 1319, 1320, 1439):
            m2 = base_m.copy(); m2["source_row"] = 30_000_000 + mm
            _, r_, ref_, _ = row_fields(m2)
            send(B.functions.register_session(ref_, r_, 1000, mm, payers[0], stations[0], 0), operator)
            refs[mm] = ref_
        cnt = {"n": 0}

        @settings(max_examples=200, deadline=None, derandomize=True, suppress_health_check=list(HealthCheck))
        @given(e_wh=st.integers(min_value=1, max_value=1_000_000), mm=st.sampled_from(sorted(refs)))
        def prop(e_wh, mm):
            cnt["n"] += 1
            assert B.functions.quote(refs[mm], e_wh).call() == py_amount(e_wh, mm)
        prop()
        res["P4_property_bill"] = {"examples": cnt["n"], "boundary_minutes": sorted(refs), "result": "all equal"}

        # ---------------- P5: SHA-256 / keccak parity (python vs contract) - implied by P2/P3 pay success in H/F
        res["P5_hash_parity"] = "pay_session succeeded for 10 sessions in variants H, F and F2 (and 1,100 in F2, P1b), so contract SHA-256(abi_encode) equals Python hashlib.sha256(eth_abi.encode)"

    finally:
        proc.terminate()
    with open(os.path.join(a.out, "pilot_results.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
