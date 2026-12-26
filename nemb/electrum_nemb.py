"""Nember (NEMB) support for an unmodified Electrum.

Bitcart runs every coin daemon in its own process, so instead of maintaining a
fork of Electrum this module changes the few coin-specific parts of the pinned
release at import time:

- network constants (address prefixes, genesis, coin type, default servers);
- block headers: 120 bytes from block 1 on, hashed with EmberPow;
- difficulty: DarkGravityWave for every block, as in the node's src/pow.cpp;
- relay fee and supply limits.

The EmberPow light hash does not recompute the mix hash (that needs the 2.5 GB
DAG), so a lying server can build fake new headers more cheaply than by mining.
Connect only to servers you trust.

Copyright (c) 2026 Nember developers. MIT license.
"""

import functools

import electrum
import electrum.address_synchronizer
import electrum.bip21
import electrum.commands
import electrum.daemon
import electrum.interface
import electrum.invoices
import electrum.network
import electrum.payment_identifier
import electrum.storage
import electrum.transaction
import electrum.verifier
import electrum.wallet
import electrum.wallet_db
import emberpow
from electrum import bitcoin, blockchain, constants, fee_policy
from electrum.blockchain import Blockchain, InvalidHeader, MissingHeader
from electrum.crypto import sha256d

HEADER_SIZE = 120
GENESIS_SIZE = 80
GENESIS_PADDING = bytes(HEADER_SIZE - GENESIS_SIZE)
POW_LIMIT = int("00000fff" + "ff" * 28, 16)  # consensus.powLimit, the same on testnet
DGW_PAST = 180
SPACING = 60
URI_SCHEME = "nember"
MIN_RELAY_FEE = 1_000_000  # favils per 1000 bytes (0.01 NEMB)
SUPPLY_LIMIT = 21_000_000_000  # nMaxMoney sanity limit of the node


class _NemberNet(constants.AbstractNet):
    # Keep every check on: Electrum skips header validation on "testnets".
    TESTNET = False
    SEGWIT_HRP = "nemb-unused"  # Nember has no bech32 addresses
    BOLT11_HRP = SEGWIT_HRP
    LN_REALM_BYTE = 0
    LN_DNS_SEEDS = ()
    DEFAULT_PORTS = {"t": "50001", "s": "50002"}
    # Only P2PKH extended keys: zpub and ypub keys are refused.
    XPRV_HEADERS = {"standard": 0x0488ADE4}
    XPRV_HEADERS_INV = {0x0488ADE4: "standard"}
    XPUB_HEADERS = {"standard": 0x0488B21E}
    XPUB_HEADERS_INV = {0x0488B21E: "standard"}
    CHECKPOINTS = ()
    FALLBACK_LN_NODES = ()
    GENESIS_HEADER: str
    EMBERPOW_TIME: int


class NemberMainnet(_NemberNet):
    NET_NAME = "nember"
    WIF_PREFIX = 150
    ADDRTYPE_P2PKH = 53
    ADDRTYPE_P2SH = 92
    BIP44_COIN_TYPE = 1036
    GENESIS = "00000010b16f7627ed7a7f1459fbffb84426f4aa49f04950940e400309fa2aa1"
    GENESIS_HEADER = (
        "0400000000000000000000000000000000000000000000000000000000000000000000001c927e6884c9a55afab02f3e"
        "5271ba45d22990abafd46537bdf6f5697a01e860904e106bffff001e0522a800"
    )
    EMBERPOW_TIME = 1796230801
    DEFAULT_SERVERS = {
        "electrum.nember.org": {"s": "50002", "version": "1.6"},
        "electrum2.nember.org": {"s": "50002", "version": "1.6"},
    }


class NemberTestnet(_NemberNet):
    NET_NAME = "nember-testnet"
    WIF_PREFIX = 193
    ADDRTYPE_P2PKH = 65
    ADDRTYPE_P2SH = 127
    BIP44_COIN_TYPE = 1
    XPRV_HEADERS = {"standard": 0x04358394}
    XPRV_HEADERS_INV = {0x04358394: "standard"}
    XPUB_HEADERS = {"standard": 0x043587CF}
    XPUB_HEADERS_INV = {0x043587CF: "standard"}
    GENESIS = "00000074ff21c81acbf69c542b1c7168c983973c9c540d1d65582ce431345772"
    GENESIS_HEADER = (
        "0400000000000000000000000000000000000000000000000000000000000000000000000abc962e97bdfa0795eb441f"
        "2832fa5ab2cda53cc381280dcdb5ea08320cc1f900c8086bffff001e00350d00"
    )
    EMBERPOW_TIME = 1795737601
    DEFAULT_SERVERS = {}


