#!/bin/sh
# Only the read-only restored claim and a bounded pod-local tmpfs are mounted.
set -eu
umask 077
test -f /source/mosquitto.db && test ! -L /source/mosquitto.db && test -s /source/mosquitto.db
test "$(wc -c </source/mosquitto.db)" -le 104857600
mkdir /work/broker
cp /source/mosquitto.db /work/broker/mosquitto.db
cmp /source/mosquitto.db /work/broker/mosquitto.db
printf '%s\n' 'listener 1883 127.0.0.1' 'allow_anonymous true' 'persistence true' 'persistence_location /work/broker/' 'persistence_file mosquitto.db' 'autosave_interval 0' 'log_dest stderr' > /work/test.conf
topic="soyspray-recovery-test/$(cat /proc/sys/kernel/random/uuid)"
client="home-$(cut -c1-12 /proc/sys/kernel/random/uuid)"
start() {
    mosquitto -c /work/test.conf >/work/broker.log 2>&1 &
    broker=$!
    i=0
    until mosquitto_pub -h 127.0.0.1 -t "$topic/ready" -m ok >/dev/null 2>&1; do
        kill -0 "$broker"
        i=$((i + 1)); test "$i" -lt 25; sleep 1
    done
    ! grep -Eiq 'error|corrupt|unsupported' /work/broker.log
}
stop() { kill -TERM "$broker"; wait "$broker"; broker=''; }
broker=''
trap 'if test -n "$broker"; then kill -TERM "$broker" 2>/dev/null || true; fi' EXIT
start
# Report only whether a retained message from the restored database was delivered.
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
stop
start
test "$(mosquitto_sub -V mqttv311 -h 127.0.0.1 -c -i "$client" -q 1 -t "$topic/queue" -C 1 -W 5)" = queued
test "$(mosquitto_sub -h 127.0.0.1 -q 1 -t "$topic/retained" -C 1 -W 5)" = kept
stop
printf '{"original_retained_observed":%s,"broker_restarted":true,"durable_session":true,"retained_after_restart":true}\n' "$retained" > /dev/termination-log
