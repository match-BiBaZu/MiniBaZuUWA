"""Test ADS sampling and the browser-to-source HTTP path without a PLC."""

from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from dashboard import AdsSource, Upstream, make_server, unavailable


class Source(AdsSource):
    def request(self, *command, net_id=None, port=None):
        if command[0] == "inventory":
            return json.dumps([{"net_id": "5.75.145.248.2.1", "terminals": [
                {"address": 1005, "vendor": 2, "product": 0x0C5C3052, "model": "EL3164", "state": 8, "link": 0},
                {"address": 1004, "vendor": 2, "product": 0x10063052, "model": "EL4102", "state": 8, "link": 0},
                {"address": 1006, "vendor": 2, "product": 0x07D43052, "model": "EL2004", "state": 8, "link": 0},
            ]}])
        if command[0] == "read":
            assert net_id == "5.75.145.248.2.1" and command[1] == "i16"
            if port == 1004:
                assert command[2] in ("@0xF302:0x40410001", "@0xF302:0x40810001")
                return "-12"
            assert port == 1005
            if command[2] == "@0xF302:0x60100011":
                raise RuntimeError("Unreadable channel")
            return "0"
        assert command == ("read-many", "bool", "GVL_IO.Output") and port == 301
        return "GVL_IO.Output\tfalse"


class FixedSource:
    def __init__(self, snapshot):
        self.snapshot = snapshot

    def status(self):
        return self.snapshot


@contextmanager
def serve(source, web=False):
    with make_server("127.0.0.1", 0, source, web) as server:
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


class DashboardTest(unittest.TestCase):
    def test_native_values_and_mapped_output_status(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "test.toml"
            path.write_text('''[ads]
host = "10.77.18.2"
local_net_id = "10.77.18.1.1.1"
net_id = "5.75.145.248.1.1"
[[signals]]
name = "Output 1"
terminal = 1006
port = 301
type = "bool"
location = "GVL_IO.Output"
''', encoding="utf-8")
            snapshot = Source("unused", path).sample()
        analog, output, digital = snapshot["masters"][0]["terminals"]
        self.assertEqual(snapshot["state"], "online")
        self.assertEqual([point["value"] for point in analog["signals"]], [0, None, 0, 0])
        self.assertEqual(analog["signals"][1]["error"], "Unreadable channel")
        self.assertEqual([point["value"] for point in output["signals"]], [-12, -12])
        self.assertIs(digital["signals"][0]["value"], False)

    def test_browser_relay_and_service_state(self):
        source = FixedSource({"state": "online", "sampled_at": "2026-12-08T01:01:01+00:00", "masters": []})
        with serve(source) as origin, serve(Upstream(origin + "/api/status"), web=True) as display:
            with urlopen(display, timeout=2) as page:
                self.assertIn(b"CX9020 I/O status", page.read())
            with urlopen(display + "/api/status", timeout=2) as response:
                self.assertEqual(json.load(response), source.snapshot)
            source.snapshot = unavailable("PLC offline")
            with self.assertRaises(HTTPError) as exception:
                urlopen(display + "/api/status", timeout=2)
            with exception.exception as response:
                self.assertEqual(response.code, 503)
                self.assertEqual(json.load(response)["message"], "PLC offline")
            with self.assertRaises(HTTPError) as exception:
                urlopen(Request(display + "/api/status", data=b"{}", method="POST"), timeout=2)
            self.assertEqual(exception.exception.code, 501)
            exception.exception.close()
        with serve(Upstream(origin + "/api/status"), web=True) as display:
            with self.assertRaises(HTTPError) as exception:
                urlopen(display + "/api/status", timeout=2)
            with exception.exception as response:
                self.assertEqual(response.code, 503)
                self.assertIn("ROSmini status source unavailable", json.load(response)["message"])


if __name__ == "__main__":
    unittest.main()
