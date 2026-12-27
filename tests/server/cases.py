import json, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
part, port, P, W, C = sys.argv[1:6]
B = f"http://127.0.0.1:{port}/api"; tok = None; bad = 0
run = lambda *a, **k: subprocess.run(a, capture_output=True, text=True, **k)
sh = lambda *a, **k: run(*C.split(), *a, **k)
def check(name, cond, info=""):
    global bad; print("  ok  " if cond else "  FAIL", name, "" if cond else info, flush=True); bad += not cond
def q(m, p, d=None, auth=True):
    r = urllib.request.Request(B+p, json.dumps(d).encode() if d is not None else None, {"Content-Type": "application/json", **({"Authorization": "Bearer "+tok} if tok and auth else {})}, method=m)
    try: return json.load(urllib.request.urlopen(r, timeout=60))
    except urllib.error.HTTPError as e: return {"HTTP": e.code, "body": e.read().decode()[:300]}
    except OSError as e: return {"HTTP": 0, "body": str(e)}
def ctl_once(p): return run("docker", "exec", P+"-mock-1", "python3", "-c", f"import urllib.request as u;print(u.urlopen('http://localhost:9000{p}').read().decode())").stdout.strip()
def ctl(p):  # after a restart the pretend server needs a moment; a payment that was never sent must not look like a lost one
    x = until(lambda: ctl_once(p), 30)
    if not x: sys.exit(f"The pretend server does not answer: {p}")
    return x
def st(i): return q("GET", "/invoices/"+i)
def until(f, secs=40):
    end = time.time()+secs
    while True:
        x = f()
        if x or time.time() > end: return x
        time.sleep(0.7)
def wait_status(i, s, secs=40): until(lambda: st(i).get("status") == s, secs); return brief(i)
def brief(i): x = st(i); return x.get("status"), x.get("exception_status"), x.get("sent_amount")
def inv(price, store, **k):
    i = q("POST", "/invoices", {"price": price, "store_id": store, **k}, auth=False); p = (i.get("payments") or [{}])[0]
    return i.get("id"), p.get("payment_address"), i
N = 10**8
pay = lambda a, sat, conf=0: ctl(f"/pay?addr={a}&sat={int(sat)}&conf={conf}" if conf else f"/mempool?addr={a}&sat={int(sat)}")
def store(speed=1, **k): return q("POST", "/stores", {"name": "s", "wallets": [wallet], "default_currency": "NEMB", "checkout_settings": {"transaction_speed": speed, **k}})["id"]

print(f"== {part}")
x = sh("docker", "compose", "build"); check("images are built", x.returncode == 0, x.stderr[-500:])
sh("docker", "compose", "up", "-d", "backend", "worker", "mock")
ready = until(lambda: "Application startup complete" in (x := run("docker", "logs", P+"-backend-1")).stdout+x.stderr, 90); check("server starts", ready)
admin = lambda mail: run("docker", "exec", "-i", P+"-backend-1", "python", "create_admin.py", input=mail+"\ntestpassword1\n")
check("nothing is open before the administrator exists", q("GET", "/manage/policies").get("HTTP") == 0)
code = "import json,urllib.request as u,urllib.error as e\ntry: print(u.urlopen(u.Request('http://backend:8000/users',json.dumps({'email':'x@example.com','password':'testpassword1'}).encode(),{'Content-Type':'application/json','X-Forwarded-For':'9.9.9.9'})).status)\nexcept e.HTTPError as x: print(x.code)"
check("a stranger cannot become the administrator", (x := run("docker", "exec", P+"-mock-1", "python3", "-c", code)).stdout.strip() == "403", x.stdout+x.stderr[-300:])
a = until(lambda: (x := admin("a@example.com")).returncode == 0 and x or None, 30); check("administrator from the command line", a, admin("a@example.com").stderr)
check("second administrator refused", admin("c@example.com").returncode != 0)
sh("docker", "compose", "up", "-d"); until(lambda: "HTTP" not in q("GET", "/manage/policies"), 60)
check("registration closed", "HTTP" in q("POST", "/users", {"email": "b@example.com", "password": "testpassword1"}))
x = q("POST", "/token", {"email": "a@example.com", "password": "testpassword1", "permissions": ["full_control"]}); tok = x.get("access_token") or x.get("id"); check("login", tok, x)
until(lambda: "ready" in run("docker", "logs", P+"-mock-1").stdout, 60)
code = """
import sys;sys.path.insert(0,"daemons")
import electrum_nemb,hashlib,json
from electrum import bip32,bitcoin
seed=hashlib.pbkdf2_hmac("sha512",("abandon "*11+"about").encode(),b"mnemonic",2048)
r=bip32.BIP32Node.from_rootseed(seed,xtype="standard").subkey_at_private_derivation("m/44'/1036'/0'")
print(json.dumps({"xprv":r.to_xprv(),"xpub":r.to_xpub(),"addr":[bitcoin.pubkey_to_address("p2pkh",r.subkey_at_public_derivation([0,i]).eckey.get_public_key_hex()) for i in range(3)]}))
"""
K = json.loads(run("docker", "exec", P+"-nemb-1", "/home/electrum/.venv/bin/python", "-c", code).stdout)
new = lambda key: q("POST", "/wallets", {"name": "w", "xpub": key, "currency": "nemb"})
wallet = until(lambda: new(K["xpub"]).get("id"), 40); check("public key accepted", wallet)

