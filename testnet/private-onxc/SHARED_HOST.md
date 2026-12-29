# Option B — temporary shared VPS private ONXC testnet

**Decision:** use the existing OENEXA VPS temporarily without changing the
production Compose stacks. Move to dedicated and independently administered
hosts later. This does not constitute a live deployment or acceptance.
A shared kernel, Docker daemon, disk I/O, host administrator, and hardware
remain common failure domains. No financial or signing workflow is authorized.

## 1. Read-only audit before any change

On the authorized VPS operator session, run the reviewed script
`sh host-audit.sh` (use an authorized operator with Docker read access).
It lists capacity, listeners, running/stopped projects and targeted container
resource settings; it does not change containers, dump environment variables
or inspect credential mounts. Keep output restricted and redact sensitive
identifiers before sharing. Obtain peak memory, CPU and disk I/O history
from existing production monitoring, not only a momentary sample.

**Initial operator-provided evidence (29 December 2026):** seven existing
Compose projects (Caddy, core, docs, explorer, node, pay, UI), nine running
containers, approximately 31.18 GiB reported container memory ceiling,
existing node healthy, exchange-integration unhealthy. No four-validator
private project or separate testnet PostgreSQL is visible in the supplied
listing. This does not rule out stopped containers, a non-Docker deployment
or a different host. CPU count, available memory, disk space and production
peak usage still require evidence. The reported production node is not
evidence of a chain-ID-2 testnet. Investigate existing unhealthy services via
their owners; do not upgrade/restart those services as part of this testnet.

If any existing private validator identities or persisted database are found,
stop preparation. Record the exact existing project, paths, genesis,
four validator identities and verified backups. Do not reproduce generator
output, recreate genesis, initialize the DB or rename the project. Compare
current resource settings to the candidate overlay and skip changes that
are not needed. Adoption/rolling changes require a separate reviewed plan.

## 2. Candidate budget (all services including two optional probes)

| Service | Count | CPU cap each | Memory cap each | PID cap |
|---|---:|---:|---:|---:|
| Native validators | 4 | 0.75 | 1024 MiB | 128 |
| Read-only RPC gateways | 2 | 0.25 | 256 MiB | 64 |
| Separate PostgreSQL 17 | 1 | 1.0 | 1536 MiB | 128 |
| Optional acceptance probes | 2 | 0.25 | 256 MiB | 64 |
| Total upper bound | 9 | 5 vCPU total | 6656 MiB total | |

Normal seven-service runtime is capped at 4.5 vCPU and 6144 MiB. No
additional swap above memory limits; bounded 10 MiB x 3 local rotated logs
per service; no automatic restart on shared host. Containers may be OOM
killed or throttle at these initial pilot limits: verify actual performance
before proceeding; never remove caps to obtain a passing test. Do not use
these numbers to infer production capacity or guarantee disk I/O isolation.

Require at least 2 vCPU and 2 GiB additional free reserve beyond this
testnet's worst-case budget, plus reviewed production peak utilization and
alerts. The first-start guard checks the current 5-minute load, available
memory, cgroup v2 controllers, free disk (25 GiB minimum on production/root
and Docker filesystems, 50 GiB free on separately bounded storage), and
host-bound fresh approval. These thresholds are conservative starting
gates, not an actual performance sizing study. Review higher production
reserves if needed. No shared production DB, no production Caddy routing,
no public ports, no external Docker networks, no host network, no Docker
socket mounts, and no global Docker daemon modifications.

## 3. Preparation and approval (off-host)

Do not run the production deployment script, root ecosystem CLI or main
push deploy workflow to create this testnet. Review the [repository inventory](REPOSITORY_INVENTORY.md)
and existing DevSecOps failed gate. Resolve or obtain independent security
review of the blocking issues, review production health, backups and peak
usage, resource budget and network segmentation, and verify images before
any deployment. Never use global prune, global stop or production Compose
down, or build source packages/images on the busy production server.

The approved Compose project must be `oenexa-private-onxc`. For a **new**
deployment only, reserve an encrypted, independently bounded filesystem
mounted at `/opt/oenexa-testnet/storage` outside `/opt/oenexa` and the
Docker root filesystem; it must not share the production filesystem.
No partitioning, formatting, quota creation or filesystem expansion is
automated. A separately mounted existing bounded filesystem can avoid new
hosting cost, but if none is available obtain an approved storage solution
before using the shared host. Even separate filesystems can share hardware
I/O. Verify encryption, monitored limits and encrypted backup externally.

