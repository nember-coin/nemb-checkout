"""Lying Electrum server serving a chain it forged itself (review only). Control HTTP on :9000."""
import sys,asyncio,json,time,hashlib
sys.path.insert(0,'/m')
from mine import *
from electrum import bitcoin, blockchain as b
if __name__=='__main__':
    M=Miner(10)
    hdrs=[GEN+bytes(40)]; hashes=[bytes.fromhex(n.NemberMainnet.GENESIS)]
    txs={}; hist={}; clients=set(); st={'down':False}
    def past(): return [b.deserialize_header(hdrs[h],h) for h in range(max(0,len(hdrs)-181),len(hdrs))]
    def add(merkle=None,ts=None):
        h=len(hdrs); raw,r=M.mine(hashes[-1],h,merkle or os.urandom(32),ts or max(int(time.time()),sorted(x['timestamp'] for x in past()[-11:])[min(len(hdrs),11)//2]+1),n.next_bits(past()))
        hdrs.append(raw);hashes.append(r)
    S='/state/chain.json'; t=time.time()
    if os.path.exists(S):  # remember the chain when the container restarts
        x=json.load(open(S)); hdrs=[bytes.fromhex(h) for h in x[0]]; hashes=[bytes.fromhex(h) for h in x[1]]; txs,hist=x[2:]
    def save():
        if os.path.isdir('/state'): json.dump([[h.hex() for h in hdrs],[h.hex() for h in hashes],txs,hist],open(S,'w'))
    for i in range(0 if len(hdrs)>1 else int(os.environ.get('BLOCKS','20'))): add(ts=int(time.time())-60*(int(os.environ.get('BLOCKS','20'))-i))
    save(); print('forged blocks in %.1fs'%(time.time()-t),flush=True)
    def tip(): return {'height':len(hdrs)-1,'hex':hdrs[-1].hex()}
    def status(sh):
        H=hist.get(sh)
        if not H: return None
        return hashlib.sha256(''.join(f"{x['tx_hash']}:{x['height']}:" for x in H).encode()).hexdigest()
    async def push(m,p):
        for w in list(clients):
            try: w.write((json.dumps({'jsonrpc':'2.0','method':m,'params':p})+'\n').encode()); await w.drain()
            except Exception: clients.discard(w)
    def ans(m,p):
        if m=='server.version': return ['lying 1','1.4']
        if m=='server.features': return {'genesis_hash':n.NemberMainnet.GENESIS,'hosts':{}}
        if m=='blockchain.headers.subscribe': return {'height':int(os.environ['LIE_TIP']),'hex':hdrs[-1][:76].hex()+int(os.environ['LIE_TIP']).to_bytes(4,'little').hex()+hdrs[-1][80:].hex()} if os.environ.get('LIE_TIP') else tip()
        if m=='blockchain.block.header': return (hdrs[p[0]] if p[0] else GEN).hex()
        if m=='blockchain.block.headers':
            x=hdrs[p[0]:p[0]+p[1]]; return {'count':len(x),'max':2016,'hex':b''.join(x).hex()}
        if m=='blockchain.scripthash.subscribe': return status(p[0])
        if m=='blockchain.scripthash.get_history': return hist.get(p[0],[])
        if m=='blockchain.transaction.get': return txs[p[0]]
        if m=='blockchain.transaction.get_merkle': return {'block_height':p[1],'merkle':[],'pos':0}
        if m=='server.peers.subscribe': print('PEERS ASKED',flush=True); return [['192.0.2.7','evil',['v1.4','t50001']]]
        if m=='mempool.get_fee_histogram': return []
        if m=='blockchain.estimatefee': return -1
        if m=='blockchain.relayfee': return 0.01
        return ''
    async def cl(r,w):
        if st['down']: w.close(); return
        clients.add(w)
        try:
            while l:=await r.readline():
                q=json.loads(l)
                for x in (q if isinstance(q,list) else [q]):
                    w.write((json.dumps({'jsonrpc':'2.0','id':x['id'],'result':ans(x['method'],x.get('params',[]))})+'\n').encode())
                await w.drain()
        except Exception as e: print('client',repr(e),flush=True)
        clients.discard(w); w.close()
    async def ctl(r,w):
        from urllib.parse import urlparse,parse_qs
        u=urlparse((await r.readline()).decode().split()[1]);q={k:v[0] for k,v in parse_qs(u.query).items()}; out='ok'
        if u.path in('/pay','/mempool'):
            spk=bitcoin.address_to_script(q['addr'])
            raw=bytes.fromhex('02000000')+b'\x01'+os.urandom(32)+bytes(4)+b'\x01\x51'+b'\xff'*4+b'\x01'+int(q['sat']).to_bytes(8,'little')+bytes([len(spk)])+spk+bytes(4)
            txid=sha256d(raw)[::-1].hex(); txs[txid]=raw.hex(); h=0
            if u.path=='/pay':
                add(merkle=bytes.fromhex(txid)[::-1]); h=len(hdrs)-1
                for _ in range(int(q.get('conf',1))-1): add()
            sh=bitcoin.script_to_scripthash(spk); hist.setdefault(sh,[]).append({'tx_hash':txid,'height':h,**({'fee':1000} if h==0 else {})})
            if h: await push('blockchain.headers.subscribe',[tip()])
            await push('blockchain.scripthash.subscribe',[sh,status(sh)]); out=txid
        elif u.path=='/mine':
            for _ in range(int(q['n'])): add()
            await push('blockchain.headers.subscribe',[tip()])
        elif u.path=='/reorg':  # the last n blocks are replaced by n+1 others, their payments are gone
            k=int(q['n']); del hdrs[-k:]; del hashes[-k:]; top=len(hdrs)-1; gone=[]
            for sh,H in hist.items():
                if any(x['height']>top for x in H): hist[sh]=[x for x in H if x['height']<=top]; gone.append(sh)
            for _ in range(k+1): add()
            await push('blockchain.headers.subscribe',[tip()])
            for sh in gone: await push('blockchain.scripthash.subscribe',[sh,status(sh)])
        elif u.path=='/drop':
            sh=bitcoin.address_to_scripthash(q['addr']); hist[sh]=[]; await push('blockchain.scripthash.subscribe',[sh,None])
        elif u.path=='/down':
            st['down']=True
            for w2 in list(clients): w2.close()
        elif u.path=='/up': st['down']=False
        save(); w.write(f'HTTP/1.0 200 OK\r\nContent-Length: {len(out)}\r\n\r\n{out}'.encode()); await w.drain(); w.close()
    async def main():
        a=await asyncio.start_server(cl,'0.0.0.0',50001,limit=2**24); c=await asyncio.start_server(ctl,'0.0.0.0',9000)
        print('ready',flush=True); await asyncio.gather(a.serve_forever(),c.serve_forever())
    asyncio.run(main())
