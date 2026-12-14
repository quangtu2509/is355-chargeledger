#!/usr/bin/env python3
"""Deploy the DApp contracts (CLTToken + ChargeLedgerF3) and write dapp/deployment.<network>.json.

The DApp is a demonstration of variant F3 (record hashed on chain at registration). It is not part of any
registered scenario; nothing here writes to results/.

  Local (Anvil, no real keys): start `anvil` in another terminal, then
      python3 -I dapp/deploy_dapp.py --network anvil
  Anvil's first account (publicly known test key) becomes owner and operator, its second account the payer.

  Sepolia (same key handling as experiments/run_sepolia.py; no key or RPC URL is ever written to a file):
      export SEPOLIA_RPC_URL=...   CL_PASSPHRASE=...
      python3 -I dapp/deploy_dapp.py --network sepolia --keyfile ~/.ape/accounts/chargeledger.json \
          --payer 0xYourPayerAccount [--operator 0x...] [--mint-clt 1000]
  The deployer becomes owner and operator. Each --payer receives --mint-clt test tokens (CLT, no value).
  Deployment costs about 7.6 million gas for the ledger under the Amsterdam schedule (about 0.008 ETH at 1 gwei),
  plus the token: keep about 0.02 SepoliaETH on the deployer.
"""
import argparse, datetime, json, os, re, sys, time

from eth_account import Account
from vyper import compile_code
from web3 import Web3

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CONTRACTS = os.path.join(ROOT, "pilot", "contracts")
OUT = os.path.join(ROOT, "dapp")
RATES = [3784, 9014, 12064]
SERVICE_FEE = 20
# the ten station addresses of experiments/run_sepolia.py (no private key exists for them)
STATIONS = [Web3.to_checksum_address(Web3.keccak(f"chargeledger-station-{i}".encode())[:20]) for i in range(10)]
ANVIL_KEYS = [  # Anvil's default test accounts 0 and 1 (mnemonic "test test ... junk"; public, local use only)
    "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80",
    "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d",
]
EXPLORER = {11155111: "https://sepolia.etherscan.io", 31337: ""}


def redact(text):
    u = os.environ.get("SEPOLIA_RPC_URL", "")
    if u:
        text = text.replace(u, "<RPC-URL-REDACTED>")
    return re.sub(r"(/v2/|/v3/|apikey=|api_key=|key=)[A-Za-z0-9_-]{8,}", lambda m: m.group(1) + "<REDACTED>", text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--network", choices=["anvil", "sepolia"], required=True)
    ap.add_argument("--rpc", default="http://127.0.0.1:8545", help="Anvil only")
    ap.add_argument("--keyfile", default="~/.ape/accounts/chargeledger.json", help="Sepolia only")
    ap.add_argument("--payer", action="append", default=[], help="address that receives CLT (repeatable)")
    ap.add_argument("--operator", action="append", default=[], help="extra operator address (repeatable)")
    ap.add_argument("--mint-clt", type=int, default=1000, help="CLT minted to each payer (1 CLT = 100 fen)")
    a = ap.parse_args()

    if a.network == "anvil":
        w3 = Web3(Web3.HTTPProvider(a.rpc))
        acct = Account.from_key(ANVIL_KEYS[0])
        payers = a.payer or [Account.from_key(ANVIL_KEYS[1]).address]
    else:
        url = os.environ.get("SEPOLIA_RPC_URL")
        pw = os.environ.get("CL_PASSPHRASE")
        if not url or not pw:
            sys.exit("set SEPOLIA_RPC_URL and CL_PASSPHRASE in the shell (never in a file of the repository)")
        w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 60}))
        acct = Account.from_key(Account.decrypt(json.load(open(os.path.expanduser(a.keyfile))), pw))
        payers = a.payer
        if not payers:
            sys.exit("give at least one --payer address (the MetaMask account that will pay in the demo)")
    if not w3.is_connected():
        sys.exit("RPC not reachable" + ("" if a.network == "sepolia" else f": is anvil running on {a.rpc}?"))
    chain_id = w3.eth.chain_id
    if a.network == "sepolia" and chain_id != 11155111:
        sys.exit(f"not Sepolia (chain id {chain_id})")
    me = acct.address
    bal = w3.eth.get_balance(me)
    print(f"deployer {me}, chain {chain_id}, balance {w3.from_wei(bal, 'ether')} ETH", flush=True)

    def send(fn_or_ctor, what):
        tx = fn_or_ctor.build_transaction({"from": me, "nonce": w3.eth.get_transaction_count(me, "pending"),
                                           "chainId": chain_id})
        tx["gas"] = int(w3.eth.estimate_gas({k: v for k, v in tx.items() if k != "gas"}) * 1.2) + 10_000
        h = w3.eth.send_raw_transaction(acct.sign_transaction(tx).raw_transaction)
        r = w3.eth.wait_for_transaction_receipt(h, timeout=300)
        assert r.status == 1, f"{what} reverted"
        print(f"  {what}: gas {r.gasUsed:,}, block {r.blockNumber}, tx 0x{bytes(r.transactionHash).hex()}", flush=True)
        return r

    art = {}
    for name in ("CLTToken", "ChargeLedgerF3"):
        out = compile_code(open(os.path.join(CONTRACTS, name + ".vy")).read(), output_formats=["abi", "bytecode"])
        art[name] = (out["abi"], out["bytecode"])
    r_tok = send(w3.eth.contract(abi=art["CLTToken"][0], bytecode=art["CLTToken"][1]).constructor(), "deploy CLTToken")
    token = w3.eth.contract(address=r_tok.contractAddress, abi=art["CLTToken"][0])
    r_led = send(w3.eth.contract(abi=art["ChargeLedgerF3"][0], bytecode=art["ChargeLedgerF3"][1])
                 .constructor(token.address, RATES, SERVICE_FEE), "deploy ChargeLedgerF3")
    led = w3.eth.contract(address=r_led.contractAddress, abi=art["ChargeLedgerF3"][0])
    for op in [me] + a.operator:
        send(led.functions.set_operator(Web3.to_checksum_address(op), True), f"set_operator {op}")
    for p in payers:
        send(token.functions.mint(Web3.to_checksum_address(p), a.mint_clt * 100), f"mint {a.mint_clt} CLT to {p}")

    dep = dict(network=a.network, chainId=chain_id, explorer=EXPLORER.get(chain_id, ""),
               rpc=a.rpc if a.network == "anvil" else "", token=token.address, ledger=led.address,
               deployBlock=r_tok.blockNumber, owner=me, operators=[me] + a.operator, payers=payers,
               stations=STATIONS, rates_1e4=RATES, service_fee_fen=SERVICE_FEE, variant="F3",
               deployedUtc=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    path = os.path.join(OUT, f"deployment.{a.network}.json")
    json.dump(dep, open(path, "w"), indent=1)
    print(f"wrote {os.path.relpath(path, ROOT)}: token {token.address}, ledger {led.address}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                       # never print the RPC URL (it carries the API key)
        sys.exit(redact(f"{type(e).__name__}: {e}"))
