# pragma version ^0.4.0
# ChargeLedger Test Token (CLT): minimal ERC-20 mock, 2 decimals. No monetary value.

event Transfer:
    sender: indexed(address)
    receiver: indexed(address)
    value: uint256

event Approval:
    owner: indexed(address)
    spender: indexed(address)
    value: uint256

owner: public(address)
totalSupply: public(uint256)
balanceOf: public(HashMap[address, uint256])
allowance: public(HashMap[address, HashMap[address, uint256]])


@deploy
def __init__():
    self.owner = msg.sender


@external
@view
def name() -> String[32]:
    return "ChargeLedger Test Token"


@external
@view
def symbol() -> String[8]:
    return "CLT"


@external
@view
def decimals() -> uint8:
    return 2


@external
def mint(to: address, amount: uint256):
    assert msg.sender == self.owner, "not owner"
    assert to != empty(address), "zero address"
    self.totalSupply += amount
    self.balanceOf[to] += amount
    log Transfer(sender=empty(address), receiver=to, value=amount)


@external
def approve(spender: address, amount: uint256) -> bool:
    self.allowance[msg.sender][spender] = amount
    log Approval(owner=msg.sender, spender=spender, value=amount)
    return True


@external
def transfer(to: address, amount: uint256) -> bool:
    self._transfer(msg.sender, to, amount)
    return True


@external
def transferFrom(frm: address, to: address, amount: uint256) -> bool:
    allowed: uint256 = self.allowance[frm][msg.sender]
    assert allowed >= amount, "insufficient allowance"
    self.allowance[frm][msg.sender] = allowed - amount
    self._transfer(frm, to, amount)
    return True


@internal
def _transfer(frm: address, to: address, amount: uint256):
    assert to != empty(address), "zero address"
    assert self.balanceOf[frm] >= amount, "insufficient balance"
    self.balanceOf[frm] -= amount
    self.balanceOf[to] += amount
    log Transfer(sender=frm, receiver=to, value=amount)
