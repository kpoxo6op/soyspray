set -eu
umask 077
ulimit -c 0
test "$(id -u)" = 1001
test "$(stat -f -c %T /dev/shm)" = tmpfs
test -d /data && test ! -L /data
tmp=$(mktemp -d /dev/shm/soyspray-rd-XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
cd /data
inventory() {
    find . -xdev -mindepth 1 -path './lost+found' -prune -o -mindepth 1 -printf '%p\t%y\t%D\t%i\t%s\t%T@\t%C@\0' > "$tmp/stat"
    LC_ALL=C sort -z "$tmp/stat"
}
inventory > "$tmp/before"
test "$(wc -c < "$tmp/before")" -lt 32768
find . -xdev -mindepth 1 -path './lost+found' -prune -o -mindepth 1 -print0 > "$tmp/list"
find . -xdev -mindepth 1 -path './lost+found' -prune -o -type f -printf '%s\n' > "$tmp/sizes"
awk '{sum+=$1; n++} END{exit !(sum>0 && sum<=50331648 && n>=2 && n<=256)}' "$tmp/sizes"
LC_ALL=C sort -z "$tmp/list" > "$tmp/names"
tar --create --format=gnu --file=- --no-recursion --null --verbatim-files-from --files-from="$tmp/names"
inventory > "$tmp/after"
cmp -s "$tmp/before" "$tmp/after"
