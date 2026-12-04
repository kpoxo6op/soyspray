set -eu
umask 077
export PATH=/usr/lib/postgresql/17/bin:$PATH
echo restore-stage=input >&2
cat >/scratch/dump.pg
echo restore-stage=initialize >&2
initdb --no-locale --encoding=UTF8 --auth-local=trust -U dispatch -D /scratch/db >/dev/null 2>&1
echo restore-stage=boot >&2
pg_ctl -D /scratch/db -l /scratch/pg.log -o "-c listen_addresses='' -c unix_socket_directories=/tmp -c shared_buffers=32MB" -w start >/dev/null 2>&1
trap 'pg_ctl -D /scratch/db -m fast -w stop >/dev/null 2>&1 || true' EXIT
echo restore-stage=create >&2
createdb -h /tmp -U dispatch dispatcharr
echo restore-stage=import >&2
pg_restore --exit-on-error --single-transaction -h /tmp -U dispatch -d dispatcharr /scratch/dump.pg >/dev/null 2>&1
echo restore-stage=integrity >&2
pg_amcheck -h /tmp -U dispatch -d dispatcharr --install-missing >/dev/null 2>&1
echo restore-stage=query >&2
psql -XAtq -U dispatch -h /tmp -d dispatcharr -v ON_ERROR_STOP=1 -c "SELECT count(DISTINCT c.id),count(DISTINCT s.id),count(DISTINCT a.id),count(*) FILTER (WHERE s.url ~* '^https?://') FROM public.dispatcharr_channels_channel c JOIN public.dispatcharr_channels_channelstream l ON l.channel_id=c.id JOIN public.dispatcharr_channels_stream s ON s.id=l.stream_id JOIN public.m3u_m3uaccount a ON a.id=s.m3u_account_id"
