#!/bin/sh
# Put a backup back, on this server or on a new one. It replaces everything that is stored now.
#   ./restore.sh nemb-checkout-20270101-120000.tar.gz
set -e
[ -f "$1" ] || { echo "Usage: $0 backup-file" >&2; exit 1; }
file=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
cd "$(dirname "$0")"
project=${COMPOSE_PROJECT_NAME:-nemb-checkout}
image=$(sed -n 's/^ *image: *\(caddy:.*\)$/\1/p' docker-compose.yml)
gzip -t "$file"
if [ "$2" != "--yes" ]; then
	printf 'This replaces the data of "%s". Type yes to go on: ' "$project"
	read -r answer
	[ "$answer" = yes ] || exit 1
fi
docker compose create --build
docker compose stop
docker run --rm -v "$project"_dbdata:/v/dbdata -v "$project"_datadir:/v/datadir \
	-v "$project"_nemb_data:/v/nemb_data -v "$project"_caddy_data:/v/caddy_data -v "$file":/backup.tar.gz:ro \
	--entrypoint sh "$image" -c 'for d in /v/*; do find "$d" -mindepth 1 -delete; done; tar xzf /backup.tar.gz -C /v'
echo "Restored. Start it with: docker compose up -d"
