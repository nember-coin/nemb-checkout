#!/bin/sh
# Sets up the checkout server on a new machine. Running it again changes no data and keeps .env.
#   ./setup.sh
set -e
cd "$(dirname "$0")"
stop() { echo; echo "$*" >&2; exit 1; }

docker info >/dev/null 2>&1 || stop "Docker does not answer. Install it from https://docs.docker.com/engine/install/ and run this as root or with sudo."
docker compose version >/dev/null 2>&1 || stop "The Docker Compose plugin is missing: https://docs.docker.com/compose/install/linux/"

if [ -f .env ]; then
	echo "Using the settings in .env."
else
	printf 'Domain of the checkout, for example pay.example.com: '
	read -r domain
	domain=$(printf %s "$domain" | sed 's#^[a-zA-Z]*://##; s#[/ ].*$##' | tr 'A-Z' 'a-z')
	printf %s "$domain" | grep -Eq '^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]$' || stop "This is not a domain name: $domain"
	address=$(getent ahosts "$domain" | awk '{print $1}' | sort -u | tr '\n' ' ') || true
	[ "$address" ] || stop "$domain does not point to any server yet. Add an A record at your domain provider, wait a few minutes and run this again."
	echo "$domain points to: $address"
	case $address in *:*) stop "Remove the AAAA record of $domain. This server listens on IPv4 only, so some customers could not open it." ;; esac
	printf 'Is that the public address of this server? [y/N] '
	read -r answer
	case $answer in y* | Y*) ;; *) stop "Change the A record of $domain first, then run this again." ;; esac
	password=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')
	[ ${#password} = 48 ] || stop "Could not make a random password."
	umask 077
	sed "s/pay\.example\.com/$domain/; s/^DB_PASSWORD=.*/DB_PASSWORD=$password/" .env.example >.env.new
	mv .env.new .env
fi

echo "Building and starting the inside of the server. The first time takes a few minutes."
docker compose build
docker compose up -d backend worker
echo "Waiting for the server."
n=0
until docker compose exec -T backend python -c 'import urllib.request as u; u.urlopen("http://127.0.0.1:8000/cryptos", timeout=5)' >/dev/null 2>&1; do
	n=$((n + 1))
	[ $n -lt 60 ] || stop "The server did not start. See: docker compose logs backend"
	sleep 2
done

echo
echo "Now make your administrator account. In a new installation nobody can reach the server from the internet yet."
docker compose exec backend python create_admin.py || stop "The shop was not opened. Run ./setup.sh again. If the administrator exists already, open it with: docker compose up -d"

docker compose up -d
url=$(sed -n 's/^SITE_URL=//p' .env)
echo
echo "Waiting for the HTTPS certificate."
n=0
until docker compose exec -T proxy wget -q -T 5 -O /dev/null "$url/api/cryptos" 2>/dev/null; do
	n=$((n + 1))
	if [ $n -ge 30 ]; then
		echo "This server cannot open $url yet. Try it in your browser. If it does not open there either,"
		echo "check that ports 80 and 443 are open in the firewall, then see: docker compose logs proxy"
		break
	fi
	sleep 3
done
store=$(docker compose exec -T backend cat /tmp/store_id 2>/dev/null) || true
echo
echo "Admin panel: $url/admin"
[ ! "$store" ] || echo "Store ID for WooCommerce: $store"
cat <<E
Do these now:
  1. Turn on two-factor login in the profile.
  2. Make a small invoice, pay it and check that the payment reaches your wallet.
  3. Copy .env to another computer and keep it private.
E
