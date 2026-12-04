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
  python3 -I run_sepolia.py window --window A --only-missing --network sepolia ...   # finish an interrupted window
  python3 -I run_sepolia.py all --network anvil --anvil "$(which anvil)" ...   # rehearsal + reference gas
  python3 -I run_sepolia.py <step> --network anvil --anvil-url http://127.0.0.1:8595 ...   # steps on a running Anvil
Common options: --support ../data_prep --out ../results --commit <git commit>

Safety rules (results/DEVIATIONS.md row 17, after window A ran out of SepoliaETH on 03/12):
  * what is done is read from the contract (sessions(ref).payer / .settled), never from the CSV: with
    --only-missing a settled session is skipped, a registered but unpaid one is only paid, the rest get both calls;
    without it a window that already has a registered session is refused
  * before a window: the plan and the balance are printed; the window is refused when the balance is below 3 x the
    cost estimated from the mean gas already measured on the same network at the current base fee + tip
  * a transaction the RPC refuses before broadcast is "send_error" (valid = 0), with no 120 s wait; "insufficient
    funds" stops the window at once
  * rows are written after every session (atomic replace), so an interruption keeps every finished session
  * window B is refused until the 50 window-A sessions are settled on chain (override: --force)
  * every row carries run_id (start time of the run), segment (A1, A2, ... per run of that window), valid, invalid_reason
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


def _redact(text):
    """Remove the RPC URL (it carries the API key) from any text that is printed or logged."""
    import re
    for u in (os.environ.get("SEPOLIA_RPC_URL", ""), ):
        if len(u) >= 20:
            text = text.replace(u, "<RPC-URL-REDACTED>")
    return re.sub(r"(/v2/|/v3/|apikey=|api_key=|key=)[A-Za-z0-9_-]{8,}", lambda m: m.group(1) + "<API-KEY-REDACTED>", text)


def _excepthook(tp, val, tb):
    """Tracebacks of failed requests contain the URL; make.sepolia-* tees them into results/logs."""
    import traceback
    sys.stderr.write(_redact("".join(traceback.format_exception(tp, val, tb))))


sys.excepthook = _excepthook


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")


