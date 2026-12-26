#!/bin/bash
# Runs the WooCommerce plugin against a pretend checkout server in throw-away containers.
# Usage: run.sh <folder of the unpacked WooCommerce plugin> [name] [hpos: yes|no] [object cache: yes|no]
set -e
HERE=$(cd "$(dirname "$0")" && pwd); PLUGIN=$(cd "$HERE/../../woocommerce/nemb-checkout-woocommerce" && pwd)
WC=$1; N=${2:-nembt}; HPOS=${3:-yes}; CACHE=${4:-no}
down() { docker rm -fv $N-wp $N-db >/dev/null 2>&1 || true; docker network rm $N >/dev/null 2>&1 || true; }
[ "$KEEP" = 1 ] || trap down EXIT; down
docker network create $N >/dev/null
docker run -d --name $N-db --network $N -e MARIADB_ROOT_PASSWORD=x -e MARIADB_DATABASE=wp mariadb:11 >/dev/null
docker run -d --name $N-wp --network $N -e WORDPRESS_DB_HOST=$N-db -e WORDPRESS_DB_USER=root -e WORDPRESS_DB_PASSWORD=x -e WORDPRESS_DB_NAME=wp $PORT \
  -v "$PLUGIN":/var/www/html/wp-content/plugins/nemb-checkout-woocommerce:ro -v "$WC":/var/www/html/wp-content/plugins/woocommerce:ro \
  -v "$HERE/mu":/var/www/html/wp-content/mu-plugins:ro -v "$HERE":/t:ro --tmpfs /state:mode=777 wordpress:php8.3-apache >/dev/null
docker run --rm --entrypoint cat wordpress:cli-php8.3 /usr/local/bin/wp | docker exec -i $N-wp sh -c 'cat > /usr/local/bin/wp; chmod +x /usr/local/bin/wp; echo memory_limit=1G > /usr/local/etc/php/conf.d/m.ini; echo opcache.enable_cli=0 >> /usr/local/etc/php/conf.d/m.ini'
wp() { docker exec -u www-data $N-wp wp "$@"; }
for i in $(seq 60); do docker exec $N-wp test -f wp-config.php && docker exec $N-db mariadb -px -e 'select 1' >/dev/null 2>&1 && break; sleep 1; done
wp core install --url=${URL:-http://localhost} --title=t --admin_user=a --admin_password=a --admin_email=a@example.com --skip-email | tail -1
wp plugin activate woocommerce nemb-checkout-woocommerce | tail -1
wp option update woocommerce_currency NEMB >/dev/null; wp option update woocommerce_manage_stock yes >/dev/null
wp option update woocommerce_nemb_checkout_settings '{"enabled":"yes","title":"NEMB","description":"","server_url":"https://pay.test","store_id":"STORE12345"}' --format=json >/dev/null
wp option update woocommerce_custom_orders_table_enabled $HPOS >/dev/null
[ $HPOS = no ] && wp option update woocommerce_custom_orders_table_data_sync_enabled no >/dev/null
[ $CACHE = yes ] && docker exec $N-wp cp /t/object-cache.php /var/www/html/wp-content/object-cache.php
echo "== HPOS $HPOS, object cache $CACHE"; wp eval-file /t/cases.php
R="docker exec -u www-data $N-wp wp eval-file /t/race.php"
$R mk 0 slowpost 3; $R pay & $R pay & $R pay & wait; $R show tabs
$R mk 1 slowget 4; $R pay & $R hook & $R hook & $R cron & wait; $R show paid
