#!/usr/bin/env python3
"""T5-02 (H5) confirmation latency and cost, and T6-02 (H1, H5) end to end, on Sepolia; the same code on Anvil
gives the reference gas for "gas within +-1% of Anvil" (Anvil latency is never reported).

Week 4 plan: variant F on Sepolia; the 100 sessions with sepolia_subset = 1; window A (50 sessions) and window B
(50 sessions, another day or time of day); register then pay each session, waiting for 1 confirmation; log send
time, block, gas used, effective gas price; 120 s receipt timeout; a transaction not mined is re-sent with the
same nonce and at least 10% higher fees, at most twice, then recorded as "timeout"; logic reverts are logged and
not retried. T6-02: read the SessionSettled events through the RPC after 2 confirmations and compare with the
reference bills.

Keys and secrets (never written anywhere by this script):
  --keyfile  an encrypted JSON keystore (the file `ape accounts generate chargeledger` writes to
             ~/.ape/accounts/chargeledger.json); passphrase from the environment variable CL_PASSPHRASE
  RPC URL    from the environment variable SEPOLIA_RPC_URL (contains the API key); the raw files only record
             the provider name given with --rpc-name
One account is owner, operator and payer (results/DEVIATIONS.md row 16); the 10 recipients are fixed addresses
that only receive tokens.

Usage (one deployment, then one call per window, then the read-back):
  python3 -I run_sepolia.py deploy  --network sepolia --keyfile ~/.ape/accounts/chargeledger.json --rpc-name alchemy ...
  python3 -I run_sepolia.py window --window A --network sepolia ...
  python3 -I run_sepolia.py window --window B --network sepolia ...
  python3 -I run_sepolia.py readback --network sepolia ...
  python3 -I run_sepolia.py all --network anvil --anvil "$(which anvil)" ...   # rehearsal + reference gas
Common options: --support ../data_prep --out ../results --commit <git commit>
Raw files: results/raw/T5-02_latency.csv (one row per transaction attempt chain, Sepolia),
           results/raw/T5-02_anvil_gas.csv (same calls on Anvil), results/raw/T6-02_readback.csv,
           deployment record results/logs/T5-02_<network>_deployment.json (addresses and block only).
"""
import argparse, datetime, importlib.util, json, os, platform, subprocess, sys, time

import pandas as pd
from eth_account import Account
from web3 import Web3

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("run_h3_h4", os.path.join(HERE, "run_h3_h4.py"))
rh = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(rh)

TIMEOUT_S, MAX_RESENDS, BUMP = 120, 2, 1.125      # Week 4 Section 1.3: 120 s, at most two re-sends, >= +10% fees
PAGE = 100                                         # Week 4 Step 7 page size for log reads
MINT = 10_000_000                                  # 100,000.00 CLT, as in the Week 4 plan
STATIONS = [Web3.to_checksum_address(rh.keccak(f"chargeledger-station-{i}".encode())[:20]) for i in range(10)]


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")


