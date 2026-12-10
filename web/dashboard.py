"""EtherCAT status and a loopback-only operator view for MiniBaZuUWA."""

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import re
import subprocess
import threading
import time
import tomllib
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler, Request


WEB_ROOT = Path(__file__).resolve().parent
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/dashboard.css": ("dashboard.css", "text/css; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
    "/status.js": ("status.js", "text/javascript; charset=utf-8"),
    "/overview": ("plant/index.html", "text/html; charset=utf-8"),
    "/overview/": ("plant/index.html", "text/html; charset=utf-8"),
    "/plant/overview.css": ("plant/overview.css", "text/css; charset=utf-8"),
    "/plant/overview.js": ("plant/overview.js", "text/javascript; charset=utf-8"),
    "/plant/pulse.js": ("plant/pulse.js", "text/javascript; charset=utf-8"),
    "/plant/signals.json": ("plant/signals.json", "application/json; charset=utf-8"),
    "/plant/geometry.json": ("plant/assets/geometry.json", "application/json; charset=utf-8"),
    "/plant/conveyor.glb": ("plant/assets/conveyor.glb", "model/gltf-binary"),
    "/plant/scene.bundle.js": ("plant/assets/scene.bundle.js", "text/javascript; charset=utf-8"),
    "/plant/three-LICENSE": ("plant/assets/three-LICENSE", "text/plain; charset=utf-8"),
}
SIGNAL_TYPES = {"bool", "i8", "u8", "i16", "u16", "i32", "u32", "f32", "f64"}
WRITE_TYPES = {"bool", "i16"}
STEPPER_REQUEST = "GVL_STEPPER.bRunRequest"
STEPPER_SPEED = "GVL_STEPPER.fVelocitySetpoint"
STEPPER_MAX_VELOCITY = "GVL_STEPPER.fMaxVelocity"
STEPPER_APPLIED_VELOCITY = "GVL_STEPPER.fAppliedVelocity"
STEPPER_READY = (
    "GVL_STEPPER.bConfigured",
    "GVL_STEPPER.bBothReady",
    "GVL_STEPPER.bBothStopped",
)
STEPPER_GUI_MAX_RPM = 100
REGULATOR_SETPOINT = "GVL_IO.iSetRegulatorPressure"
REGULATOR_FEEDBACK = "GVL_IO.iReadRegulatorFeedback"
REGULATOR_RAW_FULL_SCALE = 32767
REGULATOR_VOLTAGE_FULL_SCALE = 10
NOZZLE_OUTPUTS = tuple(f"GVL_IO.bSetNozzleOn{channel}" for channel in range(1, 7))
PULSE_COMMANDS = {"configure": 1, "fire": 2, "arm": 3, "cancel": 4}
PULSE_STATUS = (
    ("version", "u16", "uiInterfaceVersion"),
    ("request_id", "u32", "udiRequestId"), ("ack_id", "u32", "udiAckId"),
    ("result", "u16", "uiResult"), ("state", "u16", "uiState"),
    ("output_mask", "u8", "usiOutputMask"), ("completed", "u32", "udiCompletedCount"),
    ("duration_ms", "u32", "udiAppliedDurationMs"), ("delay_ms", "u32", "udiAppliedDelayMs"),
    ("valve_mask", "u8", "usiAppliedValveMask"), ("input", "u8", "usiAppliedInput"),
    ("falling", "bool", "bAppliedFallingEdge"),
    ("min_duration_ms", "u32", "udiMinDurationMs"), ("max_duration_ms", "u32", "udiMaxDurationMs"),
    ("max_delay_ms", "u32", "udiMaxDelayMs"),
)
PULSE_FIELDS = (
    ("duration_ms", "u32", "udiDurationMs"), ("delay_ms", "u32", "udiDelayMs"),
    ("valve_mask", "u8", "usiValveMask"), ("input", "u8", "usiInput"),
    ("falling", "bool", "bFallingEdge"),
)
SYMBOL = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+", re.ASCII)
MAX_RESPONSE = 256 * 1024
COE_POINTS = {
    0x0C5C3052: tuple((f"Analog input {i + 1}", 0x60000011 + (i << 20)) for i in range(4)),
    0x10063052: (("DAC output 1", 0x40410001), ("DAC output 2", 0x40810001)),
}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def unavailable(message, state="unavailable"):
    return {"state": state, "sampled_at": None, "masters": [], "plc_signals": [], "message": message}


