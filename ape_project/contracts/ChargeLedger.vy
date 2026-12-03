# pragma version ^0.4.0
# ChargeLedger: experimental EV-charging billing and tamper-evident settlement.
# Three immutable switches give the deployable variants from one source:
#   HASH_CHECK  = record commitment stored at registration, verified at payment (improvement I2a)
#   ONE_TIME    = a session can be settled only once                              (improvement I2b)
#   STORE_PLAIN = energy_wh and start_minute stored in plain and matched at payment
# Variants (HASH_CHECK, ONE_TIME, STORE_PLAIN):
#   B  = (F, F, F) weak baseline (Week 4)
#   H  = (T, F, T) hash without one-time flag      G = (F, T, F) one-time flag only
#   F  = (T, T, T) ChargeLedger as in Week 4 (hash plus plain energy/start)
#   B2 = (F, T, T) strong baseline: plain energy/start and settled flag, no hash
#   F2 = (T, T, F) hash-only ChargeLedger: energy/start are bound by record_hash, not stored
# quote_payload(p) runs every check of pay_session except the caller and returns the bill, so a payer can
# verify a record before paying in every variant. quote(ref, energy) is kept for Week 4 compatibility;
# without STORE_PLAIN it is a calculator only.

interface IToken:
    def transferFrom(frm: address, to: address, amount: uint256) -> bool: nonpayable


struct Session:
    record_hash: bytes32
    energy_wh: uint256
    start_minute: uint256
    payer: address
    recipient: address
    rate: uint256          # tariff snapshot, 1e-4 CNY per kWh
    service_fee: uint256   # snapshot, experimental fen
    discount: uint256      # snapshot, experimental fen
    settled: bool


struct Payload:
    schema_tag: bytes32
    source_file_hash: bytes32
    source_row: uint256
    post_id: uint256
    energy_wh: uint256
    start_minute: uint256
    hist_gross_fen: uint256
    hist_paid_fen: uint256


event SessionRegistered:
    ref: indexed(bytes32)
    payer: indexed(address)
    recipient: indexed(address)
    energy_wh: uint256
    rate: uint256
    record_hash: bytes32

event SessionSettled:
    ref: indexed(bytes32)
    payer: indexed(address)
    recipient: indexed(address)
    energy_wh: uint256
    amount: uint256

event OperatorSet:
    operator: indexed(address)
    allowed: bool

event TariffUpdated:
    rates: uint256[3]
    service_fee: uint256


MAX_WH: constant(uint256) = 1_000_000      # 1 MWh per session
MAX_RATE: constant(uint256) = 100_000      # 10 CNY/kWh in 1e-4 CNY units

TOKEN: public(immutable(address))
HASH_CHECK: public(immutable(bool))
ONE_TIME: public(immutable(bool))
STORE_PLAIN: public(immutable(bool))

owner: public(address)
operators: public(HashMap[address, bool])
rates: public(uint256[3])                  # [off-peak, normal, sharp]
service_fee: public(uint256)
sessions: public(HashMap[bytes32, Session])


@deploy
def __init__(token: address, rates: uint256[3], service_fee: uint256, hash_check: bool, one_time: bool,
             store_plain: bool):
    assert token != empty(address), "zero token"
    for i: uint256 in range(3):
        assert rates[i] > 0 and rates[i] <= MAX_RATE, "bad rate"
    self.owner = msg.sender
    self.rates = rates
    self.service_fee = service_fee
    TOKEN = token
    HASH_CHECK = hash_check
    ONE_TIME = one_time
    STORE_PLAIN = store_plain


@external
def set_operator(operator: address, allowed: bool):
    assert msg.sender == self.owner, "not owner"
    self.operators[operator] = allowed
    log OperatorSet(operator=operator, allowed=allowed)


@external
def set_tariff(new_rates: uint256[3], new_service_fee: uint256):
    assert msg.sender == self.owner, "not owner"
    for i: uint256 in range(3):
        assert new_rates[i] > 0 and new_rates[i] <= MAX_RATE, "bad rate"
    self.rates = new_rates
    self.service_fee = new_service_fee
    log TariffUpdated(rates=new_rates, service_fee=new_service_fee)


