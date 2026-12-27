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
# The customer's browser sends the total of the cart. Bitcart does not compare it with the products, so anybody
# could buy at a price of their own. The store itself (logged in or with a token) can still set any price.
invoices = "/app/api/services/crud/invoices.py"
replace(
    invoices,
    "            await self.validate_stock_levels(products)\n",
    "            await self.validate_stock_levels(products)\n"
    "            if not is_store_admin:\n"
    "                await self.validate_product_prices(products, data, store)\n",
)
head = "    async def validate_stock_levels(self, products: dict[str, int]) -> None:\n"
replace(
    invoices,
    head,
    '''    async def validate_product_prices(self, products: dict[str, int], data: dict[str, Any], store: models.Store) -> None:
        rows = (
            await self.session.execute(
                select(models.Product.id, models.Product.price).where(
                    models.Product.id.in_(list(products)), models.Product.store_id == store.id
                )
            )
        ).all()
        currency = self.resolve_currency("", store)
        if len(rows) != len(products) or data["currency"].upper() != currency.upper():
            raise HTTPException(422, "These products are not sold by this store in this currency")
        total = sum((price * products[product_id] for product_id, price in rows), Decimal(0))
        # The shop page rounds the total to the decimals of the currency.
        if data["price"] < currency_table.round_received(currency, total) or (total > 0 and data["price"] <= 0):
            raise HTTPException(
                422, "The price of a product has changed. Please refresh your page and re-fill your cart from scratch"
            )

'''
    + head,
)
