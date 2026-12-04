"""Export original source and native scheduler evidence through the existing Lease collector."""

import argparse
import json
import socket
import subprocess
import sys
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
BASE = "/apis/coordination.k8s.io/v1/namespaces/monitoring/leases"
LABEL = "soyspray.vip/longhorn-qualification"
HOSTS = {"boys": "node-1", "mqtt": "node-0"}


def stamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def lease(api, role, kind, moment):
    name = f"soyspray-home-{role}-{kind}"
    uri = BASE + "/" + name
    previous = api.request("GET", uri)
    labels = {LABEL: role}
    spec = {
        "holderIdentity": name,
        "renewTime": moment.astimezone(UTC)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z"),
    }
    if previous:
        if (
            previous["metadata"]["labels"].get(LABEL) != role
            or previous["spec"].get("holderIdentity") != name
        ):
            raise ValueError("Foreign monitoring lease")
        if previous["spec"].get("renewTime") == spec["renewTime"]:
            return
        previous["spec"] = spec
        api.request("PUT", uri, previous)
    else:
        api.request(
            "POST",
            BASE,
            {
                "apiVersion": "coordination.k8s.io/v1",
                "kind": "Lease",
                "metadata": {"namespace": "monitoring", "name": name, "labels": labels},
                "spec": spec,
            },
        )


def native_timer(name, max_interval, now):
    def system(*args):
        return subprocess.run(
            ["systemctl", *args],
            capture_output=True,
            text=True,
            env={
                "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin",
                "LC_ALL": "C",
                "TZ": "UTC",
            },
            timeout=5,
        ).stdout.strip()

    timer = name + ".timer"
    fired = system("show", timer, "-p", "LastTriggerUSec", "--value")
    if not fired:
        fired = system("show", timer, "-p", "ActiveEnterTimestamp", "--value")
    try:
        last = datetime.strptime(fired, "%a %Y-%m-%d %H:%M:%S UTC").replace(tzinfo=UTC)
    except ValueError:
        return False
    return (
        system("is-enabled", timer) == "enabled"
        and system("is-active", timer) == "active"
        and system("show", name + ".service", "-p", "Result", "--value") == "success"
        and 0 <= (now - last).total_seconds() <= max_interval
    )


def first_due(start):
    candidate = start.replace(hour=16, minute=5, second=0, microsecond=0)
    if candidate <= start:
        candidate += timedelta(days=1)
    # First independent archive should be available within one hourly reconciler interval plus jitter.
    return candidate + timedelta(minutes=75)


def runway(start, count, role, now):
    return (
        now >= start
        and now < start + timedelta(days=25)
        and count < (1536 - 336 if role == "boys" else 32 - 7)
    )


def check(role, now):
    if socket.gethostname().split(".")[0] != HOSTS[role]:
        raise ValueError("Wrong native scheduler host")
    if role == "boys":
        sys.path.insert(0, "/opt/soyspray-boys-home-proof")
        from steady import LH, SOURCE, STREAM, TARGET, Api, complete, list_resources

        api = Api()
        job, cron, name = "seagate-home-src", "10,40 * * * *", "soyspray-boys-shadow"
        namespace, ticket, interval = "lh-home-boys-parallel", "qualification-window", 11 * 60
        volume = SOURCE
        points = list_resources(
            api, "Backup", LH, "soyspray.vip/stream=boys-parallel,backup-target=" + TARGET
        )
        count = len(points)
        shadow = api.get("PersistentVolumeClaim", "lh-home-boys-parallel-shadow", namespace)
        handle = "pvc-" + shadow["metadata"]["uid"]
        if shadow["spec"].get("volumeName") != handle:
            raise ValueError("Shadow identity differs")
        sources = []
        for b in points:
            tags = b.get("status", {}).get("labels", {})
            if (
                b.get("status", {}).get("state") != "Completed"
                or tags.get("soyspray-source-job") != job
            ):
                continue
            if (
                b["metadata"]["labels"].get("soyspray.vip/stream") != STREAM["soyspray.vip/stream"]
                or tags.get("soyspray-source") != volume
                or not complete(b, b["metadata"]["name"], handle)
            ):
                raise ValueError("Independent source identity differs")
            sources.append(stamp(tags["soyspray-source-time"]))
    else:
        sys.path.insert(0, "/opt/soyspray-durable-home-proof")
        from mosquitto import Api, C, history, status

        api = Api()
        job, cron, name = "seagate-mqtt-src", "5 16 * * *", "soyspray-mosquitto-home"
        volume, interval = C["source"], 71 * 60
        namespace, ticket = "lh-home-ds-" + volume[4:12], "mosquitto-daily-enrollment"
        count = len(history(api))
        latest = status(api)[
            "newest"
        ]  # requires the immutable application restore and filesystem receipts
        sources = [stamp(latest[0])] if latest else []
    window = api.get("ConfigMap", ticket, namespace)
    if not window or not window.get("immutable") or window["data"].get("source") != volume:
        raise ValueError("Qualification enrollment absent")
    start = stamp(window["metadata"]["creationTimestamp"])
    if sources and max(sources) > now:
        raise ValueError("Future source timestamp")
    if sources:
        lease(api, role, "source", max(sources))
    expected = api.request("GET", "/apis/batch/v1/namespaces/longhorn-system/cronjobs/" + job)
    source = api.get("Volume", volume, "longhorn-system")
    enrolled = (
        source
        and source["metadata"]["labels"].get("recurring-job-group.longhorn.io/" + job) == "enabled"
    )
    scheduled = (
        expected
        and not expected["spec"].get("suspend", False)
        and expected["spec"]["schedule"] == cron
    )
    lease(api, role, "observed", now)
    if enrolled and scheduled and native_timer(name, interval, now):
        lease(api, role, "scheduler", now)
    worker = api.request("GET", BASE + "/soyspray-home-" + role + "-retention-ready")
    maintained = bool(
        worker
        and worker["metadata"].get("labels", {}).get(LABEL) == role
        and 0 <= (now - stamp(worker["spec"]["renewTime"])).total_seconds() < 26 * 3600
        and count < (1536 if role == "boys" else 32)
    )
    room = maintained or runway(start, count, role, now)
    if room:
        lease(api, role, "runway", now)
    if role == "mqtt" and now >= first_due(start):
        lease(api, role, "due", now)
    print(
        json.dumps(
            {
                "stream": role,
                "independent_source": max(sources).isoformat() if sources else None,
                "count": count,
                "runway_week": room,
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=HOSTS)
    check(parser.parse_args().role, datetime.now(UTC))
