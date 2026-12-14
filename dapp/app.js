/* ChargeLedger DApp: front end for ChargeLedgerF3 + CLTToken (ethers v6, no build step).
   Data: abi/*.json, sessions.json (built by build_dapp_data.py), deployment.<network>.json (deploy_dapp.py). */
"use strict";
const { ethers } = window;
const $ = (id) => document.getElementById(id);
const ZERO = ethers.ZeroAddress;
const PAYLOAD_T = ["bytes32", "bytes32", "uint256", "uint256", "uint256", "uint256", "uint256", "uint256"];
const FIELDS = ["schema tag", "source-file hash", "source row", "post id", "energy (Wh)", "start minute",
                "historical gross (fen)", "historical paid (fen)"];
const coder = ethers.AbiCoder.defaultAbiCoder();

const S = {
  deployments: {}, dep: null, abi: {}, sessions: [], byRef: new Map(),
  provider: null, signer: null, account: null, mode: null, localAccounts: [],
  led: null, tok: null, ledRO: null, sel: null, isOwner: false, isOperator: false, lastQuote: null,
};

/* ---------------------------------------------------------------- helpers */
const cny = (fen) => (Number(fen) / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " CNY";
const short = (a) => (a ? a.slice(0, 6) + "…" + a.slice(-4) : "–");
const now = () => new Date().toLocaleTimeString("en-GB");
const kwh = (wh) => (Number(wh) / 1000).toLocaleString("en-US", { maximumFractionDigits: 3 }) + " kWh";

function explorerLink(kind, value) {
  const base = S.dep && S.dep.explorer;
  if (!base || !value) return value ? `<span class="mono small">${value}</span>` : "";
  return `<a class="mono small" target="_blank" rel="noopener" href="${base}/${kind}/${value}">${kind === "tx" ? short(value) : value}</a>`;
}

function reason(e) {
  const cands = [e && e.reason, e && e.revert && e.revert.args && e.revert.args[0],
    e && e.info && e.info.error && e.info.error.data && e.info.error.data.message,
    e && e.info && e.info.error && e.info.error.message, e && e.shortMessage, e && e.message];
  for (const c of cands) if (c) return String(c).replace(/^execution reverted:?\s*/i, "");
  return "unknown error";
}

function log(html, cls = "") {
  const li = document.createElement("li");
  li.innerHTML = `<span class="t">${now()}</span><span class="${cls}">${html}</span>`;
  $("log").prepend(li);
  return li;
}

function setBusy(b) { document.querySelectorAll("main button").forEach((x) => { x.disabled = b; }); }

function payloadOf(s, mutate) {
  const p = s.payload.slice();
  if (mutate) mutate(p);
  return p;
}

function localHash(p) { return ethers.sha256(coder.encode(PAYLOAD_T, p)); }

/* ---------------------------------------------------------------- loading */
async function getJSON(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r.json();
}

async function boot() {
  try {
    const [led, tok, ses] = await Promise.all([getJSON("abi/ChargeLedgerF3.json"), getJSON("abi/CLTToken.json"),
      getJSON("sessions.json")]);
    S.abi = { led, tok };
    S.sessions = ses.sessions;
    S.sessions.forEach((s) => S.byRef.set(s.ref.toLowerCase(), s));
  } catch (e) {
    log(`Could not load the DApp data (${e.message}). Serve this folder over HTTP: <span class="mono">python3 -m http.server 8000</span>`, "bad");
    return;
  }
  for (const n of ["sepolia", "anvil"]) {
    try { S.deployments[n] = await getJSON(`deployment.${n}.json`); } catch (_) { /* not deployed */ }
  }
  const names = Object.keys(S.deployments);
  const sel = $("netSelect");
  sel.innerHTML = names.map((n) => `<option value="${n}">${n}</option>`).join("") || `<option>no deployment file</option>`;
  const want = new URLSearchParams(location.search).get("net");
  if (want && S.deployments[want]) sel.value = want;
  chooseDeployment(sel.value);
  sel.onchange = () => { chooseDeployment(sel.value); disconnect(); };
  fillSessionList("");
  log(`Loaded ${S.sessions.length.toLocaleString()} sessions. ${names.length ? "Connect a wallet to start." : "No deployment file: run deploy_dapp.py first."}`);
}

function chooseDeployment(name) {
  S.dep = S.deployments[name] || null;
  $("ledgerAddr").innerHTML = S.dep ? explorerLink("address", S.dep.ledger) : "–";
  $("btnLocal").classList.toggle("hidden", !(S.dep && S.dep.network === "anvil"));
  updateBadge();
}

function updateBadge(chainOk) {
  const b = $("netBadge");
  if (!S.dep) { b.textContent = "no deployment"; b.className = "badge off"; return; }
  if (!S.account) { b.textContent = `${S.dep.network} · not connected`; b.className = "badge"; return; }
  b.textContent = chainOk === false ? `wrong network (need chain ${S.dep.chainId})` : `${S.dep.network} · chain ${S.dep.chainId}`;
  b.className = "badge " + (chainOk === false ? "off" : "on");
}

/* ---------------------------------------------------------------- wallet */
async function connectMetaMask() {
  if (!S.dep) return log("No deployment selected.", "bad");
  if (!window.ethereum) return log("MetaMask not found. Install it, or use “Local Anvil” for a local demo.", "bad");
  S.mode = "metamask";
  S.provider = new ethers.BrowserProvider(window.ethereum);
  await S.provider.send("eth_requestAccounts", []);
  const net = await S.provider.getNetwork();
  if (Number(net.chainId) !== S.dep.chainId) {
    const hex = "0x" + S.dep.chainId.toString(16);
    try {
      await S.provider.send("wallet_switchEthereumChain", [{ chainId: hex }]);
    } catch (e) {
      if (S.dep.network === "anvil") {
        await S.provider.send("wallet_addEthereumChain", [{ chainId: hex, chainName: "Anvil (local)",
          rpcUrls: [S.dep.rpc], nativeCurrency: { name: "ETH", symbol: "ETH", decimals: 18 } }]);
      } else {
        updateBadge(false);
        return log(`Switch MetaMask to ${S.dep.network} (chain ${S.dep.chainId}) and connect again.`, "bad");
      }
    }
    S.provider = new ethers.BrowserProvider(window.ethereum);
  }
  S.signer = await S.provider.getSigner();
  if (!window.__clListeners) {
    window.__clListeners = true;
    window.ethereum.on("accountsChanged", () => { if (S.mode === "metamask") connectMetaMask().catch((e) => log(reason(e), "bad")); });
    window.ethereum.on("chainChanged", () => location.reload());
  }
  await afterConnect();
}

async function connectLocal() {
  if (!S.dep || S.dep.network !== "anvil") return;
  S.mode = "local";
  S.provider = new ethers.JsonRpcProvider(S.dep.rpc);
  try {
    S.localAccounts = (await S.provider.listAccounts()).map((a) => a.address);
  } catch (e) {
    return log(`Anvil not reachable at ${S.dep.rpc}: start <span class="mono">anvil</span> first.`, "bad");
  }
  const sel = $("localAccount");
  const label = (a, i) => `#${i} ${short(a)}${a === S.dep.owner ? " (owner, operator)" : S.dep.payers.includes(a) ? " (payer)" : ""}`;
  sel.innerHTML = S.localAccounts.slice(0, 5).map((a, i) => `<option value="${i}">${label(a, i)}</option>`).join("");
  sel.classList.remove("hidden");
  sel.onchange = () => useLocalAccount(Number(sel.value));
  await useLocalAccount(0);
}

async function useLocalAccount(i) {
  S.signer = await S.provider.getSigner(i);
  $("localAccount").value = String(i);
  await afterConnect();
}

function disconnect() {
  S.provider = S.signer = S.account = S.led = S.tok = S.ledRO = null;
  $("localAccount").classList.add("hidden");
  ["acct", "roles", "ethBal", "cltBal", "allow"].forEach((id) => { $(id).textContent = "–"; });
  updateBadge();
}

async function afterConnect() {
  S.account = await S.signer.getAddress();
  S.led = new ethers.Contract(S.dep.ledger, S.abi.led, S.signer);
  S.ledRO = new ethers.Contract(S.dep.ledger, S.abi.led, S.provider);
  S.tok = new ethers.Contract(S.dep.token, S.abi.tok, S.signer);
  const code = await S.provider.getCode(S.dep.ledger);
  if (code === "0x") {
    updateBadge(false);
    return log(`No contract at ${S.dep.ledger} on this chain. Was the node restarted? Run deploy_dapp.py again.`, "bad");
  }
  updateBadge(true);
  if (!$("payerAddr").value) $("payerAddr").value = (S.dep.payers && S.dep.payers[0]) || S.account;
  log(`Connected ${short(S.account)} (${S.mode === "local" ? "local Anvil account" : "MetaMask"}).`, "ok");
  await refreshAccount();
  await renderSession();
  await loadHistory();
}

async function refreshAccount() {
  if (!S.account) return;
  const [eth, clt, allow, owner, isOp] = await Promise.all([
    S.provider.getBalance(S.account), S.tok.balanceOf(S.account), S.tok.allowance(S.account, S.dep.ledger),
    S.ledRO.owner(), S.ledRO.operators(S.account)]);
  S.isOwner = owner.toLowerCase() === S.account.toLowerCase();
  S.isOperator = isOp;
  $("acct").innerHTML = explorerLink("address", S.account);
  const isPayer = (S.dep.payers || []).some((a) => a.toLowerCase() === S.account.toLowerCase()) || clt > 0n;
  const roles = [S.isOwner && "owner", S.isOperator && "operator", isPayer && "payer"].filter(Boolean);
  $("roles").innerHTML = roles.map((r) => `<span class="role">${r}</span>`).join("");
  $("ethBal").textContent = Number(ethers.formatEther(eth)).toFixed(4);
  $("cltBal").textContent = cny(clt).replace("CNY", "CLT");
  $("allow").textContent = allow > 10n ** 30n ? "unlimited" : cny(allow).replace("CNY", "CLT");
  $("ownerCard").classList.toggle("hidden", !S.isOwner);
}

/* ---------------------------------------------------------------- sessions */
function fillSessionList(q) {
  q = q.trim().toLowerCase();
  const hits = S.sessions.filter((s) => !q || `${s.sample_id} ${s.district} ${s.location} ${s.start_time} ${s.tier}`
    .toLowerCase().includes(q)).slice(0, 300);
  $("sessionSelect").innerHTML = hits.map((s) =>
    `<option value="${s.ref}">${s.sample_id} · ${s.district} · ${s.start_time.slice(0, 16)} · ${kwh(s.energy_wh)} · ${cny(s.reference_amount_fen)}</option>`).join("");
  if (hits.length && (!S.sel || !hits.includes(S.sel))) { $("sessionSelect").value = hits[0].ref; selectSession(hits[0].ref); }
}

function selectSession(ref) {
  S.sel = S.byRef.get(ref.toLowerCase());
  S.lastQuote = null;
  $("quoteBox").innerHTML = "";
  renderSession();
}

async function renderSession(mutated) {
  const s = S.sel;
  if (!s) return;
  $("sessionInfo").innerHTML = `<b>${s.sample_id}</b> · ${s.district}, ${s.location} · post ${s.post_id}<br>
    ${s.start_time} → ${s.end_time} · <b>${kwh(s.energy_wh)}</b> · start tier <b>${s.tier}</b> (${(s.rate_1e4 / 1e4).toFixed(4)} CNY/kWh)<br>
    Reference bill (our tariff): <b>${cny(s.reference_amount_fen)}</b> · operator's recorded amount: ${cny(s.hist_gross_fen)}`;
  const p = mutated || s.payload;
  $("recordTable").innerHTML = FIELDS.map((f, i) => {
    let v = String(p[i]);
    if (i === 0) v = `"${ethers.decodeBytes32String(p[0])}"`;
    if (i === 1) v = short(v);
    const changed = mutated && String(mutated[i]) !== String(s.payload[i]);
    return `<tr><td>${f}</td><td class="mono ${changed ? "changed" : ""}">${v}${changed ? ` (was ${s.payload[i]})` : ""}</td></tr>`;
  }).join("");
  const lh = localHash(p);
  $("refHash").textContent = s.ref;
  $("localHash").textContent = lh;
  const station = S.dep ? S.dep.stations[s.post_id % 10] : "";
  $("stationAddr").innerHTML = station ? explorerLink("address", station) : "–";
  const st = $("chainState");
  if (!S.ledRO) { $("chainHash").textContent = "connect to read"; st.className = "state"; st.textContent = "Not connected."; return; }
  const c = await S.ledRO.sessions(s.ref);
  const registered = c.payer !== ZERO;
  $("chainHash").innerHTML = registered
    ? `${c.record_hash} <span class="${c.record_hash === lh ? "match" : "nomatch"}">${c.record_hash === lh ? "✓ matches" : "✗ differs"}</span>`
    : "–";
  if (!registered) { st.className = "state"; st.innerHTML = "<b>Not registered</b> on this ledger."; return; }
  st.className = "state " + (c.settled ? "settled" : "registered");
  st.innerHTML = `<b>${c.settled ? "Settled" : "Registered, not paid"}</b> · payer ${explorerLink("address", c.payer)} ·
    rate snapshot ${(Number(c.rate) / 1e4).toFixed(4)} CNY/kWh · service fee ${cny(c.service_fee)}`;
}

/* ---------------------------------------------------------------- transactions */
async function runTx(label, contract, method, args, { force = false, from = null } = {}) {
  if (!S.signer) { log("Connect a wallet first.", "bad"); return null; }
  const li = log(`${label}: simulating…`, "pending");
  try {
    const target = from ? S.ledRO : contract;
    await target[method].staticCall(...args, ...(from ? [{ from }] : []));
  } catch (e) {
    const r = reason(e);
    li.lastChild.className = "bad";
    li.lastChild.innerHTML = `${label}: <b>rejected by the contract</b> – “${r}”${force && !from ? " · sending anyway…" : ""}`;
    if (!force || from) return { reverted: true, reason: r };
  }
  const t0 = performance.now();
  try {
    const tx = await contract[method](...args, ...(force ? [{ gasLimit: 400000n }] : []));
    li.lastChild.className = "pending";
    li.lastChild.innerHTML = `${label}: sent ${explorerLink("tx", tx.hash)}, waiting for 1 confirmation…`;
    const rc = await tx.wait();
    const secs = ((performance.now() - t0) / 1000).toFixed(1);
    const fee = rc.gasUsed * (rc.gasPrice || rc.effectiveGasPrice || 0n);
    li.lastChild.className = "ok";
    li.lastChild.innerHTML = `${label}: <b>confirmed</b> in block ${rc.blockNumber} after ${secs} s · gas ${rc.gasUsed.toLocaleString()}
      · fee ${Number(ethers.formatEther(fee)).toFixed(6)} ETH · ${explorerLink("tx", rc.hash)}`;
    return rc;
  } catch (e) {
    const rc = e.receipt;
    li.lastChild.className = "bad";
    li.lastChild.innerHTML = rc
      ? `${label}: <b>failed on chain</b> (status 0) in block ${rc.blockNumber} · gas ${rc.gasUsed.toLocaleString()} · ${explorerLink("tx", rc.hash)}`
      : `${label}: ${e.code === "ACTION_REJECTED" ? "cancelled in the wallet" : reason(e)}`;
    return null;
  } finally {
    await refreshAccount().catch(() => {});
    await renderSession().catch(() => {});
  }
}

async function guarded(fn) {
  setBusy(true);
  try { await fn(); } catch (e) { log(reason(e), "bad"); } finally { setBusy(false); }
}

async function doRegister() {
  const s = S.sel;
  const payer = $("payerAddr").value.trim();
  if (!ethers.isAddress(payer)) return log("Enter a valid payer address.", "bad");
  const station = S.dep.stations[s.post_id % 10];
  await runTx(`Register ${s.sample_id}`, S.led, "register_session", [s.payload, ethers.getAddress(payer), station, 0]);
}

async function doApprove() {
  await runTx("Approve CLT for the ledger", S.tok, "approve", [S.dep.ledger, ethers.MaxUint256]);
}

async function doQuote(payload = S.sel.payload) {
  try {
    const amt = await S.ledRO.quote_payload(payload);
    S.lastQuote = amt;
    const same = Number(amt) === S.sel.reference_amount_fen;
    $("quoteBox").innerHTML = `On-chain bill: <span class="big">${cny(amt)}</span>
      <span class="${same ? "match" : "nomatch"}">${same ? "✓ equals the reference bill" : "✗ differs from the reference bill"}</span>`;
    log(`Quote ${S.sel.sample_id}: ${cny(amt)}`, "ok");
    return amt;
  } catch (e) {
    $("quoteBox").innerHTML = `<span class="nomatch">Quote rejected: “${reason(e)}”</span>`;
    log(`Quote ${S.sel.sample_id}: rejected – “${reason(e)}”`, "bad");
    return null;
  }
}

async function doPay() {
  const amt = await doQuote();
  if (amt === null) return;
  await runTx(`Pay ${S.sel.sample_id} (${cny(amt)})`, S.led, "pay_session", [S.sel.payload, amt]);
}

const force = () => $("forceSend").checked;

async function attackDouble() {
  const c = await S.ledRO.sessions(S.sel.ref);
  if (!c.settled) return log(`${S.sel.sample_id} is not settled yet: pay it once (step 2), then try to pay it again.`, "bad");
  const amt = BigInt(S.sel.reference_amount_fen);
  await runTx(`Attack: pay ${S.sel.sample_id} again`, S.led, "pay_session", [S.sel.payload, amt], { force: force() });
}

async function attackTamper() {
  const p = payloadOf(S.sel, (x) => { x[4] = String(Math.floor(Number(x[4]) * 0.9)); });
  await renderSession(p);
  log(`Record changed: energy ${S.sel.payload[4]} → ${p[4]} Wh; the local hash is now ${short(localHash(p))}, the stored one is unchanged.`);
  const amt = BigInt(Math.floor((Number(p[4]) * S.sel.rate_1e4 + 50000) / 100000) + 20);
  await runTx(`Attack: pay ${S.sel.sample_id} with energy −10%`, S.led, "pay_session", [p, amt], { force: force() });
  setTimeout(() => renderSession(), 6000);
}

async function attackWrongAmount() {
  const amt = BigInt(S.sel.reference_amount_fen) - 1n;
  await runTx(`Attack: pay ${S.sel.sample_id} with ${cny(amt)}`, S.led, "pay_session", [S.sel.payload, amt], { force: force() });
}

async function attackNotPayer() {
  const other = ethers.Wallet.createRandom().address;
  await runTx(`Attack: pay ${S.sel.sample_id} from ${short(other)} (simulated)`, S.led, "pay_session",
    [S.sel.payload, BigInt(S.sel.reference_amount_fen)], { from: other });
}

async function ownerMint() {
  const a = $("ownerAddr").value.trim();
  if (!ethers.isAddress(a)) return log("Enter a valid address.", "bad");
  const n = BigInt(Math.max(1, Number($("mintAmt").value || 0))) * 100n;
  await runTx(`Mint ${cny(n).replace("CNY", "CLT")} to ${short(a)}`, S.tok, "mint", [ethers.getAddress(a), n]);
}

async function ownerSetOp() {
  const a = $("ownerAddr").value.trim();
  if (!ethers.isAddress(a)) return log("Enter a valid address.", "bad");
  await runTx(`Make ${short(a)} an operator`, S.led, "set_operator", [ethers.getAddress(a), true]);
}

/* ---------------------------------------------------------------- history */
async function loadHistory() {
  if (!S.ledRO) return;
  const latest = await S.provider.getBlockNumber();
  const step = 2000;
  const events = [];
  try {
    for (let from = S.dep.deployBlock; from <= latest; from += step) {
      // the last chunk ends at "latest": the provider caches the block number for a few seconds
      const to = from + step - 1 >= latest ? "latest" : from + step - 1;
      events.push(...(await S.ledRO.queryFilter(S.ledRO.filters.SessionSettled(), from, to)));
    }
  } catch (e) {
    $("histSummary").textContent = `could not read events (${reason(e)})`;
    return;
  }
  events.sort((a, b) => b.blockNumber - a.blockNumber);
  let total = 0n;
  $("histBody").innerHTML = events.map((ev) => {
    const a = ev.args;
    total += a.amount;
    const s = S.byRef.get(a.ref.toLowerCase());
    return `<tr><td>${ev.blockNumber}</td><td>${s ? s.sample_id : short(a.ref)}</td><td>${kwh(a.energy_wh)}</td>
      <td>${cny(a.amount)}</td><td>${explorerLink("address", a.payer)}</td><td class="mono small">${short(a.recipient)}</td>
      <td>${explorerLink("tx", ev.transactionHash)}</td></tr>`;
  }).join("") || `<tr><td colspan="7" class="hint">No session settled on this ledger yet.</td></tr>`;
  $("histSummary").textContent = events.length ? `${events.length} sessions, ${cny(total)} in total` : "";
}

/* ---------------------------------------------------------------- wiring */
$("btnMetaMask").onclick = () => guarded(connectMetaMask);
$("btnLocal").onclick = () => guarded(connectLocal);
$("filter").oninput = (e) => fillSessionList(e.target.value);
$("sessionSelect").onchange = (e) => selectSession(e.target.value);
$("btnRegister").onclick = () => guarded(doRegister);
$("btnApprove").onclick = () => guarded(doApprove);
$("btnQuote").onclick = () => guarded(() => doQuote());
$("btnPay").onclick = () => guarded(async () => { await doPay(); await loadHistory(); });
$("btnDouble").onclick = () => guarded(attackDouble);
$("btnTamper").onclick = () => guarded(attackTamper);
$("btnWrongAmt").onclick = () => guarded(attackWrongAmount);
$("btnNotPayer").onclick = () => guarded(attackNotPayer);
$("btnMint").onclick = () => guarded(ownerMint);
$("btnSetOp").onclick = () => guarded(ownerSetOp);
$("btnHistory").onclick = () => guarded(loadHistory);
boot();
