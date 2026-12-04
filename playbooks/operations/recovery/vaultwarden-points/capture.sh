set -eu
umask 077
ulimit -c 0
test "$(id -u)" = 1000
test "$(stat -f -c '%T' /dev/shm)" = tmpfs
test -d /data && test ! -L /data && test -f /data/db.sqlite3 && test ! -L /data/db.sqlite3
# Originals are read only. All operator-created paths stay inside this newly allocated tmpfs subtree.
tmp=$(mktemp -d /dev/shm/soyspray-vw-XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
ulimit -f 49152
mkdir -m 700 "$tmp/conf" "$tmp/sql"
cd /data
inventory() {
    find . -xdev \( -path './lost+found' -o -path './db.sqlite3' -o -path './db.sqlite3-wal' -o -path './db.sqlite3-shm' -o -path './db.sqlite3-journal' \) -prune -o -mindepth 1 -printf '%p\t%y\t%D\t%i\t%s\t%T@\t%C@\0' > "$tmp/stats"
    LC_ALL=C sort -z "$tmp/stats"
}
# A failed traversal must not turn a partial inventory into a valid archive.
check_tree() {
    find . -xdev \( -path './lost+found' -o -path './db.sqlite3' -o -path './db.sqlite3-wal' -o -path './db.sqlite3-shm' -o -path './db.sqlite3-journal' \) -prune -o -mindepth 1 -print0 > "$tmp/list"
    test "$(wc -c < "$tmp/list")" -lt 65536
}
inventory > "$tmp/before"
check_tree
test "$(wc -c < "$tmp/before")" -lt 262144
ln -s /data/db.sqlite3 "$tmp/db.sqlite3"
for suffix in wal shm; do
    if test -e "/data/db.sqlite3-$suffix"; then
        test ! -L "/data/db.sqlite3-$suffix"
        ln -s "/data/db.sqlite3-$suffix" "$tmp/db.sqlite3-$suffix"
    fi
done
# Vaultwarden 1.37.2 opens DATABASE_URL with mode=ro and VACUUM INTO beside that URL.
DATA_FOLDER="$tmp/conf" CONFIG_FILE="$tmp/conf/empty.json" DATABASE_URL="$tmp/db.sqlite3" /vaultwarden backup >/dev/null 2>&1
set -- "$tmp"/db_*.sqlite3
test "$#" -eq 1 && test -f "$1" && test ! -L "$1"
mv -- "$1" "$tmp/sql/db.sqlite3"
touch -d @0 "$tmp/sql/db.sqlite3"
LC_ALL=C sort -z "$tmp/list" > "$tmp/sorted"
tar --create --format=gnu --file="$tmp/archive.tar" --no-recursion --null --verbatim-files-from --files-from="$tmp/sorted"
tar --append --file="$tmp/archive.tar" -C "$tmp/sql" db.sqlite3
check_tree
LC_ALL=C sort -z "$tmp/list" > "$tmp/lastnames"
cmp -s "$tmp/sorted" "$tmp/lastnames"
inventory > "$tmp/after"
cmp -s "$tmp/before" "$tmp/after"
test "$(stat -c %s "$tmp/archive.tar")" -le 16777216
cat "$tmp/archive.tar"