@internal
@pure
def _tier(minute: uint256) -> uint256:
    # minute of day. off-peak 00:00-08:00, 11:00-13:00, 22:00-24:00; sharp 19:00-21:00; else normal
    if minute < 480:
        return 0
    if minute < 660:
        return 1
    if minute < 780:
        return 0
    if minute < 1140:
        return 1
    if minute < 1260:
        return 2
    if minute < 1320:
        return 1
    return 0


@internal
@pure
def _amount(energy_wh: uint256, rate: uint256, fee: uint256, discount: uint256) -> uint256:
    gross: uint256 = (energy_wh * rate + 50_000) // 100_000 + fee
    if discount >= gross:
        return 0
    return gross - discount


@external
def register_session(ref: bytes32, record_hash: bytes32, energy_wh: uint256, start_minute: uint256,
                     payer: address, recipient: address, discount: uint256):
    assert self.operators[msg.sender], "not operator"
    assert self.sessions[ref].payer == empty(address), "session exists"
    assert payer != empty(address) and recipient != empty(address), "zero address"
    assert payer != recipient, "payer is recipient"
    assert energy_wh > 0 and energy_wh <= MAX_WH, "bad energy"
    assert start_minute < 1440, "bad start"
    rate: uint256 = self.rates[self._tier(start_minute)]
    self.sessions[ref].payer = payer
    self.sessions[ref].recipient = recipient
    self.sessions[ref].rate = rate
    self.sessions[ref].service_fee = self.service_fee
    self.sessions[ref].discount = discount
    if HASH_CHECK:
        assert record_hash != empty(bytes32), "empty hash"
        self.sessions[ref].record_hash = record_hash
    if STORE_PLAIN:
        self.sessions[ref].energy_wh = energy_wh
        self.sessions[ref].start_minute = start_minute
    log SessionRegistered(ref=ref, payer=payer, recipient=recipient, energy_wh=energy_wh, rate=rate, record_hash=record_hash)


@internal
@view
def _verify(p: Payload, ref: bytes32):
    # record checks shared by pay_session and quote_payload
    if ONE_TIME:
        assert not self.sessions[ref].settled, "already settled"
    if HASH_CHECK:
        digest: bytes32 = sha256(abi_encode(p.schema_tag, p.source_file_hash, p.source_row, p.post_id,
                                            p.energy_wh, p.start_minute, p.hist_gross_fen, p.hist_paid_fen))
        assert digest == self.sessions[ref].record_hash, "hash mismatch"
    if STORE_PLAIN:
        assert p.energy_wh == self.sessions[ref].energy_wh, "energy mismatch"
        assert p.start_minute == self.sessions[ref].start_minute, "start mismatch"


@external
@view
def quote_payload(p: Payload) -> uint256:
    ref: bytes32 = keccak256(abi_encode(p.source_file_hash, p.source_row))
    assert self.sessions[ref].payer != empty(address), "unknown session"
    self._verify(p, ref)
    return self._amount(p.energy_wh, self.sessions[ref].rate, self.sessions[ref].service_fee,
                        self.sessions[ref].discount)


@external
@view
def quote(ref: bytes32, energy_wh: uint256) -> uint256:
    assert self.sessions[ref].payer != empty(address), "unknown session"
    if STORE_PLAIN:
        assert energy_wh == self.sessions[ref].energy_wh, "energy mismatch"
    return self._amount(energy_wh, self.sessions[ref].rate, self.sessions[ref].service_fee,
                        self.sessions[ref].discount)


@external
@nonreentrant
def pay_session(p: Payload, expected_amount: uint256):
    ref: bytes32 = keccak256(abi_encode(p.source_file_hash, p.source_row))
    payer: address = self.sessions[ref].payer
    assert payer != empty(address), "unknown session"
    assert msg.sender == payer, "not payer"
    self._verify(p, ref)
    amount: uint256 = self._amount(p.energy_wh, self.sessions[ref].rate, self.sessions[ref].service_fee,
                                   self.sessions[ref].discount)
    assert amount == expected_amount, "quote mismatch"
    if ONE_TIME:
        self.sessions[ref].settled = True      # effects before interaction
    recipient: address = self.sessions[ref].recipient
    if amount > 0:
        ok: bool = extcall IToken(TOKEN).transferFrom(payer, recipient, amount)
        assert ok, "transfer failed"
    log SessionSettled(ref=ref, payer=payer, recipient=recipient, energy_wh=p.energy_wh, amount=amount)
