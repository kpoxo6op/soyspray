#!/bin/bash
# Installs source and dependencies only on node-1. Ordinary timers never fetch code.
set -euo pipefail
umask 077
test "$(hostname -s)" = node-1
test "$(id -u)" = 0
revision=${1:?full delivered revision}
[[ "$revision" =~ ^[a-f0-9]{40}$ ]]
base=/var/lib/soyspray-secondary-steady
tools=/var/lib/soyspray-home-executor
install -d -o root -g root -m 0700 "$base" "$base/releases" "$base/home"
export HOME="$base/home" UV_CACHE_DIR="$base/cache" PYTHONDONTWRITEBYTECODE=1
export PATH="$tools/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
for binary in kubectl nerdctl restic uv make git; do command -v "$binary" >/dev/null; done
checkout="$base/releases/$revision"
install -d -o root -g root -m 0700 "$checkout"
if ! test -d "$checkout/.git"; then
    git -C "$checkout" init -q
    git -C "$checkout" remote add origin https://github.com/kpoxo6op/soyspray.git
    git -C "$checkout" config remote.origin.promisor true
    git -C "$checkout" config remote.origin.partialclonefilter blob:none
    git -C "$checkout" sparse-checkout set --no-cone '/Makefile' '/scripts/' '/apps/common.mk' '/apps/node-backup/' '/apps/obsidian-offsite-backup/' '/playbooks/operations/recovery/secondary-home/' '/playbooks/operations/recovery/secondary-steady/'
fi
cd "$checkout"
test "$(git remote get-url origin)" = https://github.com/kpoxo6op/soyspray.git
if ! git cat-file -e "$revision^{commit}" 2>/dev/null; then
    git -c gc.auto=0 fetch -q --no-tags --depth=1 --filter=blob:none origin "$revision"
fi
if ! git rev-parse --verify HEAD >/dev/null 2>&1; then git -c advice.detachedHead=false checkout -q --detach "$revision"; fi
test "$(git rev-parse HEAD)" = "$revision"
test -z "$(git status --porcelain --untracked-files=all)"
scope=playbooks/operations/recovery/secondary-steady
runtime="$base/runtimes/$revision"
if ! test -x "$runtime/bin/python"; then
    install -d -m 0700 "$base/runtimes"
    uv venv --python "$tools/runtime/bin/python" "$runtime"
fi
uv pip sync --only-binary :all: --python "$runtime/bin/python" "$scope/requirements.txt"
uv pip check --python "$runtime/bin/python"
"$runtime/bin/python" - <<'PY'
import botocore.session
import yaml
import boto3
assert 'IfNoneMatch' in botocore.session.get_session().get_service_model('s3').operation_model('PutObject').input_shape.members
PY
# Exercises root command routing with local source. No cluster or writer calls.
"$runtime/bin/python" - <<'PY'
from scripts.app_command import command
for app in ('node-backup', 'obsidian-offsite-backup'):
    assert 'restore-check' in command(app, 'restore-check', 'python3')
PY
for app in obsidian-offsite-backup node-backup; do
    make -ns -f "apps/$app/Makefile" PROFILE=home-pilot PYTHON="$runtime/bin/python" home-backup >/dev/null
done
printf 'Secondary executor prepared at revision %s\n' "$revision"
