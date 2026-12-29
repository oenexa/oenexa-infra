"""Prepare *new* testnet state on an authorized host; never overwrite existing state."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile

NODE_REV = "7a0d17e5b7316fedbc46e90a351500943a3394e9"
WALLET_MIGRATIONS = {
    "001_onxc_testnet_wallet.sql": "3d6f3da41a3db6ec31aed6b3b62428c59e3a2d7b895fc4ac53d6e245ddc6f9e1",
    "grant-testnet-app.sql": "fb8f402d8485c08d729dcee1adc1b0e064299ad72045512812f27d31da0a4eff",
}
HERE = Path(__file__).resolve().parent
DIGEST = re.compile(r"[a-z0-9][a-z0-9./:_-]*@sha256:[0-9a-f]{64}")
HEX = re.compile(r"[0-9a-f]{64}")
PEER = re.compile(r"[1-9A-HJ-NP-Za-km-z]{40,100}")


def run(args, cwd=None, env=None):
    result = subprocess.run(args, cwd=cwd, env=env, text=True, capture_output=True)
    if result.returncode:
        # Never print subprocess environment/output; it may contain private material.
        raise RuntimeError(f"{args[0]} failed (exit {result.returncode})")
    return result.stdout.strip()


def validate_images():
    for name in ("ONXC_NODE_IMAGE", "TESTNET_RUNTIME_IMAGE", "POSTGRES_IMAGE"):
        if not DIGEST.fullmatch(os.environ.get(name, "")):
            raise ValueError(f"{name} must be an approved immutable image digest")


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open("x", encoding="utf-8") as file:
        os.chmod(path, 0o600)
        file.write(value)


def token():
    return secrets.token_hex(32)


def parse_identity(keystore_path, peer_id):
    ks = json.loads(keystore_path.read_text())
    pub = base64.b64decode(ks["public_key"], validate=True)
    address = ks["address"]
    if (len(pub) != 1952 or hashlib.sha3_256(pub).hexdigest() != address
            or not PEER.fullmatch(peer_id) or ks.get("kdf") != "argon2id"
            or ks.get("cipher") != "aes256gcm" or ks.get("aad_version") != 2):
        raise ValueError("Invalid validator identity or encrypted keystore metadata")
    return {"address": address, "public_key_hex": pub.hex(), "peer_id": peer_id}


def config_for(identities, index, backend, admin):
    if len(identities) != 4 or len({i["address"] for i in identities}) != 4 or len({i["peer_id"] for i in identities}) != 4:
        raise ValueError("Four distinct validator identities required")
    if not HEX.fullmatch(backend) or not HEX.fullmatch(admin) or backend == admin:
        raise ValueError("Distinct high-entropy node tokens required")
    for identity in identities:
        pub = bytes.fromhex(identity["public_key_hex"])
        if len(pub) != 1952 or hashlib.sha3_256(pub).hexdigest() != identity["address"] or not PEER.fullmatch(identity["peer_id"]):
            raise ValueError("Invalid public validator identity")
    addresses = json.dumps([i["address"] for i in identities])
    keys = "\n".join(f'"{i["address"]}" = "{i["public_key_hex"]}"' for i in identities)
    peers = json.dumps([f'/dns4/validator-{j}/tcp/8765/p2p/{i["peer_id"]}'
                        for j, i in enumerate(identities) if index != j])
    return f'''[chain]
network_id = 2
name = "OENEXA Private ONXC Testnet"
validators = {addresses}
[chain.validator_public_keys]
{keys}
[node]
data_dir = "/data"
keystore_file = "/keys/keystore.json"
miner_enabled = true
log_level = "info"
[p2p]
listen_addr = "0.0.0.0:8765"
bootstrap_peers = {peers}
max_peers = 8
enable_nat = false
enable_dht = false
static_relays = []
[rpc]
enabled = true
listen_addr = "127.0.0.1:8545"
auth_token = "{backend}"
admin_token = "{admin}"
cors_origins = []
[storage]
blocks_dir = "/data/blocks"
state_dir = "/data/state"
pruning_mode = "archive"
[metrics]
enabled = false
[upgrade]
release_url = ""
auto_apply = false
[kms]
enabled = false
[zk]
enabled = false
'''


def certificate(ca, destination, name, usage):
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    key, cert = destination / (name + ".key"), destination / (name + ".crt")
    server = usage == "serverAuth"
    cn = destination.parent.name if server else "private-testnet-operator"
    if server and destination.parent.name == "postgres":
        cn = "postgres"
    with tempfile.TemporaryDirectory() as work:
        request = Path(work) / "request.pem"
        extension = Path(work) / "extensions.cnf"
        extension.write_text(f"basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage={usage}\n"
                             + (f"subjectAltName=DNS:{cn}\n" if server else ""))
        run(["openssl", "req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
             "-nodes", "-subj", f"/CN={cn}", "-keyout", str(key), "-out", str(request)])
        run(["openssl", "x509", "-req", "-in", str(request), "-CA", str(ca / "ca.crt"),
             "-CAkey", str(ca / "ca.key"), "-set_serial", "0x" + secrets.token_hex(16),
             "-days", "30", "-sha256", "-extfile", str(extension), "-out", str(cert)])
    key.chmod(0o600)
    return cert


def new_ca(path):
    path.mkdir(mode=0o700, parents=True)
    run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
         "-nodes", "-subj", "/CN=OENEXA Private Testnet " + path.name, "-days", "90",
         "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
         "-keyout", str(path / "ca.key"), "-out", str(path / "ca.crt")])
    (path / "ca.key").chmod(0o600)


def prepare(state, node, wallet):
    validate_images()
    if not state.is_absolute() or state.exists() or state.is_symlink() or not re.fullmatch(r"/[A-Za-z0-9/_.-]+", str(state)):
        raise ValueError("Use a new absolute state directory outside repositories")
    if any(state.is_relative_to(p) for p in (node, wallet, HERE)):
        raise ValueError("Private state must be outside source checkouts")
    if run(["git", "rev-parse", "HEAD"], cwd=node) != NODE_REV or run(["git", "status", "--porcelain"], cwd=node):
        raise ValueError("Clean approved node source revision required")
    for name, digest in WALLET_MIGRATIONS.items():
        if hashlib.sha256((wallet / "migrations" / name).read_bytes()).hexdigest() != digest:
            raise ValueError("Wallet migration digest mismatch: " + name)
    os.umask(0o077)
    state.mkdir(mode=0o700)
    ids, backends, admins = [], [], []
    env = {**os.environ, "GOWORK": "off"}
    for i in range(4):
        root = state / f"validator-{i}"
        root.mkdir()
        (root / "data").mkdir()
        password = token()
        with tempfile.TemporaryDirectory(dir=state) as work:
            output = run(["go", "run", "-mod=readonly", "scripts/generate_testnet_keys.go", "1", work],
                         cwd=node, env={**env, "ONXC_PASSWORD": password})
            match = re.search(r"Node 0: ([a-f0-9]{64}) \(PeerID: ([1-9A-HJ-NP-Za-km-z]+)\)", output)
            if not match:
                raise ValueError("Unexpected identity generator output")
            (root / "keys").mkdir()
            ks = root / "keys/keystore.json"
            shutil.copyfile(Path(work) / "oenexa-node-0/keystore.json", ks)
            ks.chmod(0o600)
            identity = parse_identity(ks, match[2])
            if identity["address"] != match[1]:
                raise ValueError("Generated address mismatch")
            ids.append(identity)
        write(root / "keys/password", password + "\n")
        backends.append(token())
        admins.append(token())
    with tempfile.TemporaryDirectory(prefix="private_genesis_", dir=node) as work:
        helper = Path(work) / "main.go"
        shutil.copyfile(HERE / "genesis-helper.go", helper)
        genesis = run(["go", "run", "-mod=readonly", str(helper), *[i["address"] for i in ids]], cwd=node, env=env)
    if not HEX.fullmatch(genesis):
        raise ValueError("Invalid calculated genesis")
    for i in range(4):
        write(state / f"validator-{i}/config/config.toml", config_for(ids, i, backends[i], admins[i]))
    for i, gateway in enumerate(("rpc-a", "rpc-b")):
        root = state / gateway
        ca, server, client = state / "offline-ca" / gateway, root / "server", root / "client"
        new_ca(ca)
        certificate(ca, server, "server", "serverAuth")
        cert = certificate(ca, client, "client", "clientAuth")
        shutil.copyfile(ca / "ca.crt", server / "client-ca.crt")
        shutil.copyfile(ca / "ca.crt", client / "server-ca.crt")
        fingerprint = run(["openssl", "x509", "-in", str(cert), "-noout", "-fingerprint", "-sha256"]).split("=", 1)[1]
        write(server / "client.fingerprint", fingerprint + "\n")
        client_token = token()
        write(server / "client.token", client_token + "\n")
        write(client / "client.token", client_token + "\n")
        write(server / "backend.token", backends[i] + "\n")
    pg = state / "postgres"
    (pg / "data").mkdir(parents=True)
    ca = state / "offline-ca/postgres"
    new_ca(ca)
    certificate(ca, pg / "credentials", "server", "serverAuth")
    (pg / "client").mkdir()
    shutil.copyfile(ca / "ca.crt", pg / "client/ca.crt")
    write(pg / "credentials/admin.password", token() + "\n")
    runtime = token()
    write(pg / "credentials/runtime.password", runtime + "\n")
    write(pg / "client/runtime.password", runtime + "\n")
    (state / "wallet-migrations").mkdir()
    for name in WALLET_MIGRATIONS:
        shutil.copyfile(wallet / "migrations" / name, state / "wallet-migrations" / name)
        (state / "wallet-migrations" / name).chmod(0o644)
    write(state / "approved-network.json", json.dumps({
        "chain_id": 2, "genesis": genesis, "validators": [i["address"] for i in ids],
        "node_revision": NODE_REV,
    }, indent=2) + "\n")
    write(state / "deployment.env", "STATE_DIR=" + str(state) + "\n" + "".join(
        name + "=" + os.environ[name] + "\n"
        for name in ("ONXC_NODE_IMAGE", "TESTNET_RUNTIME_IMAGE", "POSTGRES_IMAGE")
    ))
    print("New testnet material prepared. Review genesis and image provenance before starting.")
    print("Public genesis:", genesis)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--node-checkout", required=True, type=Path)
    parser.add_argument("--wallet-checkout", required=True, type=Path)
    args = parser.parse_args()
    prepare(args.state_dir.resolve(), args.node_checkout.resolve(), args.wallet_checkout.resolve())
