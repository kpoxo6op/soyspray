"""Bound the Boys qualification window using the existing node-exporter readings."""

import re
from urllib.parse import urlencode

from pilot import LH, TARGET, complete, matches, path, require

BOYS_SOURCE = "pvc-0283d8b0-df1b-4755-816b-55a629268beb"
POINT_GROWTH_SCOPE = "boys-native-v1"
LIMIT = 32 * 48
SAMPLE = 48
NAMESPACE = "lh-home-boys-parallel"
SHADOW = NAMESPACE + "-shadow"
GIB = 1024**3
MIB = 1024**2
PROM = "/api/v1/namespaces/monitoring/services/http:kube-prometheus-stack-prometheus:http-web/proxy/api/v1/query?"
NODE = 'instance="192.168.20.10:9100"'
LANE = (
    NODE
    + ',mountpoint="/run/soyspray-seagate-longhorn/data",device="/dev/mapper/soyspray-seagate-longhorn",fstype="ext4"'
)
MEDIA = NODE + ',mountpoint="/srv/media",fstype="ext4"'


def inventory(api):
    points = []
    seen = set()
    cursor = ""
    while True:
        params = {"limit": 250, "labelSelector": "backup-target=" + TARGET}
        if cursor:
            params["continue"] = cursor
        page = api.request(
            "GET",
            path("Backup", LH) + "?" + urlencode(params),
            accept="application/json;as=PartialObjectMetadataList;g=meta.k8s.io;v=v1",
        )
        require(
            page["kind"] == "PartialObjectMetadataList", "Native inventory must be metadata only"
        )
        # Re-imported Backup CRs may lack our original namespace labels.
        for item in page["items"]:
            m = item["metadata"]
            if not m["name"].startswith("backup-boys-local-"):
                continue
            require(
                re.fullmatch(r"backup-boys-local-[0-9a-f]{16}", m["name"]) and m["uid"] not in seen,
                "Invalid or duplicated Boys archive metadata",
            )
            seen.add(m["uid"])
            points.append(
                (m["creationTimestamp"], m["name"], m["uid"], m["labels"]["backup-volume"])
            )
        require(len(points) <= LIMIT, "Point inventory exceeds qualification limit")
        cursor = page["metadata"].get("continue")
        if not cursor:
            return sorted(points)


def peak_bytes(api, points):
    if not points:
        return 0, 0
    pvc = api.get("PersistentVolumeClaim", SHADOW, NAMESPACE)
    require(
        pvc
        and matches(
            {
                "metadata": {"labels": {"soyspray.vip/stream": "boys-parallel"}},
                "spec": {"storageClassName": SHADOW},
                "status": {"phase": "Bound"},
            },
            pvc,
        ),
        "Cannot identify the stable Boys shadow",
    )
    handle = "pvc-" + pvc["metadata"]["uid"]
    pv = api.get("PersistentVolume", handle)
    require(
        pvc["spec"]["volumeName"] == handle
        and pv
        and matches(
            {
                "claimRef": {"uid": pvc["metadata"]["uid"], "name": SHADOW, "namespace": NAMESPACE},
                "csi": {"driver": "driver.longhorn.io", "volumeHandle": handle},
            },
            pv["spec"],
        ),
        "Unexpected stable shadow binding",
    )
    shadow_points = [item for item in points if item[3] == handle]
    require(shadow_points, "Existing Boys archives cannot establish current shadow history")
    # Charge this shadow's first base materialization against the permanent whole-volume
    # reserve once. Later captures are the actual incremental observations.
    samples = shadow_points[1:][-SAMPLE:]
    peak = 0
    for _, name, uid, _ in samples:
        b = api.get("Backup", name, LH)
        require(
            b
            and b["metadata"]["uid"] == uid
            and complete(b, name, handle)
            and b["status"]["labels"].get("soyspray-source") == BOYS_SOURCE,
            "Require completed native Boys point on the bound local shadow",
        )
        status = b["status"]
        values = [status.get(k) for k in ("newlyUploadDataSize", "reUploadedDataSize")]
        require(
            all(isinstance(v, str) and v.isascii() and v.isdigit() for v in values),
            "Missing native Boys transfer accounting",
        )
        peak = max(peak, sum(int(v) for v in values))
    return peak, len(samples)


def query(api, expression):
    resp = api.request("GET", PROM + urlencode({"query": expression}))
    require(resp and resp["status"] == "success", "Prometheus capacity query unavailable")
    values = resp["data"]["result"]
    require(len(values) == 1, "Receiver metric is absent or ambiguous")
    return float(values[0]["value"][1])


def metric(api, kind, selector):
    key = "node_filesystem_" + kind + "_bytes{" + selector + "}"
    return query(api, f"{key} and (time() - timestamp({key}) < 180)")


def budget(count, free, total, media_free, media_total, peak):
    require(0 <= count < LIMIT, "32-day rehearsal limit reached; archives retained")
    require(14 * GIB < total <= 16 * GIB and 0 <= free <= total, "Unexpected 16 GiB receiver")
    require(
        0 <= media_free <= media_total and media_free >= media_total / 5 + 64 * GIB,
        "Seagate media must retain 20% free plus its 64 GiB growth allowance",
    )
    # Allocation/index overhead is an allowance, not observable via the backup CR.
    # Round native transfer bytes up to 1 MiB, then add another 1 MiB per capture.
    per_point = max(2 * MIB, ((peak + MIB - 1) // MIB + 1) * MIB)
    forecast = (LIMIT - count) * per_point
    require(
        free >= total / 5 + 256 * MIB + forecast,
        "Projected remaining Boys points exceed current receiver room",
    )
    return int(forecast)


def check(api):
    points = inventory(api)
    count = len(points)
    peak, samples = peak_bytes(api, points)
    forecast = budget(
        count,
        metric(api, "avail", LANE),
        metric(api, "size", LANE),
        metric(api, "avail", MEDIA),
        metric(api, "size", MEDIA),
        peak,
    )
    return {
        "growth_scope": POINT_GROWTH_SCOPE,
        "existing_points": count,
        "incremental_samples": samples,
        "peak_boys_transfer_bytes": peak,
        "projected_additional_bytes": forecast,
    }
