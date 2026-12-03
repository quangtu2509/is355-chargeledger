# pragma version ^0.4.0
# TEST ONLY (scenario T4-05): a malicious ERC-20 whose transferFrom tries to re-enter
# ChargeLedger.pay_session with the same payload before moving the tokens. The inner call is made with
# revert_on_failure=False, so the outer payment can still finish and the test can read what happened:
#   reentry_succeeded  - did the re-entrant pay_session go through (must be False)
#   reentry_revert_len - length of the inner revert data (0 = bare revert of the @nonreentrant lock;
#                        a reason string such as "not payer" would be about 100 bytes)
# Not used by any experiment runner and never deployed outside tests.

struct Payload:
    schema_tag: bytes32
    source_file_hash: bytes32
    source_row: uint256
    post_id: uint256
    energy_wh: uint256
    start_minute: uint256
    hist_gross_fen: uint256
    hist_paid_fen: uint256

owner: public(address)
balanceOf: public(HashMap[address, uint256])
allowance: public(HashMap[address, HashMap[address, uint256]])

ledger: public(address)
payload: Payload
amount: uint256
armed: public(bool)
reentry_attempted: public(bool)
reentry_succeeded: public(bool)
reentry_revert_len: public(uint256)


@deploy
def __init__():
    self.owner = msg.sender


@external
def mint(to: address, amount: uint256):
    assert msg.sender == self.owner, "not owner"
    self.balanceOf[to] += amount


@external
def approve(spender: address, amount: uint256) -> bool:
    self.allowance[msg.sender][spender] = amount
    return True


@external
def arm(ledger: address, p: Payload, amount: uint256):
    self.ledger = ledger
    self.payload = p
    self.amount = amount
    self.armed = True


@external
def transferFrom(frm: address, to: address, amount: uint256) -> bool:
    if self.armed:
        self.armed = False
        self.reentry_attempted = True
        data: Bytes[292] = abi_encode(self.payload, self.amount, method_id=method_id(
            "pay_session((bytes32,bytes32,uint256,uint256,uint256,uint256,uint256,uint256),uint256)"))
        ok: bool = False
        resp: Bytes[256] = b""
        ok, resp = raw_call(self.ledger, data, max_outsize=256, revert_on_failure=False)
        self.reentry_succeeded = ok
        self.reentry_revert_len = len(resp)
    assert self.allowance[frm][msg.sender] >= amount, "insufficient allowance"
    self.allowance[frm][msg.sender] -= amount
    assert self.balanceOf[frm] >= amount, "insufficient balance"
    self.balanceOf[frm] -= amount
    self.balanceOf[to] += amount
    return True