class Net:
    def __init__(self, a):
        self.a, self.proc = a, None
        if a.network == "anvil":
            self.proc = subprocess.Popen([a.anvil, "--port", str(a.port), "--silent"],
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            url, self.rpc_name = f"http://127.0.0.1:{a.port}", "local anvil"
        else:
            url, self.rpc_name = os.environ.get("SEPOLIA_RPC_URL", ""), a.rpc_name
            if not url:
                sys.exit("SEPOLIA_RPC_URL is not set (export it in the shell; never put it in the repository)")
        self.w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 60}))
        for _ in range(100):
            try:
                if self.w3.is_connected():
                    break
            except Exception:
                pass
            time.sleep(0.2)
        self.chain_id = self.w3.eth.chain_id
        if a.network == "sepolia":
            assert self.chain_id == 11155111, f"not Sepolia (chain id {self.chain_id})"
            pw = os.environ.get("CL_PASSPHRASE")
            if not pw:
                sys.exit("CL_PASSPHRASE is not set")
            self.acct = Account.from_key(Account.decrypt(json.load(open(os.path.expanduser(a.keyfile))), pw))
        else:
            self.acct = Account.from_key(rh.keccak(b"chargeledger-anvil-rehearsal"))   # throw-away rehearsal key
            self.w3.provider.make_request("anvil_setBalance", [self.acct.address, hex(10 ** 20)])
        self.me = self.acct.address
        self.art = {}
        for name in ("CLTToken.vy", "ChargeLedger.vy"):
            out = rh.compile_code(open(os.path.join(rh.CONTRACTS, name)).read(), output_formats=["abi", "bytecode"])
            self.art[name] = (out["abi"], out["bytecode"])

    def close(self):
        if self.proc:
            self.proc.terminate()

    def fees(self, bump=1.0):
        base = self.w3.eth.get_block("latest")["baseFeePerGas"]
        try:
            tip = self.w3.eth.max_priority_fee
        except Exception:
            tip = Web3.to_wei(1.5, "gwei")
        tip = max(tip, Web3.to_wei(1, "gwei"))
        return int((2 * base + tip) * bump), int(tip * bump)

    def transact(self, fn_or_ctor, function, label):
        """Send, wait for 1 confirmation, re-send with the same nonce and higher fees if not mined in 120 s.
        Returns one dict per logical transaction (never raises on a revert or timeout)."""
        nonce = self.w3.eth.get_transaction_count(self.me, "pending")
        try:
            gas = int(fn_or_ctor.estimate_gas({"from": self.me}) * 1.2) + 10_000
        except Exception as e:                                       # logic revert: logged, not retried
            return dict(function=function, label=label, status="reverted", error=str(e)[:160], attempts=0,
                        nonce=nonce, sent_utc=utc())
        # latency uses the monotonic clock (WSL can step the wall clock); wall-clock times are logged only
        rec, hashes, t_first, sent_first, wall_first = None, [], None, None, None
        for attempt in range(MAX_RESENDS + 1):
            mf, tip = self.fees(BUMP ** attempt)
            tx = fn_or_ctor.build_transaction({"from": self.me, "nonce": nonce, "gas": gas, "maxFeePerGas": mf,
                                               "maxPriorityFeePerGas": tip, "chainId": self.chain_id})
            raw = self.acct.sign_transaction(tx).raw_transaction
            t_send = time.monotonic()
            if t_first is None:
                t_first, sent_first, wall_first = t_send, utc(), time.time()
            try:
                h = self.w3.eth.send_raw_transaction(raw)
                hashes.append(h.to_0x_hex() if hasattr(h, "to_0x_hex") else "0x" + h.hex())
            except Exception as e:                                   # e.g. "already known" / "nonce too low"
                hashes.append(f"send error: {str(e)[:80]}")
            deadline = t_send + TIMEOUT_S
            while time.monotonic() < deadline:
                for hh in [x for x in hashes if x.startswith("0x")]:
                    try:
                        rec = self.w3.eth.get_transaction_receipt(hh)
                    except Exception:
                        rec = None
                    if rec is not None:
                        break
                if rec is not None:
                    break
                time.sleep(0.25 if self.a.network == "anvil" else 1.0)
            if rec is not None:
                break
        t_rec, wall_rec = time.monotonic(), time.time()
        if rec is None:
            return dict(function=function, label=label, status="timeout", attempts=len(hashes), nonce=nonce,
                        sent_utc=sent_first, tx_hash=";".join(hashes), latency_s=None)
        blk = self.w3.eth.get_block(rec.blockNumber)
        return dict(function=function, label=label, status="success" if rec.status == 1 else "failed",
                    attempts=len(hashes), nonce=nonce, tx_hash=rec.transactionHash.to_0x_hex()
                    if hasattr(rec.transactionHash, "to_0x_hex") else "0x" + rec.transactionHash.hex(),
                    sent_utc=sent_first, receipt_utc=datetime.datetime.fromtimestamp(wall_rec, datetime.timezone.utc)
                    .isoformat(timespec="milliseconds"),
                    latency_s=round(t_rec - t_first, 3), block_number=rec.blockNumber,
                    block_time_minus_send_s=round(blk["timestamp"] - wall_first, 3), gas_used=rec.gasUsed,
                    effective_gas_price_gwei=rec.effectiveGasPrice / 1e9,
                    cost_eth=rec.gasUsed * rec.effectiveGasPrice / 1e18, contract_address=rec.contractAddress)


def deployment_path(a):
    return os.path.join(a.out, "logs", f"T5-02_{a.network}_deployment.json")


def contracts(net, dep):
    tok = net.w3.eth.contract(address=dep["token"], abi=net.art["CLTToken.vy"][0])
    led = net.w3.eth.contract(address=dep["ledger"], abi=net.art["ChargeLedger.vy"][0])
    return tok, led


