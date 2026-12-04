# Obsidian half-hourly logical recovery

Node-1 reads a stable, bounded CouchDB document export and compares it with an
independently restored daily Seagate base. Each UTC half-hour key contains the
documents added or changed since that base, removed document IDs, the base
object digest and the complete reconstructed inventory digest. Stable points
occupy a small immutable object. Each restore needs exactly one known daily
base and one half-hour object. The existing writer can conditionally put a
known key and the independent reader can get it. The existing encrypted
receiver, AWS Longhorn route, daily local base and older points remain active.

Use the normal inventory and the existing secondary executor release:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b \
  playbooks/operations/recovery/obsidian-points/rollout.yml -e ob_action=activate
```

Capture runs at minutes 02 and 32 UTC, with two bounded retry opportunities
per half-hour. The worker leaves the established daily base and audit windows
free. It uses the single executor lock, a six-minute deadline and a rolling ceiling of 1,536 registered half-hour points.
The [source and receiver workers](../home-retention/README.md#secondary-archives-and-barman)
rotate verified old points and preserve every referenced daily base. It preserves the receiver's floor, forecast daily bases
and room for later small points. Source export is bounded at 64 MiB per
successful interval and changed data at 8 MiB per point. Daily media/DB growth
can exhaust these allowances. The systemd receipt records actual export size
and point bytes after a new write. No cleanup or AWS fallback runs here.

An independent read reconstructs every point and checks document identity,
the full digest, note chunks and decoded attachments. The first point and the
17:18 UTC daily rotating audit also restore a real isolated CouchDB. The node-1
status command shows the conservative seven-day recovery-age test:

```sh
sudo /usr/bin/python3 -EsB /opt/soyspray-obsidian-points/points.py status
```

To restore a known UTC half-hour, use the existing secondary runtime cited by
`systemctl cat soyspray-obsidian-points-capture.service` with the same program
and `restore --slot YYYYMMDDHHMM`. A slot ends in 00 or 30. The exact object
locator survives loss of the executor receipt directory. Rebuild the existing
secondary escrow, trusted CA and digest-pinned CouchDB runtime before a
blank-host drill. The logical archive recovers current application documents.
CouchDB server configuration, admin identities, purged history and unrelated
databases require their separate recovery routes. A pre-existing missing note
chunk remains an explicit application-data gap in the report.
