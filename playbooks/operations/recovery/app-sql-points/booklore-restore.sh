set -eu
umask 077
echo restore-stage=input >&2
cat >/scratch/dump.sql
test -s /scratch/dump.sql
echo restore-stage=initialize >&2
mariadb-install-db --no-defaults --auth-root-authentication-method=normal --datadir=/scratch/db >/dev/null 2>&1
echo restore-stage=boot >&2
mariadbd --no-defaults --datadir=/scratch/db --socket=/tmp/sql.sock --pid-file=/tmp/sql.pid --skip-networking --skip-log-bin --innodb-use-native-aio=0 --innodb-buffer-pool-size=32M --tmpdir=/tmp >/dev/null 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true' EXIT
for i in $(seq 1 40); do mariadb-admin --no-defaults --socket=/tmp/sql.sock -uroot ping >/dev/null 2>&1 && break; kill -0 "$pid"; sleep 1; done
sql() { mariadb --no-defaults --socket=/tmp/sql.sock -uroot --batch --skip-column-names "$@"; }
echo restore-stage=create >&2
sql -e 'CREATE DATABASE booklore'
echo restore-stage=import >&2
sql booklore </scratch/dump.sql >/dev/null 2>&1
echo restore-stage=integrity >&2
mariadb-check --no-defaults --socket=/tmp/sql.sock -uroot booklore >/dev/null
echo restore-stage=query >&2
sql booklore -e 'SELECT (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()),(SELECT COUNT(*) FROM book),(SELECT COUNT(*) FROM book_metadata),(SELECT COUNT(*) FROM users),(SELECT COUNT(*) FROM library)'
