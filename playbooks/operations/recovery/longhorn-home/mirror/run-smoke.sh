#!/bin/bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P)
printf -v remote 'sudo -n /bin/bash -c %q' "$(cat "$here/node1-smoke.sh")"
tar -C "$here" -cf - bridge.py fixture.py |
    ssh -o BatchMode=yes -o ConnectTimeout=4 -o StrictHostKeyChecking=yes -o UpdateHostKeys=no \
        ubuntu@192.168.20.11 "$remote"