def signal_value(text):
    value = json.loads(text)
    if type(value) not in (int, float, bool) or (isinstance(value, float) and not math.isfinite(value)):
        raise ValueError("Invalid signal value")
    return value


def load_settings(path):
    with path.open("rb") as settings:
        config = tomllib.load(settings)
    endpoint = config["ads"]
    for key in ("host", "local_net_id", "net_id"):
        if not isinstance(endpoint.get(key), str) or not endpoint[key]:
            raise ValueError(f"Missing ads.{key}")
    signals = config.get("signals", [])
    for signal in signals:
        if signal.get("type") not in SIGNAL_TYPES or any(
            not isinstance(signal.get(key), str) or not signal[key] or "\t" in signal[key] or "\n" in signal[key]
            for key in ("name", "location")
        ):
            raise ValueError("Each signal needs a name, a supported type, and a location")
        if type(signal.get("port")) is not int or not 1 <= signal["port"] <= 65535:
            raise ValueError("Each signal needs an ADS port between 1 and 65535")
        if type(signal.get("terminal")) is not int or not 1 <= signal["terminal"] <= 65535:
            raise ValueError("Each signal needs an EtherCAT terminal address between 1 and 65535")
        if "master" in signal and not isinstance(signal["master"], str):
            raise ValueError("Signal master, when set, must be an AMS Net ID")
    return endpoint, signals, config.get("camera", {}).get("recorder_url")


def load_plc_signals(path):
    if path is None:
        return None, [], None
    with path.open("rb") as settings:
        plc = tomllib.load(settings)["plc"]
    port = plc["port"]
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid PLC ADS port")
    regulator_max_bar = plc.get("regulator", {}).get("full_scale_bar")
    if (regulator_max_bar is not None and (type(regulator_max_bar) not in (int, float)
                                          or not 0 < regulator_max_bar <= 10)):
        raise ValueError("Regulator full_scale_bar must be greater than 0 and at most 10")
    signals = []
    names = set()
    for key, direction in (("inputs", "input"), ("outputs", "output"), ("optional_inputs", "input")):
        supported = WRITE_TYPES if direction == "output" else SIGNAL_TYPES
        for item in plc.get(key, []):
            symbol, label, kind = (item.get(key) for key in ("symbol", "name", "type"))
            if (not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol) or symbol in names
                    or not isinstance(label, str) or not label or kind not in supported):
                raise ValueError(f"Invalid or duplicate PLC {direction} signal: {symbol!r}")
            names.add(symbol)
            row = {"symbol": symbol, "name": label, "type": kind, "direction": direction}
            if key == "optional_inputs":
                row["optional"] = True
            signals.append(row)
    return port, signals, regulator_max_bar


class UnknownOutput(ValueError):
    pass


class StepperNotReady(RuntimeError):
    pass


class PulseNotReady(RuntimeError):
    pass


class CameraRecorder:
    def __init__(self, url):
        parts = urlsplit(url)
        if (parts.scheme not in {"http", "https"} or not parts.hostname or parts.username
                or parts.password or parts.path not in {"", "/"} or parts.query or parts.fragment):
            raise ValueError("camera.recorder_url must be the HTTP(S) address of the IDS recorder")
        self.url = url.rstrip("/")
        self.opener = build_opener(ProxyHandler({}))

    def request(self, action, *, post=False):
        request = Request(f"{self.url}/api/{action}", data=b"{}" if post else None,
                          headers={"Content-Type": "application/json"} if post else {})
        try:
            with self.opener.open(request, timeout=1) as response:
                body = response.read(MAX_RESPONSE + 1)
            status = json.loads(body)
        except HTTPError as error:
            error.close()
            if error.code == 409:
                raise PulseNotReady("The IDS recorder is busy. Finish the current recording first.") from error
            raise PulseNotReady(f"The IDS recorder returned HTTP {error.code}. No pressure pulse was sent.") from error
        except (OSError, HTTPException, ValueError) as error:
            raise PulseNotReady("The IDS recorder did not respond. No pressure pulse was sent.") from error
        if len(body) > MAX_RESPONSE or not isinstance(status, dict):
            raise PulseNotReady("The IDS recorder returned invalid status. No pressure pulse was sent.")
        return status

    def wait_for(self, phase, seconds):
        deadline = time.monotonic() + seconds
        while True:
            status = self.request("status")
            if status.get("phase") == "error":
                raise PulseNotReady("The IDS could not start. Close the live preview and check the recorder.")
            if status.get("mode") != "plc" or status.get("active") is not True:
                raise PulseNotReady("The IDS capture was interrupted. No pressure pulse was sent.")
            if status.get("phase") == phase:
                return
            if time.monotonic() >= deadline or status.get("phase") == "exporting":
                raise PulseNotReady(f"The IDS did not reach {phase}. No pressure pulse was sent.")
            time.sleep(0.04)

    def start(self, trigger):
        self.request("arm", post=True)
        try:
            self.wait_for("armed", 5)
            trigger()
            self.wait_for("recording", 0.8)
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            try:
                status = self.request("status")
                if status.get("mode") == "plc" and status.get("phase") in {"preparing", "armed"}:
                    self.request("cancel", post=True)
            except PulseNotReady:
                pass
            raise


