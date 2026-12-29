"""Shared production VPS testnet guard; only the separate project is addressable."""
import argparse
import hashlib
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
from datetime import datetime, timezone

from prepare import DIGEST

PROJECT = "oenexa-private-onxc"
HERE = Path(__file__).resolve().parent
MOUNT = Path("/opt/oenexa-testnet/storage")
STATE = MOUNT / "state"
PROD = Path("/opt/oenexa")
GIB = 1024 ** 3
# Includes concurrently running acceptance probes. Strict candidate limits,
# not a measured resource requirement or an independent-failure-domain claim.
TEST_CPU = 5
TEST_MEMORY = 6656 * 1024 ** 2
RESERVED_CPU = 2
RESERVED_MEMORY = 2 * GIB
MIN_STATE_FREE = 50 * GIB
MIN_PROD_FREE = 25 * GIB
DOCKER = ["docker", "--host", "unix:///var/run/docker.sock"]


class GuardError(ValueError):
    """An expected, non-sensitive guard refusal."""


KEYS = {"STATE_DIR", "ONXC_NODE_IMAGE", "TESTNET_RUNTIME_IMAGE", "POSTGRES_IMAGE", "TESTNET_VALIDATOR_IMAGE"}
APPROVALS = {"peak_usage_reviewed", "production_backup_verified", "production_alerts_active",
             "encrypted_bounded_storage_verified", "image_provenance_verified", "network_isolation_reviewed",
             "no_other_testnet_instances_verified", "production_unhealthy_services_reviewed"}
# No DOCKER_HOST/CONTEXT, COMPOSE_* or ambient image variables.
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin",
       "HOME": "/root", "LANG": "C", "LC_ALL": "C"}


def capture(args):
    result = subprocess.run(args, check=True, text=True, capture_output=True, env=ENV)
    return result.stdout.strip()


def free_bytes(path):
    fs = os.statvfs(path)
    return fs.f_bavail * fs.f_frsize


def check_capacity(cpus, avail_memory, load5, state_free, prod_free, workload_cpu=TEST_CPU, workload_memory=TEST_MEMORY):
    if cpus < workload_cpu + RESERVED_CPU or load5 > cpus - workload_cpu - RESERVED_CPU:
        raise GuardError("Insufficient CPU headroom for the capped testnet and production reserve")
    if avail_memory < workload_memory + RESERVED_MEMORY:
        raise GuardError("Insufficient available memory for the capped testnet and production reserve")
    if state_free < MIN_STATE_FREE:
        raise GuardError("Bounded testnet filesystem has insufficient free space")
    if prod_free < MIN_PROD_FREE:
        raise GuardError("Insufficient production/Docker filesystem free-space reserve")


def machine_fingerprint():
    return hashlib.sha256(Path("/etc/machine-id").read_bytes().strip()).hexdigest()


def read_approval():
    path = STATE / "shared-host-approval.json"
    assert_private_path(path, file=True)
    data = json.loads(path.read_text())
    if data.get("host_fingerprint") != machine_fingerprint():
        raise GuardError("Approval not bound to this host")
    if not isinstance(data.get("reviewer"), str) or not data["reviewer"].strip():
        raise GuardError("Named infrastructure reviewer required")
    approved_time = datetime.fromisoformat(data["reviewed_at"])
    now = datetime.now(timezone.utc)
    age = (now - approved_time).total_seconds()
    if not 0 <= age <= 86400:
        raise GuardError("A fresh infrastructure approval (within 24 hours) is required")
    if any(data.get(key) is not True for key in APPROVALS):
        raise GuardError("Shared-host approval gates are incomplete")


def assert_private_path(path, file=False):
    if path.resolve(strict=True) != path:
        raise GuardError("Unexpected symlink in dedicated testnet path")
    metadata = path.stat()
    if metadata.st_uid != 0 or metadata.st_mode & (0o022 if not file else 0o077):
        raise GuardError("Testnet control path must be root owned and non-writable by other users")
    if file and not stat.S_ISREG(metadata.st_mode):
        raise GuardError("Expected a regular protected control file")
    if not file and not stat.S_ISDIR(metadata.st_mode):
        raise GuardError("Expected a dedicated directory")


def read_env(path):
    assert_private_path(path, file=True)
    return parse_env(path.read_text())


def parse_env(contents):
    values = {}
    for line in contents.splitlines():
        key, sep, value = line.partition("=")
        if not sep or key not in KEYS or key in values:
            raise GuardError("Unexpected or duplicate deployment environment entry")
        values[key] = value
    if set(values) != KEYS or values["STATE_DIR"] != str(STATE):
        raise GuardError("Shared deployment must use the exact dedicated state path and four image digests")
    for key in KEYS - {"STATE_DIR"}:
        if not DIGEST.fullmatch(values[key]):
            raise GuardError("Immutable approved image digest required")
    return values


