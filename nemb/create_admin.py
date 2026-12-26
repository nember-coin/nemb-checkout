"""Create the administrator from the command line, before the shop is reachable from the internet."""
import getpass
import json
import sys
import urllib.error
import urllib.request

email = input("Email: ").strip()
password = getpass.getpass("Password (8 or more characters): ") if sys.stdin.isatty() else input()
if sys.stdin.isatty() and password != getpass.getpass("Password again: "):
    sys.exit("The passwords are not the same.")
request = urllib.request.Request(
    "http://127.0.0.1:8000/users",
    json.dumps({"email": email, "password": password}).encode(),
    {"Content-Type": "application/json"},
)
try:
    with urllib.request.urlopen(request, timeout=30) as response:
        user = json.load(response)
except urllib.error.HTTPError as error:
    sys.exit(f"Not created: {error.read().decode()}")
except OSError as error:
    sys.exit(f"The server is not ready yet, try again in a minute ({error}).")
if not user.get("is_superuser"):
    sys.exit("An account was created, but it is not the administrator: someone was here before you.")
print("Administrator created. You can start the rest now.")
