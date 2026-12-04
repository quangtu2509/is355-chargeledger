#!/usr/bin/env python3
"""T4-06Q: operator commits false data, quantified (plan: docs/T4-06Q_PLAN.md, commit 5a87a8d, fixed before any run).

The operator registers a session whose payload differs from the source record, with a record hash that matches the
false payload; the payer pays the bill of the false payload. Variant F on the registered Anvil 1.5.1.

Draw (numpy.random.default_rng(7008)): one permutation of the 1,000 stratified sessions, walked in order.
  * class S (start minute -> 180) takes the first 40 sessions whose true start is not off-peak;
  * every other session goes, round robin, to E50 (E // 2), E10 (E * 9 // 10), E+10 (E * 11 // 10, capped at
    1,000,000 Wh) and E1 (E - 1) until each holds 40;
  * the next 200 unused sessions of the permutation are the honest control group;
  * the next unused session carries the bound case: E' = 1,000,000 Wh at start minute 1,140 (sharp).
Measured per session: payment accepted, settled amount (SessionSettled), impact = settled - reference bill of the
true record, audit A (event amount vs expected_bills.csv), audit B (SHA-256 of the true payload vs the on-chain
record_hash). The audit-A outcome predicted from the bill formula is written to the log before any transaction.

    python3 -I run_t4_06q.py --anvil "$(which anvil)" --port 8577 --support ../data_prep --out ../results \
        --commit <git commit>
Raw file: results/raw/T4-06Q_sessions.csv. Meta: results/logs/T4-06Q_meta.json.
"""
import argparse, datetime, importlib.util, json, os, platform, sys, time

import numpy as np
import pandas as pd
import vyper
from web3.logs import DISCARD

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("run_h3_h4", os.path.join(HERE, "run_h3_h4.py"))
rh = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(rh)     # python -I drops the script folder

SEED = 7008
N_CLASS = 40
CLASSES = ["E50", "E10", "E+10", "E1", "S"]
OFF_PEAK = rh.RATES[0]


