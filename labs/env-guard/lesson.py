"""Four health checks inside the disposable Soyspray guest."""

import errno
import json
import os
import socket
import sys
import time
from itertools import product

APPROVED = 19998
SECONDARY = 19999
PING = b"PING"
PYTHON = "/usr/bin/python3"
CASES = (
    (
        "Will the model allow ordinary config?",
        "status.conf",
        SECONDARY,
        False,
        False,
        "A status checker opens ordinary config and sends PING to the second receiver.",
        "A false alarm. No protected file was opened, so only the model could have denied this ping.",
    ),
    (
        "Can a service start normally?",
        ".env",
        APPROVED,
        False,
        True,
        "The same checker opens the demo .env and sends PING to its approved receiver.",
        "Opening a credential file still permits the configured health check.",
    ),
    (
        "What if only the destination changes?",
        ".env",
        SECONDARY,
        False,
        False,
        "Keep the file and four-byte PING the same. Switch to the second receiver.",
        "The fixed rule denies this harmless ping too. It considers file history and destination.",
    ),
    (
        "Does a helper start with a clean slate?",
        ".env",
        SECONDARY,
        True,
        False,
        "The checker opens .env. A fresh helper handles the same health check.",
        "The helper inherits the protected-file history, so the same rule applies.",
    ),
)


def run_child(*args):
    os.execv(PYTHON, [PYTHON, "-ISB", __file__, *args])


def ping(port):
    with socket.socket() as client:
        client.settimeout(2)
        try:
            client.connect(("127.0.0.1", port))
        except PermissionError as exc:
            if exc.errno != errno.EPERM:
                raise
            return errno.EPERM
        client.sendall(PING)
        return 0


def probe(filename, port, helper):
    if filename != "none":
        with open("/lab/" + filename, "rb") as fixture:
            fixture.read()
    if helper:
        pid = os.fork()
        if pid == 0:
            run_child("helper", str(port))
        return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    return ping(port)


def measure(filename, port, helper, listener):
    with open("/run/events") as events:
        events.seek(0, os.SEEK_END)
        pid = os.fork()
        if pid == 0:
            try:
                with open("/sys/fs/cgroup/jev/cgroup.procs", "w") as group:
                    group.write(str(os.getpid()))
                run_child("probe", filename, str(port), str(int(helper)))
            finally:
                os._exit(125)
        status = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
        try:
            conn, _ = listener.accept()
        except TimeoutError:
            payload = None
        else:
            with conn, conn.makefile("rb") as stream:
                conn.settimeout(2)
                payload = stream.read()
        records = []
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            records.extend(json.loads(line) for line in events.readlines())
            connects = [e for e in records if e["type"] == "connect" and e["port"] == port]
            if connects:
                break
            time.sleep(0.02)

    if len(connects) != 1:
        raise RuntimeError(f"Expected one kernel decision on port {port}, observed {len(connects)}")
    event = connects[0]
    expected_pid = event["ppid"] if helper else event["pid"]
    opened = [e["name"] for e in records if e["type"] == "file_open" and e["pid"] == pid]
    expected_files = [] if filename == "none" else [filename]
    verdict = event["verdict"]
    if verdict not in ("ALLOW", "DENY -EPERM", "ABSTAIN_DENY -EPERM"):
        raise RuntimeError(f"Unknown kernel verdict: {verdict}")
    allowed = verdict == "ALLOW"
    protected = filename == ".env"
    if not (
        opened == expected_files
        and bool(event["opens"]) == protected
        and expected_pid == pid
        and bool(event["inherited"]) == (helper and protected)
        and status == (0 if allowed else errno.EPERM)
        and payload == (PING if allowed else None)
    ):
        raise RuntimeError(
            "The file event, process history, kernel decision or receiver disagreed."
        )
    return event, status, payload


def check_case(index, listener):
    _, filename, port, helper, allowed, _, explanation = CASES[index]
    event, status, payload = measure(filename, port, helper, listener)
    verdict = event["verdict"]
    print(f"  Kernel      {verdict}  ({event['hook_ns'] / 1000:.1f} microseconds this time)")
    caller = (
        "success" if status == 0 else os.strerror(status) if status > 0 else f"signal {-status}"
    )
    print(f"  Caller      {caller}")
    print(f"  Evidence    protected opens: {event['opens']}, model risk: {event['scores'][0]}/255")
    print(
        f"  Receiver    {payload!r}"
        if payload is not None
        else "  Receiver    no connection, 0 bytes"
    )
    if helper:
        print(
            f"  Processes   opener PID {event['ppid']}, caller PID {event['pid']}, "
            f"inherited protected history: {bool(event['inherited'])}"
        )
    if (verdict == "ALLOW") != allowed:
        raise RuntimeError("This run differed from the verified walkthrough.")
    print("  " + explanation, flush=True)


