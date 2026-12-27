"""Create the administrator, and if wanted the wallet and the store, before the shop is reachable from the internet."""
import getpass
import json
import sys
import urllib.error
import urllib.request

API = "http://127.0.0.1:8000"
TTY = sys.stdin.isatty()


def call(path, data=None, token=None, method="POST"):
    headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    body = None if data is None else json.dumps(data).encode()
    request = urllib.request.Request(API + path, body, headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        text = error.read().decode()
        try:
            detail = json.loads(text)["detail"]
        except (ValueError, KeyError, TypeError):
            detail = text
        return error.code, detail
    except OSError as error:
        sys.exit(f"The server is not ready ({error}). Try again in a minute. If that does not help, see: docker compose logs backend")


def finish(message=None):
    if token:  # the login of this script must not stay valid
        call(f"/token/{token}", None, token, "DELETE")
    sys.exit(message)


def ask(question):
    try:
        return input(question).strip()
    except EOFError:
        return ""


token = None
email = ask("Email: ")
password = getpass.getpass("Password (use a long one, 8 or more characters): ") if TTY else ask("")
if TTY and password != getpass.getpass("Password again: "):
    sys.exit("The passwords are not the same.")
status, user = call("/users", {"email": email, "password": password})
if status == 200 and not user.get("is_superuser"):
    sys.exit("An account was created, but it is not the administrator: someone was here before you.")
created = status == 200
if created:
    token = user.get("token")
else:
    status, login = call("/token", {"email": email, "password": password, "permissions": ["full_control"]})
    if status != 200:
        sys.exit(f"Not created: {user}")
    token = login.get("access_token")
print("Administrator created." if created else "This administrator exists already.")
if not token:  # the account asks for a second factor
    print("Add the wallet and the store in the admin panel.")
    sys.exit()

if not created and call("/wallets", None, token, "GET")[1].get("result"):
    print("A wallet is there already. Change it in the admin panel.")
    finish()

print("Next: the key for a shop from your wallet. It starts with xpub. Never type your recovery words here.")
key = ask("Key (xpub...), or Enter to add it later: ")
if not key:
    print("You can start the rest now. Add the wallet and the store in the admin panel.")
    finish()
while True:
    status, wallet = call("/wallets", {"name": "NEMB", "xpub": key, "currency": "nemb"}, token)
    if status == 200:
        break
    print(f"The server did not accept this key: {wallet}")
    key = ask("Key (xpub...), or Enter to add it later: ")
    if not key:
        finish()
name = ask("Name of your shop (customers see it): ") or "Shop"
status, store = call("/stores", {"name": name, "wallets": [wallet["id"]], "default_currency": "NEMB"}, token)
if status == 200:
    # A longer time to pay means fewer late payments. The number of confirmations stays at the safe default.
    settings = {"expiration": 60, "email_required": False}
    status, answer = call(f"/stores/{store['id']}/checkout_settings", settings, token, "PATCH")
if status != 200:
    finish(f"The wallet was added, but the store is not complete. Finish it in the admin panel: {store if 'id' not in store else answer}")
with open("/tmp/store_id", "w") as file:  # setup.sh shows it again at the end
    file.write(store["id"])
print(f"Wallet and store are ready. Store ID (WooCommerce asks for it): {store['id']}")
finish()
