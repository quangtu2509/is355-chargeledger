#!/usr/bin/env python3
"""T1-01 (H1): contract bill vs the independent TOU reference bill, on every manifest session.

Week 4 plan (Table 1, Section 2.3): 1,100 sessions x variants B and F; register each session, call
quote(ref, energy), pay with expectedAmount = reference, and compare quote, event amount and the token
balance change with amount_fen. B2 and F2 are added (results/DEVIATIONS.md row 10); quote_payload, which did
not exist in Week 4, is compared too.

    python3 -I run_t1_01.py --anvil "$(which anvil)" --port 8575 --support ../data_prep --out ../results \
        --commit <git commit of the code>

Raw file: results/raw/T1-01_bills.csv, one row per session x variant (every session is written, also when a
call reverts). Metadata: results/logs/T1-01_meta.json. Helpers (deployment, payload, reference bill) come from
run_h3_h4.py unchanged, so both scenarios use the same session encoding.
"""
import argparse, datetime, importlib.util, json, os, platform, sys, time

import pandas as pd
from web3.logs import DISCARD

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("run_h3_h4", os.path.join(HERE, "run_h3_h4.py"))
rh = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(rh)

VARIANTS = ["B", "F", "B2", "F2"]          # B and F registered in Week 4; B2, F2 added after feedback items 1-2


def run(ch, man, fh, meta, common, variants):
    rows = []
    for v in variants:
        token, led, _ = ch.fresh_pair(v, ch.payers)
        t0 = time.time()
        for i, m in man.reset_index(drop=True).iterrows():
            payload, minute = rh.row_fields(m, fh)
            rec, ref = rh.rec_ref(payload)
            payer = ch.payers[i % 10]
            station = ch.stations[int(m.charging_post_id) % 10]
            reference = int(m.amount_fen)
            r1 = ch.send(led.functions.register_session(ref, rec, payload[4], minute, payer, station, 0), ch.operator)
            q = qp = None
            q_err = qp_err = ""
            try:
                q = led.functions.quote(ref, payload[4]).call()
            except Exception as e:                       # recorded, never dropped
                q_err = str(e)[:120]
            try:
                qp = led.functions.quote_payload(payload).call()
            except Exception as e:
                qp_err = str(e)[:120]
            pb0, sb0 = token.functions.balanceOf(payer).call(), token.functions.balanceOf(station).call()
            r2 = ch.send(led.functions.pay_session(payload, reference), payer)
            debit = pb0 - token.functions.balanceOf(payer).call()
            credit = token.functions.balanceOf(station).call() - sb0
            ev = led.events.SessionSettled().process_receipt(r2, errors=DISCARD)
            ev_amount = int(ev[0]["args"]["amount"]) if len(ev) == 1 else None
            ok = dict(quote_ok=int(q == reference), quote_payload_ok=int(qp == reference),
                      event_ok=int(ev_amount == reference), debit_ok=int(debit == reference),
                      credit_ok=int(credit == reference))
            rows.append(dict(scenario_id="T1-01", hypothesis="H1", variant=v, sample_id=m.sample_id, set=m.set,
                             district=m.district, month=m.month, start_minute=minute,
                             rate=rh.tier_rate(minute), energy_wh=payload[4], reference_amount_fen=reference,
                             register_status=r1.status, pay_status=r2.status,
                             quote_fen=q, quote_payload_fen=qp, event_amount_fen=ev_amount,
                             payer_debit_fen=debit, recipient_credit_fen=credit, **ok,
                             all_match=int(all(ok.values()) and r1.status == 1 and r2.status == 1),
                             error=(q_err or qp_err), network="anvil", **common))
        n_ok = sum(r["all_match"] for r in rows if r["variant"] == v)
        meta.setdefault("seconds", {})[v] = round(time.time() - t0, 1)
        print(f"T1-01 {v:2s} sessions matching the reference bill on all five checks: {n_ok}/{len(man)}", flush=True)
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--anvil", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--support", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--smoke", action="store_true", help="tiny run to test the script; never use for results")
    a = ap.parse_args()
    for sub in ("raw", "logs"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)
    man, fh = rh.load_data(a.support)
    assert len(man) == 1100 and man.amount_fen.notna().all()
    if a.smoke:
        man = man.head(15)
    run_date = datetime.date.today().isoformat()
    common = dict(git_commit=a.commit, run_date=run_date, machine=platform.node())
    meta = {"scenario": "T1-01", "run_date": run_date, "git_commit": a.commit, "command": " ".join(sys.argv),
            "python": platform.python_version(), "os": platform.platform(), "vyper": rh.vyper.__version__,
            "web3": __import__("web3").__version__,
            "source_sha256": {f: rh.sha256_file(os.path.join(rh.CONTRACTS, f)) for f in ("ChargeLedger.vy", "CLTToken.vy")}
            | {"run_h3_h4.py": rh.sha256_file(os.path.join(HERE, "run_h3_h4.py")),
               "run_t1_01.py": rh.sha256_file(os.path.abspath(__file__)),
               "expected_bills.csv": rh.sha256_file(os.path.join(a.support, "expected_bills.csv")),
               "sample_manifest.csv": rh.sha256_file(os.path.join(a.support, "sample_manifest.csv"))}}
    t0 = time.time()
    ch = rh.Chain(a.anvil, a.port, 40)
    try:
        meta["anvil"] = ch.w3.client_version
        df = run(ch, man, fh, meta, common, VARIANTS)
    finally:
        ch.close()
    meta["wall_seconds"] = round(time.time() - t0, 1)
    name = "T1-01_bills_smoke.csv" if a.smoke else "T1-01_bills.csv"
    df.to_csv(os.path.join(a.out, "raw", name), index=False)
    meta["rows"] = {name: len(df)}
    if not a.smoke:
        json.dump(meta, open(os.path.join(a.out, "logs", "T1-01_meta.json"), "w"), indent=1)
    print(json.dumps({k: meta[k] for k in ("scenario", "rows", "wall_seconds")}))


if __name__ == "__main__":
    main()
