import gzip
import struct
from unittest.mock import Mock, patch

import offline as o
import pytest


def catalog():
    return (
        {
            "begin_wal": o.PREFIX + "C0",
            "end_wal": o.PREFIX + "C1",
            "begin_xlog": "76/C00A48A8",
            "end_xlog": "76/C103C638",
        },
        {
            "begin_wal": o.WAL,
            "end_wal": o.PREFIX + "E4",
            "begin_xlog": "76/E30813F0",
            "end_xlog": "76/E4000000",
        },
    )


def test_closed_local_interval():
    early, late = catalog()
    rows = o.segment_range(early, late)
    assert len(rows) == 36 and rows[-1] == o.WAL and o.PREFIX + "E4" not in rows
    with pytest.raises(RuntimeError):
        o.segment_range(early, {**late, "end_wal": o.WAL})
    with pytest.raises(RuntimeError):
        o.segment_range(early, {**late, "begin_xlog": "75/E30813F0"})


def artificial_wal():
    raw = bytearray(o.SEG)
    start, _ = o.p.wal_bounds(o.WAL, o.SEG)
    system = o.p.SOURCES[o.SOURCE][2]
    struct.pack_into("<HHIQI4xQII", raw, 0, 0xD116, 6, o.TLI, start, 0, int(system), o.SEG, 8192)
    offset = o.p.lsn_number(o.STOP) - start
    struct.pack_into("<IIQBB2x", raw, offset, 24, 0, start + offset - 48, 64, 0)
    struct.pack_into("<I", raw, offset + 20, o.crc32c(raw[offset : offset + 20]))
    return raw, offset, system


def test_crc_and_native_terminal_switch():
    assert o.crc32c(b"123456789") == 0xE3069283
    raw, at, system = artificial_wal()
    packed = gzip.compress(raw, compresslevel=1)
    assert o.sealed_switch(packed, system)[1] == o.STOP
    with pytest.raises(RuntimeError):
        o.sealed_switch(packed, str(int(system) + 1))
    raw[at + 20] ^= 1
    with pytest.raises(RuntimeError):
        o.sealed_switch(gzip.compress(raw, compresslevel=1), system)
    with pytest.raises((EOFError, OSError)):
        o.sealed_switch(packed[:-4], system)


def test_missing_or_replaced_base_member_is_rejected():
    x = o.Offline("a" * 32)
    pre = f"archive/{o.SERVER}/base/{o.BASE}/"

    def xml(names):
        return (
            "<ListBucketResult><IsTruncated>false</IsTruncated>"
            + "".join(
                "<Contents><Key>" + pre + k + "</Key><Size>12</Size></Contents>" for k in names
            )
            + "</ListBucketResult>"
        )

    for names, ok in [
        (("backup.info", "data.tar.gz"), True),
        (("backup.info", "wrong"), False),
        (("backup.info",), False),
    ]:
        with patch("pilot.signed_request", return_value=(xml(names), "200")):
            if ok:
                o.native_base_inventory(x, ("reader", "ca"), {"bytes": 24, "objects": 2})
            else:
                with pytest.raises(RuntimeError):
                    o.native_base_inventory(x, ("reader", "ca"), {"bytes": 24, "objects": 2})


def test_production_resource_creation_rejected_before_api():
    x = o.Offline("a" * 32)
    with patch("pilot.kube") as k, pytest.raises(RuntimeError):
        x.create(o.p.PG, "Cluster", x.ns, x.src, {})
    k.assert_not_called()


def test_readiness_has_no_source_sql_or_cloud_fallback():
    x = o.Offline("b" * 32)
    early, late = catalog()
    raw, _, system = artificial_wal()
    assert system == x.system
    packed = gzip.compress(raw, compresslevel=1)
    operations = []

    def req(_reader, _ca, endpoint, path, *args, **kw):
        assert endpoint == x.endpoint
        operations.append((path, args))
        if path.endswith("history.gz"):
            return gzip.compress(b"1\t0/1000\tancestor\n"), "200"
        if args == ("--head",):
            return "", "200"
        assert path.endswith(o.WAL + ".gz") and kw["binary"]
        return packed, "200"

    x.archive_signing = Mock(return_value=(("a", "b", "c"), "ca"))
    with (
        patch.object(o, "control", return_value=({"restore_bytes": 1024}, {})),
        patch.object(o, "native_base_inventory"),
        patch.object(o, "metadata", side_effect=[{**early, "cluster_size": "1024"}, late]),
        patch("pilot.sql", side_effect=AssertionError("no source sql")),
        patch("pilot.signed_request", side_effect=req),
    ):
        _raw, target, digest, refetch = o.archive(x)
        assert target == o.STOP and refetch()[2] == digest
    x.archive_signing.assert_called_once_with("reader")
    assert sum(args == ("--head",) for _, args in operations) == 36
    assert not any("00E4.gz" in key for key, _ in operations)


def test_foreign_scratch_preserved():
    x = o.Offline("a" * 32)
    x.owned = {"cluster.postgresql.cnpg.io": "ours"}
    with (
        patch.object(o, "namespace"),
        patch("pilot.get", return_value={"metadata": {"uid": "different", "labels": x.labels}}),
        patch.object(x, "teardown") as teardown,
        pytest.raises(RuntimeError),
    ):
        x.cleanup_owned()
    teardown.assert_not_called()
