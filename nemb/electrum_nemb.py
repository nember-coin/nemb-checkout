"""Nember (NEMB) support for an unmodified Electrum.

Bitcart runs every coin daemon in its own process, so instead of maintaining a
fork of Electrum this module changes the few coin-specific parts of the pinned
release at import time:

- network constants (address prefixes, genesis, coin type, default servers);
- block headers: 120 bytes from block 1 on, hashed with EmberPow;
- difficulty: DarkGravityWave for every block, as in the node's src/pow.cpp;
- which chain to follow: always the one with the most work;
- relay fee and supply limits.

Headers up to the last entry of CHUNK_HASHES must lead to those known blocks. For
every later header the whole proof of work is computed again (pow/), so a lying
server has to mine for real. It can still hide payments, or mine its own chain if it
has enough graphics cards: use a server you trust and wait for confirmations.

Copyright (c) 2026 Nember developers. MIT license.
"""

import collections
import concurrent.futures
import ctypes
import functools
import os
import pathlib
import statistics
import threading
import time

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
MAX_FUTURE = 720  # seconds, MAX_FUTURE_BLOCK_TIME_DGW of the node
MEDIAN_SPAN = 11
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
    CHECKPOINTS = ()  # Electrum's own kind does not work with DarkGravityWave, see CHUNK_HASHES
    CHUNK_HASHES: tuple[str, ...] = ()  # hash of the last block of every 2016 blocks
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
    CHUNK_HASHES = (
        "0000000090a50c6f02587ec6d0692a108b7286151cb9154d3222bf0bb86e81dd",
        "00000000051c628173c200b26a5337285c44f91f35fe9c2bc7cc38d6bf50d46c",
        "0000000019e345b43a92312034d644fcfed615afd8d67e017ec0e4e2cfc2d88e",
        "0000000015cde5cb2a98b33187a51c0e408e1c9fe1cb8319e03e003a3cb3b0bf",
        "000000001c9683667dfaebd0e8c5e294bf9c4ce30f16dc627623677186ce5b23",
        "000000001b9c23cddf14c5a1e176cd23669cb39f7326dc604c65e308c42910ee",
        "0000000027f53e0ebee536497a0911ef72cd222a757167195e07041d1beaef81",
        "000000000b25ee0d0728ef2f07c867a7d06f7945e500e6db8ef5a73a6b955efb",
        "0000000001e5e8c76ce50058ba4b61c4c6c9f7ae83c7f22c289c7ee296e36e69",
        "0000000004102ac8dc1f34f4c634843f09f10e617cd875669122dbd71b825319",
        "0000000004d8c11d03ce5353e24c1946533ec3177ed21ca2fe482da212946ef6",
        "000000000119f5bca52938a126c4cfe61e6699cb2f36cd96c44866663daed948",
        "000000000541315cf07489216cf1d3cbd5e48d7c3389b7990e5afad69f109327",
        "00000000057a463d7e4463c62dd83e46fc89ba2165e6c19a4c9a1074214db415",
        "000000000674ee67989879cd28718cd973d5e5a3399e966ad3a7c9d33691fc92",
        "000000000468eda50f24cf25ead87e7ff0f6252d1d84e2b3bc1c9d93dc1156d9",
        "00000000029af3c35caad42490033a55235e35c87bfabc06e298b0f32cd0a422",
    )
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


# ---- full proof of work ----

EPOCH_LENGTH = 7500
_pow = ctypes.CDLL(str(pathlib.Path(__file__).with_name("nemb_pow.so")))
_pow.nemb_pow_context.restype = ctypes.c_void_p
_pow.nemb_pow_context.argtypes = [ctypes.c_int]
_pow.nemb_pow_free.argtypes = [ctypes.c_void_p]
_pow.nemb_pow_check.argtypes = [
    ctypes.c_void_p,
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_ulonglong,
    ctypes.c_char_p,
    ctypes.c_char_p,
]
_pow_lock = threading.Lock()
_pow_contexts: collections.OrderedDict[int, int] = collections.OrderedDict()  # epoch -> light cache, 40 MB each
_pow_threads = concurrent.futures.ThreadPoolExecutor(min(4, os.cpu_count() or 1))


def _pow_context(epoch: int) -> int:
    if epoch not in _pow_contexts:
        context = _pow.nemb_pow_context(epoch * EPOCH_LENGTH)
        if not context:
            raise MemoryError("no memory for the EmberPow light cache")
        _pow_contexts[epoch] = context
        while len(_pow_contexts) > 2:
            _pow.nemb_pow_free(_pow_contexts.popitem(last=False)[1])
    _pow_contexts.move_to_end(epoch)
    return _pow_contexts[epoch]


