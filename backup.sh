#!/bin/sh
# Save everything that the checkout server stores into one file. The shop is closed for a few seconds.
#   ./backup.sh [folder]
set -e
cd "$(dirname "$0")"
project=$(docker compose config | sed -n 's/^name: *//p')
folder=$(cd "${1:-.}" && pwd)
file=nemb-checkout-$(date +%Y%m%d-%H%M%S).tar.gz
image=$(sed -n 's/^ *image: *\(caddy:.*\)$/\1/p' docker-compose.yml)
for volume in dbdata datadir nemb_data caddy_data; do docker volume inspect "${project}_$volume" >/dev/null; done
umask 077
trap 'rm -f "$folder/$file.part"; docker compose start' EXIT
trap 'exit 130' INT HUP TERM
docker compose stop
docker run --rm --init -v "$project"_dbdata:/v/dbdata:ro -v "$project"_datadir:/v/datadir:ro \
	-v "$project"_nemb_data:/v/nemb_data:ro -v "$project"_caddy_data:/v/caddy_data:ro \
	--entrypoint sh "$image" -c '[ -f /v/dbdata/PG_VERSION ] || { echo "No database found." >&2; exit 1; }; tar czf - -C /v .' \
	>"$folder/$file.part"
gzip -t "$folder/$file.part"
mv "$folder/$file.part" "$folder/$file"
echo "Saved $folder/$file. Keep it private, and copy it and .env to another computer."
