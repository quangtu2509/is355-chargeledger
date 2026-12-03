# pragma version ^0.4.0
# ChargeLedgerPacked: same behaviour and interface as ChargeLedger.vy, with the session packed by hand into
# two 256-bit words (plus record_hash when HASH_CHECK). Exploratory variant for Week 4 feedback item 3;
# layout and the estimate written before measuring are in docs/PACKING.md.
#   word1 = payer | rate << 160 | energy_wh << 177 | start_minute << 197 | settled << 208
#   word2 = recipient | service_fee << 160 | discount << 208
# Differences from ChargeLedger.vy: service_fee and discount must be < 2**48 (new checks); the public getter
# `sessions` returns the packed words, and `session(ref)` returns the decoded fields.
# Switches and variants as in ChargeLedger.vy: (HASH_CHECK, ONE_TIME, STORE_PLAIN)
#   B (F,F,F)  H (T,F,T)  G (F,T,F)  F (T,T,T)  B2 (F,T,T)  F2 (T,T,F)

interface IToken:
    def transferFrom(frm: address, to: address, amount: uint256) -> bool: nonpayable


struct Packed:
    record_hash: bytes32
    word1: uint256
    word2: uint256


struct Session:
    record_hash: bytes32
    energy_wh: uint256
    start_minute: uint256
    payer: address
    recipient: address
    rate: uint256
    service_fee: uint256
    discount: uint256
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


MAX_WH: constant(uint256) = 1_000_000      # 1 MWh per session   (< 2**20)
MAX_RATE: constant(uint256) = 100_000      # 10 CNY/kWh          (< 2**17)
MAX_FEN: constant(uint256) = 2**48 - 1     # service_fee and discount

ADDR_MASK: constant(uint256) = 2**160 - 1
RATE_SHIFT: constant(uint256) = 160
RATE_MASK: constant(uint256) = 2**17 - 1
ENERGY_SHIFT: constant(uint256) = 177
ENERGY_MASK: constant(uint256) = 2**20 - 1
START_SHIFT: constant(uint256) = 197
START_MASK: constant(uint256) = 2**11 - 1
SETTLED_BIT: constant(uint256) = 2**208
FEE_SHIFT: constant(uint256) = 160
DISC_SHIFT: constant(uint256) = 208
FEN_MASK: constant(uint256) = 2**48 - 1

TOKEN: public(immutable(address))
HASH_CHECK: public(immutable(bool))
ONE_TIME: public(immutable(bool))
STORE_PLAIN: public(immutable(bool))

owner: public(address)
operators: public(HashMap[address, bool])
rates: public(uint256[3])                  # [off-peak, normal, sharp]
service_fee: public(uint256)
sessions: public(HashMap[bytes32, Packed])


@deploy
def __init__(token: address, rates: uint256[3], service_fee: uint256, hash_check: bool, one_time: bool,
             store_plain: bool):
    assert token != empty(address), "zero token"
    for i: uint256 in range(3):
        assert rates[i] > 0 and rates[i] <= MAX_RATE, "bad rate"
    assert service_fee <= MAX_FEN, "bad fee"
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
    assert new_service_fee <= MAX_FEN, "bad fee"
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


@internal
@pure
def _addr(word: uint256) -> address:
    return convert(convert(word & ADDR_MASK, uint160), address)


@internal
@pure
def _amount_packed(energy_wh: uint256, w1: uint256, w2: uint256) -> uint256:
    return self._amount(energy_wh, (w1 >> RATE_SHIFT) & RATE_MASK, (w2 >> FEE_SHIFT) & FEN_MASK,
                        (w2 >> DISC_SHIFT) & FEN_MASK)


