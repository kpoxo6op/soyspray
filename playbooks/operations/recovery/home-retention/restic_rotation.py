"""Rotate only exact verified snapshot IDs within either of the two new private Restic repositories."""

import hashlib
import importlib
import json
import re
import sys
import tempfile
from pathlib import Path

import policy
import secureio as io


class Small:
    def __init__(self, tag):
        sys.path.insert(0, "/opt/soyspray-small-app-points")
        self.s = importlib.import_module("points")
        self.tag = tag
        self.supported = set(self.s.APPS) | {"sql-booklore", "sql-dispatch"}
        policy.need(tag in self.supported, "Unsupported owned Restic source")
        self.context = self.s.core.storage(self.s.LEAF, self.s.IDS)
        self.tree = None

    def start(self, ctx):
        self.tree = ctx
        self.s.repo(ctx)

    def call(self, args, write=False):
        return self.s.cli(self.tree, args, readonly=not write, limit=2 * 1024**2)

    def records(self, missing=()):
        rows = json.loads(self.call(["snapshots", "--json"]))
        active = {}
        for row in rows:
            tags = row.get("tags", [])
            policy.need(
                row["hostname"] == "node-0-small-apps"
                and len(tags) == 1
                and row["id"] not in active
                and re.fullmatch("[0-9a-f]{64}", row["id"]),
                "Unregistered Restic host or tag",
            )
            app, day = tags[0].rsplit("-", 1)
            policy.need(
                app in self.supported
                and re.fullmatch("[0-9]{8}", day)
                and row["paths"]
                == (["/database.dump"] if app.startswith("sql-") else ["/point.tar"]),
                "Foreign Restic snapshot",
            )
            record = self.tree.read(f"receipts/{app}/{day}.json", 4096)
            intent = self.tree.read(f"intent/{app}/{day}.json", 2048)
            policy.need(record and intent, "Unverified Restic point; rotation suspended")
            r = json.loads(record)
            a = json.loads(intent)
            policy.need(
                r["snapshot"] == row["id"]
                and r["capture"] == a["capture"]
                and re.fullmatch("[0-9a-f]{64}", a["sha256"])
                and self.s.core.moment(r["capture"]).strftime("%Y%m%d") == day,
                "Snapshot or intent mismatch",
            )
            active[row["id"]] = (app, day, r)
        accepted = {sid for sid, (app, _, _) in active.items() if app == self.tag}
        # A missing snapshot is valid only in an authenticated pending retirement. Never hide a failed source write.
        for day in self.s.dates(self.tree, self.tag):
            r = json.loads(self.tree.read(f"receipts/{self.tag}/{day}.json", 4096))
            policy.need(
                r["snapshot"] in accepted or r["snapshot"] in missing, "Receipt lost its snapshot"
            )
        self.active = active
        return [
            policy.Point(sid, r["capture"], r["checked"])
            for sid, (app, _, r) in active.items()
            if app == self.tag
        ]

    def verify(self, point):
        tag, day, r = self.active[point.key]
        is_sql = tag.startswith("sql-")
        path = "/database.dump" if is_sql else "/point.tar"
        data = self.s.cli(self.tree, ["dump", point.key, path], limit=24 * 1024**2)
        a = json.loads(self.tree.read(f"intent/{tag}/{day}.json", 2048))
        policy.need(
            hashlib.sha256(data).hexdigest() == a["sha256"],
            "Protected Restic boundary digest differs",
        )
        if is_sql:
            sys.path.insert(0, "/opt/soyspray-app-sql-points")
            sql = importlib.import_module("sqlpoints")
            sql.restore(tag[4:], sql.PROFILES[tag[4:]], data)
        else:
            with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
                root = Path(tmp)
                info = self.s.fileset.extract(data, root, tag)
                self.s.checks.check(tag, root, info)

    def metadata(self, p):
        app, day, _ = self.active[p.key]
        return [
            io.item(self.tree, f"{folder}/{app}/{day}.json", 4096)
            for folder in ("receipts", "intent")
        ]

    def validate_key(self, k):
        return (
            re.fullmatch(r"(?:receipts|intent)/" + re.escape(self.tag) + r"/[0-9]{8}\.json", k)
            is not None
        )

    def budget(self):
        self.s.core.receiver.capacity(
            self.tree.fd,
            64 * 1024**2,
            self.s.core.receiver.other_staging(),
            self.s.core.receiver.boys_forecast(),
        )