def _pad_genesis(raw: bytes, height: int) -> bytes:
    if height == 0 and len(raw) == GENESIS_SIZE:
        return raw + GENESIS_PADDING
    return raw


# ---- headers ----


def serialize_header(header: dict) -> bytes:
    return (
        int(header["version"]).to_bytes(4, "little")
        + bytes.fromhex(header["prev_block_hash"])[::-1]
        + bytes.fromhex(header["merkle_root"])[::-1]
        + int(header["timestamp"]).to_bytes(4, "little")
        + int(header["bits"]).to_bytes(4, "little")
        + int(header["nonce"]).to_bytes(4, "little")  # block height from block 1 on
        + int(header["nonce64"]).to_bytes(8, "little")
        + bytes.fromhex(header["mix_hash"])[::-1]
    )


def deserialize_header(raw: bytes, height: int) -> dict:
    if not raw:
        raise InvalidHeader(f"Invalid header: {raw!r}")
    raw = _pad_genesis(raw, height)
    if len(raw) != HEADER_SIZE:
        raise InvalidHeader(f"Invalid header length: {len(raw)}")
    header = {
        "version": int.from_bytes(raw[0:4], "little"),
        "prev_block_hash": raw[4:36][::-1].hex(),
        "merkle_root": raw[36:68][::-1].hex(),
        "timestamp": int.from_bytes(raw[68:72], "little"),
        "bits": int.from_bytes(raw[72:76], "little"),
        "nonce": int.from_bytes(raw[76:80], "little"),
        "nonce64": int.from_bytes(raw[80:88], "little"),
        "mix_hash": raw[88:120][::-1].hex(),
        "block_height": height,
    }
    if height > 0 and header["nonce"] != height:
        raise InvalidHeader(f"header at {height} says it is block {header['nonce']}")
    return header


@functools.lru_cache(maxsize=8192)
def hash_raw_header(raw: bytes) -> str:
    net = constants.net
    if raw[GENESIS_SIZE:] in (b"", GENESIS_PADDING):
        # The genesis block is X16R: compare its exact bytes instead of hashing.
        if raw[:GENESIS_SIZE].hex() != net.GENESIS_HEADER:
            raise InvalidHeader("80-byte header is not the genesis block")
        return net.GENESIS
    if len(raw) != HEADER_SIZE:
        raise InvalidHeader(f"Invalid header length: {len(raw)}")
    if int.from_bytes(raw[68:72], "little") < net.EMBERPOW_TIME:
        raise InvalidHeader("header is older than EmberPow")
    nonce64 = int.from_bytes(raw[80:88], "little")
    return emberpow.light_verify(sha256d(raw[:80])[::-1], raw[88:120][::-1], nonce64).hex()


# ---- difficulty ----


