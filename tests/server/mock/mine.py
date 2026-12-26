# forge headers with random mix hashes, no DAG
import sys,os,time,multiprocessing as mp
sys.path.insert(0,"/home/electrum/site/daemons")
import emberpow
from electrum.crypto import sha256d
import electrum_nemb as n
from electrum.blockchain import Blockchain
GEN=bytes.fromhex(n.NemberMainnet.GENESIS_HEADER)
def worker(q,o,cur):
    lv=emberpow.light_verify
    while True:
        i,hh,T=q.get(); mix=os.urandom(32); x=int.from_bytes(os.urandom(7),"little")
        while cur.value==i:
            for _ in range(20000):
                x+=1
                r=lv(hh,mix,x)
                if r<T: o.put((i,mix,x,r)); break
            else: continue
            break
class Miner:
    def __init__(s,k=10):
        s.o=mp.Queue();s.cur=mp.Value('i',0);s.qs=[mp.Queue() for _ in range(k)]
        for q in s.qs: mp.Process(target=worker,args=(q,s.o,s.cur),daemon=True).start()
    def mine(s,prev,height,merkle,ts,bits):
        T=(Blockchain.bits_to_target(bits)+1).to_bytes(32,"big")
        h80=(0x30000000).to_bytes(4,"little")+prev[::-1]+merkle+ts.to_bytes(4,"little")+bits.to_bytes(4,"little")+height.to_bytes(4,"little")
        hh=sha256d(h80)[::-1]; s.cur.value+=1; c=s.cur.value
        for q in s.qs: q.put((c,hh,T))
        while True:
            i,mix,x,r=s.o.get()
            if i==c: break
        s.cur.value=c+1000000 if c<1000000 else c+1
        return h80+x.to_bytes(8,"little")+mix[::-1], r