class AdsSource:
    def __init__(self, driver, config, plc_config=None):
        self.driver = str(driver)
        self.settings, self.signals, recorder_url = load_settings(config)
        self.camera_recorder = CameraRecorder(recorder_url) if recorder_url else None
        self.plc_port, self.plc_signals, self.regulator_max_bar = load_plc_signals(plc_config)
        self.outputs = {row["symbol"]: row for row in self.plc_signals if row["direction"] == "output"}
        inputs = {row["symbol"]: row["type"] for row in self.plc_signals if row["direction"] == "input"}
        self.stepper_enabled = (all(inputs.get(symbol) == "bool" for symbol in (*STEPPER_READY, STEPPER_REQUEST))
                                and inputs.get(STEPPER_APPLIED_VELOCITY) == "f64")
        self.ads_lock = threading.RLock()

    def request(self, *command, net_id=None, port=None):
        args = [self.driver, "--host", self.settings["host"], "--local-net-id",
                self.settings["local_net_id"], "--net-id", net_id or self.settings["net_id"],
                "--timeout-ms", "900"]
        if port is not None:
            args.extend(["--port", str(port)])
        with self.ads_lock:
            run = subprocess.run(args + list(command), capture_output=True, encoding="utf-8",
                                 errors="replace", timeout=6 if command == ("trigger-camera",) else 3, check=False)
        if run.returncode:
            message = " ".join(run.stderr.split())[:220]
            raise RuntimeError(message or f"ADS driver returned {run.returncode}")
        return run.stdout.strip()

    @staticmethod
    def point(name, value=None, error=None, unit=None):
        return {"name": name, "value": value, "error": error, "unit": unit}

    def batch_values(self, signals, port):
        args = [value for kind, location in signals for value in (kind, location)]
        lines = self.request("read-many", *args, port=port).splitlines()
        if len(lines) != len(signals):
            raise ValueError("Unexpected number of signal values")
        values = []
        for line, (_, expected) in zip(lines, signals):
            location, separator, value = line.partition("\t")
            if not separator or location != expected:
                raise ValueError("Unexpected signal address in ADS response")
            values.append(signal_value(value))
        return values

    def coe_values(self, master, address, channels):
        points = []
        for name, index_offset in channels:
            location = f"@0xF302:0x{index_offset:08x}"
            try:
                value = signal_value(self.request("read", "i16", location, net_id=master,
                                                  port=address))
                points.append(self.point(name, value, unit="raw"))
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
                points.append(self.point(name, error=brief_error(error)))
        return points

    def mapped_values(self, masters):
        by_port = {}
        for signal in self.signals:
            matching = [terminal for master in masters for terminal in master["terminals"]
                        if terminal["address"] == signal["terminal"]
                        and signal.get("master", master["net_id"]) == master["net_id"]]
            if len(matching) == 1:
                by_port.setdefault(signal["port"], []).append((signal, matching[0]))
        for port, entries in by_port.items():
            for start in range(0, len(entries), 128):
                batch = entries[start:start + 128]
                try:
                    values = self.batch_values([(signal["type"], signal["location"])
                                                for signal, _ in batch], port)
                    for (signal, terminal), value in zip(batch, values):
                        terminal["signals"].append(self.point(signal["name"], value))
                except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
                    for signal, terminal in batch:
                        terminal["signals"].append(self.point(signal["name"], error=brief_error(error)))

    def plc_values(self):
        points = []
        for optional in (False, True):
            signals = [row for row in self.plc_signals if row.get("optional", False) == optional]
            for start in range(0, len(signals), 128):
                batch = signals[start:start + 128]
                try:
                    values = self.batch_values([(row["type"], row["symbol"]) for row in batch], self.plc_port)
                    points.extend({**row, "value": value, "error": None} for row, value in zip(batch, values))
                except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
                    points.extend({**row, "value": None, "error": brief_error(error)} for row in batch)
        for point in points:
            if point["type"] != "i16" or point["symbol"] not in (REGULATOR_SETPOINT, REGULATOR_FEEDBACK):
                continue
            setpoint = point["symbol"] == REGULATOR_SETPOINT
            full_scale = self.regulator_max_bar or REGULATOR_VOLTAGE_FULL_SCALE
            point["name"] = "Regulator setpoint" if setpoint else "Regulator feedback"
            point["engineering"] = {"unit": "bar" if self.regulator_max_bar is not None else "V",
                                    "value": regulator_units(point["value"], full_scale), "max": full_scale}
        return points

    def write_output(self, symbol, value=None, *, toggle=False, unit=None):
        if not isinstance(symbol, str) or symbol not in self.outputs:
            raise UnknownOutput("Choose a configured PLC output")
        kind = self.outputs[symbol]["type"]
        if unit == "bar":
            if symbol != REGULATOR_SETPOINT or kind != "i16" or toggle:
                raise ValueError("Pressure in bar is supported for the regulator setpoint only")
            if self.regulator_max_bar is None:
                raise ValueError("The regulator pressure range is unconfirmed")
            if type(value) not in (int, float) or not 0 <= value <= self.regulator_max_bar:
                raise ValueError(f"Enter a pressure from 0 to {self.regulator_max_bar:g} bar")
            value = round(value / self.regulator_max_bar * REGULATOR_RAW_FULL_SCALE)
        if toggle and kind != "bool":
            raise ValueError("Toggle requires a digital PLC output")
        with self.ads_lock:
            if symbol in NOZZLE_OUTPUTS:
                pulse = self.pulse_status()
                if pulse and (pulse["state"] != 0 or pulse["request_id"] != pulse["ack_id"]):
                    raise PulseNotReady("Cancel or finish the pressure pulse before changing manual valve outputs.")
            if toggle:
                current = signal_value(self.request("read", kind, symbol, port=self.plc_port))
                if type(current) is not bool:
                    raise RuntimeError("Could not read the current digital output value")
                value = not current
            result = self._write_and_read_back(kind, symbol, value)
            if toggle:
                result["written"] = value
            if unit == "bar":
                result.update(raw_readback=result["readback"], unit=unit,
                              readback=regulator_units(result["readback"], self.regulator_max_bar),
                              written=regulator_units(value, self.regulator_max_bar))
            return result

    def _write_and_read_back(self, kind, symbol, value):
        if kind == "bool" and type(value) is bool:
            argument = "true" if value else "false"
        elif kind == "i16" and type(value) is int and -32768 <= value <= 32767:
            argument = str(value)
        else:
            raise ValueError("Value does not match the PLC output type")
        self.request("write", kind, symbol, argument, port=self.plc_port)
        try:
            readback = signal_value(self.request("read", kind, symbol, port=self.plc_port))
            return {"readback": readback, "readback_error": None}
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
            return {"readback": None, "readback_error": brief_error(error)}

    def command_stepper(self, request):
        if request == {"action": "stop"}:
            with self.ads_lock:
                return self._write_and_read_back("bool", STEPPER_REQUEST, False)

        if (not isinstance(request, dict) or request.keys() != {"action", "rpm", "reverse"}
                or request["action"] != "start" or type(request["rpm"]) is not int
                or not 1 <= request["rpm"] <= STEPPER_GUI_MAX_RPM or type(request["reverse"]) is not bool):
            raise ValueError("Start requires 1–100 rpm and a direction")
        rpm = -request["rpm"] if request["reverse"] else request["rpm"]
        with self.ads_lock:
            readiness = [("bool", symbol) for symbol in (*STEPPER_READY, STEPPER_REQUEST)]
            configured, ready, stopped, running, limit = self.batch_values(
                readiness + [("f64", STEPPER_MAX_VELOCITY)], self.plc_port)
            if configured is not True or ready is not True or stopped is not True or running is not False:
                raise StepperNotReady("Both motors must be ready and stopped before starting.")
            if type(limit) not in (int, float) or abs(rpm) > limit:
                raise StepperNotReady("The speed exceeds the current PLC limit.")
            self.request("write", "f64", STEPPER_SPEED, str(rpm), port=self.plc_port)
            actual = signal_value(self.request("read", "f64", STEPPER_SPEED, port=self.plc_port))
            if type(actual) not in (float, int) or actual != rpm:
                raise StepperNotReady("The PLC did not confirm the selected speed.")
            return self._write_and_read_back("bool", STEPPER_REQUEST, True)

    def pulse_status(self):
        if self.plc_port is None:
            return None
        try:
            values = self.batch_values([(kind, f"GVL_PULSE.{symbol}") for _, kind, symbol in PULSE_STATUS],
                                       self.plc_port)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
            return None
        if any(type(value) is not (bool if entry[1] == "bool" else int)
               for entry, value in zip(PULSE_STATUS, values)):
            return None
        status = {entry[0]: value for entry, value in zip(PULSE_STATUS, values)}
        if (status["version"] != 1 or not 0 <= status["state"] <= 3 or not 0 <= status["output_mask"] <= 63
                or not 0 <= status["input"] <= 8 or not 0 <= status["valve_mask"] <= 63
                or not 0 < status["min_duration_ms"] <= status["max_duration_ms"] <= 0xFFFFFFFF
                or not 0 <= status["max_delay_ms"] <= 0xFFFFFFFF):
            return None
        return status

    def command_pulse(self, payload):
        action = payload.get("action") if isinstance(payload, dict) else None
        if not isinstance(action, str) or action not in PULSE_COMMANDS:
            raise ValueError("Choose configure, fire, arm or cancel.")
        keys = {"action", *(field[0] for field in PULSE_FIELDS)} if action == "configure" else {"action"}
        record = action == "fire" and payload.keys() == {"action", "camera"} and payload["camera"] is True
        if payload.keys() != keys and not record:
            raise ValueError("Unexpected or missing pulse parameters.")
        if action == "configure":
            if (any(type(payload[key]) is not int for key in ("duration_ms", "delay_ms", "valve_mask", "input"))
                    or not 1 <= payload["valve_mask"] <= 63 or not 0 <= payload["input"] <= 8
                    or type(payload["falling"]) is not bool or (payload["input"] == 0 and payload["falling"])):
                raise ValueError("Choose at least one valve and a valid trigger.")
        with self.ads_lock:
            status = self.pulse_status()
            if status is None:
                raise PulseNotReady("The TwinCAT pressure pulse interface is unavailable.")
            if status["request_id"] != status["ack_id"]:
                raise PulseNotReady("The PLC is processing a pulse command.")
            if record:
                if self.camera_recorder is None:
                    raise PulseNotReady("The IDS recorder is not configured.")
                if status["input"] != 0 or status["state"] != 0 or status["output_mask"] or not status["valve_mask"]:
                    raise PulseNotReady("Apply an idle software pulse preset and close any manual valves first.")
                self.camera_recorder.start(lambda: self.request("trigger-camera", port=self.plc_port))
            if action == "configure":
                if (not status["min_duration_ms"] <= payload["duration_ms"] <= status["max_duration_ms"]
                        or not 0 <= payload["delay_ms"] <= status["max_delay_ms"]):
                    raise ValueError("Duration or delay is outside the PLC limits.")
                for key, kind, symbol in PULSE_FIELDS:
                    self.request("write", kind, f"GVL_PULSE.{symbol}", json.dumps(payload[key]), port=self.plc_port)
            self.request("write", "u8", "GVL_PULSE.usiCommand", str(PULSE_COMMANDS[action]), port=self.plc_port)
            request_id = (status["request_id"] + 1) & 0xFFFFFFFF or 1
            try:
                self.request("write", "u32", "GVL_PULSE.udiRequestId", str(request_id), port=self.plc_port)
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                raise RuntimeError(f"Command {request_id} outcome unknown. Check the PLC pulse status.") from error
            return {"request_id": request_id}

    def sample(self):
        try:
            masters = json.loads(self.request("inventory", "--json"))
            for master in masters:
                for terminal in master["terminals"]:
                    channels = COE_POINTS.get(terminal["product"], ()) if terminal["vendor"] == 2 else ()
                    terminal["signals"] = self.coe_values(master["net_id"], terminal["address"], channels)
            self.mapped_values(masters)
            plc_signals = self.plc_values()
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.TimeoutExpired) as error:
            return unavailable(brief_error(error))
        pulse = self.pulse_status()
        if pulse:
            manual_locked = pulse["state"] != 0 or pulse["request_id"] != pulse["ack_id"]
            effective = {symbol: bool(pulse["output_mask"] & (1 << index))
                         for index, symbol in enumerate(NOZZLE_OUTPUTS)}
            for point in plc_signals:
                if point["symbol"] in effective:
                    point.update(value=effective[point["symbol"]], error=None, manual_locked=manual_locked)
        return {"state": "online", "sampled_at": now(), "masters": masters,
                "plc_signals": plc_signals, "message": None, "pulse": pulse}


