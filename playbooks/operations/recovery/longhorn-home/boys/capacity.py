"""Bound the Boys qualification window using the existing node-exporter readings."""

from urllib.parse import urlencode

from pilot import LH, TARGET, path, require

LIMIT = 32 * 48
GIB = 1024**3
MIB = 1024**2
PROM = "/api/v1/namespaces/monitoring/services/http:kube-prometheus-stack-prometheus:http-web/proxy/api/v1/query?"
NODE = 'instance="192.168.20.10:9100"'
LANE = (
    NODE
    + ',mountpoint="/run/soyspray-seagate-longhorn/data",device="/dev/mapper/soyspray-seagate-longhorn",fstype="ext4"'
)
MEDIA = NODE + ',mountpoint="/srv/media",fstype="ext4"'


def count_points(api):
    count = 0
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
        count += sum(b["metadata"]["name"].startswith("backup-boys-local-") for b in page["items"])
        cursor = page["metadata"].get("continue")
        if not cursor:
            return count


def query(api, expression, allow_empty=False):
    resp = api.request("GET", PROM + urlencode({"query": expression}))
    require(resp and resp["status"] == "success", "Prometheus capacity query unavailable")
    values = resp["data"]["result"]
    if allow_empty and not values:
        return 0
    require(len(values) == 1, "Receiver metric is absent or ambiguous")
    return float(values[0]["value"][1])


def metric(api, kind, selector):
    key = "node_filesystem_" + kind + "_bytes{" + selector + "}"
    return query(api, f"{key} and (time() - timestamp({key}) < 180)")


def budget(count, free, total, media_free, media_total, hourly_growth):
    require(0 <= count < LIMIT, "32-day rehearsal limit reached; archives retained")
    require(14 * GIB < total <= 16 * GIB and 0 <= free <= total, "Unexpected 16 GiB receiver")
    require(
        0 <= media_free <= media_total and media_free >= media_total / 5 + 64 * GIB,
        "Seagate media must retain 20% free plus its 64 GiB growth allowance",
    )
    # Model at least one 2 MiB allocation per point or the largest observed one-hour loss.
    # A single full scratch volume plus 20% of the hard lane cap remains reserved.
    forecast = (LIMIT - count) * max(2 * MIB, hourly_growth / 2)
    require(
        free >= total / 5 + 256 * MIB + forecast,
        "Projected remaining Boys points exceed current receiver room",
    )
    return int(forecast)


def check(api):
    count = count_points(api)
    avail = "node_filesystem_avail_bytes{" + LANE + "}"
    peak = query(
        api, f"max_over_time((clamp_min(({avail} offset 1h) - {avail}, 0))[24h:30m])", True
    )
    forecast = budget(
        count,
        metric(api, "avail", LANE),
        metric(api, "size", LANE),
        metric(api, "avail", MEDIA),
        metric(api, "size", MEDIA),
        peak,
    )
    return {"existing_points": count, "projected_additional_bytes": forecast}
