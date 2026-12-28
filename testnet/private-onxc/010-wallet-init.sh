(
  set -eu
  # The outer entrypoint runs as the postgres OS account. No password in argv or SQL logs.
  WALLET_RUNTIME_PASSWORD=$(cat /pg-credentials/runtime.password)
  case "$WALLET_RUNTIME_PASSWORD" in
    *[!a-f0-9]*|'') echo "Invalid wallet runtime password" >&2; exit 1 ;;
  esac
  test "${#WALLET_RUNTIME_PASSWORD}" -eq 64
  export WALLET_RUNTIME_PASSWORD
  psql -X -v ON_ERROR_STOP=1 --username postgres --dbname postgres <<'SQL'
\getenv runtime_password WALLET_RUNTIME_PASSWORD
CREATE ROLE wallet_testnet_owner NOLOGIN;
CREATE ROLE wallet_testnet_app NOLOGIN;
CREATE ROLE wallet_testnet_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD :'runtime_password';
GRANT wallet_testnet_app TO wallet_testnet_runtime;
CREATE DATABASE oenexa_wallet_testnet OWNER wallet_testnet_owner;
REVOKE ALL ON DATABASE oenexa_wallet_testnet FROM PUBLIC;
GRANT CONNECT ON DATABASE oenexa_wallet_testnet TO wallet_testnet_runtime;
\connect oenexa_wallet_testnet
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SET ROLE wallet_testnet_owner;
\i /wallet-migrations/001_onxc_testnet_wallet.sql
\i /wallet-migrations/grant-testnet-app.sql
RESET ROLE;
SQL
)