Prepare the fresh testnet state using the existing `prepare.py` on a
separate reviewed build workstation (only if no actual state exists);
use the exact designated target path `/opt/oenexa-testnet/storage/state`.
Transfer securely to the host without overwriting existing state; review
offline expected genesis and verify ownership as in the dedicated runbook.
Use the same pinned node, Go, runtime and wallet migrations. Build the
validator wrapper from the approved immutable upstream node and runtime
digest off-host, then publish to an approved registry as a distinct
testnet-only image with build evidence and its own immutable digest.
Stage the three verified runtime images on the host via a reviewed,
resource-bounded maintenance procedure, after checking disk and capacity.
Do not pull or build images during the guard's start command.

Review and secure the testnet checkout outside production. Its code and the
`/opt/oenexa-testnet` parent, storage mount, state directory and control
files must be root owned and not group/other writable; the file modes of
control files must exclude group/other access. Only the exact validator and
database data/credential subtrees need their respective runtime UIDs.
Create the existing `deployment.env` with its exact state path, upstream
node digest, runtime digest, PostgreSQL digest, and append one verified
`TESTNET_VALIDATOR_IMAGE` digest. The guard accepts only those five distinct
fields, and no ambient Compose/Docker variables. No keys or tokens are
stored in that file.

The authorized infrastructure reviewer must record a reviewed,
host-bound approval at `state/shared-host-approval.json` (0600, root);
use `sudo python3 shared_host.py fingerprint` to obtain the host-local
fingerprint. The schema requires a non-empty `reviewer`, `host_fingerprint`,
ISO-8601 timezone-qualified `reviewed_at` (approval valid for 24 hours),
and affirmative, independently evidenced approvals for
`peak_usage_reviewed`, `production_backup_verified`,
`production_alerts_active`, `encrypted_bounded_storage_verified`,
`image_provenance_verified`, `network_isolation_reviewed`,
`no_other_testnet_instances_verified`, and
`production_unhealthy_services_reviewed`.
Never fill these values as true automatically. Record evidence separately
in restricted operations records. Do not commit approvals or credentials.

## 4. Reviewed first start only

Run from the root-owned, reviewed testnet configuration directory on the
authorized host. The guard fixes the local Docker socket, Compose project,
two configuration files and state path.

```sh
sudo python3 shared_host.py config
sudo python3 shared_host.py start
sudo python3 shared_host.py status
```

The `start` guard intentionally **refuses an existing Compose project**
(including stopped containers). It is not a rolling upgrade or restart
command. If it refuses, do not bypass it by starting the base file or
re-running initialization. Adoption/rolling upgrades must establish the
actual identity and state first. The overlay contains the candidate caps;
CI renders the base and overlay (no live deployment).

For an existing verified private deployment, take verified backups and
capture baseline live read-only consensus/genesis/DB evidence before any
changes. Compare its project, image digests, mount paths, network isolation
and actual cgroups/log caps. If there are gaps, stage an approved
testnet-only rolling plan: change one validator at a time, verify committed
block advancement and validator identity before proceeding; coordinate the
RPC sidecar namespace with its specific validator. For the DB, separately
validate backup/restore and schedule the dedicated testnet DB change.
Do not combine a major database/chain upgrade with a resource-only change.
No automatic existing deployment upgrade is implemented. Preserve original
state and use its exact reviewed configuration for rollback. Never restart
or replace production services, and keep transaction broadcast disabled.

## 5. Acceptance and stop conditions

After full startup and verification of actual resource and network limits,
use the bounded/read-only acceptance probes when approved:

```sh
sudo python3 shared_host.py rpc-probe
sudo python3 shared_host.py db-probe
```

Record chain ID 2, pinned offline genesis, distinct validator addresses,
peer count and advancing common canonical blocks, exact address/nonce echo
and DB TLS/permissions; then use wallet read-only checks from the validated
wallet build. Verify actual post-start resource limits (targeted Docker
inspect), production health, disk and load; stop on unexpected production
latency, pressure, unhealthy state, chain divergence or TLS/auth failure.
The stop command is scoped to the fixed testnet project and does not
require current deployment approval; first confirm its project identity.

```sh
sudo python3 shared_host.py stop
```

Retain logs, encrypted testnet data, keystores, high-water marks and signed
transaction evidence. Do not delete or reset it. If the guard is unavailable,
an authorized operator must identify only the exact testnet project
containers and stop them individually; never issue a broad Docker stop.
Independent hosting, custody, backup/recovery, actual native wire proof,
wallet settlement and all financial/broadcast authorization remain open.

## Validation boundary

11 Python configuration/guard tests (including six shared-profile tests),
9 real loopback hybrid TLS fixture tests and shell syntax tests were executed
locally. Compose rendering of the shared overlay must pass PR CI. The
read-only audit has not been run by the assistant on the actual VPS; user
provided only partial outputs. No actual shared-host bootstrap, resource cap
enforcement, disk behavior, database initialization or rolling upgrade has
been demonstrated in the authoring workspace. Do not treat this draft as
deployed.
