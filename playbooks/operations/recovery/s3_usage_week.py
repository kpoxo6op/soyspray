"""Measure two Sydney S3 buckets over an exact UTC week from existing daily AWS Usage exports."""

import argparse
import csv
import json
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

BUCKETS = {
    "immich-offsite-archive-au2": "archive",
    "soyspray-recovery-au2-403732031071": "recovery",
}
FIELDS = ["Service", "Operation", "UsageType", "Resource", "StartTime", "EndTime", "UsageValue"]


def week(paths, start):
    end = start + timedelta(days=7)
    seen = set()
    storage_days = defaultdict(set)
    totals = defaultdict(int)
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = csv.DictReader(stream, skipinitialspace=True)
            if rows.fieldnames != FIELDS:
                raise ValueError("Expected the seven-column S3 Usage export")
            for row in rows:
                bucket = BUCKETS.get(row["Resource"])
                if row["Service"] != "AmazonS3" or bucket is None:
                    continue
                stamp = datetime.strptime(row["StartTime"], "%m/%d/%y %H:%M:%S")
                finish = datetime.strptime(row["EndTime"], "%m/%d/%y %H:%M:%S")
                if finish.date() <= start or stamp.date() >= end:
                    continue
                if stamp.time() != time.min or finish != stamp + timedelta(days=1):
                    raise ValueError(
                        "Daily UTC export required; a selected interval is not a full day"
                    )
                day = stamp.date()
                operation, usage = row["Operation"], row["UsageType"]
                key = (day, bucket, operation, usage)
                if key in seen:
                    raise ValueError("Overlapping exports or duplicate usage row")
                seen.add(key)
                value = row["UsageValue"]
                if not value.isascii() or not value.isdigit():
                    raise ValueError("Unexpected noninteger UsageValue")
                if operation == "StandardStorage" and usage == "APS2-TimedStorage-ByteHrs":
                    storage_days[bucket].add(day)
                totals[bucket, usage, operation] += int(value)
    if any(len(storage_days[bucket]) != 7 for bucket in BUCKETS.values()):
        raise ValueError(
            "Both buckets need seven complete days evidenced by daily StandardStorage rows"
        )
    return {
        "utc_start_inclusive": str(start),
        "utc_end_exclusive": str(end),
        "usage": [
            {"bucket": bucket, "usage_type": usage, "operation": op, "usage_value": value}
            for (bucket, usage, op), value in sorted(totals.items())
        ],
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("daily_exports", nargs="+", type=Path)
    cli.add_argument("--cutover-utc-day", required=True, type=date.fromisoformat)
    cli.add_argument("--period", choices=["before", "after"], required=True)
    args = cli.parse_args()
    start = args.cutover_utc_day + timedelta(days=-7 if args.period == "before" else 1)
    if start + timedelta(days=7) > datetime.now(timezone.utc).date():
        cli.error("Selected UTC week has not ended")
    try:
        print(json.dumps(week(args.daily_exports, start), sort_keys=True, indent=2))
    except (ValueError, OSError) as exc:
        cli.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
