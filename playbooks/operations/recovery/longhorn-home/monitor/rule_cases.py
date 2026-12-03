"""Generate a two-file public fixture for the deployed Prometheus version's promtool."""

import io
import sys
import tarfile
from pathlib import Path

import yaml

SOURCE = Path(__file__).resolve().parents[5] / "apps/prometheus/config/alerts/home-feed.yaml"
rules = yaml.safe_load(SOURCE.read_text())["spec"]
selected = next(g for g in rules["groups"] if g["name"] == "longhorn-home-qualification")
by_name = {r["alert"]: r for r in selected["rules"]}


def series(lease, values):
    labels = f'job="kube-state-metrics",namespace="monitoring",lease="soyspray-home-{lease}"'
    return {"series": f"kube_lease_renew_time{{{labels}}}", "values": values}


def expected(name, when, labels=None):
    sample = by_name[name]
    return {
        "eval_time": when,
        "alertname": name,
        "exp_alerts": []
        if labels is None
        else [
            {"exp_labels": {**sample["labels"], **labels}, "exp_annotations": sample["annotations"]}
        ],
    }


live = "0+60x70"
stalled = "0+0x70"
base = [
    series(f"{role}-{key}", stalled if role == "boys" and key in ("scheduler", "runway") else live)
    for role in ("boys", "mqtt")
    for key in ("observed", "scheduler", "runway")
]
base.append(series("boys-source", stalled))
cases = {
    "rule_files": ["rules.yaml"],
    "evaluation_interval": "1m",
    "tests": [
        {
            "interval": "1m",
            "input_series": base,
            "alert_rule_test": [
                expected("BoysHomeRecoveryPointStale", "59m"),
                expected("BoysHomeRecoveryPointGettingOld", "46m", {}),
                expected("BoysHomeRecoveryPointStale", "61m", {}),
                expected(
                    "LonghornHomeSchedulerUnhealthy",
                    "14m",
                    {"lease": "soyspray-home-boys-scheduler"},
                ),
                expected(
                    "LonghornHomeQualificationRunwayLow",
                    "17m",
                    {"lease": "soyspray-home-boys-runway"},
                ),
                expected("LonghornHomeObservationMissing", "30m"),
                expected("MosquittoHomeRecoveryPointStale", "61m"),
            ],
        },
        {
            "interval": "1m",
            "input_series": base + [series("mqtt-due", live)],
            "alert_rule_test": [
                expected(
                    "MosquittoHomeRecoveryPointStale",
                    "3m",
                    {
                        "job": "kube-state-metrics",
                        "namespace": "monitoring",
                        "lease": "soyspray-home-mqtt-source",
                    },
                )
            ],
        },
    ],
}


if __name__ == "__main__":
    with tarfile.open(mode="w|", fileobj=sys.stdout.buffer) as archive:
        for name, value in (("rules.yaml", {"groups": [selected]}), ("cases.yaml", cases)):
            data = yaml.safe_dump(value).encode()
            header = tarfile.TarInfo(name)
            header.size = len(data)
            archive.addfile(header, io.BytesIO(data))