if part == "payments":
    for name, key in (("12 words", "abandon "*11+"about"), ("Electrum seed", "wild father tree among universe such mobile favorite target dynamic credit identify"), ("private key", K["xprv"]), ("address", K["addr"][0]), ("zpub", "zpub6rFR7y4Q2AijBEqTUquhVz398htDFrtymD9xYYfG1m4wAcvPhXNfE3EfH1r1ADqtfSdVCToUG868RvUUkgDKf31mGDtKsAYz2oz2AGutZYs"), ("nonsense", "hello")):
        x = new(key); check(f"{name} refused as a wallet", "HTTP" in x, x)
    for hot in (True, False): x = q("POST", "/wallets/create", {"currency": "nemb", "hot_wallet": hot}); check("wallet button refused", x.get("HTTP") == 422 and "Nember Wallet" in x["body"], x)
    check("installer closed for strangers", "HTTP" in q("POST", "/configurator/deploy", {"mode": "Manual"}, auth=False))
    logo = urllib.request.urlopen(f"http://127.0.0.1:{port}/nemb-logo.svg"); check("logo of the payment page", b"<svg" in logo.read()[:600] and logo.headers["Content-Type"].startswith("image/svg"), logo.headers)
    check("Bitcart is credited", q("GET", "/manage/policies")["allow_powered_by_bitcart"] is True)
    s = q("POST", "/stores", {"name": "s", "wallets": [wallet], "default_currency": "NEMB"}); check("new stores show the logo", s["checkout_settings"]["custom_logo_link"] == "/nemb-logo.svg", s); check("10 confirmations by default", s["checkout_settings"]["transaction_speed"] == 10, s)
    i, a, x = inv(5, s["id"]); check("first address is the wallet's first", a == K["addr"][0], a)
    pay(a, 5*N, 9); check("9 confirmations are not enough", wait_status(i, "confirmed")[0] == "confirmed", brief(i))
    ctl("/mine?n=1"); check("10 are", wait_status(i, "complete")[0] == "complete", brief(i))
    s1, s2 = store(1), store(1)
    b, c = inv(1, s1), inv(1, s2); check("every order has its own address", len({a, b[1], c[1]}) == 3)
    pay(b[1], N-1, 1); check("one favil short is not paid", until(lambda: float(st(b[0])["sent_amount"]) > 0) and st(b[0])["status"] == "pending", brief(b[0]))
    pay(b[1], 1, 1); check("the rest completes it", wait_status(b[0], "complete")[0] == "complete", brief(b[0]))
    pay(c[1], 3*N, 1); check("paid too much", wait_status(c[0], "complete")[:2] == ("complete", "paid_over"), brief(c[0]))
    d = inv(2, s["id"]); pay(d[1], 2*N, 3); wait_status(d[0], "confirmed"); ctl("/reorg?n=3"); time.sleep(6); ctl("/mine?n=10"); time.sleep(6)
    check("payment lost in a reorganisation is not complete", st(d[0])["status"] != "complete", brief(d[0])); print("      status then:", brief(d[0]))
    e = inv(2, s1); pay(e[1], 2*N); check("seen without confirmations", wait_status(e[0], "paid")[0] == "paid", brief(e[0])); ctl(f"/drop?addr={e[1]}"); ctl("/mine?n=1"); time.sleep(4); check("a double spent payment is not complete", st(e[0])["status"] != "complete", brief(e[0]))
    q("PATCH", "/stores/"+s1, {"checkout_settings": {"rate_rules": "X_X = coingecko(X_X)\nNEMB_EUR = 0.5"}}); x = inv(3, s1, currency="EUR")[2]; check("3 EUR at 0.5 is 6 NEMB", x["payments"] and float(x["payments"][0]["amount"]) == 6, x["payments"])
    f = q("PATCH", "/stores/"+s2, {"checkout_settings": {"expiration": 1}}); f = inv(4, s2)
    x = wait_status(f[0], "expired", 80); check("unpaid order expires", x[0] == "expired", x); pay(f[1], 4*N, 1); time.sleep(5); print("      paid after expiry:", brief(f[0]))
    x = q("GET", f"/invoices?query={f[1]}"); check("invoice is found by its address", [y["id"] for y in x.get("result", [])] == [f[0]], str(x)[:200])
