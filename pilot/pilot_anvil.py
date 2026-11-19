#!/usr/bin/env python3
"""ChargeLedger Week 4 pilot on a local Anvil node (Vyper 0.4.3 contracts, web3.py).

Pilot only: 1 deployment per variant, small n. Results are written to results/pilot_results.json.
Usage: python3 -I pilot_anvil.py --anvil /path/to/anvil --support /path/to/chargeledger_support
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
VARIANTS = {"B": (False, False), "H": (True, False), "G": (False, True), "F": (True, True)}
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
    res = {"date": datetime.date.today().isoformat()}

    proc = subprocess.Popen([a.anvil, "--port", "8546", "--accounts", "40", "--silent"],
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
                return str(e).replace("execution reverted: ", "")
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
        for k, (hc, ot) in VARIANTS.items():
            led[k], g = deploy("ChargeLedger.vy", token.address, RATES, SERVICE_FEE, hc, ot)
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
        res["P1_bill_correctness"] = {"sessions": len(man), "matches": n_ok, "mismatches": mism,
                                      "seconds": round(time.time() - t0, 1)}

        # ---------------- P2: gas per function and variant (10 sessions each, fresh refs)
        sub = man[man.set == "strat"].head(10).reset_index(drop=True)
        gas = {}
        big = 2 ** 255
        for k in ["B", "H", "G", "F"]:
            L = led[k]
            reg, pay_new, pay_old, appr = [], [], [], []
            seen_rec = set()
            payer = payers[0]
            token.functions.mint(payer, 10_000_000).transact({"from": owner})
            r = send(token.functions.approve(L.address, big), payer)
            appr.append(r.gasUsed)
            for i, m in sub.iterrows():
                # use a distinct source_row offset per variant so refs do not collide with P1
                m2 = m.copy(); m2["source_row"] = int(m.source_row) + 1_000_000 * (1 + "BHGF".index(k))
                payload, rec, ref, minute = row_fields(m2)
                station = stations[i % 2]
                r1 = send(L.functions.register_session(ref, rec, int(m.energy_wh), minute, payer, station, 0), operator)
                reg.append(r1.gasUsed)
                amt = py_amount(int(m.energy_wh), minute)
                new_recipient = station not in seen_rec
                r2 = send(L.functions.pay_session(payload, amt), payer)
                assert r2.status == 1, (k, i, "pay failed")
                (pay_new if new_recipient else pay_old).append(r2.gasUsed)
                seen_rec.add(station)
            # zero-amount settlement
            m = sub.iloc[0].copy(); m["source_row"] = int(m.source_row) + 7_000_000 + 1_000_000 * "BHGF".index(k)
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
        res["P2_gas"] = gas

        # ---------------- P3: attack / abuse suite on all four variants
        att = {}
        base_m = man[man.set == "strat"].iloc[20].copy()
        for k in ["B", "H", "G", "F"]:
            L = led[k]; out = {}
            off = 20_000_000 + 1_000_000 * "BHGF".index(k)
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
            out["A1_duplicate_settlement"] = {"first_ok": first.status == 1, "second_attempt": "ACCEPTED (double debit %d)" % (bal0 - bal1) if second is None else "reverted: " + second}
            # A2 tampered energy (payer lowers energy by 1000 Wh and adjusts expected amount)
            payload, rec, ref, minute = row_fields(mk(2))
            send(L.functions.register_session(ref, rec, e, minute, payer, stations[3], 0), operator)
            tp = list(payload); tp[4] = e - 1000
            r_ = try_call(L.functions.pay_session(tuple(tp), py_amount(e - 1000, minute)), payer)
            out["A2_tampered_energy"] = "ACCEPTED (bill %d instead of %d)" % (py_amount(e - 1000, minute), amt) if r_ is None else "reverted: " + r_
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
        res["P3_attacks"] = att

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
        res["P5_hash_parity"] = "pay_session succeeded for 10 sessions in variants H and F, so contract SHA-256(abi_encode) equals Python hashlib.sha256(eth_abi.encode)"

    finally:
        proc.terminate()
    with open(os.path.join(a.out, "pilot_results.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
