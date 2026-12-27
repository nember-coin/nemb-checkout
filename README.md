# NEMB checkout

A ready-made way for a shop to accept Nember (NEMB). It runs the open-source
payment processor [Bitcart](https://github.com/bitcart/bitcart) on your own
server, with NEMB added. You get a checkout page, a small web shop, an admin
panel and an API.

- Payments go straight to your own wallet. The server holds only an extended
  public key (`xpub`), so it can watch payments but not spend them.
- No fee and no account with anyone.
- This is not an official Bitcart package and Bitcart does not support it.

Made by the developers of the Nember Network ([nember.org](https://nember.org)). The original is
at [github.com/nember-coin/nemb-checkout](https://github.com/nember-coin/nemb-checkout). Get it only
from there: a changed copy could send payments to somebody else. You may use, change and share it under
the license, which asks you to keep the copyright notice.

## What you need

- A server with Docker and the Docker Compose plugin (check with `docker compose version`), 2 GB of memory and about 5 GB
  of free disk space. Images exist for x86-64 and ARM64. It was tested on x86-64.
- A domain name with an A record that points to the server, and no AAAA record (the package
  listens on IPv4 only), with ports 80 and 443 open. Do this before
  you start, otherwise the first certificate requests fail and Caddy has to wait before it
  tries again.
- The extended public key (starts with `xpub`) of a NEMB wallet that uses
  standard `N...` addresses. In Nember Wallet it is under Settings, "Key for a
  shop". Use a separate wallet for the shop: whoever has the key can see all its
  payments. Never enter a seed or a private key.

## Start

```sh
git clone --branch v0.1.0 https://github.com/nember-coin/nemb-checkout.git
cd nemb-checkout
./setup.sh
```

(`git` says something about a "detached HEAD". That is normal: it means that you have exactly this version.)

`setup.sh` asks for your domain, your email and a password, the `xpub` of your wallet and the name of your
shop. Then it makes the administrator account, the wallet and the store, opens the server to the
internet and shows the store ID for WooCommerce. If something goes wrong, run it again: it keeps
what is already there. The administrator account can be made only on the server itself, and nobody
else can register.

Caddy gets the HTTPS certificate itself, usually within a minute. If the page
does not open, check the domain and ports 80 and 443, then see
`docker compose logs proxy`.

Then open `https://your-domain/admin`:

1. Turn on two-factor login: the account icon at the top right, Profile, "Setup 2FA". Write
   down the recovery codes and keep them on paper. After 10 wrong passwords in 15 minutes the
   server stops logins from that address until the 15 minutes are over. An attacker with
   many addresses can still guess, so use a long password too.
   Behind Cloudflare or another proxy, all visitors can look like one address to the server,
   and then a stranger's wrong passwords stop your login as well.
2. Make a small invoice (Invoices, "New invoice"), open its link and pay it from another wallet.
   Check that the address belongs to your shop's wallet and that the payment reaches it.

Use one `xpub` on one server only. Two servers with the same key give the same
addresses to different customers.

### By hand

`setup.sh` does the same as this:

1. `cp .env.example .env && chmod 600 .env`, then open `.env`. Replace `pay.example.com` in all
   three lines and set `DB_PASSWORD` (`openssl rand -hex 24`). Do not change the password later.
2. `docker compose build`
3. `docker compose up -d backend worker`
4. `docker compose exec backend python create_admin.py`
5. `docker compose up -d`

If you gave no `xpub`, or want another store, use the admin panel:

1. Wallets: add a wallet with currency `nemb` and paste your `xpub`. The server
   refuses seeds and private keys. The "+" button in that field does not work here
   on purpose, because it would make a wallet whose seed has been on the server. Leave the wallet's own
   "Transaction speed" empty, because it overrides the confirmations of the store.
2. Stores: create a store with that wallet and choose `NEMB` as the default
   currency (the form starts with USD).
3. "Checkout settings", an icon in the row of the store. `setup.sh` sets 60 minutes and no email:
   - Transaction speed is the number of confirmations: 10 by default, which is about 10 minutes, and 10 is the most.
     With 0 an order counts as paid before the payment is in a block, and such a
     payment can still disappear. Use fewer only for small amounts.
   - Invoice expiration: 15 minutes by default. 60 is safer, see Late payments.
   - "Require email on checkout" is on by default. Turn it off if you do not need the email.

## Security

What the package does by itself:

- The server has no key that can spend your coins. It refuses seeds and private keys.
- Only ports 80 and 443 are open. The database and the coin daemon are in separate networks inside
  Docker, which the pages for customers cannot reach either. Each part has a memory limit and only the
  rights that it needs.
- The size and duration of requests and the size of the logs are limited, so that one stranger cannot
  easily stop the server or fill its disk. A large attack from many addresses still can.
- Nobody else can register, and a list of orders, customers or wallets needs a login.
- Wrong passwords and wrong two-factor codes are limited.
- An order counts as paid only after confirmations in the chain, 10 by default. The proof of work of
  the blocks is checked on your own server.
- The server refuses a cart whose price is lower than its products. The WooCommerce plugin compares the
  amount and the currency with the order and ignores a forged notification.

What you have to do:

- Use a long password that you use nowhere else, and turn on two-factor login.
- Keep the seed of the wallet on paper, never on the server. Move larger amounts to another wallet.
- **Check now and then that the `xpub` in the admin panel is still yours,** and that your
  store uses that wallet and no other. Somebody who gets into the
  admin panel or the server cannot take the coins that you have, but can send new payments to a wallet
  of their own.
- Install the updates of the server's system, and log in to it with an SSH key instead of a password.
- Keep WordPress, WooCommerce and all other plugins up to date. Another plugin with a hole can change
  your shop, whatever this one does.
- Keep `.env` and the backups private.
- Deliver only when an invoice is `complete`, and look at a large order yourself in the explorer.

No software is free of mistakes, see Not tested yet. To report a security problem, see
[SECURITY.md](SECURITY.md).

## Your logo

The payment page shows the Nember logo. To show your own, put the link of a picture in "Custom logo
link" in the checkout settings of the store. The small "Powered by Bitcart" at the bottom thanks the people
whose work this package is built on. You can turn it off under Server management, Policies.

## Prices

Set the store currency to `NEMB` and prices are in NEMB. There is no exchange
rate feed for NEMB. To show prices in another currency, set your own rate in
the store (the icon "Configure exchange rates", "Custom rate rules"), for example
0.5 EUR for 1 NEMB. The first line is the rule for all other currencies:

```
X_X = coingecko(X_X)
NEMB_EUR = 0.5
```

You have to update this rate yourself. Without a rule an invoice in another
currency offers no way to pay with NEMB.

## Late payments

A customer who pays after the invoice has expired has paid you, but the order does not
become paid by itself. When an invoice expires unpaid, Bitcart also gives its address to
a later invoice, so a late payment can count for somebody else's order. Set a longer
expiration, for example 60 minutes, and check the payments before you send something
valuable.

If a customer says that they have paid, ask for the transaction or the address. Look it
up on the [explorer](https://explorer.nember.org) and search for the address under
Invoices in the admin panel. If it is right, tick the row of the invoice and choose
"Mark as complete" under Actions.

When the checkout has no connection to a NEMB server, new invoices offer no way to pay.
Payments to invoices that are already open are found when the connection is back, if
the invoice has not expired by then.

## Without WooCommerce

You do not need a web shop to accept NEMB.

### Send a payment link

1. In the admin panel open Invoices, "New invoice". Enter the price and choose the store.
   Under "Order" you can write what it is for. "Invoice expiration" is the time to pay in
   minutes, for example 1440 for one day. Without it the setting of the store counts.
2. The copy button in the list copies the ID of the invoice. The link for the customer is
   `https://your-domain/i/ID`. Send it by email or in a chat.
3. Wait until the invoice is `complete`, then deliver. `paid` means only that the payment has been
   seen, and `confirmed` that it is in a block but does not have enough confirmations yet.

Everybody who has the link can see the invoice, also the email, address and notes in it.

### Use the built-in shop

Your domain opens a small shop. Add things to it in the admin panel under Products. The
quantity goes down when a payment is complete, and -1 means unlimited. The customer fills
the cart, can leave an email, an address and notes, and pays on the same page. You find the
address and notes under Invoices, with the arrow at the start of the row.

- The server refuses an order whose total is lower than the prices of its products, or whose
  products or currency belong to another store. Plain Bitcart does not check this. If you raise
  a price, customers who already have the product in the cart are asked to fill it again.
- An order without products has the price that its sender chose, so look at the products and the
  price before you deliver. A program of your own that sells products for less must log in with
  a token of the store's owner.
- If you use discounts: the discount of the first product counts for the whole cart. This is
  how Bitcart works.
- The shop tells the customer "Success!" when it sees the payment. Deliver only when the
  invoice is `complete`.
- Things in an unpaid invoice are not reserved. Two customers can pay for the last one.

### Your own site, game or bot

Create an invoice with the API, send the customer to `/i/ID` and ask for the status:

```sh
curl https://your-domain/api/invoices -H "Content-Type: application/json" \
  -d '{"store_id": "STORE_ID", "price": "0.5", "currency": "NEMB", "order_id": "7"}'
curl https://your-domain/api/invoices/ID
```

Create the invoice on your server, not in the browser, and remember its ID and price. With a
`notification_url` the checkout tells your server when the status changes. Anybody can send
such a message, so always ask for the invoice yourself and deliver only when it is `complete`
and the price is right.

## WooCommerce

The plugin in [`woocommerce/`](woocommerce/) adds NEMB to a WooCommerce shop. It
works with the block checkout and the classic one, sends the shop's currency and
marks the order as paid when the payment is complete.

1. Download `nemb-checkout-woocommerce-0.1.0.zip` from the
   [release](https://github.com/nember-coin/nemb-checkout/releases) and upload it in WordPress under Plugins, "Add Plugin", "Upload Plugin". Activate it.
2. Under WooCommerce, Settings, Payments, open "Nember (NEMB)", tick
   "Accept NEMB" and enter the address of your checkout server and the store ID from its admin panel.
3. For prices in NEMB, choose the currency "Nember" under WooCommerce, Settings,
   General, with the currency position "Right with space". For prices in another
   currency, set a rate first (see Prices).
4. In the store's checkout settings leave "Allow anonymous invoice creation"
   on. The shop has no login on the checkout server.
5. Buy something from yourself and check that the order becomes "Processing".

What happens to an order:

| Payment | Order |
| --- | --- |
| Not paid | Pending. The customer can pay again with a new invoice |
| Seen, waiting for confirmations | On hold |
| Complete, right amount and currency | Processing, or Completed when there is nothing to ship |
| Complete, but too much was sent | The same, with a note |
| Expired with a part paid, or not confirmed in time | On hold with a note. The stock does not change until you accept the order |
| Complete, but the order total has changed | On hold with a note |
| Complete after the order was cancelled | Processing or Completed |

The shop never trusts a notification by itself. It asks the checkout server about
the invoices that it created. If a notification is lost, the shop checks again
when the customer returns, and on a schedule for up to 14 days. To check at once, open
the order and choose "Check NEMB payment" under Order actions.

If you change the address of the checkout server, the shop still accepts payments to invoices of the
previous one for 14 days. If somebody broke into the previous server or its domain is no longer yours,
turn "Previous server" off in the settings of the plugin.

The link of an invoice also contains the link back to the order. Without the browser that made the
order, WooCommerce asks for the email of the order before it shows the address of the buyer.

WooCommerce cancels unpaid orders after "Hold stock" (60 minutes by default, under
Products, Inventory). Set it longer than the expiration of invoices, for example 90
minutes with an expiration of 60. For small prices in NEMB set the number of decimals
under General so that nothing is rounded away.

Refunds are not automatic: send the NEMB back from your wallet. A shop on the same
private network as the checkout server must be added to the allowed internal hosts
under Server management, Policies, otherwise Bitcart does not send notifications to it.

Tested with WordPress 7.2, WooCommerce 11.4 and PHP 8.3, with and without the new order
storage (HPOS) and with a persistent object cache.

WordPress does not update this plugin by itself. To update it, upload the new zip the same way.

## Update and backup

```sh
./backup.sh /path/to/folder                   # stops the shop for a few seconds
./restore.sh nemb-checkout-DATE.tar.gz        # on this server or on a new one
```

- The folder must exist. Nothing is saved by itself, so run it regularly. The backup page in the admin
  panel does not work in this package.
- Copy the backup and `.env` to another computer and keep them private: they contain
  the accounts, the orders and your `xpub`.
- Restore only backups that you made yourself. A backup from somebody else can bring its own
  administrator and programs.
- Do not delete single volumes. Without the daemon's data, invoices that are open can
  no longer be paid.
- After restoring an old backup, addresses that were given out since then are given out
  again. Check late payments by hand for a while.
- Your coins depend only on your wallet's seed, which is not on the server.
- Images and Python code are pinned to exact versions. Update only to a version
  of this package that was tested, and make a backup first.

## If something goes wrong

Run these on the server, in the folder `nemb-checkout`.

| Problem | What to do |
| --- | --- |
| The page does not open | `docker compose ps`, then `docker compose logs proxy` |
| "port is already allocated" | Another web server uses port 80 or 443. Stop it, then `docker compose up -d` |
| Forgotten password | `docker compose exec backend python -m api.cli reset-password you@example.com` |
| Lost phone | Log in with a recovery code |
| Lost phone and codes | `docker compose exec backend python reset_2fa.py you@example.com`, then turn two-factor login on again |
| "Too many wrong passwords", also for you | Wait 15 minutes, or `docker compose exec redis sh -c 'redis-cli --scan --pattern "login:rate:*" \| xargs -r redis-cli del'` |
| The backend restarts after you changed `DB_PASSWORD` | `docker compose exec database psql -U postgres -c "ALTER USER postgres PASSWORD 'the value in .env'"`, then `docker compose restart backend worker` |

"Forgot password?" on the login page sends nothing unless you have set up a mail server.

## Not tested yet

Purchases, payments, network failures, backup and restore were tested in closed test
networks. An earlier build was also tested with a real domain and certificate. These things
were not tested:

- A server that is open to the internet directly on ports 80 and 443. The test with a real
  domain went through a tunnel.
- Emails to customers. Bitcart can send them when you set up a mail server.
- An update to a newer version of Bitcart. Stay on the versions that this package pins.
- ARM64 servers.
- A WooCommerce shop at a commercial web host. A test shop with a public HTTPS address
  worked, but it reached the internet through a tunnel.
- The plugin with other PHP versions than 8.3. For 7.4 and 8.5 only the syntax was checked.

Nobody outside the project has done a security audit. Start with small amounts, and tell us
if something does not work.

## Good to know

- The first start needs the internet: besides the images it downloads a small file from bitcart.ai.
- Requests can have 10 MB at most, also images that you upload in the admin panel.
- The coin daemon checks every block header, including the whole proof of work, and
  follows the chain with the most work. Old blocks must match a list that comes with
  this package. A server that lies cannot make up a payment without real mining, but it
  can hide one, and somebody with many graphics cards could mine a false chain for a
  daemon that sees only their server. That is why confirmations matter.
- By default the daemon uses the project's two ElectrumX servers and never the ones that
  a server recommends. To use only your own, set `NEMB_SERVER=host:50002:s` and
  `NEMB_ONESERVER=true` in `.env`.
- Keep the server's clock right (NTP). Like the Nember node, the daemon refuses blocks that
  are more than 12 minutes ahead of it.
- The checkout sees a payment within seconds. Nember Wallet shows it with the
  next block. If 20 or more orders in a row stay unpaid, use Settings,
  "Search deeper" in the wallet to find later payments.
- Browsers remember that your domain uses HTTPS (HSTS, one year), so the domain
  cannot go back to plain HTTP.
- The admin panel and the web shop load fonts and icons from Google and
  jsDelivr. The payment page does not.
- You are responsible for the tax and legal rules that apply to your shop.

## How it works

`nemb/electrum_nemb.py` teaches the unmodified Electrum library used by Bitcart
about Nember: address prefixes, 120-byte EmberPow headers, the proof of work and the
difficulty rule. `nemb/pow/` is the EmberPow code of the Nember node. `nemb/nemb.py` is the coin daemon, `nemb/sdk_nemb.py` and
`nemb/patch_backend.py` register the coin in Bitcart.

Check the headers your daemon has downloaded (it must be fully synced). With `--all` it
computes the work of every block again, which takes a minute or a few:

```sh
docker compose exec -T nemb python - --all < tests/test_electrum_nemb.py
```

`tests/server/run.sh` runs the whole server against a pretend NEMB server (parts: `payments`, `trouble`,
`shop`, `login`, `limits`), and `tests/woocommerce/run.sh` tests the plugin in a real WooCommerce shop.

`tools/plugin-zip.sh` makes the zip of the plugin for a release.

MIT license, Copyright (c) 2026 Nember developers. Bitcart and Electrum are MIT licensed. emberpow and `nemb/pow/crypto` are
Apache-2.0.