elif part == "limits":
    import http.client, socket
    s = store(); i = inv(1, s)[0]
    w = socket.create_connection(("127.0.0.1", int(port))); opened = time.time()
    w.sendall(f"GET /api/ws/invoices/{i} HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n".encode())
    x = w.recv(4096); check("payment page gets its live connection", b" 101 " in x[:20], x)
    c = http.client.HTTPConnection("127.0.0.1", int(port), timeout=60)
    try: c.request("POST", "/api/invoices", b" "*(20*2**20), {"Content-Type": "application/json"}); x = c.getresponse().status
    except OSError as e: x = type(e).__name__  # refused before all of it was sent
    check("20 MB request refused", x in (413, "ConnectionResetError", "BrokenPipeError"), x); print("     ", x)
    slow = []
    for n in range(900 if sys.platform != "linux" else 3000):
        try: k = socket.create_connection(("127.0.0.1", int(port)), timeout=5); k.sendall(b"POST /api/invoices HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: 1000\r\n\r\n{"); slow.append(k)
        except OSError: break
    t0 = time.time(); x = [inv(1, s)[0] for _ in range(5)]; check(f"{len(slow)} unfinished requests do not block a customer", len(slow) > 800 and all(x) and time.time()-t0 < 15, (len(slow), x)); print("     ", round(time.time()-t0, 1), "s for 5 invoices")
    see = lambda c, h, p: run("docker", "exec", f"{P}-{c}-1", "sh", "-c", f"nc -z -w 3 {h} {p} && echo open").stdout.strip()
    check("the test itself can see an open port", see("checkout", "backend", 8000) == "open")
    check("customer pages cannot reach the inside", not any(see("checkout", *x) for x in (("redis", 6379), ("database", 5432), ("nemb", 5000))))
    x = json.loads(run("docker", "inspect", *run("docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={P}").stdout.split()).stdout); x = [k for k in x if "-mock-" not in k["Name"]]
    check(f"logs, memory and rights of all {len(x)} parts are limited", len(x) == 10 and all(k["HostConfig"]["LogConfig"]["Config"].get("max-size") and k["HostConfig"]["Memory"] and "ALL" in (k["HostConfig"]["CapDrop"] or []) for k in x), [k["Name"] for k in x])
    w.settimeout(1); pings = 0
    def alive():  # like a browser, answer the server's pings
        global pings
        while time.time()-opened < 75:
            try: x = w.recv(4096)
            except TimeoutError: continue
            except OSError: return False
            if not x or x[0] == 0x88: return False
            if x[0] == 0x89: pings += 1; w.sendall(bytes([0x8A, 0x80 | x[1], 0, 0, 0, 0])+x[2:2+x[1]])
        return True
    check("the live connection is still open after 75 s", alive()); print("     ", pings, "pings")