class HomeAssistant:
    def __init__(self):
        sys.path.insert(0, "/opt/soyspray-ha-points")
        self.h = importlib.import_module("points")
        self.context = self.h.repo.area(self.h.C)
        self.tag = "home-assistant"
        self.tree = None

    def start(self, ctx):
        self.tree, self.store = ctx
        self.h.repo.init(self.tree, self.store)

    def call(self, args, write=False):
        return self.h.repo.cli(self.tree, self.store, args, write=write)

    def records(self, missing=()):
        snaps = json.loads(self.call(["snapshots", "--json"]))
        self.active = {}
        ids = set()
        for s in snaps:
            policy.need(
                s["hostname"] == "home-assistant"
                and s["paths"] == ["/data"]
                and len(s.get("tags", [])) == 1
                and re.fullmatch(r"ha-[0-9a-f-]{36}", s["tags"][0])
                and re.fullmatch("[0-9a-f]{64}", s["id"])
                and s["id"] not in ids,
                "Foreign HA snapshot",
            )
            uid = s["tags"][0][3:]
            raw = self.tree.read("receipts/" + uid + ".json", 4096)
            policy.need(raw, "Unverified HA snapshot")
            r = json.loads(raw)
            policy.need(
                r["snapshot"] == s["id"]
                and r["point_uid"] == uid
                and r["source"] == self.h.C["source"]
                and r["mode"] in ("seed", "daily"),
                "HA source identity differs",
            )
            ids.add(s["id"])
            if r["mode"] == "daily":
                self.active[s["id"]] = r
        for k in self.h.receipt_keys(self.tree):
            s = json.loads(self.tree.read("receipts/" + k, 4096))["snapshot"]
            policy.need(s in ids or s in missing, "Orphan HA receipt")
        return [
            policy.Point(sid, int(self.h.watch.stamp(r["capture"]).timestamp()), r["checked"])
            for sid, r in self.active.items()
        ]

    def verify(self, p):
        self.h.repo.check(self.tree, self.store, p.key)

    def metadata(self, p):
        return [io.item(self.tree, "receipts/" + self.active[p.key]["point_uid"] + ".json", 4096)]

    def validate_key(self, k):
        return re.fullmatch(r"receipts/[0-9a-f-]{36}\.json", k) is not None

    def budget(self):
        self.h.repo.admit(self.store)


def run(backend, mode, now):
    with backend.context as ctx:
        backend.start(ctx)
        tree = backend.tree
        txnkey = "rotation/" + backend.tag + "-pending.json"
        pending = tree.read(txnkey, 65536)
        txn = json.loads(pending) if pending else None
        ids = txn["old"] if txn else []
        policy.need(
            all(re.fullmatch("[0-9a-f]{64}", i) for i in ids) and len(ids) <= 2,
            "Bad pending snapshot IDs",
        )
        current = backend.records(ids)
        candidates, reason = policy.select(current, now)
        if not txn and not candidates:
            return {
                "source": backend.tag,
                "verified": len(current),
                "eligible": 0,
                "status": reason,
            }
        if not txn:
            keep = policy.boundaries(current, candidates)
            txn = {
                "schema": 1,
                "source": backend.tag,
                "old": [p.key for p in candidates],
                "boundaries": [p.key for p in keep],
                "metadata": [x for p in candidates for x in backend.metadata(p)],
            }
        policy.need(
            txn["source"] == backend.tag
            and txn["schema"] == 1
            and all(backend.validate_key(x["key"]) for x in txn["metadata"]),
            "Unexpected maintenance transaction",
        )
        if mode == "plan":
            return {
                "source": backend.tag,
                "verified": len(current),
                "eligible": len(txn["old"]),
                "status": "dry-run",
            }
        backend.budget()
        byid = {p.key: p for p in current}
        remaining = set(txn["old"]) & byid.keys()
        policy.need(
            remaining <= {p.key for p in candidates} and set(txn["boundaries"]) <= byid.keys(),
            "Retained history or health changed; pause retirement",
        )
        for sid in txn["boundaries"]:
            backend.verify(byid[sid])
        backend.call(["check"])
        if not pending:
            tree.publish(txnkey, io.json_bytes(txn))
        for sid in txn["old"]:
            if sid in byid:
                backend.call(["forget", sid], write=True)
        live = backend.records(set(txn["old"]))
        policy.need(
            not set(txn["old"]).intersection(p.key for p in live) and len(live) >= 30,
            "Forget postcondition failed",
        )
        # Only compact this exclusive, freshly inventoried repository. Bound each rewrite pass.
        backend.call(["prune", "--dry-run", "--max-repack-size", "128M"], write=True)
        backend.call(["prune", "--max-repack-size", "128M"], write=True)
        backend.call(["check"])
        for entry in txn["metadata"]:
            io.drop_file(tree, entry)
        io.drop_file(tree, io.item(tree, txnkey, 65536))
        return {
            "source": backend.tag,
            "expired": len(txn["old"]),
            "verified_remaining": len(live),
            "status": "rotated",
        }
