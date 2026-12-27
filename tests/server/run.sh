#!/bin/bash
# Runs the whole checkout server against a pretend NEMB server with a home-made chain. No real coins, no network.
#   tests/server/run.sh payments 18101     tests/server/run.sh trouble 18102      tests/server/run.sh shop 18103      tests/server/run.sh login 18104      tests/server/run.sh limits 18105      (KEEP=1 leaves it running)
D=$(cd "$(dirname "$0")/../.." && pwd); P=nembt-$1; W=$(mktemp -d)
C="docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v $D:$D:ro -v $W:$W -w $D
 -e COMPOSE_PROJECT_NAME=$P -e COMPOSE_FILE=$D/docker-compose.yml:$D/tests/server/mock.yml -e TESTDIR=$D/tests/server
 -e SITE_ADDRESS=:80 -e SITE_HOST=localhost:$2 -e SITE_URL=http://localhost:$2 -e HTTPS_ENABLED=false -e DB_PASSWORD=testpassword
 -e BIND_IP=127.0.0.1 -e HTTP_PORT=$2 -e HTTPS_PORT=$(($2+400)) -e NEMB_SERVER=mock:50001:t -e NEMB_ONESERVER=true"
python3 "$D/tests/server/cases.py" "$1" "$2" "$P" "$W" "$C docker:cli"; r=$?
[ "$KEEP" ] || { $C docker:cli docker compose down -v -t 3 >/dev/null 2>&1; docker run --rm -v "$W":/w alpine sh -c 'rm -rf /w/*' 2>/dev/null; rm -rf "$W"; }
exit $r
