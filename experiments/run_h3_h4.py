#!/usr/bin/env python3
"""Registered runs for H3 and H4 after Week 4 feedback items 1-2 (variants B2 and F2 added).

Scenarios (Week 4 report, Table 1 and Table 4; changes in results/DEVIATIONS.md):
  T1-03  duplicate and tampered payments: 7 attack classes x 200 attempts (G3 mutator, seeds 7001-7007)
         on variants B, B2, F, F2; each attempt on a freshly registered real session
  T2-01  ablation: 16-case abuse matrix + 1,000 stratified sessions registered and paid, on all six variants
  T5-01  gas per function x variant x state size (0 / 100 / 1,000 stored sessions) x recipient state

Each scenario starts its own Anvil node, so they can run in parallel:
  python3 -I run_h3_h4.py --scenario T2-01 --anvil "$(which anvil)" --port 8550 --support ../data_prep \
          --out ../results --commit <git commit of the code>
Raw files: results/raw/<scenario>_*.csv (one row per call or attempt; every attempt is written).
Run metadata (versions, source hashes, wall time): results/logs/<scenario>_meta.json.
"""
import argparse, datetime, hashlib, json, os, platform, random, subprocess, sys, time
import pandas as pd
import eth_abi
from eth_utils import keccak, to_checksum_address
from web3 import Web3
from web3.exceptions import ContractLogicError
import vyper
from vyper import compile_code

HERE = os.path.dirname(os.path.abspath(__file__))
CONTRACTS = os.path.join(HERE, "..", "pilot", "contracts")
RATES = [3784, 9014, 12064]
SERVICE_FEE = 20
MAX_WH = 1_000_000
# (HASH_CHECK, ONE_TIME, STORE_PLAIN); keep in step with ape_project/tests/conftest.py
VARIANTS = {"B": (False, False, False), "H": (True, False, True), "G": (False, True, False),
            "F": (True, True, True), "B2": (False, True, True), "F2": (True, True, False)}
PAYLOAD_T = ["bytes32", "bytes32", "uint256", "uint256", "uint256", "uint256", "uint256", "uint256"]
TAG = b"ChargeLedger.v1".ljust(32, b"\0")
# Week 4 gas estimates (report Section 2.5); registered only for B and F
ESTIMATE = {("B", "register_session", "new"): 123_400, ("F", "register_session", "new"): 189_700,
            ("B", "pay_session", "overwrite"): 57_768, ("F", "pay_session", "overwrite"): 86_468,
            ("B", "pay_session", "new"): 57_768 + 17_100, ("F", "pay_session", "new"): 86_468 + 17_100}
ATTACK_CLASSES = ["duplicate", "energy", "start", "post_id", "hist_gross", "hist_paid", "schema_tag"]
FIELD_INDEX = {"energy": 4, "start": 5, "post_id": 3, "hist_gross": 6, "hist_paid": 7, "schema_tag": 0}


def tier_rate(minute):
    for lim, k in ((480, 0), (660, 1), (780, 0), (1140, 1), (1260, 2), (1320, 1)):
        if minute < lim:
            return RATES[k]
    return RATES[0]


def py_amount(e_wh, minute, disc=0):
    g = (e_wh * tier_rate(minute) + 50_000) // 100_000 + SERVICE_FEE
    return 0 if disc >= g else g - disc