elif part == "login":
    from concurrent.futures import ThreadPoolExecutor
    def login(pw, mail="a@example.com", path="/token", xff=None):
        d = json.dumps({"email": mail, "password": pw}).encode() if path == "/token" else urllib.parse.urlencode({"username": mail, "password": pw}).encode()
        h = {"Content-Type": "application/json" if path == "/token" else "application/x-www-form-urlencoded", **({"X-Forwarded-For": xff} if xff else {})}
        t = time.time()
        try: r = urllib.request.urlopen(urllib.request.Request(B+path, d, h), timeout=60); return r.status, "", time.time()-t
        except urllib.error.HTTPError as e: return e.code, e.read().decode(), time.time()-t
    good, redis = "testpassword1", lambda *a: run("docker", "exec", P+"-redis-1", "redis-cli", *a).stdout.split()
    keys = lambda: redis("--scan", "--pattern", "login:rate:*")
    def clear(): [redis("del", k) for k in keys()]
    clear(); check("30 right passwords are never limited", {login(good)[0] for _ in range(30)} == {200})
    a, b = [login("wrong") for _ in range(4)], [login("wrong", "nobody@example.com") for _ in range(4)]
    check("same answer for an unknown email", {x[:2] for x in a} == {x[:2] for x in b}, (a[0], b[0]))
    ta, tb = (sorted(x[2] for x in y)[1] for y in (a, b)); check("same time for an unknown email", 0.5 < ta/tb < 2, (ta, tb)); print("     ", round(ta*1000), "ms and", round(tb*1000), "ms")
    clear(); x = [login("wrong%d" % i)[0] for i in range(12)]; check("10 wrong passwords, then stop", x == [401]*10+[429]*2, x)
    x = login(good); check("the right password waits too", x[0] == 429 and "15 minutes" in x[1], x)
    check("a made up address does not help", {login("wrong", xff="9.9.9.%d" % i)[0] for i in range(5)} == {429}); check("nor the other login address", login(good, path="/token/oauth2")[0] == 429); check("nor another email", login("x", "b@example.com")[0] == 429)
    check("who is logged in keeps working", "HTTP" not in q("GET", "/stores")); check("customers can still pay", inv(1, store())[0])
    code = "import json,urllib.request as u;print(u.urlopen(u.Request('http://proxy/api/token',json.dumps({'email':'a@example.com','password':'testpassword1'}).encode(),{'Content-Type':'application/json','Host':'localhost'})).status)"
    x = run("docker", "exec", P+"-mock-1", "python3", "-c", code); check("another address can log in", x.stdout.strip() == "200", x.stderr[-300:])
    k = keys(); ttl = int(redis("ttl", next(k for k in k if redis("get", k)[0] != "0"))[0]); check("the block ends in 15 minutes", 0 < ttl <= 900, ttl)
    clear(); check("then the right password works", login(good)[0] == 200)
    clear(); x = list(ThreadPoolExecutor(40).map(lambda i: login("wrong%d" % i)[0], range(40))); check("40 wrong passwords at once", x.count(401) == 10 and x.count(429) == 30, x)
    clear(); [login("wrong") for _ in range(9)]; login(good); x = [login("wrong")[0] for _ in range(2)]; check("an own login does not reset the count", x == [401, 429], x)
    clear(); x = q("GET", "/users/2fa/totp/setup"); key = x.get("secret") or urllib.parse.parse_qs(urllib.parse.urlparse(next((v for v in x.values() if "otpauth" in str(v)), "")).query).get("secret", [""])[0]
    totp = run("docker", "exec", P+"-backend-1", "python", "-c", f"import pyotp;print(pyotp.TOTP('{key}').now())").stdout.strip(); x = q("POST", "/users/2fa/totp/verify", {"code": totp, "password": good}); check("two-factor login on", "HTTP" not in x, x)
    full = lambda: q("POST", "/token", {"email": "a@example.com", "password": good, "permissions": ["full_control"]}, auth=False)
    x = full(); check("the password alone is not enough any more", not x.get("access_token"), x)
    x = run("docker", "exec", P+"-backend-1", "python", "reset_2fa.py", "a@example.com"); check("lost device: two-factor off on the server", x.returncode == 0 and full().get("access_token"), x.stdout+x.stderr[-300:])
    x = run("docker", "exec", "-i", P+"-backend-1", "python", "-m", "api.cli", "reset-password", "a@example.com", input="testpassword2\ntestpassword2\n"); print("     ", (x.stdout+x.stderr)[-200:].strip()); clear(); check("lost password: a new one works", login("testpassword2")[0] == 200, x.stderr[-300:])
    code = "from api.services.crud.tokens import TokenService as T;f=T.login_rate_key;print(f('2001:db8::1')==f('2001:db8::2:3'),f('2001:db8::1')!=f('2001:db8:0:1::1'),f('::ffff:1.2.3.4')==f('1.2.3.4'),f('1.2.3.4')!=f('1.2.3.5'),f(None))"
    x = run("docker", "exec", P+"-backend-1", "python", "-c", code); check("IPv6 addresses count by network", "True True True True login:rate:unknown" in x.stdout, x.stdout+x.stderr[-300:])
