#!/usr/bin/env python3
"""Adds run_id, segment, valid and invalid_reason to the T5-02 Sepolia rows written before these columns existed
(the deploy and window-A run of 03/12 with commit f0ea941). Existing values are never changed and no row is
removed; rows that already carry a run_id are left alone, so a second call changes nothing.

    python3 -I annotate_t5_02.py --out ../results

Rules (results/DEVIATIONS.md row 17):
  * run_id = started_utc of the run in logs/T5-02_sepolia_meta.json (deploy run for "setup" rows, the first
    window-A run for "A" rows); segment = "setup" or "A1"
  * valid = 0 for a transaction the RPC refused before broadcast (tx_hash starts with "send error"; the runner of
    f0ea941 logged these as status "timeout" after 3 x 120 s) and for the pay that was then not attempted
  * valid = 1 for everything else
"""
import argparse, json, os

import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
a = ap.parse_args()
lat = os.path.join(a.out, "raw", "T5-02_latency.csv")
meta = json.load(open(os.path.join(a.out, "logs", "T5-02_sepolia_meta.json")))
d = pd.read_csv(lat)
for c in ("run_id", "segment", "invalid_reason"):
    if c not in d.columns:
        d[c] = pd.Series([None] * len(d), dtype="object")
if "valid" not in d.columns:
    d["valid"] = pd.NA
todo = d.run_id.isna()
if not todo.any():
    print("nothing to annotate")
    raise SystemExit(0)
assert set(d.loc[todo, "window"]) <= {"setup", "A"}, set(d.loc[todo, "window"])
dep_run = [r for r in meta["runs"] if r["step"] == "deploy"][0]["started_utc"]
a_run = [r for r in meta["runs"] if r["step"] == "window" and r["window"] == "A"][0]["started_utc"]
d.loc[todo & (d.window == "setup"), ["run_id", "segment"]] = [dep_run, "setup"]
d.loc[todo & (d.window == "A"), ["run_id", "segment"]] = [a_run, "A1"]
rejected = todo & d.tx_hash.fillna("").str.startswith("send error")
d.loc[todo, "valid"] = 1
d.loc[rejected, "valid"] = 0
d.loc[rejected, "invalid_reason"] = ("rejected by the RPC before broadcast: insufficient funds "
                                     "(logged as timeout by the runner of f0ea941)")
bad_reg = set(d.loc[rejected & (d.function == "register_session"), "sample_id"])
not_tried = todo & (d.function == "pay_session") & (d.status == "skipped") & d.sample_id.isin(bad_reg)
d.loc[not_tried, "valid"] = 0
d.loc[not_tried, "invalid_reason"] = "not attempted: its register was rejected before broadcast"
d["valid"] = d["valid"].astype(int)
tmp = lat + ".tmp"
d.to_csv(tmp, index=False)
os.replace(tmp, lat)
print(f"annotated {int(todo.sum())} rows: valid {int((d.loc[todo, 'valid'] == 1).sum())}, "
      f"invalid {int((d.loc[todo, 'valid'] == 0).sum())}")
