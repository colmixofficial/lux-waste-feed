import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from unittest import mock

import build
import extras
import server

DAY = (date.today() + timedelta(days=40)).isoformat()
CSV = ('\ufeff"Date";"Type de collecte";"Commune";"Localité";"Rue"\n'
       f'"{date.fromisoformat(DAY):%d/%m/%Y}";"Verre";"Bech";"Altrier";""\n').encode()


def docs(name):
    return build.documents([(DAY, "Verre", name, "", "Toutes les rues")], "2027-01-01T00:00:00Z")


class Parsing(unittest.TestCase):
    def test_document_shape(self):
        doc, = build.documents(build.parse(CSV), "now")
        self.assertEqual(doc, {
            "commune": "Bech", "slug": "bech", "updated": "now", "source": build.DATASET, "licence": "CC0",
            "types": ["Verre"], "zones": [{"place": "Altrier", "streets": ["Toutes les rues"], "dates": [[DAY, [0]]]}]})

    def test_rosport_utc_midnight_is_the_next_day(self):
        raw = json.dumps([
            {"title": "Papier et Verre", "state": "Active",
             "calendar": {"dates": ["2027-01-12T23:00:00.000Z", "2027-07-13T22:00:00.000Z", "2027-08-04"]}},
            {"title": "Centre de ressources mobile Echternach", "state": "Active",
             "calendar": {"dates": ["2027-01-15T23:00:00.000Z"]}}]).encode()
        with mock.patch.object(extras, "download", return_value=raw):
            self.assertEqual([d for d, _ in extras.rosport()], ["2027-01-13", "2027-07-14", "2027-08-04"])
        self.assertEqual([r[1] for r in extras.rows("X", [(DAY, "Papier et Verre")])], ["Papier/Carton", "Verre"])

    def test_strassen_calendar(self):
        raw = b"BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20270105\r\nSUMMARY:Verre\r\nEND:VEVENT\r\n"
        with mock.patch.object(extras, "download", return_value=raw):
            self.assertEqual(list(extras.strassen()), [("2027-01-05", "Verre")])

    def test_sica_skips_disabled(self):
        e = {"date": "2027-01-04 08:00:00", "status": "CONFIRMED", "isDisabled": False,
             "pickup_type": {"name": {"fr": "Verre"}}}
        raw = json.dumps([e, {**e, "isDisabled": True}]).encode()
        with mock.patch.object(extras, "download", return_value=raw):
            self.assertEqual(list(extras.sica("Kehlen")), [("2027-01-04", "Verre")])


class Refresh(unittest.TestCase):
    def test_failed_source_keeps_last_good_data(self):
        cache = {"national": {"at": 1, "docs": docs("Bech")}}
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(server, "CACHE", os.path.join(d, "feed.json")), \
                mock.patch.object(server, "national", side_effect=OSError("down")), \
                mock.patch.object(server, "extra", side_effect=lambda c, now: docs(c)), \
                mock.patch("sys.stderr"):
            self.assertEqual(server.refresh(cache), ["national"])
            self.assertEqual(server.load(), cache)
        self.assertIn("/waste/bech.json", server.snapshot(cache))
        state = server.health(cache)
        self.assertFalse(state["ok"])
        self.assertEqual(state["stale"], ["national"])
        self.assertGreater(state["age_seconds"], server.MAX_AGE)


class Http(unittest.TestCase):
    def setUp(self):
        server.State.cache = {"national": {"at": 1, "docs": docs("Bech")}}
        server.State.pages = server.snapshot(server.State.cache)
        server.Handler.limiter = server.Limiter()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def call(self, path, method="GET", ip="1.1.1.1"):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}{path}", method=method,
                                     data=b"x" if method == "POST" else None, headers={"X-Forwarded-For": ip})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.headers, e.read()

    def test_known_municipality(self):
        code, headers, body = self.call("/waste/bech.json")
        self.assertEqual((code, json.loads(body)["slug"]), (200, "bech"))
        self.assertEqual(headers["Cache-Control"], "public, max-age=3600")
        self.assertEqual(headers["Access-Control-Allow-Origin"], "*")
        self.assertIsNone(headers["Set-Cookie"])
        self.assertEqual(self.call("/waste/bech.json", "HEAD")[2], b"")

    def test_unknown_paths(self):
        for path in ("/waste/nowhere.json", "/waste/../server.py", "/waste/%2e%2e/server.py", "/", "/waste/"):
            code, _, body = self.call(path)
            self.assertEqual((code, json.loads(body)), (404, {"error": "not found"}))

    def test_post_is_405(self):
        self.assertEqual(self.call("/waste/bech.json", "POST")[0], 405)

    def test_rate_limit_is_per_client(self):
        codes = [self.call("/waste/bech.json")[0] for _ in range(server.PER_MINUTE + 1)]
        # a minute boundary during the loop would reset the window
        self.assertIn(codes[-1], (429, 200) if server.time.time() % 60 < 5 else (429,))
        self.assertEqual(self.call("/waste/bech.json", ip="2.2.2.2")[0], 200)


if __name__ == "__main__":
    unittest.main()