@external
def register_session(ref: bytes32, record_hash: bytes32, energy_wh: uint256, start_minute: uint256,
                     payer: address, recipient: address, discount: uint256):
    assert self.operators[msg.sender], "not operator"
    assert self.sessions[ref].word1 == 0, "session exists"
    assert payer != empty(address) and recipient != empty(address), "zero address"
    assert payer != recipient, "payer is recipient"
    assert energy_wh > 0 and energy_wh <= MAX_WH, "bad energy"
    assert start_minute < 1440, "bad start"
    assert discount <= MAX_FEN, "bad discount"
    rate: uint256 = self.rates[self._tier(start_minute)]
    w1: uint256 = convert(convert(payer, uint160), uint256) | (rate << RATE_SHIFT)
    if STORE_PLAIN:
        w1 = w1 | (energy_wh << ENERGY_SHIFT) | (start_minute << START_SHIFT)
    self.sessions[ref].word1 = w1
    self.sessions[ref].word2 = convert(convert(recipient, uint160), uint256) | (self.service_fee << FEE_SHIFT) \
        | (discount << DISC_SHIFT)
    if HASH_CHECK:
        assert record_hash != empty(bytes32), "empty hash"
        self.sessions[ref].record_hash = record_hash
    log SessionRegistered(ref=ref, payer=payer, recipient=recipient, energy_wh=energy_wh, rate=rate, record_hash=record_hash)


@internal
@view
def _verify(p: Payload, ref: bytes32, w1: uint256):
    # record checks shared by pay_session and quote_payload
    if ONE_TIME:
        assert w1 & SETTLED_BIT == 0, "already settled"
    if HASH_CHECK:
        digest: bytes32 = sha256(abi_encode(p.schema_tag, p.source_file_hash, p.source_row, p.post_id,
                                            p.energy_wh, p.start_minute, p.hist_gross_fen, p.hist_paid_fen))
        assert digest == self.sessions[ref].record_hash, "hash mismatch"
    if STORE_PLAIN:
        assert p.energy_wh == (w1 >> ENERGY_SHIFT) & ENERGY_MASK, "energy mismatch"
        assert p.start_minute == (w1 >> START_SHIFT) & START_MASK, "start mismatch"


@external
@view
def session(ref: bytes32) -> Session:
    w1: uint256 = self.sessions[ref].word1
    w2: uint256 = self.sessions[ref].word2
    return Session(record_hash=self.sessions[ref].record_hash, energy_wh=(w1 >> ENERGY_SHIFT) & ENERGY_MASK,
                   start_minute=(w1 >> START_SHIFT) & START_MASK, payer=self._addr(w1), recipient=self._addr(w2),
                   rate=(w1 >> RATE_SHIFT) & RATE_MASK, service_fee=(w2 >> FEE_SHIFT) & FEN_MASK,
                   discount=(w2 >> DISC_SHIFT) & FEN_MASK, settled=(w1 & SETTLED_BIT) != 0)


@external
@view
def quote_payload(p: Payload) -> uint256:
    ref: bytes32 = keccak256(abi_encode(p.source_file_hash, p.source_row))
    w1: uint256 = self.sessions[ref].word1
    assert w1 != 0, "unknown session"
    self._verify(p, ref, w1)
    return self._amount_packed(p.energy_wh, w1, self.sessions[ref].word2)


@external
@view
def quote(ref: bytes32, energy_wh: uint256) -> uint256:
    w1: uint256 = self.sessions[ref].word1
    assert w1 != 0, "unknown session"
    if STORE_PLAIN:
        assert energy_wh == (w1 >> ENERGY_SHIFT) & ENERGY_MASK, "energy mismatch"
    return self._amount_packed(energy_wh, w1, self.sessions[ref].word2)


@external
@nonreentrant
def pay_session(p: Payload, expected_amount: uint256):
    ref: bytes32 = keccak256(abi_encode(p.source_file_hash, p.source_row))
    w1: uint256 = self.sessions[ref].word1
    assert w1 != 0, "unknown session"
    payer: address = self._addr(w1)
    assert msg.sender == payer, "not payer"
    self._verify(p, ref, w1)
    w2: uint256 = self.sessions[ref].word2
    amount: uint256 = self._amount_packed(p.energy_wh, w1, w2)
    assert amount == expected_amount, "quote mismatch"
    if ONE_TIME:
        self.sessions[ref].word1 = w1 | SETTLED_BIT      # effects before interaction
    recipient: address = self._addr(w2)
    if amount > 0:
        ok: bool = extcall IToken(TOKEN).transferFrom(payer, recipient, amount)
        assert ok, "transfer failed"
    log SessionSettled(ref=ref, payer=payer, recipient=recipient, energy_wh=p.energy_wh, amount=amount)
