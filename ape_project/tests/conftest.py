import hashlib
import pytest
import eth_abi
from eth_utils import keccak

RATES = [3784, 9014, 12064]
FEE = 20
FILE_HASH = bytes.fromhex("6f3643db401327ec4f4a074109987706e421896869acac26a8ee1a5c6e3b45ee")
TAG = b"ChargeLedger.v1".ljust(32, b"\0")
PT = ["bytes32", "bytes32", "uint256", "uint256", "uint256", "uint256", "uint256", "uint256"]

# (HASH_CHECK, ONE_TIME, STORE_PLAIN); keep in step with pilot/pilot_anvil.py
VARIANTS = {"B": (False, False, False), "H": (True, False, True), "G": (False, True, False),
            "F": (True, True, True), "B2": (False, True, True), "F2": (True, True, False)}


def tier(minute):
    for lim, k in ((480, 0), (660, 1), (780, 0), (1140, 1), (1260, 2), (1320, 1)):
        if minute < lim:
            return RATES[k]
    return RATES[0]


def amount(wh, minute, disc=0):
    g = (wh * tier(minute) + 50_000) // 100_000 + FEE
    return max(0, g - disc)


def make(row, wh, minute, post=1001, gross=0, paid=0):
    payload = (TAG, FILE_HASH, row, post, wh, minute, gross, paid)
    rec = hashlib.sha256(eth_abi.encode(PT, list(payload))).digest()
    ref = keccak(eth_abi.encode(["bytes32", "uint256"], [FILE_HASH, row]))
    return payload, rec, ref


@pytest.fixture(scope="session")
def acc(accounts):
    return accounts


@pytest.fixture()
def env(project, acc):
    owner, op, payer, station, thief = acc[0], acc[1], acc[2], acc[3], acc[4]
    token = owner.deploy(project.CLTToken)
    led = owner.deploy(project.ChargeLedger, token, RATES, FEE, *VARIANTS["F"])
    led.set_operator(op, True, sender=owner)
    token.mint(payer, 10_000_000, sender=owner)
    token.approve(led, 2**255, sender=payer)
    return dict(owner=owner, op=op, payer=payer, station=station, thief=thief, token=token, led=led)


@pytest.fixture()
def deploy_variant(project, acc):
    """Deploy one ChargeLedger variant with a funded, approved payer."""
    def _deploy(name, packed=False):
        owner, op, payer, station = acc[0], acc[1], acc[2], acc[3]
        token = owner.deploy(project.CLTToken)
        led = owner.deploy(project.ChargeLedgerPacked if packed else project.ChargeLedger, token, RATES, FEE,
                           *VARIANTS[name])
        led.set_operator(op, True, sender=owner)
        token.mint(payer, 10_000_000, sender=owner)
        token.approve(led, 2**255, sender=payer)
        return dict(owner=owner, op=op, payer=payer, station=station, token=token, led=led)
    return _deploy