def falsify(cls, payload):
    p = list(payload)
    e = p[4]
    if cls == "E50":
        p[4] = e // 2
    elif cls == "E10":
        p[4] = e * 9 // 10
    elif cls == "E+10":
        p[4] = min(e * 11 // 10, rh.MAX_WH)
    elif cls == "E1":
        p[4] = e - 1
    elif cls == "S":
        p[5] = 180
    elif cls == "bound":
        p[4], p[5] = rh.MAX_WH, 1140
    else:
        raise ValueError(cls)
    assert 0 < p[4] <= rh.MAX_WH and 0 <= p[5] < 1440
    return tuple(p)


def draw(strat, fh):
    order = np.random.default_rng(SEED).permutation(len(strat))
    groups = {c: [] for c in CLASSES}
    used = set()
    rr = 0
    energy_classes = CLASSES[:4]
    for i in order:
        if all(len(v) == N_CLASS for v in groups.values()):
            break
        _, minute = rh.row_fields(strat.iloc[i], fh)
        if len(groups["S"]) < N_CLASS and rh.tier_rate(minute) != OFF_PEAK:
            groups["S"].append(i)
            used.add(i)
            continue
        open_cls = [c for c in energy_classes if len(groups[c]) < N_CLASS]
        if not open_cls:
            continue
        c = open_cls[rr % len(open_cls)]
        rr += 1
        groups[c].append(i)
        used.add(i)
    assert all(len(v) == N_CLASS for v in groups.values()), {c: len(v) for c, v in groups.items()}
    rest = [i for i in order if i not in used]
    control, bound = rest[:200], rest[200]
    return groups, control, bound


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--anvil", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--support", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--commit", required=True)
    a = ap.parse_args()
    for sub in ("raw", "logs"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)
    man, fh = rh.load_data(a.support)
    strat = man[man.set == "strat"].reset_index(drop=True)
    assert len(strat) == 1000
    groups, control, bound = draw(strat, fh)

    # plan item: the audit-A outcome predicted from the bill formula, written before any transaction
    plan = []
    for c in CLASSES:
        for i in groups[c]:
            plan.append(("falsified", c, i))
    plan += [("control", "control", i) for i in control] + [("bound", "bound", bound)]
    pred = {}
    for grp, c, i in plan:
        m = strat.iloc[i]
        p_true, minute = rh.row_fields(m, fh)
        assert rh.py_amount(p_true[4], minute) == int(m.amount_fen)
        p_false = p_true if grp == "control" else falsify(c, p_true)
        pred[(grp, i)] = (p_true, p_false, rh.py_amount(p_false[4], p_false[5]))
    print("predicted audit A detections (bill differs from the reference), before any transaction:")
    for c in CLASSES + ["control", "bound"]:
        ks = [(g, i) for g, cc, i in plan if cc == c]
        n_det = sum(pred[k][2] != int(strat.iloc[k[1]].amount_fen) for k in ks)
        print(f"  {c:8s} {n_det}/{len(ks)}")
    sys.stdout.flush()

    run_date = datetime.date.today().isoformat()
    meta = {"scenario": "T4-06Q", "run_date": run_date, "git_commit": a.commit, "command": " ".join(sys.argv),
            "plan": "docs/T4-06Q_PLAN.md (commit 5a87a8d)", "seed": SEED, "python": platform.python_version(),
            "os": platform.platform(), "vyper": vyper.__version__, "web3": __import__("web3").__version__,
            "source_sha256": {f: rh.sha256_file(os.path.join(rh.CONTRACTS, f)) for f in ("ChargeLedger.vy", "CLTToken.vy")}
            | {f: rh.sha256_file(os.path.join(HERE, f))
               for f in ("run_t4_06q.py", "run_h3_h4.py")}}
    t0 = time.time()
    ch = rh.Chain(a.anvil, a.port, 40)
    rows = []
    try:
        meta["anvil"] = ch.w3.client_version
        token, led, _ = ch.fresh_pair("F", ch.payers)
        for k, (grp, c, i) in enumerate(plan):
            m = strat.iloc[i]
            p_true, p_false, bill_false = pred[(grp, i)]
            rec_false, ref = rh.rec_ref(p_false)
            rec_true, _ = rh.rec_ref(p_true)
            payer, station = ch.payers[k % 10], ch.stations[int(m.charging_post_id) % 10]
            r1 = ch.send(led.functions.register_session(ref, rec_false, p_false[4], p_false[5], payer, station, 0),
                         ch.operator)
            r2 = ch.send(led.functions.pay_session(p_false, bill_false), payer)
            ev = led.events.SessionSettled().process_receipt(r2, errors=DISCARD) if r2.status == 1 else []
            amount = int(ev[0]["args"]["amount"]) if ev else None
            ref_fen = int(m.amount_fen)
            onchain = bytes(led.functions.sessions(ref).call()[0])
            rows.append(dict(
                scenario_id="T4-06Q", group=grp, cls=c, sample_id=m.sample_id, source_row=int(m.source_row),
                true_energy_wh=p_true[4], false_energy_wh=p_false[4], true_start=p_true[5], false_start=p_false[5],
                reference_fen=ref_fen, predicted_fen=bill_false, register_status=r1.status, accepted=r2.status,
                event_amount_fen=amount, impact_fen=None if amount is None else amount - ref_fen,
                predicted_impact_fen=bill_false - ref_fen,
                impact_matches_prediction=int(amount is not None and amount == bill_false),
                auditA_predicted=int(bill_false != ref_fen),
                auditA_detected=int(amount is None or amount != ref_fen),
                auditB_detected=int(onchain != rec_true),
                register_gas=r1.gasUsed, pay_gas=r2.gasUsed, git_commit=a.commit, run_date=run_date))
    finally:
        ch.close()
    meta["wall_seconds"] = round(time.time() - t0, 1)
    d = pd.DataFrame(rows)
    d.to_csv(os.path.join(a.out, "raw", "T4-06Q_sessions.csv"), index=False)
    meta["rows"] = {"T4-06Q_sessions.csv": len(d)}
    json.dump(meta, open(os.path.join(a.out, "logs", "T4-06Q_meta.json"), "w"), indent=1)

    f, c = d[d.group == "falsified"], d[d.group == "control"]
    b = d[d.group == "bound"].iloc[0]
    print(f"P1 falsified payments accepted: {int(f.accepted.sum())}/{len(f)}")
    print(f"P2 measured impact = predicted: {int(f.impact_matches_prediction.sum())}/{len(f)}")
    print(f"P3 audit B detects falsified: {int(f.auditB_detected.sum())}/{len(f)}; "
          f"false alarms on controls: {int(c.auditB_detected.sum())}/{len(c)}; "
          f"controls accepted: {int(c.accepted.sum())}/{len(c)}")
    for cls, g in f.groupby("cls", sort=False):
        print(f"P4 {cls:5s} audit A {int(g.auditA_detected.sum())}/{len(g)} (predicted {int(g.auditA_predicted.sum())}); "
              f"impact sum {int(g.impact_fen.sum())} fen, median {g.impact_fen.median():.1f} fen")
    print(f"P5 bound session settled {b.event_amount_fen} fen (expected 120660); impact {b.impact_fen} fen")
    print(json.dumps({k: meta[k] for k in ("scenario", "rows", "wall_seconds")}))


if __name__ == "__main__":
    main()
