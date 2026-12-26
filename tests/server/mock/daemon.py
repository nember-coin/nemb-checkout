# test only: the real daemon with chosen checks switched off, to be able to feed it a home-made chain
import os,sys,runpy
sys.path.insert(0,'/home/electrum/site/daemons'); os.chdir('/home/electrum/site')
import electrum_nemb as n
off=os.environ.get('TEST_OFF','').split(',')
if 'known' in off: n.NemberMainnet.CHUNK_HASHES=()
if 'mix' in off: n.verify_mix=lambda h:None
s=os.environ.get('TEST_SERVERS')
if s: n.NemberMainnet.DEFAULT_SERVERS={x:{'t':'50001','version':'1.4'} for x in s.split(',')}; 
if s:
    import electrum.network as en; en.PREFERRED_NETWORK_PROTOCOL='t'
    from electrum.interface import Interface
    Interface.bucket_based_on_ipaddress=lambda self: ''
sys.argv=['daemons/nemb.py']; runpy.run_path('daemons/nemb.py',run_name='__main__')