def deploy(net, a, common):
    rows = []
    abi, bc = net.art["CLTToken.vy"]
    r = net.transact(net.w3.eth.contract(abi=abi, bytecode=bc).constructor(), "deploy_token", "setup"); rows.append(r)
    tok_addr = r["contract_address"]
    abi, bc = net.art["ChargeLedger.vy"]
    r = net.transact(net.w3.eth.contract(abi=abi, bytecode=bc).constructor(tok_addr, rh.RATES, rh.SERVICE_FEE,
                                                                            *rh.VARIANTS["F"]), "deploy_ledger", "setup")
    rows.append(r)
    dep = {"network": a.network, "chain_id": net.chain_id, "token": tok_addr, "ledger": r["contract_address"],
           "deployer": net.me, "first_block": r["block_number"], "stations": STATIONS, "variant": "F",
           "deployed_utc": utc()}
    tok, led = contracts(net, dep)
    rows.append(net.transact(led.functions.set_operator(net.me, True), "set_operator", "setup"))
    rows.append(net.transact(tok.functions.mint(net.me, MINT), "mint", "setup"))
    rows.append(net.transact(tok.functions.approve(dep["ledger"], 2 ** 255), "approve", "setup"))
    assert all(x["status"] == "success" for x in rows), rows
    json.dump(dep, open(deployment_path(a), "w"), indent=1)
    print("deployed", {k: dep[k] for k in ("token", "ledger", "first_block")}, flush=True)
    return dep, rows


def subset(a):
    man, fh = rh.load_data(a.support)
    s = man[man.sepolia_subset == 1].sort_values("sample_id").reset_index(drop=True)
    assert len(s) == 100
    return s, fh


def window(net, a, dep, w, common):
    s, fh = subset(a)
    part = s.iloc[:50] if w == "A" else s.iloc[50:]
    if a.limit:
        part = part.head(a.limit)                       # rehearsal only
    tok, led = contracts(net, dep)
    rows = []
    for i, m in part.iterrows():
        payload, minute = rh.row_fields(m, fh)
        rec_h, ref = rh.rec_ref(payload)
        station = STATIONS[int(m.charging_post_id) % 10]
        r1 = net.transact(led.functions.register_session(ref, rec_h, payload[4], minute, net.me, station, 0),
                          "register_session", m.sample_id)
        r2 = net.transact(led.functions.pay_session(payload, int(m.amount_fen)), "pay_session", m.sample_id) \
            if r1["status"] == "success" else dict(function="pay_session", label=m.sample_id, status="skipped")
        for r in (r1, r2):
            rows.append(dict(scenario_id="T5-02", window=w, sample_id=m.sample_id, reference_fen=int(m.amount_fen), **r))
        print(f"{w} {i + 1 - (0 if w == 'A' else 50):2d}/50 {m.sample_id}: register {r1['status']} "
              f"{r1.get('latency_s')} s, pay {r2['status']} {r2.get('latency_s')} s", flush=True)
    return rows