def _mix_is_right(context: int, height: int, raw: bytes) -> bool:
    final_hash = ctypes.create_string_buffer(32)
    right = _pow.nemb_pow_check(
        context,
        height,
        sha256d(raw[:80])[::-1],
        int.from_bytes(raw[80:88], "little"),
        raw[88:120][::-1],
        final_hash,
    )
    return right == 1 and final_hash.raw.hex() == hash_raw_header(raw)


def verify_mix(headers: list) -> None:
    """Compute the mix hashes again. Call it last: it takes about 4 ms for a header."""
    by_epoch = collections.defaultdict(list)
    for header in headers:
        by_epoch[header["block_height"] // EPOCH_LENGTH].append(header)
    with _pow_lock:  # nobody may free a context that is in use
        for epoch, group in by_epoch.items():
            check = functools.partial(_check_one_mix, _pow_context(epoch))
            for height, right in list(_pow_threads.map(check, group)):  # wait for all of them
                if not right:
                    raise InvalidHeader(f"the proof of work of block {height} was not done")


def _check_one_mix(context: int, header: dict) -> tuple[int, bool]:
    return header["block_height"], _mix_is_right(context, header["block_height"], serialize_header(header))


def last_known_height() -> int:
    return len(constants.net.CHUNK_HASHES) * blockchain.CHUNK_SIZE - 1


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
        start = max(0, height - MEDIAN_SPAN)  # the difficulty is fixed, see next_bits
    else:
        start = height - DGW_PAST
    past = [self.read_header(h) for h in range(start, height)]
    if any(header is None for header in past):
        raise MissingHeader(height)
    return past


def _check_time(header: dict, past: list) -> None:
    """The time rules of the node. Without them a false chain could make its own difficulty fall."""
    if header["timestamp"] > time.time() + MAX_FUTURE:
        raise InvalidHeader(f"block {header['block_height']} is from the future: is the clock right?")
    # Of an even number the node takes the upper middle one.
    if past and header["timestamp"] <= statistics.median_high(h["timestamp"] for h in past[-MEDIAN_SPAN:]):
        raise InvalidHeader(f"block {header['block_height']} is too old for its place")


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
    known = constants.net.CHUNK_HASHES[index] if index < len(constants.net.CHUNK_HASHES) else None
    if known and len(data) != blockchain.CHUNK_SIZE * HEADER_SIZE:
        raise InvalidHeader("old headers are only accepted as a whole chunk")
    prev_hash = self.get_hash(start - 1)
    past = _read_past(self, start) if start else []
    to_check = []
    for i in range(len(data) // HEADER_SIZE):
        height = start + i
        try:
            expected = self.get_hash(height)
        except MissingHeader:
            expected = None
        header = deserialize_header(data[i * HEADER_SIZE : (i + 1) * HEADER_SIZE], height)
        prev_hash = _verify(header, prev_hash, next_bits(past), expected)
        if not known:
            _check_time(header, past)
        past.append(header)
        del past[:-DGW_PAST]
        if not known and height > 0 and expected != prev_hash:  # those we already have were checked
            to_check.append(header)
    if known and prev_hash != known:
        raise InvalidHeader(f"chunk {index} does not lead to the known block {known}")
    verify_mix(to_check)


def can_connect(self, header: dict | None, *, check_height: bool = True) -> bool:
    if header is None:
        return False
    height = header["block_height"]
    if check_height and self.height() != height - 1:
        return False
    if check_height and 1 < height <= last_known_height():
        return False  # old headers come as whole chunks, see verify_chunk
    try:
        if height == 0:
            return blockchain.hash_header(header) == constants.net.GENESIS
        prev_hash = self.get_hash(height - 1)
        if prev_hash != header.get("prev_block_hash"):
            return False
        past = _read_past(self, height)
        _verify(header, prev_hash, next_bits(past))
        if height > last_known_height():
            _check_time(header, past)
            verify_mix([header])
    except Exception:
        return False
    return True


_CHAINWORK: dict[str, int] = {}  # block hash -> work of the chain up to and including it


def get_chainwork(self, height: int | None = None) -> int:
    with self.lock:
        if height is None:
            height = self.height()  # -1, no work, before the first header has arrived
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


def _whole_headers(raw: bytes) -> int:
    """How many headers from the start of the file are in order and linked to each other."""
    prev_hash = "00" * 32
    for height in range(len(raw) // HEADER_SIZE):
        try:
            header = deserialize_header(raw[height * HEADER_SIZE : (height + 1) * HEADER_SIZE], height)
            if header["prev_block_hash"] != prev_hash:
                return height
            prev_hash = blockchain.hash_header(header)
        except InvalidHeader:
            return height
    return len(raw) // HEADER_SIZE


def repair_headers(headers_dir: pathlib.Path) -> None:
    """A power cut can leave empty or half-written headers at the end of the file, and Electrum
    would never get over them. Cut them off: they are downloaded again."""
    for fork in (headers_dir / "forks").glob("fork2_*"):
        fork.unlink()
    path = headers_dir / "blockchain_headers"
    if not path.exists():
        return
    raw = path.read_bytes()
    whole = _whole_headers(raw)
    if whole <= last_known_height():
        whole -= whole % blockchain.CHUNK_SIZE  # old headers come as whole chunks
    if whole * HEADER_SIZE != len(raw):
        print(f"nember: {path} was damaged, headers from {whole} on are downloaded again", flush=True)
        os.truncate(path, whole * HEADER_SIZE)


def _wrap_read_blockchains(original):
    @functools.wraps(original)
    def read_blockchains(self):
        repair_headers(self.headers_dir)
        original(self)

    return read_blockchains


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


def _best_chain(network) -> Blockchain:
    """The chain with the most work, whatever the current server follows."""
    interface = network.interface
    current = interface.blockchain if interface and interface.blockchain is not None else network._blockchain
    with network.bc_mgr.blockchains_lock:
        chains = list(network.bc_mgr.blockchains.values())
    best = max(chains, key=lambda chain: chain.get_chainwork())
    if current is None or best.get_chainwork() > current.get_chainwork():
        current = best
    network._blockchain = current
    return current


def _wrap_process_header_at_tip(original):
    @functools.wraps(original)
    async def process_header_at_tip(self):
        if self.tip < last_known_height():
            raise electrum.interface.GracefulDisconnect(f"server has only {self.tip} blocks")
        updated = await original(self)
        if self.blockchain.get_chainwork() < _best_chain(self.network).get_chainwork():
            raise electrum.interface.GracefulDisconnect("server follows a chain with less work")
        return updated

    return process_header_at_tip


async def _no_server_peers(self) -> list:
    return []  # connect only to the servers we know, not to those that a server recommends


def _patch() -> None:
    # Fail at the build when a new Electrum release has moved something.
    interface = electrum.interface.Interface
    for owner, names in (
        (blockchain, "HEADER_SIZE MAX_TARGET CHUNK_SIZE serialize_header deserialize_header hash_raw_header hash_header"),
        (electrum.interface, "HEADER_SIZE"),
        (blockchain.BlockchainManager, "_read_blockchains"),
        (Blockchain, "verify_chunk can_connect get_chainwork bits_to_target target_to_bits"),
        (interface, "get_block_headers get_server_peers _process_header_at_tip"),
        (electrum.network.Network, "blockchain"),
        (fee_policy, "FEERATE_MIN_RELAY FEERATE_DEFAULT_RELAY FEERATE_MAX_RELAY FEERATE_FALLBACK_STATIC_FEE FEERATE_MAX_DYNAMIC"),
        (electrum.commands, "FEERATE_DEFAULT_RELAY"),
        (electrum.bip21, "BITCOIN_BIP21_URI_SCHEME"),
        (electrum.payment_identifier, "BITCOIN_BIP21_URI_SCHEME"),
        *((m, "TOTAL_COIN_SUPPLY_LIMIT_IN_BTC") for m in (bitcoin, electrum.bip21, electrum.invoices, electrum.transaction)),
    ):
        for name in names.split():
            assert hasattr(owner, name), f"Electrum changed, not found: {owner.__name__}.{name}"

    blockchain.HEADER_SIZE = electrum.interface.HEADER_SIZE = HEADER_SIZE
    blockchain.MAX_TARGET = POW_LIMIT
    blockchain.serialize_header = serialize_header
    blockchain.deserialize_header = deserialize_header
    blockchain.hash_raw_header = hash_raw_header  # used by blockchain.hash_header
    blockchain.BlockchainManager._read_blockchains = _wrap_read_blockchains(blockchain.BlockchainManager._read_blockchains)
    Blockchain.verify_chunk = verify_chunk
    Blockchain.can_connect = can_connect
    Blockchain.get_chainwork = get_chainwork
    interface.get_block_headers = _wrap_get_block_headers(interface.get_block_headers)
    interface.get_server_peers = _no_server_peers
    interface._process_header_at_tip = _wrap_process_header_at_tip(interface._process_header_at_tip)
    electrum.network.Network.blockchain = _best_chain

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
