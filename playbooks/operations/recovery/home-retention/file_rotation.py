"""Rotate new Redis daily archives and Vaultwarden chunks, preserving all references."""

import importlib
import json
import re
import sys

import policy
import secureio as io


class Archives:
    def __init__(self, role):
        self.critical = role == "vaultwarden"
        self.tag = role
        sys.path.insert(0, "/opt/soyspray-" + role + "-points")
        self.module = importlib.import_module("points")
        self.core = self.module if self.critical else self.module.core
        self.context = (
            self.core.storage()
            if self.critical
            else self.core.storage(self.module.LEAF, self.module.IDS)
        )

    def records(self, tree, excluded=()):
        records = []
        points = {n[:-5] for n in io.names(tree, "points") if re.fullmatch(r"[0-9]{12}\.json", n)}
        receipts = {
            n[:-5] for n in io.names(tree, "receipts") if re.fullmatch(r"[0-9]{12}\.json", n)
        }
        policy.need(
            len(points) == len(io.names(tree, "points"))
            and len(receipts) == len(io.names(tree, "receipts"))
            and points - set(excluded) == receipts - set(excluded),
            "Unknown or unverified owned point",
        )
        for k in sorted((points & receipts) - set(excluded)):
            m = json.loads(tree.read("points/" + k + ".json", 65536))
            r = json.loads(tree.read("receipts/" + k + ".json", 4096))
            policy.need(r["captured"] == m["captured"], "Point and app receipt disagree")
            if self.critical:
                self.core.archive.check_identities(m, k, self.module.IDS)
                policy.need(r["users"] > 0 and r["encrypted_records"] > 0, "Missing vault proof")
            else:
                policy.need(
                    re.fullmatch("[0-9a-f]{64}", m["digest"])
                    and k.endswith("0000")
                    and 8 < m["bytes"] <= self.module.verify.PACK_LIMIT + 8
                    and r["restored_keys"] > 0
                    and r["aof_truncation_allowed"] is False,
                    "Unknown Redis point identity",
                )
            records.append(policy.Point(k, r["captured"], r["checked"]))
        return records

    def verify(self, tree, p):
        if self.critical:
            data, _ = self.core.archive.assemble(tree, p.key, self.module.IDS)
            self.core.inspect_data(data)
            self.core.proof.run(self.core.vault.Api(), self.core.vault.wait, data, p.key)
        else:
            m = json.loads(tree.read("points/" + p.key + ".json", 2048))
            packed = tree.read("archives/" + p.key + ".tar.gz", self.module.verify.PACK_LIMIT + 8)
            policy.need(
                packed
                and io.digest(packed) == m["digest"]
                and int.from_bytes(packed[:8], "big") == p.captured,
                "Retained Redis point failed hash",
            )
            self.module.app(self.core.vault.Api(), self.module.verify.unpack(packed[8:]), p.key)

    def file_targets(self, tree, drops):
        docs = []
        hashes = set()
        for p in drops:
            key = "points/" + p.key + ".json"
            m = json.loads(tree.read(key, 65536))
            docs.extend(
                [io.item(tree, key, 65536), io.item(tree, "receipts/" + p.key + ".json", 4096)]
            )
            if self.critical:
                self.core.archive.check_identities(m, p.key, self.module.IDS)
                hashes.update(m["chunks"])
            else:
                entry = io.item(
                    tree, "archives/" + p.key + ".tar.gz", self.module.verify.PACK_LIMIT + 8
                )
                policy.need(
                    entry["sha"] == m["digest"] and entry["limit"] == m["bytes"],
                    "Expired Redis object changed",
                )
                docs.append(entry)
        return docs, sorted(hashes)

    def remove_unused(self, tree, txn):
        if not self.critical:
            policy.need(not txn["chunks"], "Unrecognized Redis reachability input")
            return
        still = set()
        for n in io.names(tree, "points"):
            policy.need(re.fullmatch("[0-9]{12}[.]json", n), "Unknown vault manifest")
            m = json.loads(tree.read("points/" + n, 65536))
            self.core.archive.check_identities(m, n[:-5], self.module.IDS)
            still.update(m["chunks"])
        for h in set(txn["chunks"]) - still:
            policy.need(re.fullmatch("[0-9a-f]{64}", h), "Invalid retired chunk")
            key = "chunks/" + h[:2] + "/" + h + ".bin"
            raw = tree.read(key, self.core.archive.CHUNK)
            if raw is not None:
                policy.need(io.digest(raw) == h, "Unreachable chunk identity differs")
                io.drop_file(tree, {"key": key, "sha": h, "limit": len(raw)})


def run(backend, mode, now):
    with backend.context as tree:
        txnkey = "rotation/" + backend.tag + "-pending.json"
        pending = tree.read(txnkey, 512 * 1024)
        txn = json.loads(pending) if pending else None
        ids = txn["old"] if txn else []
        policy.need(
            len(ids) <= (48 if backend.critical else 2)
            and all(re.fullmatch("[0-9]{12}", k) for k in ids),
            "Invalid pending slots",
        )
        # The complete registered pre-retirement identities survive any interruption.
        points = backend.records(tree, ids)
        if txn:
            points += [policy.Point(*row) for row in txn["points"]]
        drop, reason = policy.select(points, now, backend.critical)
        if not txn and not drop:
            return {"source": backend.tag, "verified": len(points), "eligible": 0, "status": reason}
        if not txn:
            keep = policy.boundaries(points, drop)
            files, chunks = backend.file_targets(tree, drop)
            txn = {
                "schema": 1,
                "source": backend.tag,
                "old": [p.key for p in drop],
                "points": [[p.key, p.captured, p.checked] for p in drop],
                "kept": [p.key for p in keep],
                "files": files,
                "chunks": chunks,
            }
        policy.need(
            txn["schema"] == 1
            and txn["source"] == backend.tag
            and set(txn["old"]) <= {p.key for p in drop}
            and len(txn["files"]) <= 3 * len(txn["old"])
            and set(x[0] for x in txn["points"]) == set(txn["old"]),
            "Local history changed; refuse retirement",
        )
        permitted = {
            folder + "/" + uid + suffix
            for uid in txn["old"]
            for folder, suffix in (
                [("points", ".json"), ("receipts", ".json")]
                if backend.critical
                else [("points", ".json"), ("receipts", ".json"), ("archives", ".tar.gz")]
            )
        }
        policy.need(permitted == {f["key"] for f in txn["files"]}, "Unregistered retirement file")
        if mode == "plan":
            return {
                "source": backend.tag,
                "verified": len(points),
                "eligible": len(txn["old"]),
                "status": "dry-run",
            }
        index = {p.key: p for p in points if p.key not in txn["old"]}
        policy.need(set(txn["kept"]) <= index.keys(), "Retained boundary missing")
        for k in txn["kept"]:
            backend.verify(tree, index[k])
        if not pending:
            tree.publish(txnkey, io.json_bytes(txn))
        for entry in txn["files"]:
            io.drop_file(tree, entry)
        backend.remove_unused(tree, txn)
        remaining = backend.records(tree)
        policy.need(
            len({p.day for p in remaining}) >= 30
            and set(txn["kept"]) <= {p.key for p in remaining},
            "Lost protected baseline",
        )
        io.drop_file(tree, io.item(tree, txnkey, 512 * 1024))
        return {
            "source": backend.tag,
            "expired": len(txn["old"]),
            "verified_remaining": len(remaining),
            "status": "rotated",
        }
