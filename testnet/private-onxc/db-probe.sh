#!/bin/sh
set -eu
PGPASSWORD=$(cat /pg-client/runtime.password)
export PGPASSWORD
export PGSSLMODE=verify-full PGSSLROOTCERT=/pg-client/ca.crt PGCONNECT_TIMEOUT=5
result=$(psql -X -v ON_ERROR_STOP=1 -At -h postgres -U wallet_testnet_runtime -d oenexa_wallet_testnet <<'SQL'
SELECT current_database() = 'oenexa_wallet_testnet'
 AND current_user = 'wallet_testnet_runtime'
 AND NOT pg_has_role(current_user, 'wallet_testnet_owner', 'MEMBER')
 AND has_schema_privilege(current_user, 'wallet_testnet', 'USAGE')
 AND NOT has_schema_privilege(current_user, 'wallet_testnet', 'CREATE')
 AND has_table_privilege(current_user, 'wallet_testnet.journals', 'SELECT')
 AND has_table_privilege(current_user, 'wallet_testnet.journals', 'INSERT')
 AND NOT has_table_privilege(current_user, 'wallet_testnet.journals', 'DELETE')
 AND NOT has_table_privilege(current_user, 'wallet_testnet.journals', 'UPDATE')
 AND EXISTS (SELECT 1 FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl);
SQL
)
test "$result" = t
echo "Dedicated database TLS and runtime privilege readiness: PASS"