def brief_error(error):
    if isinstance(error, subprocess.TimeoutExpired):
        return "ADS request timed out"
    return " ".join(str(error).split())[:220]


def regulator_units(raw, full_scale):
    return raw * full_scale / REGULATOR_RAW_FULL_SCALE if type(raw) is int else None


class Sampler:
    def __init__(self, source, interval):
        self.source = source
        self.interval = interval
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.snapshot = unavailable("Waiting for the first ADS sample", "starting")
        self.worker = threading.Thread(target=self.poll, daemon=True)

    def poll(self):
        while not self.stop.is_set():
            snapshot = self.source.sample()
            with self.lock:
                self.snapshot = snapshot
            self.stop.wait(self.interval)

    def status(self):
        with self.lock:
            return self.snapshot


class Upstream:
    def __init__(self, url, preferred_url=None):
        self.endpoints = [(preferred_url, 2.5), (url, 5)] if preferred_url else [(url, 5)]
        if any(not endpoint.startswith(("http://", "https://")) for endpoint, _ in self.endpoints):
            raise ValueError("Each status source must be an HTTP(S) URL")
        self.opener = build_opener(ProxyHandler({}))

    def status(self):
        for url, timeout in self.endpoints:
            try:
                return self.fetch(url, timeout)
            except (OSError, HTTPException, ValueError, AttributeError) as error:
                message = brief_error(error)
        return unavailable(f"ROSmini status source unavailable. {message}")

    def fetch(self, url, timeout):
        try:
            response = self.opener.open(url, timeout=timeout)
        except HTTPError as error:
            if error.code != 503:
                error.close()
                raise
            response = error
        with response:
            content = response.read(MAX_RESPONSE + 1)
        if len(content) > MAX_RESPONSE:
            raise ValueError("Status source response is too large")
        status = json.loads(content)
        if status.get("state") not in ("online", "unavailable", "starting") or not isinstance(status.get("masters"), list):
            raise ValueError("Unexpected status source response")
        return status


