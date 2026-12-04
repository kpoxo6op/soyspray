import unittest
from copy import deepcopy
from unittest.mock import MagicMock, patch

import incident_resume as incident
from pilot import SOURCES


class Admission(unittest.TestCase):
    def setUp(self):
        self.p = incident.Steady("authentik")
        self.nodes = incident.MEMBERS
        self.status = {
            "readyInstances": 3,
            "currentPrimary": self.nodes[0],
            "targetPrimary": self.nodes[0],
            "instanceNames": self.nodes,
            "instancesStatus": {"healthy": self.nodes},
            "instancesReportedState": {
                n: {"timeLineID": 28, "isPrimary": i == 0, "ip": f"10.0.0.{i}"}
                for i, n in enumerate(self.nodes)
            },
        }
        self.c = {
            "spec": {
                "instances": 3,
                "replicationSlots": {"highAvailability": {"enabled": True, "slotPrefix": "_cnpg_"}},
            },
            "status": self.status,
        }
        self.rows = "\n".join(
            f"{s}|t|{n}|streaming|10.0.0.{i}"
            for i, (s, n) in enumerate(zip(incident.NEW, self.nodes[1:], strict=True), 1)
        )

    def test_strict_cluster_repair(self):
        incident.slots(self.c, self.rows)
        for rows in (
            self.rows.replace("_6|", "_5|"),
            self.rows.replace("|t|", "|f|"),
            self.rows + "\nphysical:extra|t|other|streaming|10.0.0.3",
            self.rows.replace("10.0.0.2", "10.0.0.1"),
        ):
            with self.assertRaises(RuntimeError):
                incident.slots(self.c, rows)
        self.status["instancesReportedState"][self.nodes[2]]["timeLineID"] = 27
        with self.assertRaises(RuntimeError):
            incident.slots(self.c, self.rows)

    def test_required_contiguous_segments(self):
        self.assertEqual(
            incident.required_segments(incident.WAL + "E6"),
            [incident.WAL + x for x in ("E4", "E5", "E6")],
        )
        with self.assertRaises(RuntimeError):
            incident.required_segments(incident.WAL + "A0")
        self.assertEqual(SOURCES["authentik"][3], 6)
        self.assertEqual(SOURCES["immich"][3], 20)

    def test_schedule_rollback_failure_does_not_skip_standby(self):
        schedule = {"metadata": {"uid": "foreign"}}
        home = {"metadata": {"uid": incident.UID, "annotations": {"cnpg.io/hibernation": "off"}}}
        with (
            patch.object(incident, "get", side_effect=[schedule, home]),
            patch.object(incident, "change") as change,
        ):
            with self.assertRaises(RuntimeError):
                incident.repause(self.p)
            self.assertEqual(change.call_args.args[-2:], ("off", "on"))

    def test_gap_and_atomic_handoff_order(self):
        st = {
            "phase": "paused",
            "slots": incident.OLD,
            "reason": incident.REASON,
            "last_ready": 100,
            "rpo_observed_since": 50,
        }
        events = []

        def gate(*args):
            return True

        context = {
            name: MagicMock(side_effect=gate)
            for name in ("source", "streaming", "delivered", "wal", "repause")
        }
        context.update(
            registry=MagicMock(return_value=deepcopy(st)),
            admission=MagicMock(
                return_value=("registered", "schedule", "76/E5320000", [incident.WAL + "E4"])
            ),
            objects=MagicMock(return_value=("registered", "schedule", None)),
            change=MagicMock(side_effect=lambda *a: events.append(a[-2:])),
            write_state=MagicMock(side_effect=lambda p, s: events.append(deepcopy(s))),
        )
        self.p.capacity = MagicMock(return_value=24 * incident.GIB)
        self.p.base_coverage = MagicMock()
        with (
            patch.multiple(incident, **context),
            patch.object(incident.time, "time", return_value=900),
        ):
            incident.run(self.p, True)
        self.assertEqual(events[:2], [("on", "off"), (True, False)])
        final = events[-1]
        self.assertEqual(final["slots"], incident.NEW)
        self.assertEqual(final["last_unobserved_interval"], [100, 900])
        self.assertNotIn("rpo_observed_since", final)
        self.assertEqual(self.p.base_coverage.call_count, 2)
        context["registry"].return_value = deepcopy(st)
        context["write_state"].reset_mock()
        context["source"].side_effect = RuntimeError("new foreign slot")
        with patch.multiple(incident, **context), self.assertRaises(RuntimeError):
            incident.run(self.p, True)
        context["write_state"].assert_not_called()
        context["repause"].assert_called_once()
