import importlib.util
import sys
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[1] / "playbooks/operations/storage/authentik_rejoin.py"
spec = importlib.util.spec_from_file_location("authentik_rejoin", MODULE)
op = importlib.util.module_from_spec(spec)
spec.loader.exec_module(op)


def disk(node, staged=False):
    name, uuid, old = op.DISKS[node]
    maximum = 491106508800
    reserve = old - (6 * op.GIB if staged else 0)
    return {
        "spec": {
            "allowScheduling": True,
            "disks": {
                name: {
                    "path": "/storage",
                    "allowScheduling": True,
                    "diskType": "filesystem",
                    "evictionRequested": False,
                    "storageReserved": reserve,
                }
            },
        },
        "status": {
            "diskStatus": {
                name: {
                    "diskUUID": uuid,
                    "storageMaximum": maximum,
                    "storageAvailable": maximum * 3 // 4,
                    "storageScheduled": maximum - old - 2 * op.GIB,
                    "conditions": [
                        {"type": "Ready", "status": "True"},
                        {"type": "Schedulable", "status": "True"},
                    ],
                }
            }
        },
    }


@pytest.mark.parametrize("node", op.DISKS)
def test_capacity_reserves_six_gib_and_preserves_more_than_one(node):
    d = disk(node)
    op.capacity(node, d, False)
    with pytest.raises(ValueError, match="reservation"):
        op.capacity(node, d, True)
    d = disk(node, True)
    op.capacity(node, d, True)
    status = next(iter(d["status"]["diskStatus"].values()))
    status["storageScheduled"] += op.GIB
    with pytest.raises(ValueError, match="headroom"):
        op.capacity(node, d, True)
    status["storageScheduled"] -= op.GIB
    status["storageAvailable"] = status["storageMaximum"] // 2 + 6 * op.GIB
    with pytest.raises(ValueError, match="headroom"):
        op.capacity(node, d, True)


@pytest.mark.parametrize(
    "alter,error",
    [
        ("healthy", "quorum"),
        ("lostquorum", "quorum"),
        ("wrongfork", "history"),
        ("notdiverged", "history"),
        ("stale", "Archive"),
    ],
)
def test_live_server_refuses_healthy_unavailable_or_ambiguous_replica(monkeypatch, alter, error):
    def sql(p, q):
        if "pg_control_system" in q:
            return (
                ("f" if p == op.PRIMARY else "t")
                + "|"
                + op.SYSTEM
                + ("|27" if p == op.OLD else "|28")
            )
        if "pg_stat_replication" in q:
            return (
                op.SYNC
                + "|streaming|"
                + ("async" if alter == "lostquorum" else "quorum")
                + (("\n" + op.OLD + "|streaming|async") if alter == "healthy" else "")
            )
        if "pg_stat_archiver" in q:
            return "f" if alter == "stale" else "t"
        if "pg_read_file" in q:
            return "76/000000A0" if alter == "wrongfork" else "75/BD0000A0"
        return "75/BD0000A0" if alter == "notdiverged" else "75/BE000000"

    monkeypatch.setattr(op, "sql", sql)
    with pytest.raises(ValueError, match=error):
        op.sql_guards()


def test_retain_pins_uid_version_binding_and_only_changes_reclaim_policy(monkeypatch):
    uid, pvuid, _ = op.PINS[op.OLD]
    handle = "pvc-" + uid
    ref = {"name": op.OLD, "namespace": op.NS, "uid": uid}
    pv = {
        "metadata": {"name": handle, "resourceVersion": "42", "uid": pvuid},
        "spec": {"persistentVolumeReclaimPolicy": "Delete", "claimRef": ref},
    }
    monkeypatch.setattr(op, "claim", lambda name: handle)
    monkeypatch.setattr(op, "get", lambda *args: pv)

    def patch(ns, *args):
        assert ns is None and args[:4] == ("patch", "pv", handle, "--type=json")
        ops = op.json.loads(args[-1])
        assert [x["value"] for x in ops if x["op"] == "test"] == [pvuid, "42", ref, "Delete"]
        assert [x for x in ops if x["op"] != "test"] == [
            {"op": "replace", "path": "/spec/persistentVolumeReclaimPolicy", "value": "Retain"}
        ]
        pv["spec"]["persistentVolumeReclaimPolicy"] = "Retain"

    monkeypatch.setattr(op, "kubectl", patch)
    op.retain_original()
    ref["uid"] = "foreign"
    with pytest.raises(ValueError, match="binding"):
        op.retain_original()


def test_unknown_vendor_outcome_never_reissues_or_drops_keep_flag(monkeypatch, tmp_path):
    monkeypatch.setattr(op, "MARKER", tmp_path / "issued")
    monkeypatch.setattr(sys, "argv", ["helper", "replace", "{}"])
    monkeypatch.setattr(op, "gates", lambda *args: None)
    monkeypatch.setattr(op, "retain_original", lambda: None)
    monkeypatch.setattr(op, "sql_guards", lambda: None)
    monkeypatch.setattr(
        op, "get", lambda *args: {"metadata": {"uid": op.TARGET_POD, "name": op.OLD}}
    )

    def interrupted(args, **kwargs):
        assert args == [
            op.BINARY,
            "--kubeconfig",
            op.KUBE,
            "-n",
            op.NS,
            "destroy",
            op.CL,
            "5",
            "--keep-pvc",
        ]
        raise TimeoutError()

    monkeypatch.setattr(op.subprocess, "run", interrupted)
    with pytest.raises(TimeoutError):
        op.main()
    with pytest.raises(ValueError, match="already recorded"):
        op.main()