class Handler(BaseHTTPRequestHandler):
    def local_operator(self):
        return (any(writer is not None for writer in (self.server.writer, self.server.stepper_writer,
                                                     self.server.pulse_writer))
                and self.client_address[0] == "127.0.0.1"
                and self.headers.get("Host") in self.server.operator_hosts)

    def do_GET(self):
        path = self.path.partition("?")[0]
        if path == "/api/status":
            snapshot = {**self.server.source.status(), "operator": self.local_operator()}
            snapshot.pop("stepper_control", None)
            snapshot.pop("pulse_control", None)
            snapshot.pop("pulse_camera_url", None)
            if snapshot["operator"] and self.server.stepper_writer is not None:
                snapshot["stepper_control"] = True
            if snapshot["operator"] and self.server.pulse_writer is not None:
                snapshot["pulse_control"] = True
                if self.server.camera_recorder is not None:
                    snapshot["pulse_camera_url"] = self.server.camera_recorder.url
            self.send_json(200 if snapshot["state"] == "online" else 503, snapshot)
        elif self.server.serve_page and path in ASSETS:
            filename, content_type = ASSETS[path]
            try:
                body = (WEB_ROOT / filename).read_bytes()
            except FileNotFoundError:
                self.send_error(404)
            else:
                self.send_content(200, content_type, body)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path == "/api/output":
            writer = self.server.writer
        elif self.path == "/api/stepper":
            writer = self.server.stepper_writer
        elif self.path == "/api/pulse":
            writer = self.server.pulse_writer
        else:
            self.send_json(404, {"error": "Unknown endpoint"})
            return
        if writer is None:
            self.send_json(405, {"error": "This view displays status only"})
            return
        if not self.local_operator() or self.headers.get("Origin") != f"http://{self.headers['Host']}":
            self.send_json(403, {"error": "Open the local controls page"})
            return
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, {"error": "Expected a JSON output request"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 1024:
                raise ValueError("Invalid output request size")
            self.connection.settimeout(3)
            request = json.loads(self.rfile.read(size))
            if self.path != "/api/output":
                result = writer(request)
            elif isinstance(request, dict) and request.keys() == {"symbol", "value"}:
                result = writer(request["symbol"], request["value"])
            elif (isinstance(request, dict) and request.keys() == {"symbol", "value", "unit"}
                  and request["unit"] == "bar"):
                result = writer(request["symbol"], request["value"], unit="bar")
            elif (isinstance(request, dict) and request.keys() == {"symbol", "toggle"}
                  and request["toggle"] is True):
                result = writer(request["symbol"], toggle=True)
            else:
                raise ValueError("Expected a symbol and either a value or toggle")
        except UnknownOutput as error:
            self.send_json(404, {"error": str(error)})
        except (StepperNotReady, PulseNotReady) as error:
            self.send_json(409, {"error": str(error)})
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
        except subprocess.TimeoutExpired:
            message = ("Command outcome unknown. Check the PLC pulse status."
                       if self.path == "/api/pulse" else "Write outcome unknown. Check the current output value.")
            self.send_json(504, {"error": message})
        except (OSError, RuntimeError) as error:
            self.send_json(502, {"error": brief_error(error)})
        else:
            self.send_json(200, result)

    def send_json(self, status, response):
        self.send_content(status, "application/json; charset=utf-8",
                          json.dumps(response, allow_nan=False).encode("utf-8"))

    def send_content(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, fmt, *args):
        pass  # Polling clients would otherwise fill the service journal.


def make_server(host, port, source, serve_page, writer=None, stepper_writer=None, pulse_writer=None,
                camera_recorder=None):
    if any(write is not None for write in (writer, stepper_writer, pulse_writer)) and host != "127.0.0.1":
        raise ValueError("Output writes require an IPv4 loopback listener")
    server = ThreadingHTTPServer((host, port), Handler)
    server.source = source
    server.serve_page = serve_page
    server.writer = writer
    server.stepper_writer = stepper_writer
    server.pulse_writer = pulse_writer
    server.camera_recorder = camera_recorder
    server.operator_hosts = {f"127.0.0.1:{server.server_port}", f"localhost:{server.server_port}"}
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    collect = commands.add_parser("collect", help="Poll ADS and serve the status API")
    collect.add_argument("--driver", required=True, type=Path)
    collect.add_argument("--config", required=True, type=Path)
    collect.add_argument("--plc-signals", type=Path)
    collect.add_argument("--operator-port", type=int)
    collect.add_argument("--interval", type=float, default=2)
    display = commands.add_parser("display", help="Serve the web UI and relay the status API")
    display.add_argument("--upstream", required=True)
    display.add_argument("--preferred-upstream")
    for command in (collect, display):
        command.add_argument("--listen", default="127.0.0.1")
        command.add_argument("--port", type=int, required=True)
    args = parser.parse_args()

    with ExitStack() as stack:
        operator = None
        if args.mode == "collect":
            if not math.isfinite(args.interval) or args.interval <= 0:
                parser.error("--interval must be positive")
            ads = AdsSource(args.driver, args.config, args.plc_signals)
            source = Sampler(ads, args.interval)
            if args.operator_port is not None:
                operator = stack.enter_context(make_server("127.0.0.1", args.operator_port,
                                                           source, True, ads.write_output,
                                                           ads.command_stepper if ads.stepper_enabled else None,
                                                           ads.command_pulse if ads.plc_port is not None else None,
                                                           ads.camera_recorder))
        else:
            source = Upstream(args.upstream, args.preferred_upstream)
        server = stack.enter_context(make_server(args.listen, args.port, source, args.mode == "display"))
        if args.mode == "collect":
            source.worker.start()
        if operator is not None:
            threading.Thread(target=operator.serve_forever, daemon=True).start()
            print(f"controls: http://127.0.0.1:{operator.server_port}", flush=True)
        print(f"{args.mode}: http://{args.listen}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if args.mode == "collect":
                source.stop.set()
            if operator is not None:
                operator.shutdown()


if __name__ == "__main__":
    main()
