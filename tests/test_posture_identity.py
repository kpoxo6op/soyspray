"""Exercise the two trusted ingress identities over the real archive HTTP boundary."""

import json
import threading
from http.client import HTTPConnection
from urllib.parse import quote

from apps.explain.app.posture import server


def test_archive_separates_ingress_identities_and_requires_matching_write_origin(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server, "CLIENT", tmp_path / "client.crt")
    gi = "gi.soyspray.vip"
    camera = "posture.soyspray.vip"
    signed_in = {"X-authentik-uid": "test"}
    certificate = "test certificate\nsecond line"
    verified = {"ssl-client-verify": "SUCCESS", "ssl-client-cert": quote(certificate)}
    with server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler) as http:
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()

        def request(host, identity, origin=None):
            conn = HTTPConnection(*http.server_address, timeout=3)
            headers = {"Host": host, **identity}
            body = None
            if origin:
                headers.update({"Origin": "https://" + origin, "X-Posture": "1"})
                body = b'{"parts":{},"kind":"Draft"}\n'
            conn.request("POST" if origin else "GET", "/posture/entries", body, headers)
            result = conn.getresponse()
            data = result.read()
            conn.close()
            return result.status, data

        try:
            assert request(camera, verified)[0] == 404
            server.CLIENT.write_text(certificate + "\n")
            assert request(camera, signed_in)[0] == 404
            assert request(gi, verified)[0] == 404
            assert request(gi, {})[0] == 404
            assert request(camera, {**verified, "ssl-client-verify": "NONE"})[0] == 404
            assert request(camera, {**verified, "ssl-client-cert": "other"})[0] == 404
            assert request(camera, verified, gi)[0] == 403
            assert request(gi, signed_in, camera)[0] == 403
            assert request(camera, verified, camera)[0] == 201
            assert request(gi, signed_in, gi)[0] == 201
            assert len(json.loads(request(gi, signed_in)[1])) == 2
            assert request(camera, verified) == request(gi, signed_in)
        finally:
            http.shutdown()
            thread.join()
