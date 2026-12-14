#!/usr/bin/env python3
"""F3: the F2 gap closed by hashing the record at registration (plan docs/F3_PLAN.md, commit c38a2b3, fixed before
any run; DEVIATIONS row 27).

Scenarios:
  T1-03F3  the T1-03 attack matrix (7 classes x 200, seeds 7001-7007) on F3
  T2-01F3  the T2-01 procedure (16-case abuse matrix + 1,000 stratified sessions) on F2 (control) and F3
  T1-04    register inputs that differ from the hashed record: reg_start (seed 7009) and reg_energy (seed 7010),
           200 attempts each, on B2, F, F2, F3

The functions of run_h3_h4.py are reused unchanged. For F3 an adapter turns the registered call
register_session(ref, rec, E, S, payer, recipient, d) into register_session(P', payer, recipient, d), where P' is the
record whose hash is rec, with energy E and start S (P' = P in every call except the out-of-range cases A8).

    python3 -I run_f3.py --scenario T2-01F3 --anvil "$(which anvil)" --port 8590 --support ../data_prep \
        --out ../results --commit <git commit>
Raw files: results/raw/<scenario>_*.csv. Meta: results/logs/<scenario>_meta.json.
"""
import argparse, datetime, importlib.util, json, os, platform, random, sys, time

import vyper
from vyper import compile_code
from web3.logs import DISCARD

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("run_h3_h4", os.path.join(HERE, "run_h3_h4.py"))
base = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(base)   # python -I drops the script folder
pd = base.pd

F3_SOURCE = "ChargeLedgerF3.vy"
base.VARIANTS["F3"] = (True, True, False)      # flags of F2: used only for the predicted abuse matrix
T1_04 = {"reg_start": 7009, "reg_energy": 7010}

# record hash -> record, filled by every call of rec_ref (the runner functions compute rec only through it)
RECORDS = {}
_rec_ref = base.rec_ref


def rec_ref(payload):
    rec, ref = _rec_ref(payload)
    RECORDS[rec] = tuple(payload)
    return rec, ref


base.rec_ref = rec_ref


class F3Functions:
    def __init__(self, led):
        self._led = led

    def register_session(self, ref, rec, energy_wh, start_minute, payer, recipient, discount):
        p = list(RECORDS[bytes(rec)])
        p[4], p[5] = energy_wh, start_minute
        assert rec_ref(p)[1] == ref                  # energy and start do not enter the session id
        return self._led.functions.register_session(tuple(p), payer, recipient, discount)

    def __getattr__(self, name):
        return getattr(self._led.functions, name)


class F3Ledger:
    """The deployed F3 contract seen through the registered call signature."""
    def __init__(self, led):
        self._led = led
        self.functions = F3Functions(led)

    def __getattr__(self, name):
        return getattr(self._led, name)


class Chain(base.Chain):
    def __init__(self, *a):
        super().__init__(*a)
        out = compile_code(open(os.path.join(base.CONTRACTS, F3_SOURCE)).read(), output_formats=["abi", "bytecode"])
        self.art[F3_SOURCE] = (out["abi"], out["bytecode"])

    def fresh_pair(self, variant, payers):
        if variant != "F3":
            return super().fresh_pair(variant, payers)
        token, _ = self.deploy("CLTToken.vy")
        led, dgas = self.deploy(F3_SOURCE, token.address, base.RATES, base.SERVICE_FEE)
        self.send(led.functions.set_operator(self.operator, True), self.owner)
        for p in payers:
            self.send(token.functions.mint(p, 100_000_000), self.owner)
            self.send(token.functions.approve(led.address, 2 ** 255), p)
        return token, F3Ledger(led), dgas


def amount_at(e_wh, rate):
    return (e_wh * rate + 50_000) // 100_000 + base.SERVICE_FEE


def predicted(v, cls):
    """(accepted, reason) predicted for a T1-04 attempt; see docs/F3_PLAN.md P4-P6."""
    if v == "F3":
        return 0, "hash mismatch"
    if v in ("F", "B2"):
        return 0, "start mismatch" if cls == "reg_start" else "energy mismatch"
    return 1, ""                                                       # F2