def guard_host(action):
    read_approval()
    docker_root = Path(capture(DOCKER + ["info", "--format", "{{.DockerRootDir}}"]))
    if capture(DOCKER + ["info", "--format", "{{.CgroupVersion}}"]) != "2":
        raise GuardError("Shared profile requires cgroup v2")
    controllers = Path("/sys/fs/cgroup/cgroup.controllers").read_text().split()
    if not {"cpu", "memory", "pids"}.issubset(controllers):
        raise GuardError("Required cgroup controllers are not available")
    if capture(["findmnt", "-n", "-o", "TARGET", "--target", str(STATE)]) != str(MOUNT):
        raise GuardError("State must be on the separately bounded filesystem mount")
    if any(MOUNT.stat().st_dev == path.stat().st_dev for path in (Path("/"), PROD, docker_root)):
        raise GuardError("Testnet filesystem must not share the production or Docker root filesystem")
    mem = next(int(line.split()[1]) * 1024 for line in Path("/proc/meminfo").read_text().splitlines()
               if line.startswith("MemAvailable:"))
    # First start accounts for the complete capped stack. Probes run only
    # after the seven services start; account for additional probe headroom.
    workload_cpu, workload_memory = (TEST_CPU, TEST_MEMORY) if action == "start" else (0.25, 256 * 1024**2)
    check_capacity(len(os.sched_getaffinity(0)), mem, os.getloadavg()[1],
                   free_bytes(STATE), min(free_bytes(path) for path in (Path("/"), PROD, docker_root)),
                   workload_cpu, workload_memory)
    values = read_env(STATE / "deployment.env")
    for key in ("TESTNET_VALIDATOR_IMAGE", "TESTNET_RUNTIME_IMAGE", "POSTGRES_IMAGE"):
        # The pinned upstream node image is a provenance/build input only.
        # All runtime images must already be staged. No pulls on this host.
        capture(DOCKER + ["image", "inspect", "--format", "{{.Id}}", values[key]])


def project_containers():
    return capture(DOCKER + ["ps", "-a", "--filter",
                             "label=com.docker.compose.project=" + PROJECT, "--format", "{{.ID}}"]).splitlines()


def ensure_first_start(existing):
    if existing:
        raise GuardError("Existing testnet containers found; first-start guard will not recreate or upgrade them")


def perform_guarded(action):
    # Serialize first-start/probe operations; do not allow repeated parallel
    # acceptance containers to bypass the total resource budget.
    fd = os.open(STATE / ".operation.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise GuardError("Another testnet start/probe is running") from exc
        if action == "start":
            ensure_first_start(project_containers())
        else:
            expected = {"validator-0", "validator-1", "validator-2", "validator-3", "rpc-a", "rpc-b", "postgres"}
            running = set(capture(DOCKER + ["ps", "--filter", "label=com.docker.compose.project=" + PROJECT,
                                           "--format", '{{.Label "com.docker.compose.service"}}']).splitlines())
            if not expected.issubset(running):
                raise GuardError("Expected testnet services are not all running; audit/adopt existing deployment first")
        guard_host(action)
        subprocess.run(command_for(action), check=True, env=ENV)
    finally:
        os.close(fd)


def command_for(action):
    base = DOCKER + ["compose", "--project-name", PROJECT, "--project-directory", str(HERE),
                     "--env-file", str(STATE / "deployment.env"),
                     "-f", str(HERE / "compose.yml"), "-f", str(HERE / "compose.shared.yml")]
    commands = {
        "config": ["--profile", "acceptance", "config", "--quiet"],
        "start": ["up", "-d", "--no-build", "--pull", "never"],
        "status": ["ps", "-a"],
        "stop": ["stop"],
        "rpc-probe": ["run", "--rm", "--no-deps", "--pull", "never", "probe"],
        "db-probe": ["run", "--rm", "--no-deps", "--pull", "never", "db-probe"],
    }
    return base + commands[action]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["config", "start", "status", "stop", "rpc-probe", "db-probe", "fingerprint"])
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("Authorized root operator required; no privilege escalation is performed")
    if args.action == "fingerprint":
        print(machine_fingerprint())
        return
    for directory in (Path("/opt/oenexa-testnet"), MOUNT, STATE):
        assert_private_path(directory)
    read_env(STATE / "deployment.env")
    if args.action in {"start", "rpc-probe", "db-probe"}:
        perform_guarded(args.action)
    else:
        # Stop/status remain available even if approval/capacity expires.
        # Stop is testnet-project scoped; never use a global stop or prune.
        subprocess.run(command_for(args.action), check=True, env=ENV)


if __name__ == "__main__":
    try:
        main()
    except GuardError as exc:
        print("Shared testnet guard refused:", str(exc))
        raise SystemExit(1)
    except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError) as exc:
        # Never print command output/approval contents or secrets.
        print("Shared testnet guard refused or failed:", type(exc).__name__)
        raise SystemExit(1)
