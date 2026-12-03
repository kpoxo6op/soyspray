import base64
import hashlib
import importlib.util
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / "pilot.py"
spec = importlib.util.spec_from_file_location("obsidian_home_pilot", path)
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)


def test_native_and_chunked_content_are_checked_from_the_restored_database():
    one, two = b"binary\x00", b"aa\xff"
    native = {
        "data": base64.b64encode(one).decode(),
        "content_type": "image/png",
        "digest": "md5-"
        + base64.b64encode(hashlib.md5(one, usedforsecurity=False).digest()).decode(),
    }
    expected = {
        "a": {"_id": "a", "_rev": "1-a", "_attachments": {"x/y": native}},
        "b": {
            "_id": "b",
            "_rev": "1-b",
            "type": "newnote",
            "size": len(one + two),
            "children": ["chunk", "embedded"],
            "eden": {"embedded": {"data": base64.b64encode(two).decode()}},
        },
        "chunk": {"_id": "chunk", "_rev": "1-c", "data": base64.b64encode(one).decode()},
    }
    restored = {
        **expected,
        "a": {
            "_id": "a",
            "_rev": "1-a",
            "_attachments": {"x/y": {"stub": True, "content_type": "image/png"}},
        },
    }
    report = pilot.verify(expected, restored, lambda k, n: one if (k, n) == ("a", "x/y") else None)
    assert report == {
        "documents": 3,
        "native_attachments": 1,
        "livesync_binaries": 1,
        "verified_attachment_bytes": len(one) * 2 + len(two),
        "attachment_verified": True,
    }
    with pytest.raises(pilot.PilotError, match="identical attachment bytes"):
        pilot.verify(expected, restored, lambda k, n: b"wrong")


def test_rejects_absent_attachment_bytes_and_broken_binary_chunks():
    with pytest.raises(pilot.PilotError, match="without its body"):
        pilot.native_data({"stub": True})
    with pytest.raises(pilot.PilotError, match="chunk missing"):
        pilot.binary_data({"size": 2, "children": ["nope"]}, {})
    ordinary = {"doc": {"_id": "doc", "_rev": "1-a"}}
    assert not pilot.verify(ordinary, ordinary, lambda *_: b"")["attachment_verified"]


def test_rejects_http_error_payload_conflicts_and_partial_page():
    for payload in (
        {"error": "unauthorized"},
        {"total_rows": 2, "offset": 0, "rows": []},
        {
            "total_rows": 1,
            "offset": 0,
            "rows": [{"id": "a", "doc": {"_id": "a", "_rev": "1-a", "_conflicts": ["x"]}}],
        },
    ):
        with pytest.raises(pilot.PilotError):
            pilot.docs(payload)


@pytest.mark.parametrize(
    "changed", [{"update_seq": "y"}, {"purge_seq": "p2"}, {"doc_del_count": 2}, {"doc_count": 2}]
)
def test_changed_source_aborts_before_publication(changed):
    import json

    start = {"update_seq": "x", "purge_seq": "p", "doc_count": 1, "doc_del_count": 0}
    replies = iter([start, {"total_rows": 1}, {**start, **changed}])
    with pytest.raises(pilot.PilotError, match="changed during the export"):
        pilot.stable_export(lambda path: json.dumps(next(replies)).encode())


def test_opaque_query_token_differs_and_listing_must_cover_live_count():
    import json

    info = {"update_seq": "db-opaque", "purge_seq": "p", "doc_count": 1, "doc_del_count": 0}
    listing = {
        "update_seq": "query-opaque",
        "offset": 0,
        "total_rows": 1,
        "rows": [{"id": "a", "doc": {"_id": "a", "_rev": "1-a"}}],
    }

    def get(path):
        if path:
            assert "update=true" in path
        return json.dumps(listing if path else info).encode()

    assert json.loads(pilot.stable_export(get)) == listing
    listing["total_rows"] = 0
    with pytest.raises(pilot.PilotError, match="document count changed"):
        pilot.stable_export(get)
    del info["update_seq"]
    with pytest.raises(pilot.PilotError, match="Incomplete CouchDB"):
        pilot.stable_export(get)


def test_one_archived_revision_imports_and_serves_exact_attachment(monkeypatch):
    import json
    from contextlib import contextmanager

    content = b"bounded synthetic original\x00\xff"
    doc = {
        "_id": "book",
        "_rev": "2-safe",
        "data": "example",
        "_attachments": {
            "image.png": {"content_type": "image/png", "data": base64.b64encode(content).decode()}
        },
    }
    payload = json.dumps(
        {"offset": 0, "total_rows": 1, "rows": [{"id": "book", "doc": doc}]}
    ).encode()
    calls = []

    @contextmanager
    def isolated(config, run):
        def request(method, path, data=None):
            calls.append((method, path))
            if method == "PUT":
                return b'{"ok":true}'
            if method == "POST":
                assert json.loads(data) == {"new_edits": False, "docs": [doc]}
                return b"[]"
            if "_all_docs" in path:
                return payload
            assert path == "/secondary-home-pilot/book/image.png"
            return content

        yield request

    monkeypatch.setattr(pilot, "scratch_couch", isolated)
    assert pilot.restore(payload, {}, "test")["verified_attachment_bytes"] == len(content)
    assert len(calls) == 4


