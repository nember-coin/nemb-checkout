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
# The payment page shows the Nember logo until the shop sets its own, and credits Bitcart at the bottom.
replace("/app/api/schemas/stores.py", 'custom_logo_link: str = ""', 'custom_logo_link: str = "/nemb-logo.svg"')
replace("/app/api/schemas/policies.py", "allow_powered_by_bitcart: bool = False", "allow_powered_by_bitcart: bool = True")
# The first account becomes the administrator. Only somebody on the server itself can make it (create_admin.py).
replace(
    "/app/api/views/users.py",
    "    await service.check_can_create(auth_user)\n",
    "    await service.check_can_create(auth_user)\n"
    '    if utils.routing.get_client_ip(request) != "127.0.0.1" and await service.repository.count() == 0:\n'
    '        raise HTTPException(403, "Make the administrator on the server first: ./setup.sh")\n',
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
# Bitcart limits wrong two-factor codes but not wrong passwords. Every try is counted before the password is checked,
# so that many tries at once do not slip through, and a right password takes its own try back.
tokens = "/app/api/services/crud/tokens.py"
views = pathlib.Path("/app/api/views/token.py")
text = views.read_text()
call = "token_service.create_token(auth_data, token_data)"
assert text.count(call) == 2, "Bitcart login changed"
views.write_text(
    text.replace(call, "token_service.create_token(auth_data, token_data, utils.routing.get_client_ip(request))")
)
replace(tokens, "import json\n", "import ipaddress\nimport json\n")
replace(
    tokens,
    "        token_data: HTTPCreateLoginToken | None = None,\n    ) ->",
    "        token_data: HTTPCreateLoginToken | None = None,\n        client_ip: str | None = None,\n    ) ->",
)
replace(tokens, "self.validate_credentials(user, token_data)", "self.validate_credentials(user, token_data, client_ip)")
replace(
    tokens,
    "    async def validate_credentials(self, user: models.User | None | bool, token_data: HTTPCreateLoginToken) -> models.User:\n"
    "        if not user:\n",
    '''    @staticmethod
    def login_rate_key(client_ip: str | None) -> str:
        try:
            address = ipaddress.ip_address(client_ip or "")
        except ValueError:
            return "login:rate:unknown"
        address = getattr(address, "ipv4_mapped", None) or address
        # One customer of an internet provider has a whole /64 of IPv6 addresses.
        return f"login:rate:{ipaddress.ip_network((address, 64), strict=False) if address.version == 6 else address}"

    async def validate_credentials(
        self, user: models.User | None | bool, token_data: HTTPCreateLoginToken, client_ip: str | None = None
    ) -> models.User:
        if not user:
            rate_key = self.login_rate_key(client_ip)
            await utils.redis.check_rate_limit(
                self.redis_pool, rate_key, 10, 15 * 60, "Too many wrong passwords. Please try again in 15 minutes."
            )
''',
)
# The answer and the time it takes must not tell whether an email has an account.
replace(
    tokens,
    'raise HTTPException(401, {"message": "Unauthorized", "status": status})\n',
    'raise HTTPException(401, {"message": "Unauthorized", "status": 401})\n'
    "            await self.redis_pool.decr(rate_key)\n",
)
replace(
    "/app/api/services/auth.py",
    "        if not user:\n            return False, 404\n",
    "        if not user:\n            self.password_hasher.get_password_hash(password)\n            return False, 404\n",
)
