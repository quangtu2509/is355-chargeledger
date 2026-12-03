#!/usr/bin/env python3
"""T6-01 (H1): end to end on Anvil, raw CSV -> chain -> event read-back, 3 fresh runs.

Week 4 plan: fresh Anvil and deployment per run; run Step 1; register and pay all 1,100 sessions; read the
events; compare each row and the totals with expected_bills.csv (1,000 stratified = 14,148.59 CLT,
replay100 = 1,212.36 CLT). The React dashboard of Step 7 is not built, so the read-back is done here with
eth_getLogs in pages of 100 blocks (the Week 4 page size), with the same comparison the dashboard was to
show (results/DEVIATIONS.md row 14).

Stages timed per run (wall clock on the laptop; Anvil times are NOT blockchain latency):
  step1_sample     sample_stratified.py on the verified CSV (output must equal data_prep byte for byte)
  step1_bills      tou_reference.py (expected_bills.csv must equal data_prep byte for byte)
  deploy           token + ledger (variant F) + operator + 10 payers funded and approved
  register         1,100 register_session transactions
  pay              1,100 pay_session transactions
  read_compare     SessionSettled logs -> per-session and total comparison

    python3 -I run_t6_01.py --anvil "$(which anvil)" --port 8577 --source <Charging_Data.csv> \
        --tou <Time-of-use_Price.csv> --support ../data_prep --out ../results --commit <git commit> [--tmp /tmp]
Raw files: results/raw/T6-01_runs.csv (one row per run x stage), T6-01_sessions.csv (one row per run x session).
"""
import argparse, datetime, filecmp, importlib.util, json, os, platform, shutil, subprocess, sys, tempfile, time

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DP = os.path.join(HERE, "..", "data_prep")
_spec = importlib.util.spec_from_file_location("run_h3_h4", os.path.join(HERE, "run_h3_h4.py"))
rh = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(rh)
TOTALS = {"strat": 1_414_859, "replay100": 121_236}       # fen, Week 4 Section 2.3 (T6-01 expected result)
PAGE = 100


def step1(a, work):
    out = os.path.join(work, "out")
    t = time.time()
    subprocess.run([sys.executable, "-I", os.path.join(DP, "sample_stratified.py"), "--source", a.source,
                    "--outdir", out, "--n", "1000", "--sepolia", "100", "--seed", "355"],
                   check=True, capture_output=True)
    t_sample = time.time() - t
    same_sample = all(filecmp.cmp(os.path.join(out, f), os.path.join(a.support, f), shallow=False)
                      for f in ("sample_manifest.csv", "allocation.csv"))
    t = time.time()
    subprocess.run([sys.executable, "-I", os.path.join(DP, "tou_reference.py"), "--tou", a.tou, "--source", a.source,
                    "--manifest", os.path.join(out, "sample_manifest.csv"), "--out", os.path.join(out, "expected_bills.csv")],
                   check=True, capture_output=True)
    t_bills = time.time() - t
    same_bills = filecmp.cmp(os.path.join(out, "expected_bills.csv"), os.path.join(a.support, "expected_bills.csv"),
                             shallow=False)
    return out, (t_sample, int(same_sample)), (t_bills, int(same_bills))


