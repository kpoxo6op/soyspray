"""Read-only seven-day freshness check for the scheduled, paired home Immich backup."""

import argparse
import bisect
import datetime as dt
import ipaddress
import json
import math
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

CRON = "immich-paired-backup-home"
REPO = "s3:https://192.168.20.10:9443/soyspray-home-pilot/immich"
WEEK = 7 * 86400
STEP = 60
# Scrape interval is 60s. Allow jitter, never hide a full missed scrape.
MAX_SCRAPE_GAP = 90
JOBS = {
    "kube_job_owner",
    "kube_job_status_start_time",
    "kube_job_status_completion_time",
    "kube_job_complete",
    "kube_job_status_succeeded",
}
SCHEDULE = {"kube_cronjob_info", "kube_cronjob_spec_suspend"}
UTC = dt.timezone.utc


def iso(seconds):
    return dt.datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def kube(kind, ns, name):
    return json.loads(
        subprocess.check_output(
            [
                "kubectl",
                "--kubeconfig=/etc/kubernetes/admin.conf",
                "--request-timeout=10s",
                "-n",
                ns,
                "get",
                kind,
                name,
                "--ignore-not-found",
                "-o",
                "json",
            ],
            timeout=15,
        )
        or "null"
    )


def identity(cron):
    if not cron:
        raise ValueError("home CronJob absent")
    spec = cron["spec"]
    if spec.get("suspend", False):
        raise ValueError("home CronJob suspended")
    if (
        spec["schedule"],
        spec["timeZone"],
        spec["concurrencyPolicy"],
    ) != ("7,37 * * * *", "UTC", "Forbid"):
        raise ValueError("home CronJob schedule differs")
    validate_pod(spec["jobTemplate"]["spec"]["template"]["spec"])
    return cron["metadata"]["uid"], int(cron["metadata"]["generation"])


def validate_pod(pod):
    (writer,) = pod["containers"]
    env = {item["name"]: item for item in writer["env"]}
    if not (
        [c["name"] for c in pod["initContainers"]] == ["script-bundle", "pg-dump"]
        and writer["name"] == "restic-backup"
        and writer["command"] == ["/scripts/backup.sh"]
        and env["RESTIC_REPOSITORY"]["value"] == REPO
        and all(
            env[key]["valueFrom"]["secretKeyRef"] == {"name": "immich-home-pilot", "key": key}
            for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
        )
        and env["RESTIC_CACERT"]["value"] == "/run/secrets/home-restic/ca.crt"
    ):
        raise ValueError("home CronJob writer differs from the paired pilot")


def prom_url():
    svc = kube("service", "monitoring", "kube-prometheus-stack-prometheus")
    ip = ipaddress.IPv4Address(svc["spec"]["clusterIP"])
    if not ip.is_private or 9090 not in [p["port"] for p in svc["spec"]["ports"]]:
        raise ValueError("unexpected metrics service")
    return f"http://{ip}:9090/api/v1/query"


def query(url, metrics, selector, start, end):
    # Raw range selectors expose original scrape timestamps. query_range's
    # five-minute lookback would fill gaps using old samples.
    names = "|".join(sorted(metrics))
    expr = (
        f'{{job="kube-state-metrics",namespace="immich",__name__=~"{names}",{selector}}}'
        f"[{end - start + 1}s]"
    )
    data = urllib.parse.urlencode({"query": expr, "time": str(end), "timeout": "30s"}).encode()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, data=data, timeout=40) as res:
        response = json.load(res)
    if (
        response.get("status") != "success"
        or response.get("warnings")
        or response["data"]["resultType"] != "matrix"
    ):
        raise ValueError("incomplete Prometheus range response")
    return response["data"]["result"]


