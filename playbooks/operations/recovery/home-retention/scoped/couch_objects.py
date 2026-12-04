"""Executes with the dedicated local S3 role inside the pinned existing Barman SDK container."""

import hashlib
import json
import re
import sys

BUCKET = "obsidian-home-pilot"


def check(ok):
    if not ok:
        raise ValueError("Unrecognized CouchDB archive graph")


def run(client, p):
    rows = p["rows"]
    drop = set(p["drop"])
    missing = set(p["partial"])
    check(len(rows) < 2300 and drop <= rows.keys() and missing <= drop)
    live = {}
    for prefix in ("pilot/half-", "pilot/daily-obsidian-"):
        for page in client.get_paginator("list_objects_v2").paginate(
            Bucket=BUCKET, Prefix=prefix, PaginationConfig={"PageSize": 250}
        ):
            for obj in page.get("Contents", []):
                key = obj["Key"]
                match = re.fullmatch(
                    r"pilot/(half-\d{12}|daily-obsidian-\d{8})/obsidian-main.json", key
                )
                check(match and 0 < obj["Size"] <= 64 * 1024**2 and len(live) < 2300)
                tag = match[1]
                check(tag not in live)
                live[tag] = obj["ETag"]
    if missing and not p["apply"]:
        # Reconcile only previously journaled objects. New source captures
        # remain untouched and are registered in the producer's following offer.
        live = {k: v for k, v in live.items() if k in rows}
    check(set(live) <= rows.keys() and set(rows) - set(live) <= missing)
    parents = set()
    for tag, v in rows.items():
        if tag.startswith("half-") and tag not in drop:
            check(v["base"] in live and v["base"] not in drop)
            parents.add(v["base"])
    # Header integrity locates the signed capture receipts without re-reading the library on every pass.
    for tag, etag in live.items():
        key = "pilot/" + tag + "/obsidian-main.json"
        resp = client.head_object(Bucket=BUCKET, Key=key)
        md = resp["Metadata"]
        check(resp["ETag"] == etag and md["run"] == tag)
        if tag.startswith("half-"):
            check(
                md["schema"] == "soyspray-obsidian-delta-v1"
                and md["sha256"] == rows[tag]["delta_sha"]
            )
        else:
            check(
                md["schema"] == "obsidian-home-v1"
                and re.fullmatch("[a-f0-9]{64}", md["sha256"])
            )
    if p["apply"]:
        for tag in sorted(drop, key=lambda s: s.startswith("daily-")):
            if tag not in live:
                continue
            k = "pilot/" + tag + "/obsidian-main.json"
            # Only remove an immutable, receipt-bound object. All retained dependencies were checked above.
            response = client.get_object(Bucket=BUCKET, Key=k, IfMatch=live[tag])
            with response["Body"] as f:
                digest = hashlib.sha256(f.read(64 * 1024**2 + 1)).hexdigest()
            check(digest == response["Metadata"]["sha256"] and tag not in parents)
            client.delete_object(Bucket=BUCKET, Key=k, IfMatch=live[tag])
    return {
        "verified": len(live),
        "known_parents": len(parents),
        "planned": len(drop),
        "missing": sorted(set(rows) - set(live)),
    }


if __name__ == "__main__":
    try:
        import boto3
        from botocore.config import Config

        s = boto3.client(
            "s3",
            region_name="us-east-1",
            endpoint_url="https://192.168.20.10:9448",
            verify="/keys/ca.pem",
            config=Config(
                connect_timeout=3,
                read_timeout=8,
                retries={"total_max_attempts": 2},
                s3={"addressing_style": "path"},
            ),
        )
        print(json.dumps(run(s, json.load(sys.stdin))))
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        sys.exit(1)
