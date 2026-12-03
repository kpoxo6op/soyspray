#!/bin/bash
set -euo pipefail
umask 077
[[ $# == 1 && $1 == --run-approved-three-anchors ]]
here=$(cd "$(dirname "$0")" && pwd -P)
exec systemd-run --user --scope --quiet --property=MemorySwapMax=0 \
    /home/boris/code/soyspray/soyspray-venv/bin/python3 -B "$here/issuer.py" "$@"
