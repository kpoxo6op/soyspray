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


def measure(mode, registration, *bounds):
    args = ["/usr/bin/python3", "-I", "-B", str(CHECK), mode]
    if registration:
        args.extend(["--registration", registration])
    if bounds:
        args.extend(["--bounds", *(str(b) for b in bounds)])
    proc = subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=180 if mode in ("verify", "confirm") else 100,
        check=False,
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


def epoch(stamp):
    return int(
        dt.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
        .replace(tzinfo=dt.timezone.utc)
        .timestamp()
    )


def register_result(state, result, now, *, retry=False):
    token = result["registration"]
    stamp, uid, generation, slot = token.split(",")
    baseline = epoch(stamp)
    if not uid or not generation.isdigit() or not 0 <= now - baseline < 120:
        raise ValueError("Unexpected registration identity or time")
    if retry:
        if token == state["registration"] or baseline <= state["baseline"]:
            raise ValueError("Fresh observation registration required")
        if int(slot) < state.get("generation_changed_at", 0):
            return False
        for key in (
            "confirmation",
            "reviewed_until",
            "next_week_attempt",
            "next_register_attempt",
            "generation_changed_at",
        ):
            state.pop(key, None)
        state["attempt"] = state.get("attempt", 1) + 1
    state.update(registration=token, baseline=baseline)
    return True


def sample_failure(state, measured, now):
    defect = measured.get("observed_defect")
    if not defect or measured.get("status") not in ("threshold-exceeded", "insufficient-evidence"):
        return
    a, b = epoch(measured["from_utc"]), epoch(measured["through_utc"])
    if state["baseline"] <= a <= defect["at"] <= b <= state["baseline"] + WEEK:
        state.setdefault(
            "confirmation", {"first": measured, "bounds": [a, b], "retry_at": now + 600}
        )


def catch_up(state, recent, now, probe):
    # A stopped or upgraded collector may have missed an entire recent-hour scan.
    # Inspect at most one historical hour per tick; only a full week can authorize readiness.
    if not recent.get("from_utc") or not recent.get("through_utc"):
        return
    start, end = epoch(recent["from_utc"]), epoch(recent["through_utc"])
    cursor = state.get("reviewed_until", state["baseline"])
    if cursor >= start:
        state["reviewed_until"] = max(cursor, end)
        return
    a = max(state["baseline"], cursor - 180)
    b = min(state["baseline"] + WEEK, start + 180, a + 3600)
    if b <= cursor:
        return
    prior = probe("confirm", state["registration"], a, b)
    if (
        prior.get("status") != "unverified"
        and prior.get("from_utc")
        and epoch(prior["from_utc"]) == a
        and epoch(prior["through_utc"]) == b
    ):
        sample_failure(state, prior, now)
        state["reviewed_until"] = b


def confirmed_failure(state, state_file, registration, now, probe):
    pending = state.get("confirmation")
    if not pending or now < pending["retry_at"]:
        return None
    # Successful queries are re-read on exactly the same fixed UTC interval.
    # Query transport failures cannot close an observation or create new credit.
    pending["retry_at"] = now + 3600
    atomic(state_file, state, 0o600)
    checked = probe("confirm", registration, *pending["bounds"])
    if checked["status"] == "unverified":
        return None
    if (
        checked.get("observed_defect") == pending["first"]["observed_defect"]
        and checked["status"] in ("threshold-exceeded", "insufficient-evidence")
        and [epoch(checked["from_utc"]), epoch(checked["through_utc"])] == pending["bounds"]
    ):
        return {
            "status": "confirmed-observation-failure",
            "first": pending["first"],
            "confirmation": checked,
        }
    # Late samples or a different observation can invalidate the original witness.
    state.pop("confirmation")
    sample_failure(state, checked, now)
    return None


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
            register_result(state, result, now)
            registration = state["registration"]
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
            attempt = state.get("attempt", 1)
            report["observation_attempt"] = attempt
            # Keep the original on-disk layout and evidence from older collectors.
            week_path = directory / ("week.json" if attempt == 1 else f"week-{attempt}.json")
            closed_path = directory / f"closed-window-{attempt}.json"
            final = saved(week_path)
            closed = saved(closed_path)
            if any(record and record["registration"] != registration for record in (final, closed)):
                raise ValueError("Weekly evidence belongs to another registration")
            verified_this_tick = False
            if not final and not closed and now >= state["baseline"] + 15 * 86400:
                final = {
                    "registration": registration,
                    "measured_at": now,
                    "result": {"status": "insufficient-evidence"},
                }
                atomic(week_path, final, 0o600)
            elif (
                now >= due and not final and not closed and now >= state.get("next_week_attempt", 0)
            ):
                state["next_week_attempt"] = now + 3600
                atomic(state_file, state, 0o600)
                verified_this_tick = True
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
                    atomic(week_path, final, 0o600)
                else:
                    sample_failure(state, checked, now)
            if final:
                report["window_passed"] = final["result"]["status"] == "passed-seven-days"
                report["week_ready"] = report["window_passed"] and report["healthy"]
            if now >= due and not report["week_ready"]:
                report["healthy"] = False
            changed = result.get("reason") == "CronJob UID/generation changed"
            if changed:
                state.setdefault("generation_changed_at", now)
            if not closed:
                cause = None
                if changed:
                    cause = {
                        "status": "controller-changed",
                        "previous_week": final.get("result"),
                        "observation": result,
                    }
                elif final and not report["window_passed"]:
                    cause = final["result"]
                elif not final:
                    sample_failure(state, result, now)
                    if not verified_this_tick:
                        if "confirmation" not in state and now < due:
                            catch_up(state, result, now, probe)
                        cause = confirmed_failure(state, state_file, registration, now, probe)
                if cause:
                    closed = {
                        "registration": registration,
                        "baseline": state["baseline"],
                        "closed_at": now,
                        "result": cause,
                    }
                    # tick.lock serializes saves; after fsync this path is never replaced.
                    atomic(closed_path, closed, 0o400)
            if closed:
                report.update(
                    week_ready=False,
                    healthy=False,
                    retry_pending=True,
                    last_closed_status=closed["result"]["status"],
                )
                current_hour = (
                    result.get("status") == "interim"
                    and result.get("coverage_complete")
                    and result.get("strict_under_one_hour")
                    and result.get("elapsed_seconds", 0) >= 3600
                )
                if (
                    now > closed["closed_at"]
                    and (current_hour or changed)
                    and now >= state.get("next_register_attempt", 0)
                ):
                    state["next_register_attempt"] = now + 300
                    atomic(state_file, state, 0o600)
                    fresh = probe("register", "")
                    if fresh.get("status") == "registered" and register_result(
                        state, fresh, now, retry=True
                    ):
                        report.update(
                            baseline_at=state["baseline"],
                            due_at=state["baseline"] + WEEK,
                            window_passed=False,
                            week_ready=False,
                            healthy=True,
                            retry_pending=False,
                            observation_attempt=state["attempt"],
                        )
                        for field in (
                            "max_recovery_age_upper_bound_seconds",
                            "scheduled_slots_without_observed_success",
                            "uncovered_checks",
                        ):
                            report[field] = fresh.get(field)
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
        report["healthy"] = report["week_ready"] = False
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
