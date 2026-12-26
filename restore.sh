#!/bin/sh
# Put a backup back, on this server or on a new one. It replaces everything that is stored now.
#   ./restore.sh nemb-checkout-20270101-120000.tar.gz
set -e
[ -f "$1" ] || { echo "Usage: $0 backup-file" >&2; exit 1; }
file=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
cd "$(dirname "$0")"
project=$(docker compose config | sed -n 's/^name: *//p')
[ "$project" ] || exit 1
image=$(sed -n 's/^ *image: *\(caddy:.*\)$/\1/p' docker-compose.yml)
gzip -t "$file"
[ "$(tar tzf "$file" | grep -cx './dbdata/PG_VERSION')" = 1 ] || { echo "This is not a backup made by backup.sh." >&2; exit 1; }
if [ "$2" != "--yes" ]; then
	printf 'This replaces the data of "%s". Type yes to go on: ' "$project"
	read -r answer
	[ "$answer" = yes ] || exit 1
fi
docker compose create --build
docker compose stop
# Everything is unpacked next to the old data first: a full disk changes nothing.
docker run --rm -v "$project"_dbdata:/v/dbdata -v "$project"_datadir:/v/datadir \
	-v "$project"_nemb_data:/v/nemb_data -v "$project"_caddy_data:/v/caddy_data -v "$file":/backup.tar.gz:ro \
	--entrypoint sh "$image" -c 'set -e; cd /v; new=.restore-new
trap "rm -rf /v/*/$new" EXIT
for d in *; do rm -rf "$d/$new"; mkdir "$d/$new"; tar xzf /backup.tar.gz -C "$d/$new" "./$d"; done
for d in *; do
	find "$d" -mindepth 1 -maxdepth 1 ! -name "$new" -exec rm -rf {} +
	find "$d/$new/$d" -mindepth 1 -maxdepth 1 -exec mv {} "$d/" \;
	chown "$(stat -c %u:%g "$d/$new/$d")" "$d"; chmod "$(stat -c %a "$d/$new/$d")" "$d"
done'
echo "Restored. Start it with: docker compose up -d"
