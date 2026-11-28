#!/usr/bin/env bash
# Build a diskless guest from a matching Debian kernel/BTF and pinned upstream sources.
set -euo pipefail
lab=$(cd "$(dirname "$0")" && pwd)
out=${1:?specify a new build directory}
kernel="/boot/vmlinuz-$(uname -r)"
src="$out/src"
guest="$out/guest"
mkdir -p "$src" "$guest"/{bin,proc,sys,dev,run,lab,usr/bin}
cd "$src"
revision=9389c88db493ead23452df29b2c9be21594065ce
for path in bpf/ebpf_jev.bpf.c bpf/ebpf_jev_common.h src/warden.c ml/out/ebpf_jev_model.bin; do
    curl --fail --silent --show-error --location --retry 2 \
        "https://raw.githubusercontent.com/alesha-pro/llm.asm/$revision/05-ebpf-jev/$path" -o "${path##*/}"
done

# Extract Debian's build tools privately if the laptop only has their runtime libraries.
tool=$(command -v bpftool || true)
includes=()
if [[ -z "$tool" || ! -f /usr/include/bpf/bpf_helpers.h ]]; then
    mkdir debs
    (cd debs && apt-get download bpftool libbpf-dev)
    for package in debs/*.deb; do dpkg-deb -x "$package" deps; done
    tool="$src/deps/usr/sbin/bpftool"
    includes=(-I "$src/deps/usr/include")
fi
"$tool" btf dump file /sys/kernel/btf/vmlinux format c > vmlinux.h
compiler=$(command -v clang-19 || command -v clang)
"$compiler" -O2 -g -mcpu=v3 -target bpf -D__TARGET_ARCH_x86 -I . "${includes[@]}" \
    -c ebpf_jev.bpf.c -o guard.o
"$tool" gen skeleton guard.o name jev > jev.skel.h
gcc -O2 -I . "${includes[@]}" warden.c -o warden -l:libbpf.so.1 -l:libelf.so.1 -lz

copy_executable() {
    local executable=$1 destination=$2 dependency
    install -m 755 "$executable" "$guest/$destination"
    while read -r dependency; do
        cp -L --parents "$dependency" "$guest"
    done < <(ldd "$executable" | awk '/=> \// {print $3} /^[[:space:]]*\// {print $1}')
}
copy_executable "$src/warden" bin/warden
copy_executable /usr/bin/busybox bin/busybox
copy_executable /usr/bin/python3 usr/bin/python3
ln -s busybox "$guest/bin/sh"
stdlib=$(/usr/bin/python3 -S -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')
mkdir -p "$guest$stdlib/lib-dynload"
# These demo imports use CPython builtins and pure-Python standard modules on Debian 13.
cp -r "$stdlib"/*.py "$stdlib"/{collections,encodings,json,re} "$guest$stdlib/"
install -m 644 ebpf_jev_model.bin "$guest/lab/model.bin"
install -m 644 "$lab/lesson.py" "$guest/lab/lesson.py"
install -m 755 "$lab/init" "$guest/init"
echo 'CLOUDFLARE_API_TOKEN=DEMO-ONLY' > "$guest/lab/.env"
echo 'service=soyspray-status-demo' > "$guest/lab/status.conf"
(cd "$guest" && find . -print0 | cpio --null -o -H newc --quiet | gzip -1) > "$out/guest.gz"
cp "$kernel" "$out/linux"
