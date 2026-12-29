"""List ownership exceptions in the rendered, version-controlled exercise inventory."""

import argparse
import datetime
import json
import pathlib
import subprocess
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--live", action="store_true")
parser.add_argument("--as-of", type=datetime.date.fromisoformat, default=datetime.date.today())
args = parser.parse_args()
folder = pathlib.Path(__file__).parent
if args.live:
    data = subprocess.check_output(
        [
            "kubectl",
            "get",
            "ns,deployments.apps",
            "-A",
            "-l",
            "soyspray.vip/exercise=ownership",
            "-o",
            "json",
        ]
    )
    resources = json.loads(data)["items"]
else:
    import yaml

    data = subprocess.check_output(["kubectl", "kustomize", str(folder / "desired")])
    resources = list(yaml.safe_load_all(data))
issues = []
projects = {}
workloads = []
for resource in resources:
    meta = resource["metadata"]
    project = meta.get("namespace", meta["name"])
    labels = meta.get("labels", {})
    annotations = meta.get("annotations", {})
    owner = labels.get("soyspray.vip/owner")
    team = labels.get("soyspray.vip/team")
    expires = annotations.get("soyspray.vip/review-due", "")
    queue = annotations.get("soyspray.vip/review-queue")
    asset = f"{project}/{resource['kind']}/{meta['name']}"
    if resource["kind"] == "Namespace":
        projects[project] = owner, team
    else:
        workloads.append((project, owner, team, asset))
    try:
        due = datetime.date.fromisoformat(expires)
    except (ValueError, TypeError):
        due = datetime.date.min
    if not (owner and team and queue):
        issues.append(f"{asset}: owner, team or escalation queue missing")
    elif args.as_of > due:
        issues.append(f"{asset}: review overdue since {due}; queue: {queue}")
    print(asset, owner or "unassigned", team or "unassigned", expires or "no review date")
for project, owner, team, asset in workloads:
    if projects.get(project) != (owner, team):
        issues.append(f"{asset}: project contact differs from workload contact")
if not projects:
    issues.append("ownership inventory is empty")
for item in issues:
    print(item, file=sys.stderr)
sys.exit(bool(issues))
