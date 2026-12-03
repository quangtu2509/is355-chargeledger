#!/usr/bin/env python3
"""T4-07 (detect only): an altered off-chain source file must stop the pipeline before any number is computed.

Cases (Week 4 Table 3, first half; the "deleted manifest row vs on-chain event" half needs the T6 dashboard check):
  T4-07a  unchanged Charging_Data.csv          -> SHA-256 equals data_prep/manifest.json; gate passes
  T4-07b  one byte of one data row changed     -> run_data_checks.py aborts on the hash, writes no raw file
  T4-07c  one data row deleted                 -> run_data_checks.py aborts on the hash, writes no raw file

    python3 -I run_t4_07.py --source <Charging_Data.csv> --tou <Time-of-use_Price.csv> --support ../data_prep \
        --out ../results --commit <git commit> [--tmp /tmp]

Raw file: results/raw/T4-07_cases.csv (test_id, function, case, expected, observed, passed). The altered copies
are written to --tmp and deleted afterwards; the original file is only read.
"""
import argparse, datetime, hashlib, json, os, platform, shutil, subprocess, sys, tempfile

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def gate(src, a, scratch):
    """Run run_data_checks.py on src with outputs in a scratch folder; return (exit code, last stderr line, files)."""
    out = os.path.join(scratch, "out")
    shutil.rmtree(out, ignore_errors=True)
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "run_data_checks.py"), "--source", src,
                        "--tou", a.tou, "--support", a.support, "--out", out, "--commit", "T4-07"],
                       capture_output=True, text=True)
    files = sorted(os.listdir(os.path.join(out, "raw"))) if os.path.isdir(os.path.join(out, "raw")) else []
    last = (r.stderr.strip().splitlines() or [""])[-1]
    return r.returncode, last, files


def main():
    ap = argparse.ArgumentParser()
    for k in ("source", "tou", "support", "out", "commit"):
        ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--tmp", default=tempfile.gettempdir())
    a = ap.parse_args()
    expected_sha = json.load(open(os.path.join(a.support, "manifest.json")))["source_sha256"]
    scratch = tempfile.mkdtemp(prefix="t4_07_", dir=a.tmp)
    rows = []
    try:
        s0 = sha256(a.source)
        rows.append(dict(test_id="T4-07a", function="source hash gate", case="unchanged Charging_Data.csv",
                         expected="SHA-256 equals manifest.json", observed=f"sha256 {s0[:16]}...",
                         passed=int(s0 == expected_sha)))

        raw = open(a.source, "rb").read()
        lines = raw.split(b"\n")
        # 1b: change one digit in data row 1000 (header is line 0); 1c: delete data row 1000
        i = 1000
        row = bytearray(lines[i])
        j = next(k for k in range(len(row) - 1, -1, -1) if 48 <= row[k] <= 57)
        row[j] = 48 + (row[j] - 48 + 1) % 10
        for tid, case, data in (
                ("T4-07b", f"one digit changed in data row {i} (byte {j} of the row)",
                 b"\n".join(lines[:i] + [bytes(row)] + lines[i + 1:])),
                ("T4-07c", f"data row {i} deleted", b"\n".join(lines[:i] + lines[i + 1:]))):
            p = os.path.join(scratch, "Charging_Data.csv")
            open(p, "wb").write(data)
            code, msg, files = gate(p, a, scratch)
            ok = code != 0 and "hash differs" in msg and not files
            rows.append(dict(test_id=tid, function="source hash gate (run_data_checks.py)", case=case,
                             expected="abort before any output; no raw file written",
                             observed=f"exit {code}; {msg[-90:]}; raw files written: {len(files)}", passed=int(ok)))
            os.remove(p)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    df = pd.DataFrame(rows)
    df["scenario_id"] = "T4-07"
    df["git_commit"], df["run_date"], df["machine"] = a.commit, datetime.date.today().isoformat(), platform.node()
    os.makedirs(os.path.join(a.out, "raw"), exist_ok=True)
    df.to_csv(os.path.join(a.out, "raw", "T4-07_cases.csv"), index=False)
    print(df[["test_id", "case", "observed", "passed"]].to_string(index=False))


if __name__ == "__main__":
    main()