def readback(net, a, dep, common):
    s, _ = subset(a)
    tok, led = contracts(net, dep)
    t_wait = time.time()
    while net.w3.eth.block_number < dep.get("last_block", 0) + 2:       # 2 confirmations, as in Step 7
        if a.network == "anvil":
            net.w3.provider.make_request("evm_mine", [])                 # automine makes no block without a tx
        elif time.time() - t_wait > 600:
            sys.exit("no 2 confirmations after 10 min: RPC stuck? re-run 'readback' later")
        else:
            time.sleep(2)
    last = net.w3.eth.block_number - 2
    ev = {}
    for lo in range(dep["first_block"], last + 1, PAGE):
        for e in led.events.SessionSettled().get_logs(from_block=lo, to_block=min(lo + PAGE - 1, last)):
            ev.setdefault(bytes(e["args"]["ref"]), []).append(int(e["args"]["amount"]))
    rows = []
    _, fh = rh.load_data(a.support)
    for _, m in s.iterrows():
        payload, _ = rh.row_fields(m, fh)
        _, ref = rh.rec_ref(payload)
        got = ev.get(bytes(ref), [])
        rows.append(dict(scenario_id="T6-02", hypothesis="H1; H5", sample_id=m.sample_id,
                         window="A" if m.name < 50 else "B", reference_fen=int(m.amount_fen), events=len(got),
                         event_amount_fen=got[0] if got else None,
                         match=int(len(got) == 1 and got[0] == int(m.amount_fen)), to_block=last,
                         network=a.network, rpc=net.rpc_name, **common))
    df = pd.DataFrame(rows)
    print(f"T6-02 read-back: {int(df.match.sum())}/{len(df)} sessions match; events {int(df.events.sum())}", flush=True)
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["deploy", "window", "readback", "all"])
    ap.add_argument("--network", choices=["sepolia", "anvil"], required=True)
    ap.add_argument("--window", choices=["A", "B"])
    ap.add_argument("--keyfile", default="~/.ape/accounts/chargeledger.json")
    ap.add_argument("--rpc-name", default="alchemy")
    ap.add_argument("--anvil", default="anvil")
    ap.add_argument("--port", type=int, default=8595)
    ap.add_argument("--anvil-block-time", type=int, default=0, help="rehearsal only: mine every N seconds")
    ap.add_argument("--limit", type=int, default=0, help="rehearsal only: sessions per window")
    ap.add_argument("--support", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--commit", required=True)
    a = ap.parse_args()
    if a.network == "sepolia" and a.limit:
        sys.exit("--limit is for Anvil rehearsals only")
    if a.network == "anvil" and a.step != "all":
        sys.exit("on Anvil use the step 'all' (the node does not survive between calls)")
    for sub in ("raw", "logs"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)
    common = dict(git_commit=a.commit, run_date=datetime.date.today().isoformat(), machine=platform.node())
    if a.step == "window" and not a.window:
        sys.exit("--window A or B is required")
    net = Net(a)
    lat_file = os.path.join(a.out, "raw", "T5-02_latency.csv" if a.network == "sepolia" else "T5-02_anvil_gas.csv")
    meta_path = os.path.join(a.out, "logs", f"T5-02_{a.network}_meta.json")
    meta = json.load(open(meta_path)) if (os.path.exists(meta_path) and a.network == "sepolia") else {}
    meta.setdefault("runs", []).append({
        "step": a.step, "window": a.window, "started_utc": utc(), "command": " ".join(sys.argv),
        "python": platform.python_version(), "os": platform.platform(), "account": net.me, "chain_id": net.chain_id,
        "rpc": net.rpc_name,
        "source_sha256": {f: rh.sha256_file(os.path.join(rh.CONTRACTS, f)) for f in ("ChargeLedger.vy", "CLTToken.vy")}
        | {f: rh.sha256_file(os.path.join(HERE, f)) for f in ("run_h3_h4.py", "run_sepolia.py")}})
    tx_rows = []
    try:
        if a.step in ("deploy", "all"):
            dep, rows = deploy(net, a, common)
            tx_rows += [dict(scenario_id="T5-02", window="setup", sample_id="", step="deploy", **r) for r in rows]
        else:
            dep = json.load(open(deployment_path(a)))
        if a.network == "anvil" and a.anvil_block_time:          # rehearsal: slow blocks after the setup
            net.w3.provider.make_request("evm_setAutomine", [False])
            net.w3.provider.make_request("evm_setIntervalMining", [a.anvil_block_time])
        if a.step in ("window", "all"):
            for w in ([a.window] if a.step == "window" else ["A", "B"]):
                rows = window(net, a, dep, w, common)
                tx_rows += [dict(r, step=f"window {w}") for r in rows]
                dep["last_block"] = max([r.get("block_number") or 0 for r in rows] + [dep.get("last_block", 0)])
                json.dump(dep, open(deployment_path(a), "w"), indent=1)
        if a.step in ("readback", "all"):
            df = readback(net, a, dep, common)
            df.to_csv(os.path.join(a.out, "raw", "T6-02_readback.csv" if a.network == "sepolia"
                                   else "T6-02_anvil_readback.csv"), index=False)
    finally:
        if tx_rows:                       # every transaction is written, also after an interruption
            df = pd.DataFrame(tx_rows)
            df["network"], df["rpc"] = a.network, net.rpc_name
            for k, v in common.items():
                df[k] = v
            if a.network == "sepolia" and os.path.exists(lat_file):     # windows run on different days: append
                df = pd.concat([pd.read_csv(lat_file), df], ignore_index=True)
            df.to_csv(lat_file, index=False)
        meta["runs"][-1]["finished_utc"] = utc()
        meta["runs"][-1]["transactions_written"] = len(tx_rows)
        json.dump(meta, open(meta_path, "w"), indent=1)
        net.close()

if __name__ == "__main__":
    main()
