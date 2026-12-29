import unittest
from pathlib import Path
import yaml
from shared_host import (
    check_capacity, parse_env, command_for, ensure_first_start, GuardError,
    KEYS, STATE, TEST_CPU, TEST_MEMORY, RESERVED_CPU, RESERVED_MEMORY,
    MIN_STATE_FREE, MIN_PROD_FREE, PROJECT,
)

class SharedHostTests(unittest.TestCase):
    def setUp(self):
        self.env = {name: "registry.example/test@sha256:" + "a"*64 for name in KEYS}
        self.env["STATE_DIR"] = str(STATE)

    def test_strict_env(self):
        lines = "\n".join(f"{key}={value}" for key, value in self.env.items())
        self.assertEqual(parse_env(lines), self.env)
        for invalid in (
            lines + "\nCOMPOSE_PROJECT_NAME=production",
            lines + "\nSTATE_DIR=/opt/oenexa",
            lines.replace(str(STATE), "/opt/oenexa"),
            lines.replace("@sha256:" + "a"*64, ":latest"),
            lines.replace("@sha256:" + "a"*64, "@sha256:" + "a"*64 + "\nDOCKER_HOST=tcp://example:2375"),
        ):
            with self.assertRaises(GuardError):
                parse_env(invalid)

    def test_capacity_success(self):
        check_capacity(TEST_CPU + RESERVED_CPU + 1,
                       TEST_MEMORY + RESERVED_MEMORY, 1.0,
                       MIN_STATE_FREE, MIN_PROD_FREE)

    def test_capacity_failures(self):
        baseline = [TEST_CPU + RESERVED_CPU + 1, TEST_MEMORY + RESERVED_MEMORY,
                    1.0, MIN_STATE_FREE, MIN_PROD_FREE]
        for index, value in [(0, 4), (1, 0), (2, 1.1), (3, MIN_STATE_FREE-1), (4, MIN_PROD_FREE-1)]:
            args = baseline.copy()
            args[index] = value
            with self.assertRaises(GuardError):
                check_capacity(*args)

    def test_no_recreate_existing_project(self):
        ensure_first_start([])
        with self.assertRaises(GuardError):
            ensure_first_start(["already-running"])

    def test_fixed_command_scope(self):
        for action in ("start", "status", "stop", "config", "rpc-probe", "db-probe"):
            args = command_for(action)
            self.assertEqual(args[:3], ["docker", "--host", "unix:///var/run/docker.sock"])
            self.assertEqual(args[args.index("--project-name") + 1], PROJECT)
            self.assertTrue(any(x.endswith("compose.shared.yml") for x in args))
            self.assertNotIn("prune", args)
            self.assertNotIn("down", args)
        self.assertIn("--no-build", command_for("start"))
        self.assertEqual(command_for("start")[-2:], ["--pull", "never"])

    def test_resource_budget_and_existing_isolation(self):
        base = yaml.safe_load(Path("compose.yml").read_text())
        shared = yaml.safe_load(Path("compose.shared.yml").read_text())
        self.assertEqual(set(base["services"]), set(shared["services"]))
        self.assertNotIn("networks", shared)
        total_cpu, total_mem = 0, 0
        for service, limits in shared["services"].items():
            total_cpu += limits["cpus"]
            total_mem += int(limits["mem_limit"].removesuffix("m")) * 1024**2
            self.assertEqual(limits["mem_limit"], limits["memswap_limit"])
            self.assertGreater(limits["pids_limit"], 0)
            self.assertEqual(limits["restart"], "no")
            self.assertEqual(limits["pull_policy"], "never")
            self.assertEqual(limits["logging"]["options"], {"max-size":"10m","max-file":"3"})
            self.assertNotIn("ports", limits)
            self.assertNotIn("volumes", limits)
            self.assertNotIn("network_mode", limits)
            self.assertNotIn("ports", base["services"][service])
        self.assertEqual(total_cpu, TEST_CPU)
        self.assertEqual(total_mem, TEST_MEMORY)

if __name__ == "__main__":
    unittest.main()
