import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pilot import Pilot, denied, local_region, receiver_preflight


class PilotSafety(unittest.TestCase):
    def setUp(self):
        self.pilot = Pilot("authentik", "test")
        self.pilot.spec = {"imageName": "postgres", "postgresql": {}}
        self.pilot.certs = {"replicationTLSSecret": "replication", "serverCASecret": "ca"}
        self.pilot.scratch = 5

    def test_local_region_accepts_only_the_two_receiver_shapes(self):
        for name in ("", "us-east-1", "ap-southeast-2"):
            leaf = f"<LocationConstraint>{name}</LocationConstraint>"
            for xml in (leaf, f"<CreateBucketConfiguration>{leaf}</CreateBucketConfiguration>"):
                self.assertEqual(local_region(xml), name != "ap-southeast-2")
        self.assertFalse(local_region("<Error><LocationConstraint/></Error>"))
        self.assertFalse(local_region("<CreateBucketConfiguration/>"))

    def test_source_and_drill_have_disjoint_routes(self):
        seed = self.pilot.replica_spec()
        restore = self.pilot.restore_spec("20261202T033000", "75/9810392C", 26)
        self.assertEqual(seed["bootstrap"]["pg_basebackup"]["source"], "upstream")
        self.assertNotIn("plugin", seed["externalClusters"][0])
        self.assertTrue(seed["replica"]["enabled"])
        self.assertNotIn("plugins", restore)
        self.assertEqual(restore["bootstrap"]["recovery"]["recoveryTarget"]["targetTLI"], "26")
        self.assertNotIn("connectionParameters", restore["externalClusters"][0])
        self.pilot.create = Mock()
        self.pilot.workspace(self.pilot.drill, self.pilot.restored, False)
        rules = self.pilot.create.call_args_list[0].args[-1]
        self.assertNotIn(5432, [p["port"] for rule in rules["egress"] for p in rule["ports"]])
        config = self.pilot.create.call_args.args[-1]["configuration"]
        self.assertEqual(config["s3Credentials"]["accessKeyId"]["name"], "cnpg-home-reader")
        self.assertEqual(config["destinationPath"], "s3://cnpg-authentik-home/archive/")

    def test_deny_proof_rejects_bad_signature_or_allowed_put(self):
        self.assertFalse(denied(("<Error><Code>SignatureDoesNotMatch</Code></Error>", "403")))
        self.assertFalse(denied(("", "200")))
        self.assertTrue(denied(("<Error><Code>AccessDenied</Code></Error>", "403")))

    def test_current_small_receiver_blocks_before_accessing_credentials(self):
        mount = SimpleNamespace(stdout="/dev/mapper/soyspray-seagate-pilot\n")
        with patch("pilot.subprocess.run", return_value=mount), patch("pilot.get") as get:
            with self.assertRaisesRegex(RuntimeError, "dedicated"):
                receiver_preflight(self.pilot, 999)
        get.assert_not_called()