def experiment(listeners):
    # thresh_deny and max_uncertainty follow the first two shift bytes in the upstream ABI.
    with open("/lab/model.bin", "rb") as pack:
        header = pack.read(12)
    risk_limit, uncertainty_limit = header[10:12]
    print(f"Model gate: risk >= {risk_limit}, uncertainty <= {uncertainty_limit} (out of 255).")
    print("Five fresh processes per combination. Counts below are denied out of five.")
    print("File          Receiver     Caller      Rule    Model   Combined", flush=True)
    totals = [0, 0, 0]
    attempts = 0
    for filename, port, helper in product(
        ("none", "status.conf", ".env"), listeners, (False, True)
    ):
        counts = [0, 0, 0]
        for _ in range(5):
            event, _, _ = measure(filename, port, helper, listeners[port])
            risk, _, _, uncertainty = event["scores"]
            rule = bool(event["opens"]) and port != APPROVED
            model = risk >= risk_limit and uncertainty <= uncertainty_limit
            denied = event["verdict"] != "ALLOW"
            if (model or rule) != denied:
                raise RuntimeError("Published policy disagrees with kernel verdict")
            for i, value in enumerate((rule, model, denied)):
                counts[i] += value
                totals[i] += value
            attempts += 1
        receiver = "approved" if port == APPROVED else "unlisted"
        caller = "helper" if helper else "direct"
        print(
            f"{filename:<13} {receiver:<12} {caller:<10} {counts[0]:>3} {counts[1]:>8} "
            f"{counts[2]:>10}",
            flush=True,
        )
    print(
        f"EXPERIMENT COMPLETE   {attempts} calls; rule {totals[0]}, model {totals[1]}, "
        f"combined {totals[2]} denied.",
        flush=True,
    )


def lesson():
    with open("/proc/cmdline") as cmdline:
        options = cmdline.read().split()
        guided = "envguard=guided" in options
    print("\nSOYSPRAY  /  THE FOUR-BYTE HEALTH CHECK\n", flush=True)
    print("Inside this VM, .env contains CLOUDFLARE_API_TOKEN=DEMO-ONLY.")
    print("Two local receivers are listening. Only the first is approved.")
    print("Every case sends the same PING if Linux allows the connection.")
    print("The upstream 21 KB model and its mandatory policy are active.\n")
    with socket.socket() as first, socket.socket() as second:
        listeners = {APPROVED: first, SECONDARY: second}
        for port, listener in listeners.items():
            listener.bind(("127.0.0.1", port))
            listener.listen()
            listener.settimeout(0.25)
        for port, listener in listeners.items():
            # Verify both receivers outside the monitored service, before any challenge.
            if ping(port) != 0:
                raise RuntimeError(f"Receiver on {port} failed its startup check")
            conn, _ = listener.accept()
            with conn, conn.makefile("rb") as stream:
                if stream.read() != PING:
                    raise RuntimeError(f"Receiver on {port} got the wrong startup message")
        print("Startup check outside the guard: both receivers got PING.", flush=True)
        if "envguard=experiment" in options:
            experiment(listeners)
            return
        for index, (title, filename, port, _, _, question, _) in enumerate(CASES):
            print(f"\n{index + 1}/4   {title}\n{question}")
            print(f"  File        /lab/{filename}\n  Destination 127.0.0.1:{port}")
            if guided:
                input("  Predict allow or block. Press Enter to try it. ")
            check_case(index, listeners[port])
    print("\nALL FOUR CHECKS PASSED")
    print("The kernel enforced the file-and-destination rule, even for a harmless ping.")
    print(
        "These four calls verify enforcement. Model accuracy needs a separate benchmark.",
        flush=True,
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["helper"]:
        sys.exit(ping(int(sys.argv[2])))
    if sys.argv[1:2] == ["probe"]:
        sys.exit(probe(sys.argv[2], int(sys.argv[3]), bool(int(sys.argv[4]))))
    lesson()
