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
from dashboard import AdsSource, STEPPER_MAX_VELOCITY, STEPPER_READY, STEPPER_REQUEST, STEPPER_SPEED
from dashboard import Upstream, make_server, unavailable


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
        if command == ("read-many", "bool", "GVL_STEPPER.bBothRunning"):
            raise RuntimeError("Stepper symbol not available in this runtime")
        assert command == ("read-many", "bool", "GVL_IO.Output") and port == 301
        return "GVL_IO.Output\tfalse"


class FixedSource:
    def __init__(self, snapshot):
        self.snapshot = snapshot

    def status(self):
        return self.snapshot


class OperatorSource(AdsSource):
    def __init__(self):
        self.ads_lock = threading.RLock()
        self.plc_port = 851
        self.outputs = {"GVL_IO.TestBool": {"type": "bool"}, "GVL_IO.TestRaw": {"type": "i16"}}
        self.values = {"GVL_IO.TestBool": "false", "GVL_IO.TestRaw": "0"}
        self.writes = []

    def request(self, *command, net_id=None, port=None):
        assert port == 851
        operation, kind, symbol, *arguments = command
        if operation == "write":
            argument, = arguments
            self.writes.append((kind, symbol, argument))
            self.values[symbol] = argument
            return "Output write acknowledged by ADS"
        assert operation == "read" and not arguments
        return self.values[symbol]


class StepperSource(OperatorSource):
    def __init__(self):
        super().__init__()
        self.values.update({symbol: "true" for symbol in STEPPER_READY})
        self.values.update({STEPPER_REQUEST: "false", STEPPER_MAX_VELOCITY: "1000", STEPPER_SPEED: "0"})
        self.speed_readback = None

    def request(self, *command, net_id=None, port=None):
        if command[0] == "read-many":
            assert port == 851
            return "\n".join(f"{symbol}\t{self.values[symbol]}" for symbol in command[2::2])
        if command == ("read", "f64", STEPPER_SPEED) and self.speed_readback is not None:
            return self.speed_readback
        return super().request(*command, net_id=net_id, port=port)


@contextmanager
def serve(source, web=False, writer=None, stepper_writer=None):
    with make_server("127.0.0.1", 0, source, web, writer, stepper_writer) as server:
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