elif part == "shop":
    s3, eur = store(1), q("POST", "/stores", {"name": "e", "wallets": [wallet], "default_currency": "EUR", "checkout_settings": {"rate_rules": "X_X = coingecko(X_X)\nNEMB_EUR = 0.5"}})["id"]
    def prod(store, price, n=-1):
        d = urllib.parse.urlencode({"data": json.dumps({"name": "p", "price": price, "quantity": n, "store_id": store})}).encode()
        return json.load(urllib.request.urlopen(urllib.request.Request(B+"/products", d, {"Authorization": "Bearer "+tok}), timeout=60))["id"]
    p1, p2, p3, free = prod(s3, "0.1", 5), prod(s3, "0.2"), prod(eur, "0.333"), prod(s3, "0")
    buy = lambda price, products, store=s3, cur="NEMB", **k: inv(price, store, currency=cur, products=products, **k)[2]
    for name, x in (("right price", buy("0.30000000", {p1: 1, p2: 1})), ("three pieces", buy("0.3", {p1: 3})), ("no currency", buy("0.1", {p1: 1}, cur="")), ("products as a list", buy("0.3", [p1, p2])), ("more than the price", buy("1", {p1: 1})),
                    ("EUR total rounded by the shop page", buy("0.67", {p3: 2}, eur, "EUR")), ("EUR total rounded down", buy("0.33", {p3: 1}, eur, "EUR")), ("free product", buy("0", {free: 1})), ("no products, own price", buy("0.00001", {}))): check("accepted: "+name, x.get("id"), x)
    for name, x in (("lower price", buy("0.00001", {p1: 1})), ("one favil less", buy("0.29999999", {p1: 1, p2: 1})), ("price of one for three", buy("0.1", {p1: 3})), ("list with a lower price", buy("0.1", [p1, p2])), ("price 0", buy("0", {p1: 1})), ("negative price", buy("-1", {p1: 1})),
                    ("cheaper currency", buy("0.2", {p2: 1}, cur="JPY")), ("NEMB in a EUR store", buy("0.34", {p3: 1}, eur)), ("product of another store", buy("0.34", {p3: 1})), ("one cent less", buy("0.32", {p3: 1}, eur, "EUR")),
                    ("more than in stock", buy("0.6", {p1: 6})), ("unknown product", buy("1", {"x": 1})), ("hidden behind an order number", q("POST", "/invoices/order_id/77", {"price": "0.01", "store_id": s3, "currency": "NEMB", "products": {p1: 1}}, auth=False))): check("refused: "+name, x.get("HTTP") in (403, 422), x)
    x = q("POST", "/invoices", {"price": "0.05", "store_id": s3, "products": {p1: 1}}); check("the store itself can give a lower price", x.get("id"), x)