def read_frames(url, start, end):
    frames = {}
    cursor = start - MAX_SCRAPE_GAP - 1
    while cursor < end:
        last = min(end, cursor + 12 * 3600)
        rows = query(url, SCHEDULE, f'cronjob="{CRON}"', cursor, last)
        rows += query(url, JOBS, f'job_name=~"{CRON}-[0-9]+"', cursor, last)
        for row in rows:
            m = row["metric"]
            metric = m["__name__"]
            job = m.get("job_name", "")
            for timestamp, sample in row["values"]:
                if not cursor <= timestamp <= last:
                    continue
                frame = frames.setdefault((timestamp, m["instance"], m["pod"]), {})
                values = frame.setdefault(job, {})
                value = float(sample)
                if not math.isfinite(value):
                    raise ValueError("invalid KSM sample")
                if metric == "kube_cronjob_info":
                    value = value == 1 and (
                        m.get("schedule"),
                        m.get("timezone"),
                        m.get("concurrency_policy"),
                    ) == ("7,37 * * * *", "UTC", "Forbid")
                if metric == "kube_job_owner":
                    value = value == 1 and (
                        m.get("owner_name"),
                        m.get("owner_kind"),
                        m.get("owner_is_controller"),
                    ) == (CRON, "CronJob", "true")
                if metric == "kube_job_complete" and m.get("condition") != "true":
                    continue
                values[metric] = value
        cursor = last
    return frames


def observation(frame, timestamp, first_slot=0):
    cron = frame.get("", {})
    if not cron.get("kube_cronjob_info") or cron.get("kube_cronjob_spec_suspend") != 0:
        return None
    observed, completed = False, {}
    for name, metrics in frame.items():
        if not name or not metrics.get("kube_job_owner"):
            continue
        match = re.fullmatch(re.escape(CRON) + r"-([0-9]+)", name)
        if not match:
            continue
        slot = int(match[1]) * 60
        started = metrics.get("kube_job_status_start_time", 0)
        if slot < first_slot or slot // 60 % 30 != 7 or not slot <= started <= timestamp:
            continue
        observed = True
        finished = metrics.get("kube_job_status_completion_time", 0)
        if (
            metrics.get("kube_job_complete") == 1
            and metrics.get("kube_job_status_succeeded", 0) >= 1
            and started <= finished <= timestamp
        ):
            completed[slot] = started
    return completed if observed else None


