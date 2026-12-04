set -eu
export PGCONNECT_TIMEOUT=3 PGOPTIONS='-c statement_timeout=90s -c lock_timeout=5s -c default_transaction_read_only=on'
q="SELECT pg_database_size(current_database()) FROM pg_database WHERE datname=current_database()"
bytes=$(psql --no-password -XAtq -U dispatch -d dispatcharr -c "$q")
test "$bytes" -gt 0 && test "$bytes" -lt 50331648
exec pg_dump --no-password --format=custom --compress=3 --lock-wait-timeout=5s -U dispatch -d dispatcharr