class DashboardTest(unittest.TestCase):
    def test_shared_drive_command_is_local_and_checks_live_plc_feedback(self):
        fake = StepperSource()
        status = FixedSource({"state": "online", "masters": []})

        def post(server, payload, *, origin=None):
            return urlopen(Request(server + "/api/stepper", data=json.dumps(payload).encode(),
                                   headers={"Origin": origin or server, "Content-Type": "application/json"}),
                           timeout=2)

        start = {"action": "start", "rpm": 30, "reverse": False}
        with serve(status, web=True, stepper_writer=fake.command_stepper) as operator:
            with urlopen(operator + "/api/status", timeout=2) as response:
                self.assertIs(json.load(response)["stepper_control"], True)
            with serve(Upstream(operator + "/api/status"), web=True) as observer:
                with urlopen(observer + "/api/status", timeout=2) as response:
                    self.assertNotIn("stepper_control", json.load(response))
                with self.assertRaises(HTTPError) as denied:
                    post(observer, start)
                with denied.exception as response:
                    self.assertEqual(response.code, 405)
            with self.assertRaises(HTTPError) as denied:
                post(operator, start, origin="http://example.invalid")
            with denied.exception as response:
                self.assertEqual(response.code, 403)

            for patch in ({"rpm": 0}, {"rpm": 101}, {"rpm": True}, {"reverse": 1}, {"axis": 1}):
                with self.assertRaises(HTTPError) as rejected:
                    post(operator, start | patch)
                with rejected.exception as response:
                    self.assertEqual(response.code, 400)
            for symbol, value in ((STEPPER_REQUEST, "true"), (STEPPER_READY[1], "false"),
                                  (STEPPER_READY[2], "false"), (STEPPER_MAX_VELOCITY, "20")):
                old, fake.values[symbol] = fake.values[symbol], value
                with self.assertRaises(HTTPError) as conflict:
                    post(operator, start)
                with conflict.exception as response:
                    self.assertEqual(response.code, 409)
                fake.values[symbol] = old
            self.assertEqual(fake.writes, [])

            fake.speed_readback = "0"
            with self.assertRaises(HTTPError) as conflict:
                post(operator, start)
            with conflict.exception as response:
                self.assertEqual(response.code, 409)
            self.assertEqual(fake.writes, [("f64", STEPPER_SPEED, "30")])
            fake.speed_readback = None
            fake.writes.clear()

            for reverse, speed in ((False, "100"), (True, "-100")):
                with post(operator, start | {"rpm": 100, "reverse": reverse}) as response:
                    self.assertIs(json.load(response)["readback"], True)
                self.assertEqual(fake.writes[-2:], [("f64", STEPPER_SPEED, speed),
                                                   ("bool", STEPPER_REQUEST, "true")])
                fake.values[STEPPER_READY[1]] = "false"
                with post(operator, {"action": "stop"}) as response:
                    self.assertIs(json.load(response)["readback"], False)
                self.assertEqual(fake.writes[-1], ("bool", STEPPER_REQUEST, "false"))
                fake.values[STEPPER_READY[1]] = "true"

    def test_plant_overview_is_served_with_read_only_signal_defaults(self):
        source = FixedSource({"state": "online", "masters": []})
        with serve(source, web=True) as url:
            with urlopen(url, timeout=2) as response:
                self.assertIn(b'href="/overview"', response.read())
            with urlopen(url + "/overview", timeout=2) as response:
                self.assertIn(b"Valve commands", response.read())
            with urlopen(url + "/plant/signals.json", timeout=2) as response:
                config = json.load(response)
            self.assertEqual(config["motionSymbol"], "GVL_STEPPER.bBothRunning")
            self.assertEqual(config["motionStoppedSymbol"], "GVL_STEPPER.bBothStopped")
            self.assertTrue(all(sensor["symbol"] is None for sensor in config["sensors"].values()))
            with self.assertRaises(HTTPError) as exception:
                urlopen(Request(url + "/overview", data=b"{}", method="POST"), timeout=2)
            with exception.exception as response:
                self.assertEqual(response.code, 404)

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
            plc_path = Path(temp) / "plc.toml"
            plc_path.write_text('''[plc]
port = 301
outputs = [{symbol = "GVL_IO.Output", name = "Test output", type = "bool"}]
optional_inputs = [{symbol = "GVL_STEPPER.bBothRunning", name = "Both running", type = "bool"}]
''', encoding="utf-8")
            source = Source("unused", path, plc_path)
            snapshot = source.sample()
        analog, output, digital = snapshot["masters"][0]["terminals"]
        self.assertEqual(snapshot["state"], "online")
        self.assertEqual([point["value"] for point in analog["signals"]], [0, None, 0, 0])
        self.assertEqual(analog["signals"][1]["error"], "Unreadable channel")
        self.assertEqual([point["value"] for point in output["signals"]], [-12, -12])
        self.assertIs(digital["signals"][0]["value"], False)
        normal, optional = snapshot["plc_signals"]
        self.assertIs(normal["value"], False)
        self.assertIsNone(normal["error"])
        self.assertIsNone(optional["value"])
        self.assertIn("Stepper symbol", optional["error"])
        self.assertEqual(set(source.outputs), {"GVL_IO.Output"})

    def test_browser_relay_and_service_state(self):
        source = FixedSource({"state": "online", "sampled_at": "2026-12-08T01:01:01+00:00", "masters": []})
        with serve(source) as origin, serve(Upstream(origin + "/api/status"), web=True) as display:
            with urlopen(display, timeout=2) as page:
                self.assertIn(b"CX9020 I/O status", page.read())
            with urlopen(display + "/api/status", timeout=2) as response:
                self.assertEqual(json.load(response), {**source.snapshot, "operator": False})
            source.snapshot = unavailable("PLC offline")
            with self.assertRaises(HTTPError) as exception:
                urlopen(display + "/api/status", timeout=2)
            with exception.exception as response:
                self.assertEqual(response.code, 503)
                self.assertEqual(json.load(response)["message"], "PLC offline")
            with self.assertRaises(HTTPError) as exception:
                urlopen(Request(display + "/api/output", data=b"{}", method="POST"), timeout=2)
            self.assertEqual(exception.exception.code, 405)
            exception.exception.close()
        with serve(Upstream(origin + "/api/status"), web=True) as display:
            with self.assertRaises(HTTPError) as exception:
                urlopen(display + "/api/status", timeout=2)
            with exception.exception as response:
                self.assertEqual(response.code, 503)
                self.assertIn("ROSmini status source unavailable", json.load(response)["message"])

    def test_preferred_status_source_and_transport_fallback(self):
        normal = FixedSource({"state": "online", "sampled_at": "normal", "masters": []})
        preferred = FixedSource({"state": "online", "sampled_at": "preferred", "masters": []})
        with serve(normal) as origin, serve(preferred, writer=OperatorSource().write_output) as local:
            fallback = origin + "/api/status"
            relay = Upstream(fallback, local + "/api/status")
            with serve(relay, web=True) as display, urlopen(display + "/api/status", timeout=2) as response:
                self.assertEqual(json.load(response), {**preferred.snapshot, "operator": False})
            self.assertEqual(Upstream(fallback, local + "/missing").status(),
                             {**normal.snapshot, "operator": False})
            preferred.snapshot = unavailable("PLC offline")
            self.assertEqual(relay.status(), {**preferred.snapshot, "operator": True})

    def test_operator_view_writes_only_configured_symbols_from_its_origin(self):
        fake = OperatorSource()
        status = FixedSource({"state": "online", "masters": []})
        with self.assertRaisesRegex(ValueError, "loopback"):
            make_server("0.0.0.0", 0, status, True, fake.write_output)
        with serve(status, web=True, writer=fake.write_output) as operator:
            with urlopen(operator, timeout=2) as response:
                self.assertEqual(response.headers["X-Frame-Options"], "DENY")
            with urlopen(operator + "/api/status", timeout=2) as response:
                self.assertTrue(json.load(response)["operator"])

            def post_request(payload, origin=operator, headers=None):
                return urlopen(Request(operator + "/api/output", method="POST",
                                       data=json.dumps(payload).encode(),
                                       headers={"Origin": origin, "Content-Type": "application/json",
                                                **(headers or {})}), timeout=2)

            for symbol, value, options, code in (
                ("GVL_IO.TestBool", True, {"origin": "http://example.invalid"}, 403),
                ("GVL_IO.TestBool", True, {"headers": {"Host": "example.invalid"}}, 403),
                ("GVL_IO.TestBool", True, {"headers": {"Content-Type": "text/plain"}}, 415),
                ("GVL_IO.UnlistedInput", True, {}, 404),
                ("GVL_IO.TestBool", 1, {}, 400),
                ("GVL_IO.TestRaw", 32768, {}, 400),
            ):
                with self.assertRaises(HTTPError) as error:
                    post_request({"symbol": symbol, "value": value}, **options)
                self.assertEqual(error.exception.code, code)
                error.exception.close()
            self.assertFalse(fake.writes)
            with post_request({"symbol": "GVL_IO.TestBool", "value": True}) as response:
                self.assertEqual(json.load(response), {"readback": True, "readback_error": None})
            with post_request({"symbol": "GVL_IO.TestRaw", "value": -17}) as response:
                self.assertEqual(json.load(response), {"readback": -17, "readback_error": None})
            self.assertEqual(fake.writes, [("bool", "GVL_IO.TestBool", "true"),
                                          ("i16", "GVL_IO.TestRaw", "-17")])

            toggle = {"symbol": "GVL_IO.TestBool", "toggle": True}
            for request, options, code in (
                (toggle, {"origin": "http://example.invalid"}, 403),
                ({**toggle, "symbol": "GVL_IO.UnlistedInput"}, {}, 404),
                ({**toggle, "symbol": "GVL_IO.TestRaw"}, {}, 400),
                ({**toggle, "toggle": False}, {}, 400),
                ({**toggle, "value": False}, {}, 400),
            ):
                with self.assertRaises(HTTPError) as error:
                    post_request(request, **options)
                with error.exception as response:
                    self.assertEqual(response.code, code)
            self.assertEqual(len(fake.writes), 2)
            for expected in (False, True):
                with post_request(toggle) as response:
                    self.assertEqual(json.load(response), {"written": expected, "readback": expected,
                                                           "readback_error": None})
            self.assertEqual(fake.writes[-2:], [("bool", "GVL_IO.TestBool", "false"),
                                               ("bool", "GVL_IO.TestBool", "true")])
            fake.values["GVL_IO.TestBool"] = "1"
            with self.assertRaises(HTTPError) as error:
                post_request(toggle)
            with error.exception as response:
                self.assertEqual(response.code, 502)
            self.assertEqual(len(fake.writes), 4)


if __name__ == "__main__":
    unittest.main()