def one_run(run, a, common, work):
    stages = []
    sup, (ts, oks), (tb, okb) = step1(a, work)
    shutil.copy(os.path.join(a.support, "manifest.json"), sup)        # source hash for load_data
    stages += [("step1_sample", ts, oks, "sample_manifest.csv and allocation.csv equal data_prep"),
               ("step1_bills", tb, okb, "expected_bills.csv equals data_prep")]
    man, fh = rh.load_data(sup)
    ch = rh.Chain(a.anvil, a.port + run, 40)
    try:
        t = time.time()
        token, led, _ = ch.fresh_pair("F", ch.payers)
        first_block = ch.w3.eth.block_number
        stages.append(("deploy", time.time() - t, 1, "token + ledger F + operator + 10 payers"))
        plan = []
        t = time.time(); ok = 0
        for i, m in man.reset_index(drop=True).iterrows():
            payload, minute = rh.row_fields(m, fh)
            rec, ref = rh.rec_ref(payload)
            payer, station = ch.payers[i % 10], ch.stations[int(m.charging_post_id) % 10]
            r = ch.send(led.functions.register_session(ref, rec, payload[4], minute, payer, station, 0), ch.operator)
            ok += r.status
            plan.append((m, payload, payer, ref))
        stages.append(("register", time.time() - t, int(ok == len(man)), f"{ok}/{len(man)} receipts with status 1"))
        t = time.time(); ok = 0
        for m, payload, payer, ref in plan:
            r = ch.send(led.functions.pay_session(payload, int(m.amount_fen)), payer)
            ok += r.status
        stages.append(("pay", time.time() - t, int(ok == len(man)), f"{ok}/{len(man)} receipts with status 1"))

        t = time.time()
        last = ch.w3.eth.block_number
        ev = {}
        for lo in range(first_block, last + 1, PAGE):
            for e in led.events.SessionSettled().get_logs(from_block=lo, to_block=min(lo + PAGE - 1, last)):
                ev.setdefault("0x" + e["args"]["ref"].hex().removeprefix("0x"), []).append(int(e["args"]["amount"]))
        rows = []
        for m, payload, payer, ref in plan:
            got = ev.get("0x" + ref.hex().removeprefix("0x"), [])
            rows.append(dict(scenario_id="T6-01", hypothesis="H1", run=run, sample_id=m.sample_id, set=m.set,
                             reference_fen=int(m.amount_fen), events=len(got), event_amount_fen=got[0] if got else None,
                             match=int(len(got) == 1 and got[0] == int(m.amount_fen)), **common))
        s = pd.DataFrame(rows)
        tot = {k: int(s[s.set == k].event_amount_fen.sum()) for k in TOTALS}
        tot_ok = all(tot[k] == v for k, v in TOTALS.items())
        n_ok = int(s.match.sum())
        stages.append(("read_compare", time.time() - t, int(n_ok == len(s) and tot_ok and sum(map(len, ev.values())) == len(s)),
                       f"{n_ok}/{len(s)} rows match; events {sum(map(len, ev.values()))}; "
                       f"strat {tot['strat'] / 100:.2f} CLT, replay100 {tot['replay100'] / 100:.2f} CLT"))
    finally:
        ch.close()
    st = pd.DataFrame([dict(scenario_id="T6-01", hypothesis="H1", run=run, stage=n, seconds=round(sec, 3), ok=o,
                            detail=d, network="anvil", **common) for n, sec, o, d in stages])
    return st, s


def main():
    ap = argparse.ArgumentParser()
    for k in ("anvil", "source", "tou", "support", "out", "commit"):
        ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--tmp", default=tempfile.gettempdir())
    a = ap.parse_args()
    run_date = datetime.date.today().isoformat()
    common = dict(git_commit=a.commit, run_date=run_date, machine=platform.node())
    stages, sessions = [], []
    t0 = time.time()
    for run in range(1, a.runs + 1):
        work = tempfile.mkdtemp(prefix=f"t6_01_run{run}_", dir=a.tmp)
        try:
            st, s = one_run(run, a, common, work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        stages.append(st); sessions.append(s)
        print(f"T6-01 run {run}: " + "; ".join(f"{r.stage} {r.seconds:.1f}s ok={r.ok}" for r in st.itertuples()), flush=True)
        print(f"  {st.iloc[-1].detail}", flush=True)
    os.makedirs(os.path.join(a.out, "raw"), exist_ok=True); os.makedirs(os.path.join(a.out, "logs"), exist_ok=True)
    pd.concat(stages).to_csv(os.path.join(a.out, "raw", "T6-01_runs.csv"), index=False)
    pd.concat(sessions).to_csv(os.path.join(a.out, "raw", "T6-01_sessions.csv"), index=False)
    meta = {"scenario": "T6-01", "run_date": run_date, "git_commit": a.commit, "command": " ".join(sys.argv),
            "python": platform.python_version(), "os": platform.platform(), "vyper": rh.vyper.__version__,
            "wall_seconds": round(time.time() - t0, 1),
            "source_sha256": {f: rh.sha256_file(os.path.join(rh.CONTRACTS, f)) for f in ("ChargeLedger.vy", "CLTToken.vy")}
            | {f: rh.sha256_file(os.path.join(HERE, f)) for f in ("run_h3_h4.py", "run_t6_01.py")}
            | {f: rh.sha256_file(os.path.join(DP, f)) for f in ("sample_stratified.py", "tou_reference.py")}}
    json.dump(meta, open(os.path.join(a.out, "logs", "T6-01_meta.json"), "w"), indent=1)
    print(json.dumps({"wall_seconds": meta["wall_seconds"]}))


if __name__ == "__main__":
    main()
