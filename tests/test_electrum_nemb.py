"""Checks for electrum_nemb: run inside the image. Uses the headers the mainnet daemon has verified."""
import sys, copy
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
for h in (0, 1, 2, 180, 181, 182, 2016, 20161, tip): check(f"header {h} accepted", n.can_connect(Chain(h-1), hdr(h)))
for f, v in (("bits", 0x1E0FFFFF), ("nonce64", 1), ("mix_hash", "11"*32), ("merkle_root", "22"*32), ("timestamp", hdr(tip)["timestamp"]+1), ("prev_block_hash", "33"*32)):
    x = copy.deepcopy(hdr(tip)); x[f] = v; check(f"changed {f} refused", not n.can_connect(Chain(tip-1), x))
check("round trip", all(b.serialize_header(hdr(h)) == raw[h*S:(h+1)*S] for h in (0, 1, tip)))
bad = bytearray(raw[:2016*S]); bad[1000*S+85] ^= 1
c = Chain(-1); 
try: n.verify_chunk(c, 0, bytes(bad)); check("changed chunk refused", False)
except InvalidHeader: check("changed chunk refused", True)
n.verify_chunk(c, 0, raw[:2016*S]); check("first chunk accepted", True)
check("N address accepted", bitcoin.is_address(bitcoin.hash160_to_p2pkh(bytes(20))) and bitcoin.hash160_to_p2pkh(bytes(20))[0] == "N")
check("bitcoin address refused", not bitcoin.is_address("1BoatSLRHtKNngkdXEeobR76b53LETtpyT") and not bitcoin.is_address("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"))
check("payment link", bip21.create_bip21_uri(bitcoin.hash160_to_p2pkh(bytes(20)), 150000000, None).startswith("nember:N"))
check("zpub refused", not bip32.is_xpub("zpub6rFR7y4Q2AijBEqTUquhVz398htDFrtymD9xYYfG1m4wAcvPhXNfE3EfH1r1ADqtfSdVCToUG868RvUUkgDKf31mGDtKsAYz2oz2AGutZYs"))
print("tip", tip, "failures", ok); sys.exit(bool(ok))
