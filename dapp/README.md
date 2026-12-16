# ChargeLedger DApp

A browser front end for the settlement contract **ChargeLedgerF3** (variant F3 of the paper: record hash computed on
chain at registration, one-time settlement flag) and the test token **CLTToken** (CLT, 2 decimals, no monetary value).
It lets an operator register one of the 1,100 replayed Jiaxing sessions and a payer check the bill and pay it, and it
shows what the contract rejects: a second payment, a changed record, a wrong amount and a payment from another account.

The DApp is a demonstration. It is not part of any registered scenario and writes nothing to `results/`. Bills follow
our tariff specification (published time-of-use rates, start-time rule, 0.20 CNY service fee), not the operator's
billing rule (paper Sect. 5.1).

## Files
| File | Content |
|---|---|
| `index.html`, `app.js`, `style.css` | the DApp (plain HTML and JavaScript, no build step) |
| `vendor/ethers.umd.min.js` | ethers v6.17.0 (MIT, `vendor/ethers-LICENSE.md`), bundled so the page works offline |
| `abi/*.json`, `sessions.json` | contract ABIs and the 1,100 sessions with their records, refs, record hashes and reference bills; built by `build_dapp_data.py` (no user identifiers) |
| `deploy_dapp.py` | deploys CLTToken + ChargeLedgerF3, makes the deployer owner and operator, mints CLT to the payers and writes `deployment.<network>.json` |
| `deployment.sepolia.json` | written by `deploy_dapp.py --network sepolia`: addresses of the Sepolia deployment (no keys); commit it. `deployment.anvil.json` is local and ignored by git |

## Run locally (no wallet, about 2 minutes)
Pilot venv (`requirements-pilot.txt`) and Anvil on PATH. From the repository root:
```
anvil                                            # terminal 1, leave it running
python3 -I dapp/build_dapp_data.py               # terminal 2: ABIs + sessions.json (only after a contract change)
python3 -I dapp/deploy_dapp.py --network anvil   # deploys to Anvil, writes dapp/deployment.anvil.json
python3 -m http.server 8000 --directory dapp     # serve the page
```
Open <http://localhost:8000/?net=anvil> and click **Local Anvil**. Account #0 is owner and operator, account #1 the
payer (1,000 CLT). Restarting Anvil erases the chain: run `deploy_dapp.py` again.
With MetaMask instead: click **Connect MetaMask**; the page adds the Anvil network (chain 31337, RPC
`http://127.0.0.1:8545`). Import Anvil's test keys only into a separate test profile.

## Deploy on Sepolia
Same key handling as `experiments/run_sepolia.py`: the RPC URL and the keystore passphrase come from the shell and are
never written to a file.
```
export SEPOLIA_RPC_URL=...      # e.g. the Alchemy URL used for T5-02
export CL_PASSPHRASE=...
python3 -I dapp/deploy_dapp.py --network sepolia --keyfile ~/.ape/accounts/chargeledger.json \
    --payer 0x<MetaMask account that will pay> [--operator 0x<MetaMask account that will register>]
```
The deployer becomes owner and operator; `--operator` adds the MetaMask account you will register with, so both roles
can be shown from the browser. Keep about 0.02 SepoliaETH on the deployer (the ledger alone uses about 7.6 million gas
under the schedule Sepolia runs) and some on the payer (one session costs about 0.001 SepoliaETH at 1 gwei).
Commit `dapp/deployment.sepolia.json`; then open <http://localhost:8000/?net=sepolia> and click **Connect MetaMask**.

The page is static, so it can also be published with GitHub Pages (folder `dapp/`); MetaMask works on any https page.

## What the page shows
1. **Charging session**: pick one of the 1,100 sessions. The record P (eight fields) is shown with its `ref`, the
   SHA-256 record hash computed in the browser and, once registered, the hash stored on chain (✓ when they match).
2. **Operator registers**: `register_session(P, payer, station, 0)`; the contract hashes P itself and snapshots the
   rate of the start-time tier. The station is one of the ten fixed recipient addresses of `run_sepolia.py`.
3. **Payer checks and pays**: *Approve CLT* once, *Quote bill* calls `quote_payload(P)` (every check of a payment,
   no transaction), *Pay* sends `pay_session(P, quoted amount)`. The quote is compared with the reference bill.
4. **Try to cheat**: each attempt is first simulated and shows the revert reason of the contract:
   pay again → `already settled`; energy −10% → `hash mismatch`; 0.01 CNY less → `quote mismatch`;
   another account → `not payer` (simulated only). Tick *send failing transactions to the chain* to send the
   attempt anyway (gas limit 400,000), so the failed transaction appears on Sepolia Etherscan.
   **Order matters.** `pay_session` checks, in this order: unknown session, payer, already settled, hash,
   amount. On a session that is already settled, *energy −10%* and *0.01 CNY less* therefore also show
   `already settled` (checked on Anvil, 14/12/2026). To see `hash mismatch` and `quote mismatch`, try them on a
   session that is **registered but not yet paid**; *pay again* works only after the session is paid. The
   *energy −10%* attempt changes only the record shown on the page and restores it after about 6 seconds.
5. **Activity** logs every call with block, confirmation time, gas, fee and a link to the explorer; **Settled on
   chain** lists the `SessionSettled` events of the ledger.

## Demo outline for the video (about 9 minutes)
Problem (0:45) → architecture, Fig. 1 and the variants table (1:00) → `ChargeLedgerF3.vy` and `ape test` (1:15) →
DApp: connect, pick a session, register (1:30) → the attacks and the payment (1:30, order below) → the transactions and the
`SessionSettled` event on Sepolia Etherscan, or, on a local Anvil chain, with `cast receipt <tx> status` and
`cast receipt <tx> logs` after `export ETH_RPC_URL=http://127.0.0.1:8545` (1:00) → off-chain analysis instead of AI (track without AI/ML):
`make runs-t1-05`, our tariff vs the operator's amounts (0:45) → results (1:15).
Order for the DApp part, so that each attack shows its own revert reason:
1. As operator (account #0), register a session that has not been used before, for example R012.
2. Switch to the payer (account #1); *Approve CLT* once if the allowance is not yet "unlimited".
3. **Before paying:** *energy −10%* → `hash mismatch`; *0.01 CNY less* → `quote mismatch`;
   *another account* → `not payer`.
4. *Quote bill*, then *Pay* (the on-chain bill equals the reference bill).
5. *Pay the same session again* → `already settled`.

The first payment to a station also creates the station's token balance slot, which costs extra gas (paper
Sect. 5.4; the first payment in the DApp on Anvil used 100,314 gas). A later payment to the same station should
use less; this has not been measured in the DApp, so check the Activity log before saying it in the video.
Never show a private key, the keystore passphrase or the RPC URL on screen.
