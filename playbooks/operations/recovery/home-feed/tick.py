"""Periodic read-only measurement. Persist evidence on node-0 and publish aggregate status."""

import datetime as dt
import fcntl
import json
import os
import socket
import stat
import subprocess
import tempfile
import time
from pathlib import Path

STATE = Path("/var/lib/soyspray-home-feed")
CHECK = Path(__file__).with_name("check.py")
WEEK = 7 * 86400


def atomic(path, value, mode):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump(value, output, separators=(",", ":"))
            output.write("\n")
            output.flush()
            os.fchmod(output.fileno(), mode)
            os.fsync(output.fileno())
            os.replace(temporary, path)
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)


def saved(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}


def measure(mode, registration):
    args = ["/usr/bin/python3", "-I", "-B", str(CHECK), mode]
    if registration:
        args.extend(["--registration", registration])
    proc = subprocess.run(
        args, capture_output=True, text=True, timeout=180 if mode == "verify" else 100, check=False
    )
    data = json.loads(proc.stdout)
    if proc.returncode not in (0, 1) or not isinstance(data, dict) or not data.get("status"):
        raise ValueError("Measurement did not return a gate verdict")
    return data


def measure_space():
    response = subprocess.run(
        ["/usr/bin/python3", "-IB", str(Path(__file__).with_name("space.py"))],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    return json.loads(response.stdout)


def tick(directory, now, clock_ok, probe, space):
    state_file = directory / "state.json"
    report = {
        "updated_at": now,
        "clock_ok": clock_ok,
        "registered": False,
        "healthy": False,
        "week_ready": False,
    }
    try:
        state = saved(state_file)
        report["registered"] = bool(state.get("registration"))
        if not clock_ok or now < state.get("last_tick", 0):
            raise ValueError("Untrusted system clock")
        state["last_tick"] = now
        registration = state.get("registration", "")
        result = probe("recent" if registration else "register", registration)
        atomic(directory / "latest.json", result, 0o600)
        if not registration and result["status"] == "registered":
            registration = result["registration"]
            stamp = registration.split(",", 1)[0]
            baseline = int(
                dt.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
                .replace(tzinfo=dt.timezone.utc)
                .timestamp()
            )
            if not 0 <= now - baseline < 120:
                raise ValueError("Unexpected registration time")
            state.update(registration=registration, baseline=baseline)
        if registration:
            due = state["baseline"] + WEEK
            report.update(registered=True, baseline_at=state["baseline"], due_at=due)
            report["healthy"] = (
                result["status"] in ("registered", "interim")
                and result["coverage_complete"]
                and result["strict_under_one_hour"]
            )
            for field in (
                "max_recovery_age_upper_bound_seconds",
                "scheduled_slots_without_observed_success",
                "uncovered_checks",
            ):
                report[field] = result.get(field)
            final = saved(directory / "week.json")
            if not final and now >= state["baseline"] + 15 * 86400:
                final = {
                    "registration": registration,
                    "measured_at": now,
                    "result": {"status": "insufficient-evidence"},
                }
                atomic(directory / "week.json", final, 0o600)
            elif now >= due and not final and now >= state.get("next_week_attempt", 0):
                # Persist the retry deadline before querying. A killed process must not hammer Prometheus.
                state["next_week_attempt"] = now + 3600
                atomic(state_file, state, 0o600)
                checked = probe("verify", registration)
                atomic(directory / "last-week-attempt.json", checked, 0o600)
                if (
                    checked.get("elapsed_seconds") == WEEK
                    and checked.get("coverage_complete")
                    and (
                        checked["status"] == "passed-seven-days"
                        and checked.get("strict_under_one_hour")
                        or checked["status"] == "threshold-exceeded"
                        and not checked.get("strict_under_one_hour")
                    )
                ):
                    final = {"registration": registration, "measured_at": now, "result": checked}
                    atomic(directory / "week.json", final, 0o600)
            if final:
                if final["registration"] != registration:
                    raise ValueError("Weekly result belongs to another registration")
                report["window_passed"] = final["result"]["status"] == "passed-seven-days"
                report["week_ready"] = report["window_passed"] and report["healthy"]
            if now >= due and not report["week_ready"]:
                report["healthy"] = False
        elif result.get("reason") in ("home CronJob absent", "home CronJob suspended"):
            # The paired writer also controls the monitor CronJob's suspension in Git.
            state.pop("awaiting_since", None)
            report["waiting_for_promotion"] = True
        elif result.get("reason") == "no fresh completed scheduled home Job observed yet":
            state.setdefault("awaiting_since", now)
            report["healthy"] = now - state["awaiting_since"] < 3600
        # Capacity is a separate gate. A missing mount never falls back to the root filesystem.
        try:
            sizes = space()
            report["capacity"] = sizes
            report["capacity_verified"] = True
            report["space_ok"] = all(sizes[k]["reserve_ok"] for k in ("outer", "inner"))
            anchor = state.get("space_anchor")
            if anchor:
                report["space_delta_seconds"] = now - anchor["timestamp"]
                for key in ("outer", "inner"):
                    sizes[key]["used_delta_bytes"] = sizes[key]["used_bytes"] - anchor[key]
            if not anchor or now - anchor["timestamp"] >= 86400:
                state["space_anchor"] = {
                    "timestamp": now,
                    **{key: sizes[key]["used_bytes"] for key in ("outer", "inner")},
                }
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            report["capacity_verified"] = report["space_ok"] = False
        if not report["space_ok"]:
            report["healthy"] = report["week_ready"] = False
        atomic(state_file, state, 0o600)
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        report["healthy"] = False
    finally:
        atomic(directory / "published.json", report, 0o444)
    return report


def main():
    if os.geteuid() != 0 or socket.gethostname().split(".")[0] != "node-0":
        raise SystemExit("Use the node-0 systemd service")
    info = STATE.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o700:
        raise SystemExit("Unexpected state directory")
    os.umask(0o077)
    with (STATE / "tick.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            clock_ok = (
                subprocess.check_output(
                    ["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                    timeout=10,
                    text=True,
                ).strip()
                == "yes"
            )
        except (OSError, subprocess.SubprocessError):
            clock_ok = False
        report = tick(STATE, int(time.time()), clock_ok, measure, measure_space)
        print(json.dumps(report))
        return 0 if report["healthy"] or report.get("waiting_for_promotion") else 1


if __name__ == "__main__":
    raise SystemExit(main())
