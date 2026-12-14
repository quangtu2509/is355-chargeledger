#!/usr/bin/env python3
"""Build the static data of the DApp: contract ABIs and the 1,100 sample sessions.

Reads (no dataset needed, no user identifiers):
  pilot/contracts/ChargeLedgerF3.vy, pilot/contracts/CLTToken.vy   -> dapp/abi/*.json (ABI only)
  data_prep/sample_manifest.csv, data_prep/expected_bills.csv,
  data_prep/manifest.json (SHA-256 of the source file)             -> dapp/sessions.json

Each session carries the eight-field record P of the paper (Sect. 3.1) exactly as run_h3_h4.row_fields builds it,
its ref = keccak256(abi.encode(file hash, row)), its record hash = sha256(abi.encode(P)) and the reference bill of
data_prep/expected_bills.csv (our tariff, start-time rule, service fee 20 fen, no discount).

    python3 -I dapp/build_dapp_data.py          # from the repository root, pilot venv (vyper 0.4.3, eth-abi)
"""
import csv, hashlib, json, os

import eth_abi
from eth_utils import keccak
from vyper import compile_code

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CONTRACTS = os.path.join(ROOT, "pilot", "contracts")
DATA = os.path.join(ROOT, "data_prep")
OUT = os.path.join(ROOT, "dapp")

TAG = b"ChargeLedger.v1".ljust(32, b"\0")                       # same as experiments/run_h3_h4.py
PAYLOAD_T = ["bytes32", "bytes32", "uint256", "uint256", "uint256", "uint256", "uint256", "uint256"]
RATES = [3784, 9014, 12064]
SERVICE_FEE = 20


def tier(minute):
    for lim, k in ((480, 0), (660, 1), (780, 0), (1140, 1), (1260, 2), (1320, 1)):
        if minute < lim:
            return k
    return 0


def main():
    os.makedirs(os.path.join(OUT, "abi"), exist_ok=True)
    for name in ("ChargeLedgerF3", "CLTToken"):
        out = compile_code(open(os.path.join(CONTRACTS, name + ".vy")).read(), output_formats=["abi"])
        json.dump(out["abi"], open(os.path.join(OUT, "abi", name + ".json"), "w"), indent=1)

    fh = bytes.fromhex(json.load(open(os.path.join(DATA, "manifest.json")))["source_sha256"])
    bills = {r["sample_id"]: r for r in csv.DictReader(open(os.path.join(DATA, "expected_bills.csv")))}
    sessions = []
    for m in csv.DictReader(open(os.path.join(DATA, "sample_manifest.csv"))):
        minute = int(m["start_time"][11:13]) * 60 + int(m["start_time"][14:16])
        payload = [TAG, fh, int(m["source_row"]), int(m["charging_post_id"]), int(m["energy_wh"]), minute,
                   int(m["historical_gross_fen"]), int(m["historical_paid_fen"])]
        rec = hashlib.sha256(eth_abi.encode(PAYLOAD_T, payload)).digest()
        ref = keccak(eth_abi.encode(["bytes32", "uint256"], [fh, payload[2]]))
        b = bills[m["sample_id"]]
        k = tier(minute)
        assert int(b["rate_1e4_cny_per_kwh"]) == RATES[k], m["sample_id"]
        amount = (payload[4] * RATES[k] + 50_000) // 100_000 + SERVICE_FEE
        assert amount == int(b["amount_fen"]), ("reference bill differs", m["sample_id"])
        sessions.append(dict(
            sample_id=m["sample_id"], set=m["set"], sepolia_subset=int(m["sepolia_subset"]),
            district=m["district"], location=m["location"], start_time=m["start_time"], end_time=m["end_time"],
            post_id=payload[3], energy_wh=payload[4], start_minute=minute, tier=["off-peak", "normal", "sharp"][k],
            rate_1e4=RATES[k], reference_amount_fen=amount,
            hist_gross_fen=payload[6], hist_paid_fen=payload[7],
            payload=["0x" + TAG.hex(), "0x" + fh.hex()] + [str(x) for x in payload[2:]],
            ref="0x" + ref.hex(), record_hash="0x" + rec.hex()))
    json.dump(dict(source_sha256=fh.hex(), schema_tag="ChargeLedger.v1", rates_1e4=RATES,
                   service_fee_fen=SERVICE_FEE, n=len(sessions), sessions=sessions),
              open(os.path.join(OUT, "sessions.json"), "w"), separators=(",", ":"))
    print(f"dapp/abi: 2 ABIs; dapp/sessions.json: {len(sessions)} sessions, reference bills checked")


if __name__ == "__main__":
    main()