def next_bits(past: list) -> int:
    """nBits of the block after `past` (headers, oldest first, ending with the previous block)."""
    limit = Blockchain.target_to_bits(blockchain.MAX_TARGET)
    if not past or past[-1]["block_height"] < DGW_PAST:
        return limit
    past = past[-DGW_PAST:]
    if len(past) != DGW_PAST:
        raise MissingHeader("not enough headers for the difficulty check")
    average = 0
    for n, header in enumerate(reversed(past), 1):
        target = Blockchain.bits_to_target(header["bits"])
        average = target if n == 1 else (average * n + target) // (n + 1)  # as the node does it
    if any(header["timestamp"] < constants.net.EMBERPOW_TIME for header in past):
        return limit
    span = DGW_PAST * SPACING
    actual = min(max(past[-1]["timestamp"] - past[0]["timestamp"], span // 3), span * 3)
    return Blockchain.target_to_bits(min(average * actual // span, blockchain.MAX_TARGET))


def _read_past(self, height: int) -> list:
    """The headers DarkGravityWave needs for the block at `height`."""
    if height - 1 < DGW_PAST:
        start = max(0, height - 1)  # only the previous height matters
    else:
        start = height - DGW_PAST
    past = [self.read_header(h) for h in range(start, height)]
    if any(header is None for header in past):
        raise MissingHeader(height)
    return past


def _verify(header: dict, prev_hash: str, bits: int, expected_hash: str | None = None) -> str:
    header_hash = blockchain.hash_header(header)
    if expected_hash and expected_hash != header_hash:
        raise InvalidHeader(f"hash mismatches with expected: {expected_hash} vs {header_hash}")
    if header["prev_block_hash"] != prev_hash:
        raise InvalidHeader(f"prev hash mismatch: {prev_hash} vs {header['prev_block_hash']}")
    if header["block_height"] == 0:
        return header_hash
    if header["bits"] != bits:
        raise InvalidHeader(f"bits mismatch at {header['block_height']}: {bits:#x} vs {header['bits']:#x}")
    if int(header_hash, 16) > Blockchain.bits_to_target(bits):
        raise InvalidHeader("insufficient proof of work")
    return header_hash


def verify_chunk(self, index: int, data: bytes) -> None:
    start = index * blockchain.CHUNK_SIZE
    if len(data) % HEADER_SIZE:
        raise InvalidHeader("chunk is not a whole number of headers")
    prev_hash = self.get_hash(start - 1)
    past = _read_past(self, start) if start else []
    for i in range(len(data) // HEADER_SIZE):
        height = start + i
        try:
            expected = self.get_hash(height)
        except MissingHeader:
            expected = None
        header = deserialize_header(data[i * HEADER_SIZE : (i + 1) * HEADER_SIZE], height)
        prev_hash = _verify(header, prev_hash, next_bits(past), expected)
        past.append(header)
        del past[:-DGW_PAST]


def can_connect(self, header: dict | None, *, check_height: bool = True) -> bool:
    if header is None:
        return False
    height = header["block_height"]
    if check_height and self.height() != height - 1:
        return False
    try:
        if height == 0:
            return blockchain.hash_header(header) == constants.net.GENESIS
        prev_hash = self.get_hash(height - 1)
        if prev_hash != header.get("prev_block_hash"):
            return False
        _verify(header, prev_hash, next_bits(_read_past(self, height)))
    except Exception:
        return False
    return True


_CHAINWORK: dict[str, int] = {}  # block hash -> work of the chain up to and including it


def get_chainwork(self, height: int | None = None) -> int:
    with self.lock:
        if height is None:
            height = max(0, self.height())
        todo = []
        total = 0
        while height >= 0:
            header = self.read_header(height)
            if header is None:
                raise MissingHeader(height)
            header_hash = blockchain.hash_header(header)
            if header_hash in _CHAINWORK:
                total = _CHAINWORK[header_hash]
                break
            todo.append((header_hash, header["bits"]))
            height -= 1
        for header_hash, bits in reversed(todo):
            total += 2**256 // (Blockchain.bits_to_target(bits) + 1)
            _CHAINWORK[header_hash] = total
        return total


def _wrap_get_block_headers(original):
    @functools.wraps(original)
    async def get_block_headers(self, *, start_height, count, **kwargs):
        # The genesis header is shorter than the others and Electrum expects one
        # size, so it is never requested: it is a constant.
        if start_height != 0:
            return await original(self, start_height=start_height, count=count, **kwargs)
        genesis = bytes.fromhex(constants.net.GENESIS_HEADER) + GENESIS_PADDING
        if count == 1 or self.tip == 0:
            return [genesis]
        return [genesis, *await original(self, start_height=1, count=count - 1, **kwargs)]

    return get_block_headers


def _patch() -> None:
    blockchain.HEADER_SIZE = electrum.interface.HEADER_SIZE = HEADER_SIZE
    blockchain.MAX_TARGET = POW_LIMIT
    blockchain.serialize_header = serialize_header
    blockchain.deserialize_header = deserialize_header
    blockchain.hash_raw_header = hash_raw_header  # used by blockchain.hash_header
    Blockchain.verify_chunk = verify_chunk
    Blockchain.can_connect = can_connect
    Blockchain.get_chainwork = get_chainwork
    interface = electrum.interface.Interface
    interface.get_block_headers = _wrap_get_block_headers(interface.get_block_headers)

    constants.NETS_LIST = (*constants.NETS_LIST, NemberMainnet, NemberTestnet)
    constants.net = NemberMainnet

    # Nodes relay from 0.01 NEMB per 1000 bytes; Electrum caps that at 0.0005.
    fee_policy.FEERATE_MIN_RELAY = MIN_RELAY_FEE
    fee_policy.FEERATE_DEFAULT_RELAY = MIN_RELAY_FEE
    fee_policy.FEERATE_MAX_RELAY = 10 * MIN_RELAY_FEE
    fee_policy.FEERATE_FALLBACK_STATIC_FEE = 2 * MIN_RELAY_FEE
    fee_policy.FEERATE_MAX_DYNAMIC = 100 * MIN_RELAY_FEE
    electrum.commands.FEERATE_DEFAULT_RELAY = MIN_RELAY_FEE

    electrum.bip21.BITCOIN_BIP21_URI_SCHEME = URI_SCHEME
    electrum.payment_identifier.BITCOIN_BIP21_URI_SCHEME = URI_SCHEME
    for module in (bitcoin, electrum.bip21, electrum.invoices, electrum.transaction):
        module.TOTAL_COIN_SUPPLY_LIMIT_IN_BTC = SUPPLY_LIMIT


_patch()
