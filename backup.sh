#!/bin/sh
# Save everything that the checkout server stores into one file. The shop is closed for a few seconds.
#   ./backup.sh [folder]
set -e
cd "$(dirname "$0")"
project=${COMPOSE_PROJECT_NAME:-nemb-checkout}
folder=$(cd "${1:-.}" && pwd)
file=nemb-checkout-$(date +%Y%m%d-%H%M%S).tar.gz
image=$(sed -n 's/^ *image: *\(caddy:.*\)$/\1/p' docker-compose.yml)
trap 'docker compose start' EXIT
docker compose stop
docker run --rm -v "$project"_dbdata:/v/dbdata:ro -v "$project"_datadir:/v/datadir:ro \
	-v "$project"_nemb_data:/v/nemb_data:ro -v "$project"_caddy_data:/v/caddy_data:ro -v "$folder":/out \
	--entrypoint sh "$image" -c "umask 077; tar czf /out/$file.part -C /v . && mv /out/$file.part /out/$file"
echo "Saved $folder/$file. Keep it private, and copy it and .env to another computer."
