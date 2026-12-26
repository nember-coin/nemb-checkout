# NEMB checkout

A ready-made way for a shop to accept Nember (NEMB). It runs the open-source
payment processor [Bitcart](https://github.com/bitcart/bitcart) on your own
server, with NEMB added. You get a checkout page, a small web shop, an admin
panel and an API.

- Payments go straight to your own wallet. The server holds only an extended
  public key (`xpub`), so it can watch payments but not spend them.
- No fee and no account with anyone.
- This is not an official Bitcart package and Bitcart does not support it.

## What you need

- A server with Docker and the Docker Compose plugin, and about 5 GB of free disk space.
- A domain name that points to the server, with ports 80 and 443 open.
- The extended public key (starts with `xpub`) of a NEMB wallet that uses
  standard `N...` addresses. In Nember Wallet it is under Settings, "Key for a
  shop". Use a separate wallet for the shop: whoever has the key can see all its
  payments. Never enter a seed or a private key.

## Start

```sh
cp .env.example .env       # set your domain and DB_PASSWORD
docker compose up -d --build
```

Caddy gets the HTTPS certificate itself, usually within a minute. If the page
does not open, check the domain and ports 80 and 443, then see
`docker compose logs proxy`.

Then, right away:

1. Open `https://your-domain/admin/register` and create the first account. **It
   becomes the administrator, so do this before anyone else can.** Registration
   closes after it. Turn on two-factor login in the profile.
2. Wallets: add a wallet with currency `nemb` and paste your `xpub`. Do not use
   the "+" button in that field: it makes a new wallet whose secret is kept on
   the server.
3. Stores: create a store with that wallet and choose `NEMB` as the default
   currency (the form starts with USD).
4. In the store's checkout settings choose how many confirmations to wait for.
   The default is 0, which means that an unconfirmed payment is accepted.
   Wait for more before you send goods, especially for larger amounts.
   The checkout asks the customer for an email by default. Turn that off there
   if you do not need it.
5. Make a small test payment to yourself and check that it reaches your wallet.

## Prices

Set the store currency to `NEMB` and prices are in NEMB. There is no exchange
rate feed for NEMB. To show prices in another currency, set your own rate in
the store's rate rules, for example `NEMB_EUR = <your rate>`. Without a rule an
invoice in another currency offers no way to pay with NEMB.

## WooCommerce

The "Bitcart for WooCommerce" plugin (1.0.6, by the Bitcart project) was tested
with WordPress 7.2 and WooCommerce 11.4. A payment marks the order as paid, with
these limits:

- It does not work with the block checkout that WooCommerce uses by default.
  Put the shortcode `[woocommerce_checkout]` on the checkout page instead.
- **It does not send your shop's currency.** An order of 10 EUR becomes an
  invoice of 10 in the currency of your Bitcart store. Set both to the same
  currency, or use the plugin only in a shop with prices in NEMB.
- API URL is `https://pay.example.com/api`, admin URL is
  `https://pay.example.com`, without a slash at the end.
- The checkout only notifies shops with a public address. For a shop in your
  own network, add its host name to `allowed_internal_hosts` in the server
  policies.

## Update and backup

- Images and libraries are pinned to exact versions. Update only to a version
  of this package that was tested.
- Back up `.env` and the `dbdata`, `datadir` and `nemb_data` volumes. Your coins depend
  only on your wallet's seed, which is not on the server.

## Good to know

- The coin daemon checks every block header (hash, chain and difficulty), but
  not the full mining work, because that needs a 2.5 GB data set. Use servers you trust. By
  default it uses the project's ElectrumX servers. To use your own, set
  `NEMB_SERVER=host:50002:s` and `NEMB_ONESERVER=true` in `.env`.
- The checkout sees a payment within seconds. Nember Wallet shows it with the
  next block. If more than 20 orders in a row stay unpaid, use Settings,
  "Search deeper" in the wallet to find later payments.
- Browsers remember that your domain uses HTTPS (HSTS, one year), so the domain
  cannot go back to plain HTTP.
- The admin panel and the web shop load fonts and icons from Google and
  jsDelivr. The payment page does not.
- You are responsible for the tax and legal rules that apply to your shop.

## How it works

`nemb/electrum_nemb.py` teaches the unmodified Electrum library used by Bitcart
about Nember: address prefixes, 120-byte EmberPow headers and the difficulty
rule. `nemb/nemb.py` is the coin daemon, `nemb/sdk_nemb.py` and
`nemb/patch_backend.py` register the coin in Bitcart.

Check the headers your daemon has downloaded (it must be fully synced):

```sh
docker compose exec -T nemb python - < tests/test_electrum_nemb.py
```

MIT license. Bitcart and Electrum are MIT licensed, emberpow is Apache-2.0.
