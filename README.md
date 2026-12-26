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
the store's rate rules, for example 0.5 EUR for 1 NEMB. Keep both lines, the
first one is needed for everything else:

```
X_X = coingecko(X_X)
NEMB_EUR = 0.5
```

You have to update this rate yourself. Without a rule an invoice in another
currency offers no way to pay with NEMB.

## Late payments

An invoice is open for 15 minutes by default. When it expires unpaid, Bitcart
gives its address to a later invoice. A customer who pays an expired invoice can
then pay for somebody else's order. Set a longer expiration in the store's
checkout settings, for example 60 minutes, and check the payments before you
send something valuable.

## WooCommerce

The plugin in [`woocommerce/`](woocommerce/) adds NEMB to a WooCommerce shop. It
works with the block checkout and the classic one, sends the shop's currency and
marks the order as paid when the payment is complete.

1. Make a zip of the folder `woocommerce/nemb-checkout-woocommerce` and upload it
   in WordPress under Plugins, "Add Plugin", "Upload Plugin". Activate it.
2. Under WooCommerce, Settings, Payments, open "Nember (NEMB)". Enter the address
   of your checkout server and the store ID from its admin panel.
3. For prices in NEMB, choose the currency "Nember" under WooCommerce, Settings,
   General, with the currency position "Right with space". For prices in another
   currency, set a rate first (see Prices).
4. Buy something from yourself and check that the order becomes "Processing".

What happens to an order:

| Payment | Order |
| --- | --- |
| Not paid | Pending. The customer can pay again with a new invoice |
| Seen, waiting for confirmations | On hold |
| Complete, right amount and currency | Processing or completed |
| Expired with a part paid, or not confirmed in time | On hold with a note |
| Complete, but the order total has changed | On hold with a note |

The shop never trusts a notification by itself. It asks the checkout server about
the invoices that it created. If a notification is lost, the shop checks again
when the customer returns, and on a schedule for about half a day.

Refunds are not automatic: send the NEMB back from your wallet. A shop on the same
private network as the checkout server must be added to the allowed internal hosts
in the server's policies, otherwise Bitcart does not send notifications to it.

Tested with WordPress 7.2, WooCommerce 11.4 and PHP 8.3.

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
