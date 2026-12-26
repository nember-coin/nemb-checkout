"""Checks for electrum_nemb: run inside the image. Uses the headers the mainnet daemon has verified."""
import sys, copy, pathlib, tempfile, time
sys.path.insert(0, "/home/electrum/site/daemons")
import electrum_nemb as n
from electrum import bitcoin, blockchain as b, bip32, bip21
from electrum.blockchain import InvalidHeader
raw = open("/data/nember/blockchain_headers", "rb").read(); S = 120
hdr = lambda h: b.deserialize_header(raw[h*S:(h+1)*S], h)
class Chain:
    def __init__(s, tip): s.tip = tip
    height = lambda s: s.tip
    read_header = lambda s, h: hdr(h) if 0 <= h <= s.tip else None
    get_hash = lambda s, h: "0"*64 if h < 0 else b.hash_header(hdr(h))
tip = len(raw)//S - 1; ok = 0
def check(name, cond):
    global ok; print("ok  " if cond else "FAIL", name); ok += not cond
for h in (0, 1, n.last_known_height()+1, tip-1, tip): check(f"header {h} accepted", n.can_connect(Chain(h-1), hdr(h)))
for f, v in (("bits", 0x1E0FFFFF), ("nonce64", 1), ("mix_hash", "11"*32), ("merkle_root", "22"*32), ("timestamp", hdr(tip)["timestamp"]+1), ("prev_block_hash", "33"*32)):
    x = copy.deepcopy(hdr(tip)); x[f] = v; check(f"changed {f} refused", not n.can_connect(Chain(tip-1), x))
check("round trip", all(b.serialize_header(hdr(h)) == raw[h*S:(h+1)*S] for h in (0, 1, tip)))
bad = bytearray(raw[:2016*S]); bad[1000*S+85] ^= 1
c = Chain(-1); 
try: n.verify_chunk(c, 0, bytes(bad)); check("changed chunk refused", False)
except InvalidHeader: check("changed chunk refused", True)
n.verify_chunk(c, 0, raw[:2016*S]); check("first chunk accepted", True)
known = n.constants.net.CHUNK_HASHES; last = n.last_known_height()
check("known blocks", all(b.hash_header(hdr((i+1)*2016-1)) == h for i, h in enumerate(known)))
x = copy.deepcopy(hdr(tip)); saved = n._verify; n._verify = lambda *a, **k: ""  # pretend that the cheap checks passed
for f, v in (("mix_hash", "11"*32), ("nonce64", 1)):
    y = copy.deepcopy(x); y[f] = v; check(f"wrong work ({f}) refused by the full check", not n.can_connect(Chain(tip-1), y))
check("real work accepted by the full check", n.can_connect(Chain(tip-1), x)); n._verify = saved
check("old header alone refused", not n.can_connect(Chain(999), hdr(1000)))
try: n.verify_chunk(Chain(-1), 0, raw[:2015*S]); check("short old chunk refused", False)
except InvalidHeader: check("short old chunk refused", True)
i = len(known); n.verify_chunk(Chain(last), i, raw[i*2016*S:(i+1)*2016*S]); check("first chunk after the known blocks accepted", True)
past = [hdr(h) for h in range(tip-11, tip)]; middle = sorted(h["timestamp"] for h in past)[5]
for name, t, good in (("in the middle of the last 11 refused", middle, False), ("just after it accepted", middle+1, True), ("10 minutes ahead accepted", time.time()+600, True), ("15 minutes ahead refused", time.time()+900, False)):
    try: n._check_time({"timestamp": int(t), "block_height": tip}, past); r = True
    except InvalidHeader: r = False
    check("block time " + name, r == good)
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d); f = d/"blockchain_headers"; (d/"forks").mkdir()
    for name, data, left in (("undamaged file", raw, tip+1), ("empty headers at the end", raw[:-5*S]+bytes(5*S), tip-4), ("half a header", raw[:-50], tip), ("damage in old headers", raw[:30000*S]+bytes(S)+raw[30001*S:], 30000//2016*2016), ("damaged first header", bytes(S)+raw[S:], 0), ("empty file", b"", 0)):
        f.write_bytes(data); (d/"forks"/"fork2_9_1_2").write_bytes(b"x"); n.repair_headers(d)
        check(f"header file: {name}", f.read_bytes() == raw[:left*S] and not list((d/"forks").iterdir()))
if "--all" in sys.argv:  # compute the work of every block, about 4 ms each
    n.verify_mix([hdr(h) for h in range(1, tip+1)]); check(f"full work of all {tip} blocks", True)
check("N address accepted", bitcoin.is_address(bitcoin.hash160_to_p2pkh(bytes(20))) and bitcoin.hash160_to_p2pkh(bytes(20))[0] == "N")
check("bitcoin address refused", not bitcoin.is_address("1BoatSLRHtKNngkdXEeobR76b53LETtpyT") and not bitcoin.is_address("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"))
check("payment link", bip21.create_bip21_uri(bitcoin.hash160_to_p2pkh(bytes(20)), 150000000, None).startswith("nember:N"))
check("zpub refused", not bip32.is_xpub("zpub6rFR7y4Q2AijBEqTUquhVz398htDFrtymD9xYYfG1m4wAcvPhXNfE3EfH1r1ADqtfSdVCToUG868RvUUkgDKf31mGDtKsAYz2oz2AGutZYs"))
print("tip", tip, "failures", ok); sys.exit(bool(ok))