else:
    s = store(1); a = inv(1, s); b = inv(2, s)
    ctl("/down"); time.sleep(2); t = time.time(); x = inv(3, s); check("no new payment address without a server", not x[2].get("payments"), x[:2]); print("      answered in %.0f s" % (time.time()-t))
    ctl(f"/pay?addr={a[1]}&sat={N}&conf=2"); check("not paid while the server is away", st(a[0])["status"] == "pending"); ctl("/up")
    check("payment made during the outage is found", wait_status(a[0], "complete", 60)[0] == "complete", brief(a[0]))
    y = until(lambda: (z := inv(3, s))[1] and z, 40); check("new orders work again", y)
    run("docker", "stop", "-t", "5", P+"-nemb-1"); pay(b[1], 2*N, 1); run("docker", "start", P+"-nemb-1"); check("paid while the daemon was off", wait_status(b[0], "complete", 60)[0] == "complete", brief(b[0]))
    c = inv(4, s)
    for name, where in (("at the end", "seek=$((s-3))"), ("in the middle", "seek=9")):
        e = inv(1, s); run("docker", "stop", "-t", "5", P+"-nemb-1")
        x = run("docker", "run", "--rm", "-v", P+"_nemb_data:/d", "alpine", "sh", "-c", f"f=/d/nember/blockchain_headers; s=$(($(stat -c %s $f)/120)); dd if=/dev/zero of=$f bs=120 count=3 {where} conv=notrunc"); check("headers damaged "+name, x.returncode == 0, x.stderr)
        run("docker", "start", P+"-nemb-1"); pay(e[1], N, 1); check("repaired, and the payment is found", wait_status(e[0], "complete", 60)[0] == "complete", brief(e[0]))
    x = sh("./backup.sh", W); check("backup", x.returncode == 0 and "Saved" in x.stdout, x.stdout+x.stderr[-500:]); file = x.stdout.split("Saved ")[-1].split(". Keep")[0]
    up = until(lambda: "HTTP" not in q("GET", "/manage/policies"), 60); check("works after the backup", up)
    check("wrong backup file changes nothing", sh("./restore.sh", "README.md", "--yes").returncode != 0 and sh("sh", "-c", f"tar czf {W}/other.tar.gz README.md && ./restore.sh {W}/other.tar.gz --yes").returncode != 0 and st(c[0]).get("status") == "pending")
    sh("docker", "compose", "rm", "-sf", "backend", "worker", "nemb", "database", "proxy", "renderer"); x = run("docker", "volume", "rm", *(f"{P}_{v}" for v in ("dbdata", "datadir", "nemb_data", "caddy_data"))); check("everything lost", x.returncode == 0, x.stderr)
    x = sh("./restore.sh", file, "--yes"); check("restore", x.returncode == 0 and "Restored" in x.stdout, x.stdout+x.stderr[-500:]); sh("docker", "compose", "up", "-d")
    until(lambda: "HTTP" not in q("GET", "/manage/policies"), 90); check("open order is back", st(c[0]).get("status") == "pending", st(c[0]))
    until(lambda: inv(1, s)[1], 40); pay(c[1], 4*N, 1); check("and it can be paid", wait_status(c[0], "complete", 60)[0] == "complete", brief(c[0]))
    d = inv(1, s); check("a new order gets a new address", d[1] and d[1] not in (a[1], b[1], c[1]), d[1])
    sh("docker", "compose", "restart", "-t", "5"); until(lambda: "HTTP" not in q("GET", "/manage/policies"), 90); pay(d[1], N, 1); check("works after a restart of everything", wait_status(d[0], "complete", 60)[0] == "complete", brief(d[0]))
    log = run("docker", "logs", P+"-mock-1").stdout; check("server's list of other servers is never asked", "PEERS ASKED" not in log)
print("FAILED" if bad else "ALL OK", bad); sys.exit(bool(bad))