def sha256_file(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


class Chain:
    def __init__(self, anvil, port, accounts, hardfork=""):
        extra = ["--hardfork", hardfork] if hardfork else []      # empty: the node's default (the registered runs)
        # deploy gas limit: 5M in the registered runs; a later gas schedule (Amsterdam: ledger deploy 8.8M gas) needs
        # more. 16M stays under the 16,777,216 per-transaction cap; the limit does not change the gas used.
        self.deploy_gas = 16_000_000 if hardfork else 5_000_000
        self.proc = subprocess.Popen([anvil, "--port", str(port), "--accounts", str(accounts), "--silent"] + extra,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.w3 = Web3(Web3.HTTPProvider(f"http://127.0.0.1:{port}", request_kwargs={"timeout": 60}))
        for _ in range(100):
            try:
                if self.w3.is_connected():
                    break
            except Exception:
                pass
            time.sleep(0.2)
        self.acc = self.w3.eth.accounts
        self.owner, self.operator = self.acc[0], self.acc[1]
        self.payers = self.acc[2:12]
        self.stations = self.acc[12:22]
        self.thief, self.poor = self.acc[30], self.acc[31]
        self.art = {}
        for name in ("CLTToken.vy", "ChargeLedger.vy"):
            out = compile_code(open(os.path.join(CONTRACTS, name)).read(), output_formats=["abi", "bytecode"])
            self.art[name] = (out["abi"], out["bytecode"])

    def close(self):
        self.proc.terminate()

    def send(self, fn, frm, gas=2_000_000):
        h = fn.transact({"from": frm, "gas": gas})
        try:
            return self.w3.eth.get_transaction_receipt(h)   # Anvil automines: receipt normally exists on return
        except Exception:
            return self.w3.eth.wait_for_transaction_receipt(h, timeout=60, poll_latency=0.01)

    def deploy(self, name, *args):
        abi, bc = self.art[name]
        r = self.send(self.w3.eth.contract(abi=abi, bytecode=bc).constructor(*args), self.owner, gas=self.deploy_gas)
        assert r.status == 1 and r.contractAddress, f"deployment of {name} failed (gas used {r.gasUsed})"
        return self.w3.eth.contract(address=r.contractAddress, abi=abi), r.gasUsed

    def try_call(self, fn, frm):
        """None if the call would succeed, else the revert reason."""
        try:
            fn.call({"from": frm})
            return None
        except ContractLogicError as e:
            return (getattr(e, "message", None) or str(e)).replace("execution reverted: ", "")

    def fresh_pair(self, variant, payers):
        """Fresh token and ledger for one variant; payers funded and approved."""
        token, _ = self.deploy("CLTToken.vy")
        led, dgas = self.deploy("ChargeLedger.vy", token.address, RATES, SERVICE_FEE, *VARIANTS[variant])
        self.send(led.functions.set_operator(self.operator, True), self.owner)
        for p in payers:
            self.send(token.functions.mint(p, 100_000_000), self.owner)
            self.send(token.functions.approve(led.address, 2 ** 255), p)
        return token, led, dgas


def load_data(support):
    man = pd.read_csv(os.path.join(support, "sample_manifest.csv"), dtype={"charging_post_id": str})
    bills = pd.read_csv(os.path.join(support, "expected_bills.csv"))
    man = man.merge(bills[["sample_id", "amount_fen"]], on="sample_id", how="left", validate="1:1")
    info = json.load(open(os.path.join(support, "manifest.json")))
    return man, bytes.fromhex(info["source_sha256"])


def row_fields(m, fh):
    minute = int(m.start_time[11:13]) * 60 + int(m.start_time[14:16])
    payload = (TAG, fh, int(m.source_row), int(m.charging_post_id), int(m.energy_wh), minute,
               int(m.historical_gross_fen), int(m.historical_paid_fen))
    return payload, minute


def rec_ref(payload):
    rec = hashlib.sha256(eth_abi.encode(PAYLOAD_T, list(payload))).digest()
    ref = keccak(eth_abi.encode(["bytes32", "uint256"], [payload[1], payload[2]]))
    return rec, ref


# ------------------------------------------------------------------ T1-03
def mutate(cls, payload, rng, post_ids):
    """G3 mutator: change one field of P that does not change ref. Returns (new payload, original, mutated)."""
    p = list(payload)
    i = FIELD_INDEX[cls]
    old = p[i]
    if cls == "energy":
        while True:
            d = rng.choice([1, -1, 1000, -1000, rng.randint(1, 10_000), -rng.randint(1, 10_000)])
            if 0 < old + d <= MAX_WH:
                break
        new = old + d
    elif cls == "start":
        new = rng.choice([m for m in range(1440) if m != old])
    elif cls == "post_id":
        new = rng.choice([x for x in post_ids if x != old])
    elif cls in ("hist_gross", "hist_paid"):
        d = rng.randint(1, 10_000)
        new = old + d if (old < d or rng.random() < 0.5) else old - d
    else:                                                   # schema_tag
        new = bytes(rng.getrandbits(8) for _ in range(32))
    p[i] = new
    return tuple(p), old.hex() if isinstance(old, bytes) else old, new.hex() if isinstance(new, bytes) else new


def run_t1_03(ch, man, fh, meta, common, variants, n_attempts):
    rows = []
    post_ids = sorted({int(x) for x in man.charging_post_id})
    payer = ch.payers[0]
    for ci, cls in enumerate(ATTACK_CLASSES):
        seed = 7001 + ci
        rng = random.Random(seed)
        picks = rng.sample(range(len(man)), n_attempts)
        plan = []                                           # same sessions and mutations for every variant
        for j in picks:
            m = man.iloc[j]
            payload, minute = row_fields(m, fh)
            if cls == "duplicate":
                plan.append((m, payload, minute, payload, "", ""))
            else:
                bad, old, new = mutate(cls, payload, rng, post_ids)
                plan.append((m, payload, minute, bad, old, new))
        for v in variants:
            token, led, _ = ch.fresh_pair(v, [payer])
            t0 = time.time()
            for a, (m, payload, minute, bad, old, new) in enumerate(plan):
                rec, ref = rec_ref(payload)
                station = ch.stations[int(m.charging_post_id) % 10]
                ch.send(led.functions.register_session(ref, rec, int(m.energy_wh), minute, payer, station, 0),
                        ch.operator)
                honest = py_amount(int(m.energy_wh), minute)
                if cls == "duplicate":
                    r = ch.send(led.functions.pay_session(payload, honest), payer)
                    assert r.status == 1, ("honest payment failed", v, m.sample_id)
                # attacker computes the amount the contract will charge: payload energy x registered rate
                submitted = py_amount(bad[4], minute)
                qp = ch.try_call(led.functions.quote_payload(bad), payer)
                reason = ch.try_call(led.functions.pay_session(bad, submitted), payer)
                debit = 0
                if reason is None:
                    b0 = token.functions.balanceOf(payer).call()
                    r = ch.send(led.functions.pay_session(bad, submitted), payer)
                    accepted = int(r.status == 1)
                    debit = b0 - token.functions.balanceOf(payer).call()
                    if not accepted:
                        reason = "tx failed"
                else:
                    accepted = 0
                rows.append(dict(scenario_id="T1-03", variant=v, attack_class=cls, seed=seed, attempt=a + 1,
                                 sample_id=m.sample_id, source_row=int(m.source_row), field=cls,
                                 original=old, mutated=new, honest_amount=honest, submitted_amount=submitted,
                                 accepted=accepted, revert_reason=reason or "", payer_debit=debit,
                                 quote_payload_reverted=int(qp is not None), **common))
            meta.setdefault("seconds", {})[f"{v}/{cls}"] = round(time.time() - t0, 1)
            print(f"T1-03 {v:2s} {cls:10s} accepted {sum(r['accepted'] for r in rows if r['variant'] == v and r['attack_class'] == cls)}/{n_attempts}", flush=True)
    return {"T1-03_attempts.csv": pd.DataFrame(rows)}


# ------------------------------------------------------------------ T2-01
def predicted_blocked(case, hc, ot, sp):
    if case == "A1_duplicate_settlement":
        return ot
    if case in ("A2_tampered_energy", "A2b_tampered_start"):
        return hc or sp
    if case.startswith(("A10", "A11", "A12", "A13")):
        return hc
    return True


def abuse_matrix(ch, v, man, fh):
    """16 cases on one fresh deployment; uses replay100 rows, which the gas part does not touch."""
    rep = man[man.set == "replay100"].reset_index(drop=True)
    payer = ch.payers[1]
    token, led, _ = ch.fresh_pair(v, [payer, ch.thief])
    ch.send(token.functions.mint(ch.poor, 10_000_000), ch.owner)
    station = ch.stations[3]
    out = {}

    def reg(j, who=payer):
        payload, minute = row_fields(rep.iloc[j], fh)
        rec, ref = rec_ref(payload)
        ch.send(led.functions.register_session(ref, rec, payload[4], minute, who, station, 0), ch.operator)
        return payload, rec, ref, minute

    payload, rec, ref, minute = reg(1)
    e = payload[4]; amt = py_amount(e, minute)
    ch.send(led.functions.pay_session(payload, amt), payer)
    r = ch.try_call(led.functions.pay_session(payload, amt), payer)
    out["A1_duplicate_settlement"] = r
    payload, rec, ref, minute = reg(2)
    e = payload[4]; amt = py_amount(e, minute)
    for case, idx, val in (("A2_tampered_energy", 4, e - 1000), ("A2b_tampered_start", 5, (minute + 180) % 1440),
                           ("A10_tampered_post_id", 3, payload[3] + 1), ("A11_tampered_hist_gross", 6, payload[6] + 100),
                           ("A12_tampered_hist_paid", 7, payload[7] + 100),
                           ("A13_tampered_schema_tag", 0, b"ChargeLedger.v2".ljust(32, b"\0"))):
        tp = list(payload); tp[idx] = val
        out[case] = ch.try_call(led.functions.pay_session(tuple(tp), py_amount(tp[4], minute)), payer)
    out["A3_wrong_payer"] = ch.try_call(led.functions.pay_session(payload, amt), ch.thief)
    p4, _ = row_fields(rep.iloc[4], fh)
    out["A4_unknown_session"] = ch.try_call(led.functions.pay_session(p4, amt), payer)
    out["A5_duplicate_registration"] = ch.try_call(
        led.functions.register_session(ref, rec, e, minute, payer, station, 0), ch.operator)
    p6, m6 = row_fields(rep.iloc[6], fh); rec6, ref6 = rec_ref(p6)
    out["A6_unauthorised_register"] = ch.try_call(
        led.functions.register_session(ref6, rec6, p6[4], m6, payer, station, 0), ch.thief)
    out["A7_wrong_quote"] = ch.try_call(led.functions.pay_session(payload, amt + 1), payer)
    out["A8_energy_zero"] = ch.try_call(led.functions.register_session(ref6, rec6, 0, m6, payer, station, 0), ch.operator)
    out["A8_energy_over_max"] = ch.try_call(
        led.functions.register_session(ref6, rec6, MAX_WH + 1, m6, payer, station, 0), ch.operator)
    out["A8_start_1440"] = ch.try_call(led.functions.register_session(ref6, rec6, p6[4], 1440, payer, station, 0), ch.operator)
    p9, _, _, m9 = reg(9, ch.poor)
    out["A9_no_allowance"] = ch.try_call(led.functions.pay_session(p9, py_amount(p9[4], m9)), ch.poor)
    hc, ot, sp = VARIANTS[v]
    return [dict(variant=v, case=c, predicted_blocked=int(predicted_blocked(c, hc, ot, sp)),
                 observed_blocked=int(r is not None), outcome=("reverted: " + r) if r is not None else "ACCEPTED")
            for c, r in out.items()]


def run_t2_01(ch, man, fh, meta, common, variants):
    strat = man[man.set == "strat"].reset_index(drop=True)
    gas_rows, mat_rows = [], []
    for v in variants:
        mat_rows += [dict(scenario_id="T2-01", **r, **common) for r in abuse_matrix(ch, v, man, fh)]
        token, led, dgas = ch.fresh_pair(v, ch.payers)
        meta.setdefault("deploy_gas", {})[v] = dgas
        meta.setdefault("runtime_bytes", {})[v] = len(ch.w3.eth.get_code(led.address))
        t0 = time.time()
        for i, m in strat.iterrows():
            payload, minute = row_fields(m, fh)
            rec, ref = rec_ref(payload)
            payer = ch.payers[i % 10]
            station = ch.stations[int(m.charging_post_id) % 10]
            r1 = ch.send(led.functions.register_session(ref, rec, payload[4], minute, payer, station, 0), ch.operator)
            exp = int(m.amount_fen)
            state = "new" if token.functions.balanceOf(station).call() == 0 else "overwrite"
            b0 = token.functions.balanceOf(payer).call()
            r2 = ch.send(led.functions.pay_session(payload, exp), payer)
            debit = b0 - token.functions.balanceOf(payer).call()
            ok = int(r1.status == 1 and r2.status == 1 and debit == exp)
            base = dict(scenario_id="T2-01", contract=v, input_size=1, network="anvil", sample_id=m.sample_id,
                        energy_wh=payload[4], start_minute=minute, reference_bill=exp, bill_ok=ok, **common)
            gas_rows.append(dict(base, function="register_session", state="new", gas_used=r1.gasUsed,
                                 estimated_gas=ESTIMATE.get((v, "register_session", "new"), "")))
            gas_rows.append(dict(base, function="pay_session", state=state, gas_used=r2.gasUsed,
                                 estimated_gas=ESTIMATE.get((v, "pay_session", state), "")))
        meta.setdefault("seconds", {})[v] = round(time.time() - t0, 1)
        n_ok = sum(r["bill_ok"] for r in gas_rows if r["contract"] == v and r["function"] == "pay_session")
        print(f"T2-01 {v:2s} sessions settled at the reference bill {n_ok}/{len(strat)}", flush=True)
    return {"T2-01_gas.csv": pd.DataFrame(gas_rows), "T2-01_matrix.csv": pd.DataFrame(mat_rows)}


# ------------------------------------------------------------------ T5-01
def run_t5_01(ch, man, fh, meta, common, variants, n_calls, sizes):
    strat = man[man.set == "strat"].reset_index(drop=True)          # seeding rows
    rep = man[man.set == "replay100"].reset_index(drop=True)        # measurement rows (different energies, starts)
    assert len(rep) >= 2 * n_calls * len(sizes)
    payer = ch.payers[0]
    rows = []
    for v in variants:
        token, led, _ = ch.fresh_pair(v, [payer])
        known = ch.stations[0]
        ch.send(token.functions.mint(known, 1), ch.owner)              # the known recipient already holds tokens
        stored, seed_i, meas_i = 0, 0, 0
        for size in sizes:
            while stored < size:                                     # seed the state with registered sessions
                m = strat.iloc[seed_i]; seed_i += 1
                payload, minute = row_fields(m, fh); rec, ref = rec_ref(payload)
                ch.send(led.functions.register_session(ref, rec, payload[4], minute, ch.payers[1], known, 0), ch.operator)
                stored += 1
            for k in range(2 * n_calls):
                m = rep.iloc[meas_i]; meas_i += 1
                payload, minute = row_fields(m, fh); rec, ref = rec_ref(payload)
                if k < n_calls:
                    recipient, state = to_checksum_address(keccak(f"{v}-{size}-{k}".encode())[:20]), "new"
                else:
                    recipient, state = known, "overwrite"
                r1 = ch.send(led.functions.register_session(ref, rec, payload[4], minute, payer, recipient, 0), ch.operator)
                r2 = ch.send(led.functions.pay_session(payload, py_amount(payload[4], minute)), payer)
                assert r1.status == 1 and r2.status == 1, (v, size, k)
                base = dict(scenario_id="T5-01", contract=v, input_size=1, stored_sessions=size, network="anvil",
                            sample_id=m.sample_id, **common)
                rows.append(dict(base, function="register_session", state="new", gas_used=r1.gasUsed,
                                 estimated_gas=ESTIMATE.get((v, "register_session", "new"), "")))
                rows.append(dict(base, function="pay_session", state=state, gas_used=r2.gasUsed,
                                 estimated_gas=ESTIMATE.get((v, "pay_session", state), "")))
            print(f"T5-01 {v:2s} size {size:5d} done", flush=True)
    return {"T5-01_gas.csv": pd.DataFrame(rows)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True, choices=["T1-03", "T2-01", "T5-01"])
    ap.add_argument("--anvil", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--support", required=True)
    ap.add_argument("--out", required=True, help="results folder; files go to raw/ and logs/")
    ap.add_argument("--commit", required=True, help="git commit of the code, as recorded in every raw row")
    ap.add_argument("--attempts", type=int, default=200)
    ap.add_argument("--calls", type=int, default=10)
    ap.add_argument("--smoke", action="store_true", help="tiny run to test the script; never use for results")
    ap.add_argument("--hardfork", default="", help="supplementary runs only (e.g. amsterdam): passed to Anvil; "
                    "raw and meta file names get the suffix _<hardfork>, so the registered files are never overwritten")
    a = ap.parse_args()
    for sub in ("raw", "logs"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)
    man, fh = load_data(a.support)
    sizes = [0, 100, 1000]
    if a.smoke:
        man = pd.concat([man[man.set == "replay100"], man[man.set == "strat"].head(20)])
        a.attempts, a.calls, sizes = 3, 2, [0, 5]
    run_date = datetime.date.today().isoformat()
    common = dict(git_commit=a.commit, run_date=run_date)
    meta = {"scenario": a.scenario, "run_date": run_date, "git_commit": a.commit,
            "command": " ".join(sys.argv), "python": platform.python_version(), "os": platform.platform(),
            "vyper": vyper.__version__, "web3": __import__("web3").__version__,
            "source_sha256": {f: sha256_file(os.path.join(CONTRACTS, f)) for f in ("ChargeLedger.vy", "CLTToken.vy")}
            | {"run_h3_h4.py": sha256_file(os.path.abspath(__file__))}}
    t0 = time.time()
    meta["hardfork"] = a.hardfork or "default"
    ch = Chain(a.anvil, a.port, 40, a.hardfork)
    try:
        meta["anvil"] = ch.w3.client_version
        if a.scenario == "T1-03":
            out = run_t1_03(ch, man, fh, meta, common, ["B", "B2", "F", "F2"], a.attempts)
        elif a.scenario == "T2-01":
            out = run_t2_01(ch, man, fh, meta, common, list(VARIANTS))
        else:
            out = run_t5_01(ch, man, fh, meta, common, list(VARIANTS), a.calls, sizes)
    finally:
        ch.close()
    meta["wall_seconds"] = round(time.time() - t0, 1)
    sfx = f"_{a.hardfork}" if a.hardfork else ""
    for name, df in out.items():
        if a.hardfork:
            df["hardfork"] = a.hardfork
        name = name.replace(".csv", f"{sfx}.csv")
        df.to_csv(os.path.join(a.out, "raw", name), index=False)
        meta.setdefault("rows", {})[name] = len(df)
    json.dump(meta, open(os.path.join(a.out, "logs", f"{a.scenario}{sfx}_meta.json"), "w"), indent=1)
    print(json.dumps({k: meta[k] for k in ("scenario", "rows", "wall_seconds")}))


if __name__ == "__main__":
    main()
