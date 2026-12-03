#!/bin/bash
# Run only on the independent control-plane node through prepare.yml.
set -euo pipefail
umask 077
test "$(id -u)" = 0
test "$(hostname -s)" = node-1
root=/var/lib/soyspray-home-executor
install -d -m 0700 "$root"
test "$(stat -c '%F %u %a' "$root")" = 'directory 0 700'
export HOME="$root/home" UV_CACHE_DIR="$root/cache" UV_PYTHON_INSTALL_DIR="$root/python"
export ANSIBLE_COLLECTIONS_PATH="$root/collections"
install -d -m 0700 "$HOME" "$root/bin" "$ANSIBLE_COLLECTIONS_PATH"
export PATH="$root/bin:$PATH"
cd "$root"

if ! test -x bin/uv; then
    wheel=uv-0.9.11-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl
    curl --fail --silent --show-error --retry 2 -o "$wheel" "https://files.pythonhosted.org/packages/73/da/2597becbc0fcbb59608d38fda5db79969e76dedf5b072f0e8564c8f0628b/$wheel"
    echo "e97906ca1b90dac91c23af20e282e2e37c8eb80c3721898733928a295f2defda  $wheel" | sha256sum --check --status
    unzip -p "$wheel" 'uv-0.9.11.data/scripts/uv' > bin/uv.new
    test -s bin/uv.new
    chmod 0700 bin/uv.new
    mv bin/uv.new bin/uv
fi
if ! command -v make >/dev/null; then
    apt-get download make=4.3-4.1build1
    dpkg-deb --extract ./make_4.3-4.1build1_amd64.deb make-package
    install -m 0700 make-package/usr/bin/make bin/make
fi
if ! test -x bin/restic; then
    archive=restic_0.18.1_linux_amd64.bz2
    curl --fail --location --silent --show-error --retry 2 -o "$archive" "https://github.com/restic/restic/releases/download/v0.18.1/$archive"
    echo "680838f19d67151adba227e1570cdd8af12c19cf1735783ed1ba928bc41f363d  $archive" | sha256sum --check --status
    bzip2 -dc "$archive" > bin/restic.new
    chmod 0700 bin/restic.new
    mv bin/restic.new bin/restic
fi
uv python install 3.13.9
if ! test -x runtime/bin/python; then
    uv venv --python 3.13.9 runtime
fi
if [[ "${1:-}" = tools ]]; then exit 0; fi
revision="${1:-}"
[[ "$revision" =~ ^[a-f0-9]{40}$ ]] || exit 2
checkout="$root/releases/$revision"
install -d -m 0700 "$checkout"
if ! test -d "$checkout/.git"; then
    git -C "$checkout" init -q
    git -C "$checkout" remote add origin https://github.com/kpoxo6op/soyspray.git
    git -C "$checkout" config remote.origin.promisor true
    git -C "$checkout" config remote.origin.partialclonefilter blob:none
    git -C "$checkout" sparse-checkout set --no-cone '/Makefile' '/apps/common.mk' '/apps/immich/Makefile' '/apps/immich/recovery/' '/scripts/' '/playbooks/operations/recovery/' '/inventory/soycluster/hosts.yml' '/requirements-recovery.txt' '/requirements-ansible.yml'
fi
cd "$checkout"
test "$(git remote get-url origin)" = https://github.com/kpoxo6op/soyspray.git
git -c gc.auto=0 fetch -q --no-tags --filter=blob:none --depth=1 origin refs/heads/main:refs/remotes/origin/main
test "$(git rev-parse origin/main)" = "$revision"
git -c advice.detachedHead=false checkout -q --detach "$revision"
test -z "$(git status --porcelain --untracked-files=no)"
if ! test -e soyspray-venv; then ln -s "$root/runtime" soyspray-venv; fi
test "$(readlink -f soyspray-venv)" = "$root/runtime"
uv pip install -q --python soyspray-venv/bin/python -r requirements-recovery.txt
if ! test -f "$ANSIBLE_COLLECTIONS_PATH/ansible_collections/kubernetes/core/MANIFEST.json"; then
    soyspray-venv/bin/ansible-galaxy collection install -p "$ANSIBLE_COLLECTIONS_PATH" kubernetes.core:5.4.1
fi
PATH="$root/runtime/bin:$PATH" soyspray-venv/bin/python -m scripts.recovery_preflight --app immich