def summarize(frames, start, end, first_slot=0):
    if start % STEP or end % STEP or end < start:
        raise ValueError("expected an ordered UTC minute grid")
    valid_times, latest_points, seen_slots = [], [], set()
    invalid = 0
    defect = None
    for (timestamp, _, _), frame in sorted(frames.items()):
        if not start - MAX_SCRAPE_GAP <= timestamp <= end:
            continue
        points = observation(frame, timestamp, first_slot)
        if points is None:
            invalid += timestamp >= start
            if timestamp >= start and defect is None:
                defect = {"kind": "invalid-scrape", "at": timestamp}
            continue
        seen_slots.update(points)
        current = max(points.values(), default=0)
        # Previously witnessed successes remain eligible across CronJob history
        # cleanup. Running, failed and manual Jobs do not advance recovery time.
        valid_times.append(timestamp)
        latest_points.append(max(current, latest_points[-1] if latest_points else 0))
    missing = 0
    checks = sorted(set(range(start, end + 1, STEP)) | {t for t in valid_times if t >= start})
    previous, worst = 0, 0
    for when in checks:
        idx = bisect.bisect_right(valid_times, when) - 1
        if idx < 0 or when - valid_times[idx] > MAX_SCRAPE_GAP or not latest_points[idx]:
            missing += 1
            continue
        point = latest_points[idx]
        # Just before first observing a newer success the older point still
        # bounds freshness. Never credit completion before it was witnessed.
        bound = max(when - (previous or point), when - point)
        if bound >= 3600 and defect is None:
            defect = {"kind": "age-bound", "at": when, "seconds": math.ceil(bound)}
        worst = max(worst, bound)
        previous = point
    gaps = sum(
        b - a > MAX_SCRAPE_GAP
        for a, b in zip(valid_times, valid_times[1:], strict=False)
        if b >= start
    )
    for a, b in zip(valid_times, valid_times[1:], strict=False):
        if start <= a < b <= end and b - a > MAX_SCRAPE_GAP:
            # Interior gaps bounded by real samples can be re-queried later.
            defect = {"kind": "scrape-gap", "from": a, "at": b}
            break
    expected = set(range(start + ((7 * 60 - start) % 1800), end + 1, 1800))
    return {
        "scope": "scheduled paired Immich home writer",
        "from_utc": iso(start),
        "through_utc": iso(end),
        "elapsed_seconds": end - start,
        "minute_checks": (end - start) // STEP + 1,
        "invalid_scrapes": invalid,
        "excess_scrape_gaps": gaps,
        "uncovered_checks": missing,
        "scheduled_slots": len(expected),
        "scheduled_slots_without_observed_success": len(expected - seen_slots),
        "max_recovery_age_upper_bound_seconds": math.ceil(worst) if previous else None,
        "strict_under_one_hour": bool(previous) and math.ceil(worst) < 3600,
        "coverage_complete": not (invalid or gaps or missing),
        "observed_defect": defect,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["register", "inspect", "verify", "recent", "confirm"])
    parser.add_argument("--registration", metavar="UTC,UID,GENERATION,SLOT")
    parser.add_argument("--bounds", nargs=2, type=int, metavar=("START_EPOCH", "END_EPOCH"))
    args = parser.parse_args()
    now = int(time.time()) // STEP * STEP
    try:
        if (args.mode == "confirm") != bool(args.bounds):
            raise ValueError("confirm requires the exact prior observation interval")
        initial = identity(kube("cronjob", "immich", CRON))
        uid, gen = initial
        if args.mode == "register":
            if args.registration:
                raise ValueError("register takes no prior registration")
            start = end = now
        else:
            if not args.registration:
                raise ValueError("supply the original registration")
            stamp, recorded_uid, recorded_gen, slot_text = args.registration.split(",")
            first_slot = int(slot_text)
            start = int(
                dt.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC).timestamp()
            )
            if (
                start > now
                or start % STEP
                or not start - 3600 <= first_slot <= start
                or first_slot % 1800 != 420
            ):
                raise ValueError("invalid baseline")
            if (uid, gen) != (recorded_uid, int(recorded_gen)):
                raise ValueError("CronJob UID/generation changed")
            if args.mode == "confirm":
                a, b = args.bounds
                if not (start <= a <= b <= min(now, start + WEEK)) or a % STEP or b % STEP:
                    raise ValueError("invalid historical confirmation interval")
                start, end = a, b
            elif args.mode == "recent":
                start, end = max(start, now - 3600), now
            else:
                end = min(now, start + WEEK)
        frames = read_frames(prom_url(), start, end)
        if args.mode == "register":
            slots = {
                slot
                for (t, _, _), frame in frames.items()
                if end - MAX_SCRAPE_GAP <= t <= end
                for slot in (observation(frame, t) or {})
            }
            if not slots:
                raise ValueError("no fresh completed scheduled home Job observed yet")
            first_slot = max(slots)
            anchor = kube("job", "immich", f"{CRON}-{first_slot // 60}")
            if (
                not anchor
                or not any(
                    o.get("uid") == uid
                    and o.get("name") == CRON
                    and o.get("kind") == "CronJob"
                    and o.get("controller")
                    for o in anchor["metadata"].get("ownerReferences", [])
                )
                or not any(
                    c["type"] == "Complete" and c["status"] == "True"
                    for c in anchor["status"].get("conditions", [])
                )
            ):
                raise ValueError("initial confirmed Job is missing or its controller UID differs")
            validate_pod(anchor["spec"]["template"]["spec"])
            if first_slot < start - 3600:
                raise ValueError("registration Job is too old")
        summary = summarize(frames, start, end, first_slot)
        if identity(kube("cronjob", "immich", CRON)) != initial:
            raise ValueError("CronJob changed while metrics were queried")
        clean = summary["coverage_complete"] and summary["strict_under_one_hour"]
        status = (
            "insufficient-evidence" if not summary["coverage_complete"] else "threshold-exceeded"
        )
        if clean:
            if args.mode == "register":
                status = "registered"
                summary["registration"] = f"{iso(start)},{uid},{gen},{first_slot}"
            elif args.mode == "verify" and end - start == WEEK:
                status = "passed-seven-days"
            else:
                status = "interim"
        print(json.dumps({"status": status, **summary}))
        return (
            0
            if status in ("registered", "passed-seven-days")
            or status == "interim"
            and args.mode in ("inspect", "recent", "confirm")
            else 1
        )
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "unverified", "reason": str(exc)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
