set -eu
test "$MYSQL_DATABASE" = booklore
# The application account stays inside its existing database pod.
export MYSQL_PWD="$MYSQL_PASSWORD"
query='SELECT COUNT(*),COALESCE(SUM(DATA_LENGTH+INDEX_LENGTH),0),COALESCE(SUM(TABLE_TYPE="BASE TABLE" AND ENGINE<>"InnoDB"),0) FROM information_schema.tables WHERE table_schema=DATABASE()'
shape() { mariadb --no-defaults --protocol=socket --batch --skip-column-names --user="$MYSQL_USER" --database="$MYSQL_DATABASE" --execute="$query"; }
before=$(shape)
set -- $before
test "$#" = 3 && test "$1" -gt 0 && test "$2" -lt 33554432 && test "$3" -eq 0
mariadb-dump --no-defaults --protocol=socket --user="$MYSQL_USER" --single-transaction --skip-lock-tables --quick --hex-blob --routines --triggers --events --skip-comments --skip-add-locks "$MYSQL_DATABASE"
after=$(shape)
set -- $after
test "$#" = 3 && test "$1" = "${before%%[[:space:]]*}" && test "$3" = 0