@pytest.mark.parametrize("preexisting", [True, False])
def test_insert_retry_verifies_exact_object_and_restore_without_a_second_write(
    monkeypatch, preexisting
):
    import io

    body = b"synthetic saved body"
    key = "pilot/test/obsidian-main.json"

    class Race(Exception):
        response = {"ResponseMetadata": {"HTTPStatusCode": 412}}

    class Client:
        puts = 0

        def put_object(self, **kwargs):
            assert kwargs["IfNoneMatch"] == "*"
            self.puts += 1
            raise Race()

        def get_object(self, **kwargs):
            if kwargs.get("Range"):
                assert kwargs == {"Bucket": pilot.BUCKET, "Key": key, "Range": "bytes=0-0"}
                if not preexisting:
                    missing = Exception("synthetic missing key")
                    missing.response = {
                        "ResponseMetadata": {"HTTPStatusCode": 404},
                        "Error": {"Code": "NoSuchKey"},
                    }
                    raise missing
                return {"Body": io.BytesIO(body[:1]), "ResponseMetadata": {"HTTPStatusCode": 206}}
            return {
                "Body": io.BytesIO(body),
                "ContentLength": len(body),
                "Metadata": {
                    "schema": "obsidian-home-v1",
                    "run": "test",
                    "source": "obsidian-main",
                    "sha256": hashlib.sha256(body).hexdigest(),
                },
            }

    client = Client()
    checked = []

    def restore(data, cfg, run):
        checked.append(data)
        return {"attachment_verified": True}

    monkeypatch.setattr(pilot, "restore", restore)
    assert pilot.publish(client, client, key, "test", body, {})["reused"]
    assert client.puts == (0 if preexisting else 1)
    assert checked == [body]
    with pytest.raises(pilot.PilotError, match="different content"):
        pilot.publish(client, client, key, "test", b"other body", {})
    assert checked == [body]


@pytest.mark.parametrize(
    "status,code", [(403, "AccessDenied"), (404, "NoSuchBucket"), (503, "SlowDown")]
)
def test_exact_key_probe_never_treats_access_or_receiver_failure_as_absence(status, code):
    class BackendFailure(Exception):
        response = {"ResponseMetadata": {"HTTPStatusCode": status}, "Error": {"Code": code}}

    class Reader:
        def get_object(self, **kwargs):
            assert kwargs["Range"] == "bytes=0-0"
            raise BackendFailure()

    class Writer:
        def put_object(self, **kwargs):
            pytest.fail("The writer ran without a verified absence result")

    with pytest.raises(BackendFailure):
        pilot.publish(Writer(), Reader(), "pilot/test/obsidian-main.json", "test", b"test", {})


@pytest.mark.parametrize("phase", ["create", "start"])
def test_uncertain_engine_response_cleans_only_labelled_identity(monkeypatch, phase):
    from subprocess import TimeoutExpired

    identity = "d" * 64
    registry = {}
    removed = []

    def engine(cmd, **kwargs):
        import json

        if "ps" in cmd:
            return (registry.get("name", "") + "\n").encode()
        if "inspect" in cmd:
            return json.dumps(
                [
                    {
                        "Id": identity,
                        "Name": registry["name"],
                        "Config": {
                            "Labels": {
                                "soyspray.vip/purpose": "obsidian-home-pilot",
                                "soyspray.vip/restore-owner": registry["owner"],
                            }
                        },
                        "State": {"Status": registry["state"]},
                    }
                ]
            ).encode()
        if "create" in cmd:
            registry.update(
                name=cmd[cmd.index("--name") + 1],
                owner=cmd[cmd.index("--label") + 1].partition("=")[2],
                state="created",
            )
            if phase == "create":
                raise TimeoutExpired("create", 1)
            return identity.encode()
        if "start" in cmd:
            assert cmd[-1] == identity
            registry["state"] = "running"
            raise TimeoutExpired("start", 1)
        if "stop" in cmd:
            assert cmd[-1] == identity
            registry["state"] = "exited"
            return b""
        if "rm" in cmd:
            assert cmd[-1] == identity
            removed.append(cmd[-1])
            registry.clear()
            return b""
        raise AssertionError(cmd)

    monkeypatch.setattr(pilot, "engine", engine)
    monkeypatch.setattr(pilot.time, "sleep", lambda *_: None)
    with pytest.raises(TimeoutExpired):
        with pilot.scratch_couch(
            {"couch_image": "docker.io/library/couchdb@sha256:" + "a" * 64}, "test"
        ):
            raise AssertionError("Uncertain create/start cannot authorize a restore")
    assert removed == [identity] and not registry
