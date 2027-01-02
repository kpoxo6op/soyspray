"""Remove only old Jellyfin artwork from a shared encrypted Restic store."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from playbooks.operations.recovery.s3_usage_week import BUCKETS

ROOT = Path(__file__).resolve().parents[3]
HOME = Path.home()
VAULT = HOME / ".config/soyspray/recovery"
MEDIA = "soyspray-node-0"
STORE = next(k for k, v in BUCKETS.items() if v == "recovery")
PATTERN = "/work/node-backup-*/jellyfin/metadata"
SHA = "[0-9a-f]{64}"


class Refused(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Refused(message)


def idle():
    def read(kind, *args):
        return json.loads(
            subprocess.check_output(
                ["kubectl", "-n", "media", "get", kind, *args, "-o", "json"],
                stderr=subprocess.PIPE,
                timeout=30,
            )
        )

    job = read("cronjob", "node-backup")
    require(job["spec"]["suspend"] and not job["status"].get("active"), "Active schedule")
    for obj in read("jobs")["items"]:
        if obj["metadata"]["name"].startswith("node-backup"):
            require(
                not obj["status"].get("active")
                and any(
                    c["type"] in ("Complete", "Failed") and c["status"] == "True"
                    for c in obj["status"].get("conditions", [])
                ),
                "Unfinished node job",
            )
    state = subprocess.check_output(
        [
            "systemctl",
            "--user",
            "show",
            "-p",
            "ActiveState",
            "--value",
            "soyspray-recovery-input-backup.service",
        ],
        text=True,
        timeout=15,
    ).strip()
    require(state == "inactive", "Wait for the recovery writer")


def client(scratch):
    raw = subprocess.check_output(
        [
            ROOT / "soyspray-venv/bin/ansible-vault",
            "view",
            "--vault-password-file",
            VAULT / "vault-password",
            VAULT / "node-backup.vault.yml",
        ],
        stderr=subprocess.PIPE,
        timeout=30,
    )
    creds = yaml.safe_load(raw)["node_backup_credentials"]
    require(
        set(creds)
        == {
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
            "AWS_REGION",
            "RESTIC_PASSWORD",
            "RESTIC_REPOSITORY",
        }
        and creds["RESTIC_REPOSITORY"] == f"s3:s3.ap-southeast-2.amazonaws.com/{STORE}/node"
        and creds["AWS_REGION"] == "ap-southeast-2",
        "Unexpected repository",
    )
    env = {
        "PATH": os.defpath,
        "HOME": str(HOME),
        "TMPDIR": scratch,
        "RESTIC_CACHE_DIR": scratch + "/cache",
        "GOMAXPROCS": "2",
        **creds,
    }

    def run(*args):
        return subprocess.check_output(
            [HOME / ".local/bin/restic", "--json", "-o", "s3.connections=2", *args],
            env=env,
            stderr=subprocess.PIPE,
            timeout=1200,
            text=True,
        )

    return run


def inventory(run):
    rows = json.loads(run("snapshots"))
    old, staged, other = {}, {}, set()
    for s in rows:
        key = s["id"]
        require(re.fullmatch(SHA, key), "Invalid snapshot identifier")
        if s["hostname"] != MEDIA:
            other.add(key)
            continue
        paths = [Path(p) for p in s["paths"]]
        require(
            len(paths) == 3
            and {p.name for p in paths} == {"jellyfin", "books", "content-manifest.json"}
            and len({p.parent for p in paths}) == 1
            and re.fullmatch("/work/node-backup-[a-z0-9_]+", str(paths[0].parent)),
            "Unrecognized source tree",
        )
        if s["tags"] == ["node-local"] and not s.get("original"):
            old[key] = s
        else:
            ref = s["original"]
            require(
                sorted(s["tags"]) == ["node-local", "rewrite"]
                and re.fullmatch(SHA, ref)
                and ref not in staged,
                "Unexpected replacement",
            )
            staged[ref] = s
    require(
        len(old.keys() | staged.keys()) == 30
        and any(
            s["hostname"] == "soyspray-recovery-inputs" and s["tags"] == ["recovery-inputs"]
            for s in rows
        ),
        "Unexpected snapshot set",
    )
    return old, staged, other


def summary(plan):
    old, staged, other = plan
    ids = sorted([*old, *(s["id"] for s in staged.values()), *other])
    return {
        "sha256": hashlib.sha256("".join(ids).encode()).hexdigest(),
        "originals": len(old),
        "replacements": len(staged),
        "protected": len(other),
    }


def compare(run, before, after):
    require(before["paths"] == after["paths"] and before["time"] == after["time"], "Source changed")
    root = Path(before["paths"][0]).parent / "jellyfin/metadata"
    removed = 0
    for line in run("diff", before["id"], after["id"]).splitlines():
        row = json.loads(line)
        if row["message_type"] == "statistics":
            continue
        path = Path(row["path"])
        require(
            row["message_type"] == "change"
            and row["modifier"] == "-"
            and path.is_relative_to(root)
            and ".." not in path.parts,
            "Change outside artwork",
        )
        if not row["path"].endswith("/"):
            require(path.suffix.lower() in {".jpg", ".png", ".svg"}, "Non-artwork file")
            removed += 1
    require(
        removed
        and removed
        == before["summary"]["total_files_processed"] - after["summary"]["total_files_processed"],
        "Artwork count mismatch",
    )
    return removed


def execute(run, cmd, review):
    idle()
    plan = inventory(run)
    old, staged, other = plan
    if cmd == "inspect":
        return summary(plan)
    require(summary(plan)["sha256"] == review, "Snapshot set changed. Inspect again")
    run("check")
    if cmd == "stage":
        missing = sorted(old.keys() - staged.keys())
        if missing:
            run("rewrite", "--exclude", PATTERN, *missing)
        after = inventory(run)
        require(
            after[0].keys() == old.keys() and len(after[1]) == 30 and after[2] == other,
            "Incomplete staging",
        )
        return summary(after)

    require(
        len(staged) == 30 and old and old.keys() <= staged.keys(), "Stage every replacement first"
    )
    count = sum(compare(run, o, staged[i]) for i, o in old.items())
    latest = max(staged.values(), key=lambda s: s["time"])
    subprocess.run(
        [
            ROOT / "soyspray-venv/bin/python",
            ROOT / "apps/node-backup/restore.py",
            "--snapshot",
            latest["id"],
            "--without-artwork",
        ],
        capture_output=True,
        check=True,
        timeout=1800,
    )
    idle()
    require(summary(inventory(run)) == summary(plan), "Concurrent writer")
    run("forget", *sorted(old))
    remaining = inventory(run)
    require(
        not remaining[0] and remaining[1] == staged and remaining[2] == other,
        "Retained snapshots changed",
    )
    run("prune", "--max-unused", "0")
    run("check")
    require(summary(inventory(run)) == summary(remaining), "Repository changed during pruning")
    return {**summary(remaining), "removed_image_references": count}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("inspect", "stage", "retire"))
    cli.add_argument("--review")
    args = cli.parse_args()
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as scratch:
        print(json.dumps(execute(client(scratch), args.action, args.review)))


if __name__ == "__main__":
    try:
        main()
    except Refused as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit(f"Stopped ({type(exc).__name__}). Inspect the repository before continuing.")
