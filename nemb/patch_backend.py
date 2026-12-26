"""Build step: register NEMB in the Bitcart SDK and in the API's number and explorer tables."""
import json
import pathlib
import shutil

import bitcart

coins = pathlib.Path(bitcart.__file__).parent / "coins"
shutil.copy("/tmp/sdk_nemb.py", coins / "nemb.py")
init = coins / "__init__.py"
text = init.read_text()
for old, new in (
    ("from .trx import TRX\n", "from .nemb import NEMB\nfrom .trx import TRX\n"),
    ('    "GRS": GRS,\n', '    "GRS": GRS,\n    "NEMB": NEMB,\n'),
):
    assert text.count(old) == 1, f"Bitcart SDK changed, not found: {old!r}"
    text = text.replace(old, new)
init.write_text(text)


def add(path, key, value):
    file = pathlib.Path(path)
    data = json.loads(file.read_text())
    data[key] = value
    file.write_text(json.dumps(data, indent=4) + "\n")


add("/app/api/ext/moneyformat/currencies.json", "NEMB", 8)
add("/app/api/ext/blockexplorer/explorers.json", "nemb", {"mainnet": "https://explorer.nember.org/tx/{}"})

# The admin panel offers only currencies that have an exchange rate feed. NEMB has none, so list NEMB
# itself and common currencies for shops that set their own rate.
registry = pathlib.Path("/app/api/services/plugin_registry.py")
text = registry.read_text()
old = 's.union({"SATS"})'
assert text.count(old) == 1, f"Bitcart changed, not found: {old!r}"
currencies = "NEMB AUD BRL CAD CHF CNY CZK DKK EUR GBP HUF INR JPY KRW MXN NOK NZD PLN RON SEK TRY UAH USD ZAR".split()
registry.write_text(text.replace(old, f"s.union({set(currencies)!r})"))


def replace(path, old, new):
    file = pathlib.Path(path)
    text = file.read_text()
    assert text.count(old) == 1, f"Bitcart changed, not found: {old!r}"
    file.write_text(text.replace(old, new))


# Safer defaults: wait for 10 blocks (10 minutes), and strangers cannot use the server installer.
replace("/app/api/schemas/stores.py", "transaction_speed: int = 0", "transaction_speed: int = 10")
replace(
    "/app/api/schemas/policies.py", "allow_anonymous_configurator: bool = True", "allow_anonymous_configurator: bool = False"
)
# The "+" button would make a wallet whose seed has been on the server.
head = "    async def create_wallet_seed(self, data: CreateWalletData) -> dict[str, Any]:\n"
replace(
    "/app/api/services/crud/wallets.py",
    head,
    head + '        raise HTTPException(422, "Make the wallet in Nember Wallet and paste its public key (xpub) here")\n',
)