def run_t1_04(ch, man, fh, meta, common, variants, n):
    rows = []
    payer = ch.payers[0]
    for cls, seed in T1_04.items():
        rng = random.Random(seed)
        picks = rng.sample(range(len(man)), n)
        plan = []
        for j in picks:
            m = man.iloc[j]
            payload, minute = base.row_fields(m, fh)
            e = payload[4]
            if cls == "reg_start":
                r0 = base.tier_rate(minute)
                reg_e, reg_s = e, rng.choice([x for x in range(1440) if base.tier_rate(x) != r0])
            else:
                _, _, reg_e = base.mutate("energy", payload, rng, None)
                reg_s = minute
            plan.append((m, payload, minute, reg_e, reg_s))
        # prediction for F2, written before the first transaction (plan P6)
        honest = [base.py_amount(p[4], mi) for _, p, mi, _, _ in plan]
        pred = [amount_at(p[4], base.tier_rate(s)) for _, p, _, _, s in plan]
        lo = sum(b < h for b, h in zip(pred, honest)); hi = sum(b > h for b, h in zip(pred, honest))
        meta.setdefault("prediction_F2", {})[cls] = dict(bill_differs=lo + hi, lower=lo, higher=hi,
                                                        impact_fen=sum(pred) - sum(honest))
        print(f"T1-04 prediction F2 {cls}: bill differs {lo + hi}/{n} (lower {lo}, higher {hi}), "
              f"impact {sum(pred) - sum(honest)} fen", flush=True)
        for v in variants:
            token, led, _ = ch.fresh_pair(v, [payer])
            t0 = time.time()
            for a, (m, payload, minute, reg_e, reg_s) in enumerate(plan):
                rec, ref = rec_ref(payload)                              # hash of the TRUE record
                station = ch.stations[int(m.charging_post_id) % 10]
                r1 = ch.send(led.functions.register_session(ref, rec, reg_e, reg_s, payer, station, 0), ch.operator)
                assert r1.status == 1, ("registration failed", v, cls, m.sample_id)
                ev = led.events.SessionRegistered().process_receipt(r1, errors=DISCARD)[0].args
                honest_amt = base.py_amount(payload[4], minute)
                qp = ch.try_call(led.functions.quote_payload(payload), payer)
                submitted = led.functions.quote_payload(payload).call({"from": payer}) if qp is None else honest_amt
                reason = ch.try_call(led.functions.pay_session(payload, submitted), payer)
                debit = 0
                if reason is None:
                    b0 = token.functions.balanceOf(payer).call()
                    r2 = ch.send(led.functions.pay_session(payload, submitted), payer)
                    accepted = int(r2.status == 1)
                    debit = b0 - token.functions.balanceOf(payer).call()
                    if not accepted:
                        reason = "tx failed"
                else:
                    accepted = 0
                pa, pr = predicted(v, cls)
                rows.append(dict(scenario_id="T1-04", variant=v, attack_class=cls, seed=seed, attempt=a + 1,
                                 sample_id=m.sample_id, source_row=int(m.source_row),
                                 true_energy_wh=payload[4], true_start_minute=minute,
                                 registered_energy_wh=reg_e, registered_start_minute=reg_s,
                                 event_energy_wh=ev.energy_wh, registered_rate=ev.rate,
                                 true_rate=base.tier_rate(minute), event_hash_is_true=int(bytes(ev.record_hash) == rec),
                                 honest_amount=honest_amt, predicted_f2_amount=amount_at(payload[4], base.tier_rate(reg_s)),
                                 submitted_amount=submitted, quote_payload_reverted=int(qp is not None),
                                 accepted=accepted, revert_reason=reason or "", payer_debit=debit,
                                 impact_fen=(debit - honest_amt) if accepted else 0,
                                 predicted_accepted=pa, predicted_reason=pr, register_gas=r1.gasUsed, **common))
            meta.setdefault("seconds", {})[f"{v}/{cls}"] = round(time.time() - t0, 1)
            k = sum(r["accepted"] for r in rows if r["variant"] == v and r["attack_class"] == cls)
            print(f"T1-04 {v:2s} {cls:10s} accepted {k}/{n}", flush=True)
    return {"T1-04_attempts.csv": pd.DataFrame(rows)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True, choices=["T1-03F3", "T2-01F3", "T1-04"])
    ap.add_argument("--anvil", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--support", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--attempts", type=int, default=200)
    ap.add_argument("--smoke", action="store_true", help="tiny run to test the script; never use for results")
    ap.add_argument("--hardfork", default="", help="supplementary runs only: passed to Anvil; file names get _<hardfork>")
    a = ap.parse_args()
    for sub in ("raw", "logs"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)
    man, fh = base.load_data(a.support)
    if a.smoke:
        man = pd.concat([man[man.set == "replay100"], man[man.set == "strat"].head(20)])
        a.attempts = 3
    run_date = datetime.date.today().isoformat()
    common = dict(git_commit=a.commit, run_date=run_date)
    meta = {"scenario": a.scenario, "run_date": run_date, "git_commit": a.commit, "command": " ".join(sys.argv),
            "python": platform.python_version(), "os": platform.platform(), "vyper": vyper.__version__,
            "web3": __import__("web3").__version__, "hardfork": a.hardfork or "default",
            "source_sha256": {f: base.sha256_file(os.path.join(base.CONTRACTS, f))
                              for f in ("ChargeLedger.vy", F3_SOURCE, "CLTToken.vy")}
            | {s: base.sha256_file(os.path.join(HERE, s)) for s in ("run_h3_h4.py", "run_f3.py")}}
    t0 = time.time()
    ch = Chain(a.anvil, a.port, 40, a.hardfork)
    try:
        meta["anvil"] = ch.w3.client_version
        if a.scenario == "T1-03F3":
            out = base.run_t1_03(ch, man, fh, meta, common, ["F3"], a.attempts)
            out = {"T1-03F3_attempts.csv": out["T1-03_attempts.csv"]}
        elif a.scenario == "T2-01F3":
            out = base.run_t2_01(ch, man, fh, meta, common, ["F2", "F3"])
            out = {"T2-01F3_gas.csv": out["T2-01_gas.csv"], "T2-01F3_matrix.csv": out["T2-01_matrix.csv"]}
        else:
            out = run_t1_04(ch, man, fh, meta, common, ["B2", "F", "F2", "F3"], a.attempts)
    finally:
        ch.close()
    meta["wall_seconds"] = round(time.time() - t0, 1)
    sfx = f"_{a.hardfork}" if a.hardfork else ""
    for name, df in out.items():
        df["scenario_id"] = a.scenario
        if "estimated_gas" in df:
            df["estimated_gas"] = ""          # the Week 4 estimates are for B and F only
        if a.hardfork:
            df["hardfork"] = a.hardfork
        name = name.replace(".csv", f"{sfx}.csv")
        df.to_csv(os.path.join(a.out, "raw", name), index=False)
        meta.setdefault("rows", {})[name] = len(df)
    json.dump(meta, open(os.path.join(a.out, "logs", f"{a.scenario}{sfx}_meta.json"), "w"), indent=1)
    print(json.dumps({k: meta[k] for k in ("scenario", "rows", "wall_seconds")}))


if __name__ == "__main__":
    main()
