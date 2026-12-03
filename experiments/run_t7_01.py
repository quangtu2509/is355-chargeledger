#!/usr/bin/env python3
"""T7-01 (H1): robustness of the contract bill over time, district and tariff level.

Week 4 plan: variant F; tariff vectors A = (3,784; 9,014; 12,064) (the real one), B = flat 9,014,
C = (2,000; 8,000; 15,000); every stratum (district x month) and the 56 boundary cases under each vector,
set by set_tariff before registering; register and quote every case and compare with the Python reference
that uses the same vector; report mismatches per month and district.

Cases per vector: all 1,000 stratified sessions (covers the 72 strata, 1-34 per stratum), the 56 boundary
cases (14 minutes next to a tariff change x energies 1; 3,780; 6,250; 1,000,000) and 200 random cases
(energy 1..10^6 Wh, any minute; random.Random(7100 + vector index)).

The reference reads the tariff periods from Time-of-use_Price.csv (data_prep/tou_reference.py) and replaces
the three published rates by the vector's rates, so it does not share the contract's tier code.

    python3 -I run_t7_01.py --anvil "$(which anvil)" --port 8576 --support ../data_prep \
        --tou <Time-of-use_Price.csv> --out ../results --commit <git commit>
Raw file: results/raw/T7-01_quotes.csv (one row per case x vector).
"""
import argparse, datetime, importlib.util, json, os, platform, random, sys, time

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


rh = _load("run_h3_h4", os.path.join(HERE, "run_h3_h4.py"))
tr = _load("tou_reference", os.path.join(HERE, "..", "data_prep", "tou_reference.py"))

VECTORS = {"A": [3784, 9014, 12064], "B": [9014, 9014, 9014], "C": [2000, 8000, 15000]}
PUBLISHED = [3784, 9014, 12064]               # order of the rates in Time-of-use_Price.csv tiers
BOUNDARY_MINUTES = [0, 479, 480, 659, 660, 779, 780, 1139, 1140, 1259, 1260, 1319, 1320, 1439]
BOUNDARY_ENERGIES = [1, 3780, 6250, 1_000_000]
FEE = rh.SERVICE_FEE


def reference(periods, vec, e_wh, minute):
    published = tr.rate_at(periods, minute)[0]
    rate = vec[PUBLISHED.index(published)]
    return rate, tr.amount_fen(e_wh, rate, service_fen=FEE)


def cases(man, fh, vi):
    out = []
    for _, m in man[man.set == "strat"].iterrows():
        payload, minute = rh.row_fields(m, fh)
        out.append(("stratum", m.sample_id, m.district, m.month, payload, minute))
    k = 0
    for e in BOUNDARY_ENERGIES:
        for mi in BOUNDARY_MINUTES:
            k += 1
            payload = (rh.TAG, fh, 50_000_000 + k, 1001, e, mi, 0, 0)
            out.append(("boundary", f"BND{k:02d}", "", "", payload, mi))
    rng = random.Random(7100 + vi)
    for j in range(200):
        e, mi = rng.randint(1, 1_000_000), rng.randint(0, 1439)
        payload = (rh.TAG, fh, 60_000_000 + j, 1001, e, mi, 0, 0)
        out.append(("random", f"RND{j + 1:03d}", "", "", payload, mi))
    return out


def main():
    ap = argparse.ArgumentParser()
    for k in ("anvil", "support", "tou", "out", "commit"):
        ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()
    periods = tr.load_tou(a.tou)
    man, fh = rh.load_data(a.support)
    if a.smoke:
        man = pd.concat([man[man.set == "replay100"], man[man.set == "strat"].head(10)])
    run_date = datetime.date.today().isoformat()
    common = dict(git_commit=a.commit, run_date=run_date, machine=platform.node(), network="anvil")
    meta = {"scenario": "T7-01", "run_date": run_date, "git_commit": a.commit, "command": " ".join(sys.argv),
            "python": platform.python_version(), "os": platform.platform(), "vyper": rh.vyper.__version__,
            "vectors": VECTORS,
            "source_sha256": {f: rh.sha256_file(os.path.join(rh.CONTRACTS, f)) for f in ("ChargeLedger.vy", "CLTToken.vy")}
            | {"run_h3_h4.py": rh.sha256_file(os.path.join(HERE, "run_h3_h4.py")),
               "run_t7_01.py": rh.sha256_file(os.path.abspath(__file__)),
               "tou_reference.py": rh.sha256_file(os.path.join(HERE, "..", "data_prep", "tou_reference.py")),
               "Time-of-use_Price.csv": rh.sha256_file(a.tou),
               "sample_manifest.csv": rh.sha256_file(os.path.join(a.support, "sample_manifest.csv"))}}
    rows = []
    t0 = time.time()
    ch = rh.Chain(a.anvil, a.port, 40)
    try:
        meta["anvil"] = ch.w3.client_version
        payer = ch.payers[0]
        for vi, (vname, vec) in enumerate(VECTORS.items()):
            token, led, _ = ch.fresh_pair("F", [payer])
            r = ch.send(led.functions.set_tariff(vec, FEE), ch.owner)
            assert r.status == 1 and [led.functions.rates(i).call() for i in range(3)] == vec
            for ctype, cid, district, month, payload, minute in cases(man, fh, vi):
                rec, ref = rh.rec_ref(payload)
                station = ch.stations[int(payload[3]) % 10]
                r1 = ch.send(led.functions.register_session(ref, rec, payload[4], minute, payer, station, 0), ch.operator)
                rate, bill = reference(periods, vec, payload[4], minute)
                q = led.functions.quote(ref, payload[4]).call()
                qp = led.functions.quote_payload(payload).call()
                snap = led.functions.sessions(ref).call()[5]        # Session.rate snapshot
                rows.append(dict(scenario_id="T7-01", hypothesis="H1", contract="F", vector=vname, case_type=ctype,
                                 case_id=cid, district=district, month=month, start_minute=minute,
                                 energy_wh=payload[4], reference_rate=rate, stored_rate=snap, reference_fen=bill,
                                 quote_fen=q, quote_payload_fen=qp, register_status=r1.status,
                                 match=int(r1.status == 1 and q == bill and qp == bill and snap == rate), **common))
            n = sum(1 for x in rows if x["vector"] == vname)
            ok = sum(x["match"] for x in rows if x["vector"] == vname)
            print(f"T7-01 vector {vname} {vec}: {ok}/{n} cases match the reference", flush=True)
    finally:
        ch.close()
    meta["wall_seconds"] = round(time.time() - t0, 1)
    df = pd.DataFrame(rows)
    name = "T7-01_quotes_smoke.csv" if a.smoke else "T7-01_quotes.csv"
    os.makedirs(os.path.join(a.out, "raw"), exist_ok=True)
    df.to_csv(os.path.join(a.out, "raw", name), index=False)
    if not a.smoke:
        os.makedirs(os.path.join(a.out, "logs"), exist_ok=True)
        meta["rows"] = {name: len(df)}
        json.dump(meta, open(os.path.join(a.out, "logs", "T7-01_meta.json"), "w"), indent=1)
    print(json.dumps({"rows": len(df), "wall_seconds": meta["wall_seconds"]}))


if __name__ == "__main__":
    main()
