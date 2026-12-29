# OENEXA — private ONXC testnet

**Status: implementation for review; no live private testnet verified.**
**Current decision: Option B (shared existing VPS, temporary)** — follow the [shared-host runbook](SHARED_HOST.md) first. Do not execute the dedicated-host deployment instructions on the production VPS. Option A below remains the future separate-host migration path. See the [33-repository reuse inventory](REPOSITORY_INVENTORY.md).

For Option A, this is a dedicated,
single-host integration network for chain ID 2, disposable test assets only.
It is intentionally separate from production/staging Terraform and the shared
edge gateway. No public RPC, public P2P, public database, mainnet, bridge,
customer funds, or financial HTTP routes are authorized.

## Architecture and host selection — future dedicated host (Option A)

Use a **new, dedicated Linux VPS** in an approved EU region, with a starting
sizing estimate of 8 vCPU, 16 GiB RAM and 150 GiB encrypted SSD, Docker Engine
and current Docker Compose v2, private administration over SSH keys or an
approved VPN, firewall default deny inbound, monitored NTP, and encrypted
off-host backups. Measure actual load before sizing for longer runs. A
dedicated single VPS is the economical first integration environment, not
four independently administered fault domains. Production-like validation of
Byzantine fault tolerance and independently administered wallet RPC requires
moving the four validators (and two gateway trust domains) to separately
controlled hosts. Do not waive that requirement.

- Four validators use distinct freshly generated encrypted ML-DSA-65 keystores,
  persistent independent LevelDB data and high-water marks, and one ordered
  validator set with all four public keys. P2P is private, with explicit peer IDs
  and no NAT or DHT discovery. No node is reachable over a published port.
- The RPC sidecars share the network namespaces of validators 0 and 1. Upstream
  node JSON-RPC is loopback-only, protected with separate scoped backend and
  admin tokens. The sidecars accept only eight read-only methods through TLS
  1.3, the X25519MLKEM768 hybrid key exchange, mTLS certificate validation,
  exact client-certificate fingerprint and distinct 256-bit bearer tokens.
  They reject all broadcasts, aliases, batches, administrative methods and
  HTTP routes. TLS certificate signatures are conventional ECDSA; hybrid key
  exchange is **not** a claim of fully post-quantum certificate authentication.
- PostgreSQL 17 has its own internal network, storage, TLS CA, credentials,
  non-login schema owner, non-login app role and restricted runtime login.
  Bootstrap uses the exact wallet migrations checked by SHA-256. No access
  to production databases, wallets, keys or seed fixtures. Database TLS
  uses TLS 1.3 and normal CA/hostname validation, not a hybrid-only guarantee.
- The operator-only acceptance probes are off by default. A future wallet
  CLI container may join the private RPC and DB networks when approved;
  it must not be a public financial HTTP service. A remote signer, its
  separate trust domains and broadcast authorization are intentionally absent.

## 1. Pre-deployment approval and inputs

Record approval for the dedicated VPS (region, non-secret host identifier,
operator, access method, budget and encrypted volume), and review this PR.
Use a clean checkout of node commit
`7a0d17e5b7316fedbc46e90a351500943a3394e9` (nonce address echo fix), and
wallet revision `ba58c54280533ca6ae5d5d3cd33a5aac4c314e5e` (migration hashes
are the authority). Use the node's pinned Go toolchain; dependencies must be
verified. Confirm the node's main CI and image build, and confirm any
conditional production deployment separately; a successful CI job does not
prove the image is authorized for this testnet.

Choose and verify immutable image references and provenance:

- `ONXC_NODE_IMAGE`: published or reproducibly built image from that exact
  node commit, with verified digest and source/build evidence.
- `TESTNET_RUNTIME_IMAGE`: official Node **24**, Linux Debian/slim variant,
  with OpenSSL support for X25519MLKEM768.
- `POSTGRES_IMAGE`: official PostgreSQL **17**, Debian variant, with
  the postgres account UID/GID 999; verify it with the approved digest.

Export these three non-secret image references in the operator shell in
`name@sha256:<64 lowercase hex characters>` form. Never use floating tags.
Do not place tokens, passwords, private keys or actual state under any git
checkout. TLS credentials here are generated expressly for integration
testing; private CA keys must be moved to an approved encrypted offline
secret store. For longer operation, design and test a coordinated rotation
before the 30-day leaf certificate expiry.

## 2. Prepare fresh state (no deployment yet)

On the authorized host, using a non-root operator account with permission to
create a new private state directory, from this directory:

```sh
python3 prepare.py --state-dir "$STATE_DIR" \
  --node-checkout "$NODE_CHECKOUT" --wallet-checkout "$WALLET_CHECKOUT"
```

All three path variables are operator-selected absolute paths. The state
directory must not exist and must be outside source checkouts. The script
refuses to overwrite it, checks the exact clean node revision and migration
hashes, uses the node's existing random wallet generator once per validator
with a distinct random password, and verifies each public key/address.
Peer IDs are deterministically derived from the newly generated private keys;
the validator keys themselves are **not deterministic development seeds**.
It computes the expected genesis offline using the actual pinned node
`core.DefaultGenesisConfig` and ordered addresses, rather than trusting a
live node. Review and retain the non-secret `approved-network.json` before
starting containers; verify its genesis and four public identities against
the approval record. The chain ID must always be checked separately from
genesis. The generated `deployment.env` contains only image digests and path.

The state directory holds protected secret material. If preparation fails,
do not rerun it in that directory or reuse a partial keyset: quarantine it
and seek approval for a separate fresh directory. Back up approved keystore
and high-water-mark material securely; never clone the same validator into
two simultaneously running containers.

