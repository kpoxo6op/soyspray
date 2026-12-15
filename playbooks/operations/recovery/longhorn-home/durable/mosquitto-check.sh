#!/bin/sh
# The broker runs in a separate container; kubelet owns its lifecycle.
set -eu
umask 077
topic="soyspray-recovery-test/$(cat /proc/sys/kernel/random/uuid)"
client="home-$(cut -c1-12 /proc/sys/kernel/random/uuid)"
ready() {
    i=0
    until test ! -e /work/restart && mosquitto_pub -h 127.0.0.1 -t "$topic/ready" -m ok >/dev/null 2>&1; do
        i=$((i + 1)); test "$i" -lt 60; sleep 1
    done
}
ready
rc=0
mosquitto_sub -h 127.0.0.1 -t '#' -F '%r' -C 1 -W 2 >/work/flag 2>/dev/null || rc=$?
if test "$rc" -eq 0; then
    test "$(cat /work/flag)" = 1
    retained=true
else
    test "$rc" -eq 27
    retained=false
fi
rc=0
mosquitto_sub -V mqttv311 -h 127.0.0.1 -c -i "$client" -q 1 -t "$topic/queue" -W 2 >/dev/null 2>&1 || rc=$?
test "$rc" -eq 27
mosquitto_pub -h 127.0.0.1 -q 1 -t "$topic/queue" -m queued
mosquitto_pub -h 127.0.0.1 -q 1 -r -t "$topic/retained" -m kept
touch /work/restart
ready
test "$(mosquitto_sub -V mqttv311 -h 127.0.0.1 -c -i "$client" -q 1 -t "$topic/queue" -C 1 -W 5)" = queued
test "$(mosquitto_sub -h 127.0.0.1 -q 1 -t "$topic/retained" -C 1 -W 5)" = kept
printf '{"original_retained_observed":%s,"broker_restarted":true,"durable_session":true,"retained_after_restart":true}\n' "$retained" > /dev/termination-log
touch /work/done
