"""Read-only identity and private policy check before enabling the existing socket."""

import importlib.util
import os
import subprocess
import sys

sys.path.insert(0, "/opt/soyspray-native-home")
spec = importlib.util.spec_from_file_location("native", "/opt/soyspray-native-home/native.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)
shared = native.load_common()
native.configure(shared, "obsidian")
shared.select_media()
source = subprocess.check_output(
    ["findmnt", "-nro", "SOURCE", "-M", "/srv/media"], text=True
).strip()
parent = subprocess.check_output(["lsblk", "-ndo", "PKNAME", source], text=True).strip()
serial = subprocess.check_output(["lsblk", "-ndo", "SERIAL", "/dev/" + parent], text=True).strip()
shared.need(len(sys.argv) == 2 and serial == sys.argv[1], "Physical serial mismatch")
os.chdir(shared.OWNED)
shared.check_image_file(shared.IMAGE)
shared.need(
    subprocess.check_output(["cryptsetup", "luksUUID", str(shared.IMAGE)], text=True).strip()
    == shared.expected_uuid(),
    "LUKS UUID mismatch",
)
shared.device_matches(shared.IMAGE)
shared.need(
    os.path.ismount(shared.DATA) and shared.DATA.stat().st_dev == shared.DM.stat().st_rdev,
    "Data mount mismatch",
)
for unit in ("storage", "s3", "verify"):
    subprocess.run(
        ["systemctl", "is-active", "--quiet", "soyspray-native-obsidian-" + unit + ".service"],
        check=True,
    )
pid = subprocess.check_output(
    ["systemctl", "show", "--value", "-p", "MainPID", "soyspray-native-obsidian-s3.service"],
    text=True,
).strip()
shared.need(pid.isdecimal() and int(pid) > 0, "Receiver process missing")
subprocess.run(
    [
        "nsenter",
        "-t",
        pid,
        "-n",
        "/usr/bin/python3",
        "/opt/soyspray-native-home/native.py",
        "private",
        "obsidian",
    ],
    check=True,
)