Verify the image UIDs, transfer ownership of exactly the generated subtrees
to the runtime accounts, and retain private modes (`0600` for keys/tokens,
`0700` directories; no broad recursive chmod):

```sh
for i in 0 1 2 3; do
  sudo chown -R 65532:65532 "$STATE_DIR/validator-$i"
done
sudo chown -R 65532:65532 "$STATE_DIR/rpc-a" "$STATE_DIR/rpc-b"
sudo chown 65532:65532 "$STATE_DIR/approved-network.json"
sudo chown -R 999:999 "$STATE_DIR/postgres/credentials" "$STATE_DIR/postgres/client" "$STATE_DIR/postgres/data"
sudo chmod 600 "$STATE_DIR/postgres/credentials/server.key"
sudo chown root:root "$STATE_DIR/deployment.env"
sudo chmod 600 "$STATE_DIR/deployment.env"
```

Never mount `offline-ca` into a running service. Move its private keys into
the dedicated secret store and remove them from the host only after verifying
recoverability. Keep the parent state directory restricted to the operator
and root. Migrations are read-only and independently hash-verified; make them
traversable by the database account (without making other directories public):

```sh
sudo chown -R 999:999 "$STATE_DIR/wallet-migrations"
```

## 3. Start only after approval

Run Docker on the **dedicated** host, not a production Docker context.
Run the following using a restricted operator workflow; these commands use
sudo for the illustrative rootful Docker host. Never override the approved
Compose project name or image references. Confirm Docker context, environment
and digest provenance before proceeding.

```sh
sudo docker compose --env-file "$STATE_DIR/deployment.env" config --quiet
sudo docker compose --env-file "$STATE_DIR/deployment.env" build validator-0
sudo docker compose --env-file "$STATE_DIR/deployment.env" up -d --no-build
sudo docker compose --env-file "$STATE_DIR/deployment.env" ps
```

The DB service intentionally does not automatically restart during initial
bootstrap. Inspect bootstrap completion before allowing subsequent starts.
A failed first migration may leave a partially initialized database. Stop
and quarantine it; do not retry against partial state or patch balances.
The database service uses TLS only for network connections and permits its
postgres OS user to bootstrap via a container-local socket. No host port is
published. Verify Docker bridge and host firewall rules, including absence
of any routes from shared production networks and outbound paths to public
ONXC peers. Do not expose the gateways by publishing ports.

## 4. Acceptance and evidence

Run after all four validators have started and their peer connections settle:

```sh
sudo docker compose --env-file "$STATE_DIR/deployment.env" run --rm probe
sudo docker compose --env-file "$STATE_DIR/deployment.env" run --rm db-probe
```

The RPC probe verifies distinct node validator addresses, peer count 3,
validator count 4, chain ID 2, approved genesis, matching canonical block,
address-echo and nonce agreement for a public validator address, and advancing
common height across 15 seconds. The DB probe uses TLS `verify-full` with
the dedicated CA, runtime credentials and checks required privilege boundaries.
These are read-only readiness checks, not a full wallet or consensus audit.

Record sanitized results, image digests, approved genesis, all four node
logs/health and synchronized committed height, actual gateway negative
tests, and PostgreSQL migration/role/backup-restore evidence. Confirm peers
and committed heights for validators 2 and 3 from their local node logs or
loopback RPC within their own containers; the two RPC probes alone do not
prove all four have committed each block. Test stopping and restarting one
validator, preserving data and high-water mark, verifying recovery and
advancing finalized blocks. Verify an encrypted DB backup and restoration on
an isolated disposable DB instance. Monitor disk, CPU, memory, process
restart counts, certificate expiry, clock drift, peer counts, block lag and
RPC/DB error rates; do not allow financial testing until alerts and recovery
procedures are reviewed.

Next use the wallet's actual `check-network` and
`check-nonce PUBLIC_RESERVE_ADDRESS` commands with approved public reserve
address and gateway-specific certificate, CA, fingerprint and bearer token.
Use the wallet's pinned-genesis policy; keep broadcast disabled. The two
endpoints on this host may validate transport and API compatibility but **do
not** satisfy independent operator acceptance. Provision approved separate
custody and risk/treasury approval policies, reconcile disposable funding,
move to independent hosts and obtain signoff before any signing/broadcast,
deposit/settlement acceptance or launch decision.

## Stop / rollback

If genesis, chain ID, peer identity, canonical blocks, TLS or permissions
disagree, stop the testnet. With the same reviewed Compose project and
state directory, use `docker compose --env-file ... stop` (as authorized
operator); preserve encrypted backups, logs, keystores and validator
high-water marks. Do not run `down -v`, delete or overwrite state, reset
high-water marks, or retry ambiguous broadcasts. Do not change mainnet
configurations. Restore only a verified backup after coordinated
chain-operations approval.

## Validation scope

Local tests: `python3 -m unittest -v test_prepare.py` (PyYAML),
`node --test gateway.test.mjs` (Node 24/OpenSSL), and
`sh -n node-entrypoint.sh 010-wallet-init.sh db-probe.sh`.
PR CI also renders the Compose model with dummy digest strings (no
containers or images pulled). Temporary gateway tests use disposable
loopback certificates and an HTTP fixture, not real ONXC or wallet signing.
No live VPS, Docker runtime, database bootstrap, actual consensus, backup
restore, custody, broadcasting or wallet settlement was exercised in the
authoring environment. All live acceptance gates remain open.
