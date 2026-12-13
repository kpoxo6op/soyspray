#!/bin/sh
set -eu
umask 077
 test ! -e /work/done || exit 0
if test ! -e /work/initialized; then
    test -f /source/mosquitto.db && test ! -L /source/mosquitto.db && test -s /source/mosquitto.db
    test "$(wc -c </source/mosquitto.db)" -le 104857600
    cp /source/mosquitto.db /work/mosquitto.db
    cmp /source/mosquitto.db /work/mosquitto.db
    printf '%s\n' 'listener 1883 127.0.0.1' 'allow_anonymous true' 'persistence true' 'persistence_location /var/lib/mosquitto/' 'persistence_file mosquitto.db' 'autosave_interval 0' 'log_dest stderr' > /etc/mosquitto/test.conf
    touch /work/initialized
fi
rm -f /work/restart
exec mosquitto -c /etc/mosquitto/test.conf
