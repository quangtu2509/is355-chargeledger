"""T2-01P (exploratory, Week 4 feedback item 3): the T2-01 procedure on ChargeLedgerPacked.vy.

Same 1,000 stratified sessions, same order, payers, stations and 16-case abuse matrix as T2-01 (the functions
of run_h3_h4.py are reused unchanged); only the deployed ledger is the packed contract. Rows pair with
results/raw/T2-01_gas.csv by (contract, sample_id, function). The estimate made before this run is in
docs/PACKING.md (commit 1b896f1).

    python3 -I run_packing.py --anvil "$(which anvil)" --port 8574 --support ../data_prep --out ../results --commit <hash>
"""
import argparse, datetime, json, os, platform, sys, time

import vyper
from vyper import compile_code

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_h3_h4 as base  # noqa: E402

PACKED = "ChargeLedgerPacked.vy"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--anvil", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--support", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--smoke", action="store_true", help="tiny run to test the script; never use for results")
    ap.add_argument("--hardfork", default="", help="supplementary runs only: passed to Anvil; file names get _<hardfork>")
    a = ap.parse_args()
    for sub in ("raw", "logs"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)
    man, fh = base.load_data(a.support)
    if a.smoke:
        man = base.pd.concat([man[man.set == "replay100"], man[man.set == "strat"].head(20)])
    run_date = datetime.date.today().isoformat()
    common = dict(git_commit=a.commit, run_date=run_date)
    files = ("ChargeLedger.vy", PACKED, "CLTToken.vy")
    meta = {"scenario": "T2-01P", "run_date": run_date, "git_commit": a.commit, "command": " ".join(sys.argv),
            "python": platform.python_version(), "os": platform.platform(), "vyper": vyper.__version__,
            "web3": __import__("web3").__version__,
            "source_sha256": {f: base.sha256_file(os.path.join(base.CONTRACTS, f)) for f in files}
            | {s: base.sha256_file(os.path.join(base.HERE, s)) for s in ("run_h3_h4.py", "run_packing.py")}}
    t0 = time.time()
    meta["hardfork"] = a.hardfork or "default"
    ch = base.Chain(a.anvil, a.port, 40, a.hardfork)
    try:
        meta["anvil"] = ch.w3.client_version
        out = compile_code(open(os.path.join(base.CONTRACTS, PACKED)).read(), output_formats=["abi", "bytecode"])
        ch.art["ChargeLedger.vy"] = (out["abi"], out["bytecode"])      # every deployment below is the packed ledger
        res = base.run_t2_01(ch, man, fh, meta, common, list(base.VARIANTS))
    finally:
        ch.close()
    meta["wall_seconds"] = round(time.time() - t0, 1)
    sfx = f"_{a.hardfork}" if a.hardfork else ""
    names = {"T2-01_gas.csv": f"T2-01P_gas{sfx}.csv", "T2-01_matrix.csv": f"T2-01P_matrix{sfx}.csv"}
    for name, df in res.items():
        df["scenario_id"] = "T2-01P"
        if "estimated_gas" in df:
            df["estimated_gas"] = ""      # Week 4 estimates are for the unpacked layout; see docs/PACKING.md
        df.insert(2, "layout", "packed")
        if a.hardfork:
            df["hardfork"] = a.hardfork
        df.to_csv(os.path.join(a.out, "raw", names[name]), index=False)
        meta.setdefault("rows", {})[names[name]] = len(df)
    json.dump(meta, open(os.path.join(a.out, "logs", f"T2-01P{sfx}_meta.json"), "w"), indent=1)
    print(json.dumps({k: meta[k] for k in ("scenario", "rows", "wall_seconds")}))


if __name__ == "__main__":
    main()
