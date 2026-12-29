import hashlib
import unittest
import tomllib
import yaml
from prepare import config_for, validate_images
from unittest.mock import patch

class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.ids = []
        for i in range(4):
            pub = bytes([i + 1]) * 1952
            self.ids.append({"address": hashlib.sha3_256(pub).hexdigest(),
                             "public_key_hex": pub.hex(), "peer_id": "12D3KooW" + str(i+2)*44})

    def test_four_configurations(self):
        for i in range(4):
            cfg = tomllib.loads(config_for(self.ids, i, "a"*64, "b"*64))
            self.assertEqual(cfg["chain"]["network_id"], 2)
            self.assertEqual(cfg["chain"]["validators"], [v["address"] for v in self.ids])
            self.assertEqual(len(cfg["chain"]["validator_public_keys"]), 4)
            self.assertEqual(len(cfg["p2p"]["bootstrap_peers"]), 3)
            self.assertNotIn(f"/dns4/validator-{i}/", ''.join(cfg["p2p"]["bootstrap_peers"]))
            self.assertFalse(cfg["p2p"]["enable_dht"])
            self.assertFalse(cfg["p2p"]["enable_nat"])
            self.assertEqual(cfg["rpc"]["listen_addr"], "127.0.0.1:8545")
            self.assertEqual(cfg["upgrade"]["release_url"], "")
            self.assertFalse(cfg["zk"]["enabled"])

    def test_reject_duplicate_and_mismatched_keys(self):
        with self.assertRaises(ValueError):
            config_for([self.ids[0]]*4, 0, "a"*64, "b"*64)
        self.ids[0]["public_key_hex"] = self.ids[1]["public_key_hex"]
        with self.assertRaises(ValueError):
            config_for(self.ids, 0, "a"*64, "b"*64)

    def test_reject_equal_tokens(self):
        with self.assertRaises(ValueError):
            config_for(self.ids, 0, "a"*64, "a"*64)

    def test_digest_required(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(ValueError):
                validate_images()
        with patch.dict("os.environ", {k: "example/image:latest" for k in ["ONXC_NODE_IMAGE","TESTNET_RUNTIME_IMAGE","POSTGRES_IMAGE"]}, clear=True):
            with self.assertRaises(ValueError):
                validate_images()
        with patch.dict("os.environ", {k: "example/image@sha256:"+"a"*64 for k in ["ONXC_NODE_IMAGE","TESTNET_RUNTIME_IMAGE","POSTGRES_IMAGE"]}, clear=True):
            validate_images()

    def test_compose_isolation(self):
        with open("compose.yml") as file:
            compose = yaml.safe_load(file)
        self.assertEqual(compose["name"], "oenexa-private-onxc")
        self.assertEqual(set(compose["networks"]), {"p2p","rpc","db"})
        self.assertTrue(all(n["internal"] for n in compose["networks"].values()))
        services = compose["services"]
        for name, service in services.items():
            self.assertNotIn("ports", service)
            self.assertNotIn("privileged", service)
            self.assertNotEqual(service.get("network_mode"), "host")
        for i in range(4):
            self.assertIn("p2p", services[f"validator-{i}"]["networks"])
            self.assertNotIn("db", services[f"validator-{i}"]["networks"])
        self.assertEqual(services["rpc-a"]["network_mode"], "service:validator-0")
        self.assertEqual(services["rpc-b"]["network_mode"], "service:validator-1")
        self.assertEqual(services["postgres"]["networks"], ["db"])
        self.assertEqual(services["probe"]["networks"], ["rpc"])
        self.assertEqual(services["db-probe"]["networks"], ["db"])

if __name__ == "__main__":
    unittest.main()
