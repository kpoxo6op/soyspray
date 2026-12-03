"""Guard against accepting another destination or deleting an unrelated volume."""

import ssl
import unittest
from unittest.mock import Mock, call, patch

from pilot import TARGET, URL, Api, Pilot, PilotError, complete


class PilotTest(unittest.TestCase):
    def test_target_ca_passes_tls_validation_without_admission_whitespace(self):
        from target_secret import fields

        root = ssl.create_default_context().get_ca_certs(binary_form=True)[0]
        pem = ssl.DER_cert_to_PEM_cert(root)
        result = fields(
            {
                "ca.crt": "\n" + pem + "\n",
                "AWS_ACCESS_KEY_ID": "test",
                "AWS_SECRET_ACCESS_KEY": "test",
                "AWS_REGION": "us-east-1",
            }
        )
        self.assertEqual(ssl.PEM_cert_to_DER_cert(result["AWS_CERT"]), root)
        self.assertEqual(result["AWS_CERT"], result["AWS_CERT"].strip())

    def test_native_backup_is_bound_to_destination_source_and_name(self):
        name, volume = "backup-lh-home-test", "pvc-dummy"
        status = {
            "state": "Completed",
            "progress": 100,
            "messages": None,
            "volumeName": volume,
            "backupTargetName": TARGET,
            "url": f"{URL}?volume={volume}&backup={name}",
        }
        self.assertTrue(complete({"status": status}, name, volume))
        for change in (
            {"backupTargetName": "critical-s3"},
            {"progress": 99},
            {"volumeName": "pvc-other"},
            {"messages": {"Error": "partial upload"}},
            {"error": "failed"},
            {"url": f"s3://other@us-east-1/longhorn/?volume={volume}&backup={name}"},
            {"url": f"{URL}?volume={volume}&backup=backup-other"},
        ):
            with self.subTest(change=change), self.assertRaises(PilotError):
                complete({"status": {**status, **change}}, name, volume)

    def test_refuse_foreign_bound_volume_before_any_mount_or_delete(self):
        api = Mock()
        pilot = Pilot(api, "guard-test")
        pvc = {"metadata": {"uid": "aaa"}, "spec": {"volumeName": "pvc-aaa"}}
        api.get.return_value = {
            "spec": {
                "claimRef": {
                    "name": "lh-home-guard-test-restore",
                    "namespace": "production",
                    "uid": "aaa",
                }
            }
        }
        with self.assertRaises(PilotError):
            pilot.volume(pvc, "lh-home-guard-test-restore", URL)
        api.remove.assert_not_called()
        api.ensure.assert_not_called()

    def test_waits_for_both_uid_bound_backing_objects_without_deleting_them(self):
        api = Mock()
        pilot = Pilot(api, "guard-test")
        handle, uid, name = "pvc-aaaa", "aaaa", "lh-home-guard-test-restore"
        api.get.side_effect = [
            None,
            {"kind": "PersistentVolume"},
            None,
            None,
            {"kind": "Volume"},
            None,
            None,
            None,
        ]
        with patch("pilot.time.sleep") as sleep:
            pilot.wait_for_release(name, uid, handle)
        self.assertEqual(sleep.call_count, 2)
        self.assertIn(call("Volume", handle, "longhorn-system"), api.get.call_args_list)
        api.remove.assert_not_called()

    def test_reused_claim_name_fails_release_without_deleting_anything(self):
        api = Mock()
        api.get.return_value = {"metadata": {"uid": "replacement"}}
        with self.assertRaisesRegex(PilotError, "reused"):
            Pilot(api, "guard-test").wait_for_release(
                "lh-home-guard-test-restore", "old", "pvc-old"
            )
        api.remove.assert_not_called()

    def test_delete_stays_bound_to_checked_uid_and_resource_version(self):
        api = object.__new__(Api)
        api.request = Mock()
        checked = {"metadata": {"labels": {"run": "a"}, "uid": "uid-a", "resourceVersion": "42"}}
        with self.assertRaises(PilotError):
            api.remove("PersistentVolumeClaim", "test", "scratch", {"run": "b"}, checked)
        api.request.assert_not_called()
        api.remove("PersistentVolumeClaim", "test", "scratch", {"run": "a"}, checked)
        verb, path, opts = api.request.call_args.args
        self.assertEqual(verb, "DELETE")
        self.assertEqual(path, "/api/v1/namespaces/scratch/persistentvolumeclaims/test")
        self.assertEqual(opts["preconditions"], {"uid": "uid-a", "resourceVersion": "42"})


if __name__ == "__main__":
    unittest.main()