class Net:
    def __init__(self, a):
        self.a, self.proc = a, None
        if a.network == "anvil" and a.anvil_url:                     # attach to a running node (resume tests)
            url, self.rpc_name = a.anvil_url, "local anvil"
        elif a.network == "anvil":
            self.proc = subprocess.Popen([a.anvil, "--port", str(a.port), "--silent"]
                                         + (["--hardfork", a.hardfork] if a.hardfork else []),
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
            if a.step in ("deploy", "all"):                          # later steps keep the balance (funding tests)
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
            except Exception as e:                                   # e.g. "already known" / "insufficient funds"
                hashes.append(f"send error: {str(e)[:80]}")
            if not any(x.startswith("0x") for x in hashes):          # never broadcast: no receipt can come
                err = hashes[-1]
                funds = "insufficient funds" in err.lower()
                return dict(function=function, label=label, status="send_error", attempts=len(hashes), nonce=nonce,
                            sent_utc=sent_first, tx_hash=err, latency_s=None, valid=0, fatal=funds,
                            invalid_reason="rejected by the RPC before broadcast" + (": insufficient funds" if funds else ""))
            deadline = t_send + TIMEOUT_S
            try:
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
            except KeyboardInterrupt:                                # keep the hash: the tx may still be mined
                return dict(function=function, label=label, status="interrupted", attempts=len(hashes), nonce=nonce,
                            sent_utc=sent_first, tx_hash=";".join(hashes), latency_s=None, valid=0, interrupted=True,
                            invalid_reason="run interrupted (Ctrl+C) while waiting for the receipt; outcome read "
                                           "from the contract by the next run")
            if rec is not None:
                break
        t_rec, wall_rec = time.monotonic(), time.time()
        if rec is None:
            funds = any("insufficient funds" in x.lower() for x in hashes)
            return dict(function=function, label=label, status="timeout", attempts=len(hashes), nonce=nonce,
                        sent_utc=sent_first, tx_hash=";".join(hashes), latency_s=None, fatal=funds,
                        **(dict(valid=0, invalid_reason="not mined and a re-send was refused: insufficient funds")
                           if funds else {}))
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


def label(a):
    """File label: 'sepolia', 'anvil', or 'anvil_<hardfork>' for a supplementary Anvil reference."""
    return f"anvil_{a.hardfork}" if (a.network == "anvil" and a.hardfork) else a.network


def deployment_path(a):
    return os.path.join(a.out, "logs", f"T5-02_{label(a)}_deployment.json")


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


def chain_state(led, ref):
    """'settled', 'registered' (not paid) or 'new', read from the contract."""
    st = led.functions.sessions(ref).call()
    assert len(st) == 9, st                                 # Session struct: payer is field 3, settled field 8
    if st[3] == "0x0000000000000000000000000000000000000000":
        return "new"
    return "settled" if st[8] else "registered"


def window_rows(s, w):
    return s.iloc[:50] if w == "A" else s.iloc[50:]


def plan(net, a, dep, w):
    """Per session of the window: (row, payload, minute, ref, rec_h, state). Refuses unsafe starts."""
    s, fh = subset(a)
    tok, led = contracts(net, dep)
    if w == "B" and not a.force and not a.limit:          # a --limit rehearsal never completes window A
        open_a = [m.sample_id for _, m in window_rows(s, "A").iterrows()
                  if chain_state(led, rh.rec_ref(rh.row_fields(m, fh)[0])[1]) != "settled"]
        if open_a:
            sys.exit(f"window B refused: {len(open_a)} window-A sessions are not settled on chain "
                     f"({', '.join(open_a[:5])}{' ...' if len(open_a) > 5 else ''}); finish A first or pass --force")
    part = window_rows(s, w)
    if a.limit:
        part = part.head(a.limit)                       # rehearsal only
    out = []
    for i, m in part.iterrows():
        payload, minute = rh.row_fields(m, fh)
        rec_h, ref = rh.rec_ref(payload)
        out.append((i, m, payload, minute, ref, rec_h, chain_state(led, ref)))
    started = [x[1].sample_id for x in out if x[6] != "new"]
    if started and not a.only_missing:
        sys.exit(f"window {w} refused: {len(started)} of its sessions are already registered on chain "
                 f"({', '.join(started[:5])}{' ...' if len(started) > 5 else ''}); use --only-missing to finish it")
    return out


def check_budget(net, a, todo, lat_file):
    """Balance must cover 3 x the cost of the planned calls at the mean gas measured on this network."""
    n_full = sum(1 for x in todo if x[6] == "new")
    n_pay = sum(1 for x in todo if x[6] == "registered")
    bal = net.w3.eth.get_balance(net.me)
    blk = net.w3.eth.get_block("latest")
    _, tip = net.fees()
    price = blk["baseFeePerGas"] + tip
    gas = {}
    if os.path.exists(lat_file):
        d = pd.read_csv(lat_file)
        d = d[(d.status == "success") & d.function.isin(["register_session", "pay_session"])]
        gas = d.groupby("function").gas_used.mean().to_dict()
    need = (n_full * (gas.get("register_session", 0) + gas.get("pay_session", 0))
            + n_pay * gas.get("pay_session", 0)) * price / 1e18
    print(f"plan: {n_full} sessions register + pay, {n_pay} pay only, "
          f"{len(todo) - n_full - n_pay} already settled (skipped); balance {bal / 1e18:.6f} ETH; "
          f"estimate {need:.6f} ETH at {price / 1e9:.3f} gwei"
          + ("" if gas else " (no gas measured yet on this network: estimate not available)"), flush=True)
    if bal == 0 or bal / 1e18 < 3 * need:
        sys.exit(f"refused: balance {bal / 1e18:.6f} ETH is below 3 x the estimate ({3 * need:.6f} ETH); top up first")


def window(net, a, dep, w, common, emit):
    tok, led = contracts(net, dep)
    todo = plan(net, a, dep, w)
    check_budget(net, a, todo, emit.lat_file)
    for i, m, payload, minute, ref, rec_h, state in todo:
        n = i + 1 - (0 if w == "A" else 50)
        if state == "settled":
            print(f"{w} {n:2d}/50 {m.sample_id}: already settled on chain, skipped", flush=True)
            continue
        station = STATIONS[int(m.charging_post_id) % 10]
        r1 = None
        if state == "new":
            r1 = net.transact(led.functions.register_session(ref, rec_h, payload[4], minute, net.me, station, 0),
                              "register_session", m.sample_id)
        if r1 is not None and r1.get("interrupted"):
            r2 = dict(function="pay_session", label=m.sample_id, status="skipped", valid=0,
                      invalid_reason="not attempted: its register did not succeed")
        elif r1 is None or r1["status"] == "success":
            r2 = net.transact(led.functions.pay_session(payload, int(m.amount_fen)), "pay_session", m.sample_id)
        else:
            r2 = dict(function="pay_session", label=m.sample_id, status="skipped", valid=0,
                      invalid_reason="not attempted: its register did not succeed")
        rows = [dict(scenario_id="T5-02", window=w, sample_id=m.sample_id, reference_fen=int(m.amount_fen),
                     resume="pay only (registered in an earlier run)" if r1 is None else "", **r)
                for r in ([r1] if r1 else []) + [r2]]
        emit(rows, f"window {w}")
        print(f"{w} {n:2d}/50 {m.sample_id}: register "
              f"{'(on chain already)' if r1 is None else r1['status']} {'' if r1 is None else r1.get('latency_s')} s, "
              f"pay {r2['status']} {r2.get('latency_s')} s", flush=True)
        if any(r.get("interrupted") for r in rows):
            raise KeyboardInterrupt
        if any(r.get("fatal") for r in rows):
            sys.exit(f"window {w} stopped: insufficient funds; top up, then re-run with --only-missing")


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
    page = a.page or PAGE
    for lo in range(dep["first_block"], last + 1, page):
        for attempt in range(4):                                  # Week 4: 3 retries with back-off
            try:
                logs = led.events.SessionSettled().get_logs(from_block=lo, to_block=min(lo + page - 1, last))
                break
            except Exception as e:
                body = getattr(getattr(e, "response", None), "text", "")[:300]
                if attempt == 3:
                    sys.exit(_redact(f"eth_getLogs failed for blocks {lo}-{min(lo + page - 1, last)} (page {page}): "
                                     f"{type(e).__name__}: {str(e)[:200]} {body} | A provider may limit the block range of "
                                     f"eth_getLogs (free tiers: 10 blocks): re-run with --page 10"))
                time.sleep(2 ** attempt)
        for e in logs:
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
                         match=int(len(got) == 1 and got[0] == int(m.amount_fen)), to_block=last, page_blocks=page,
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
    ap.add_argument("--hardfork", default="", help="Anvil only, supplementary: hardfork passed to Anvil; "
                    "files are named T5-02_anvil_<hardfork>_* so the reference of the plan is kept")
    ap.add_argument("--page", type=int, default=0, help="blocks per eth_getLogs call in the read-back (default 100)")
    ap.add_argument("--anvil-url", default="", help="tests only: use a running Anvil instead of starting one")
    ap.add_argument("--only-missing", action="store_true", help="finish a window: skip what is settled on chain")
    ap.add_argument("--force", action="store_true", help="start window B although window A is not complete")
    ap.add_argument("--port", type=int, default=8595)
    ap.add_argument("--anvil-block-time", type=int, default=0, help="rehearsal only: mine every N seconds")
    ap.add_argument("--limit", type=int, default=0, help="rehearsal only: sessions per window")
    ap.add_argument("--support", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--commit", required=True)
    a = ap.parse_args()
    if a.network == "sepolia" and a.limit:
        sys.exit("--limit is for Anvil rehearsals only")
    if a.network == "anvil" and a.step != "all" and not a.anvil_url:
        sys.exit("on Anvil use the step 'all' (the node does not survive between calls) or --anvil-url")
    for sub in ("raw", "logs"):
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)
    common = dict(git_commit=a.commit, run_date=datetime.date.today().isoformat(), machine=platform.node())
    if a.step == "window" and not a.window:
        sys.exit("--window A or B is required")
    net = Net(a)
    if a.hardfork and a.network != "anvil":
        sys.exit("--hardfork is for Anvil only")
    lat_file = os.path.join(a.out, "raw", "T5-02_latency.csv" if a.network == "sepolia" else f"T5-02_{label(a)}_gas.csv")
    meta_path = os.path.join(a.out, "logs", f"T5-02_{label(a)}_meta.json")
    keep = a.network == "sepolia" or a.anvil_url                  # runs accumulate; a fresh Anvil starts over
    if not keep and os.path.exists(lat_file):
        os.remove(lat_file)
    meta = json.load(open(meta_path)) if (os.path.exists(meta_path) and keep) else {}
    run_id = utc()
    meta.setdefault("runs", []).append({
        "step": a.step, "window": a.window, "only_missing": a.only_missing, "started_utc": run_id,
        "command": " ".join(sys.argv),
        "python": platform.python_version(), "os": platform.platform(), "account": net.me, "chain_id": net.chain_id,
        "rpc": net.rpc_name, "hardfork": a.hardfork or "default",
        "client": net.w3.client_version,
        "source_sha256": {f: rh.sha256_file(os.path.join(rh.CONTRACTS, f)) for f in ("ChargeLedger.vy", "CLTToken.vy")}
        | {f: rh.sha256_file(os.path.join(HERE, f)) for f in ("run_h3_h4.py", "run_sepolia.py")}})
    json.dump(meta, open(meta_path, "w"), indent=1)

    def segment(w):                                    # A1, A2, ...: valid earlier runs of the same window + 1
        n = sum(1 for r in meta["runs"][:-1] if r.get("step") in ("window", "all") and r.get("valid", True)
                and r.get("transactions_written", 0) > 0 and (r.get("window") == w or r.get("step") == "all"))
        return f"{w}{n + 1}"

    written = [0]

    def emit(rows, step):
        """Append rows to the raw file at once (write to a temporary file, then an atomic replace)."""
        df = pd.DataFrame([dict(r, step=step) for r in rows])
        df = df.drop(columns=[c for c in ("fatal", "interrupted") if c in df.columns])
        df["network"], df["rpc"] = a.network, net.rpc_name
        for k, v in common.items():
            df[k] = v
        df["run_id"] = run_id
        df["segment"] = [segment(w) if w in ("A", "B") else w for w in df.window]
        if "valid" not in df.columns:
            df["valid"] = 1
        df["valid"] = df["valid"].fillna(1).astype(int)
        if "invalid_reason" not in df.columns:
            df["invalid_reason"] = ""
        if os.path.exists(lat_file):
            old = pd.read_csv(lat_file)
            df = pd.concat([old, df], ignore_index=True)[list(old.columns) + [c for c in df.columns if c not in old.columns]]
        tmp = lat_file + ".tmp"
        df.to_csv(tmp, index=False)
        os.replace(tmp, lat_file)
        written[0] += len(rows)
        blocks = [r.get("block_number") or 0 for r in rows]
        if dep_ref and max(blocks) > dep_ref[0].get("last_block", 0):
            dep_ref[0]["last_block"] = max(blocks)
            json.dump(dep_ref[0], open(deployment_path(a), "w"), indent=1)

    emit.lat_file = lat_file
    dep_ref = []
    try:
        if a.step in ("deploy", "all"):
            dep, rows = deploy(net, a, common)
            dep_ref.append(dep)
            emit([dict(scenario_id="T5-02", window="setup", sample_id="", **r) for r in rows], "deploy")
        else:
            dep = json.load(open(deployment_path(a)))
            dep_ref.append(dep)
        if a.network == "anvil" and a.anvil_block_time:          # rehearsal: slow blocks after the setup
            net.w3.provider.make_request("evm_setAutomine", [False])
            net.w3.provider.make_request("evm_setIntervalMining", [a.anvil_block_time])
        if a.step in ("window", "all"):
            for w in ([a.window] if a.step == "window" else ["A", "B"]):
                window(net, a, dep, w, common, emit)
        if a.step in ("readback", "all"):
            df = readback(net, a, dep, common)
            df.to_csv(os.path.join(a.out, "raw", "T6-02_readback.csv" if a.network == "sepolia"
                                   else f"T6-02_{label(a)}_readback.csv"), index=False)
    finally:
        meta["runs"][-1]["finished_utc"] = utc()
        meta["runs"][-1]["transactions_written"] = written[0]
        json.dump(meta, open(meta_path, "w"), indent=1)
        net.close()

if __name__ == "__main__":
    main()
