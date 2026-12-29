#!/bin/sh
set -eu
for f in /config/config.toml /keys/keystore.json /keys/password; do
  test -s "$f" && test -r "$f" || { echo "Required validator material unavailable" >&2; exit 1; }
done
/oenexa-node config validate --config /config/config.toml | grep -q '^config OK (network_id=2 '
ONXC_PASSWORD=$(cat /keys/password)
test -n "$ONXC_PASSWORD"
export ONXC_PASSWORD
exec /oenexa-node start --config /config/config.toml --datadir /data --keystore /keys/keystore.json
