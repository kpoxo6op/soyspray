# Inputs and intermediates live in the probe pod's memory-backed volume.
set -eu
umask 077
probe_input=$1
probe_work=$2
origin=$3
test -s "$probe_input"
read -r asset expected token < "$probe_input"
case "$asset" in ''|*[!0-9a-f-]*) exit 1 ;; esac
case "$expected" in ''|*[!0-9a-f]*) exit 1 ;; esac
case "$token" in ''|*[!0-9a-f-]*) exit 1 ;; esac
test "${#asset}" = 36
test "${#expected}" = 40

mkdir "$probe_work"
mkfifo "$probe_work/hash-in"
sha1sum < "$probe_work/hash-in" > "$probe_work/hash" &
hash_pid=$!
{
    if curl --silent --fail --noproxy '*' --max-time 240 --config - \
        --write-out '%{stderr}%{http_code}' 2>"$probe_work/http" <<CONF
url = "$origin/api/assets/$asset/original"
header = "x-api-key: $token"
CONF
    then
        echo 0 > "$probe_work/curl-status"
    else
        echo 1 > "$probe_work/curl-status"
    fi
} | tee "$probe_work/hash-in" | wc -c > "$probe_work/bytes"
wait "$hash_pid"
test "$(cat "$probe_work/curl-status")" = 0
test "$(cat "$probe_work/http")" = 200
read -r actual unused < "$probe_work/hash"
test "$actual" = "$expected"
bytes=$(tr -d '[:space:]' < "$probe_work/bytes")
test "$bytes" -gt 0
printf 'original_verified=true bytes=%s\n' "$bytes"
