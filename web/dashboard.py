"""Read-only HTTP status for the MiniBaZuUWA ADS driver."""

import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import subprocess
import threading
import tomllib
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, ProxyHandler


WEB_ROOT = Path(__file__).resolve().parent
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/dashboard.css": ("dashboard.css", "text/css; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
}
SIGNAL_TYPES = {"bool", "i8", "u8", "i16", "u16", "i32", "u32", "f32", "f64"}
MAX_RESPONSE = 256 * 1024
COE_POINTS = {
    0x0C5C3052: tuple((f"Analog input {i + 1}", 0x60000011 + (i << 20)) for i in range(4)),
    0x10063052: (("DAC output 1", 0x40410001), ("DAC output 2", 0x40810001)),
}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def unavailable(message, state="unavailable"):
    return {"state": state, "sampled_at": None, "masters": [], "message": message}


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
    return endpoint, signals


class AdsSource:
    def __init__(self, driver, config):
        self.driver = str(driver)
        self.settings, self.signals = load_settings(config)

    def request(self, *command, net_id=None, port=None):
        args = [self.driver, "--host", self.settings["host"], "--local-net-id",
                self.settings["local_net_id"], "--net-id", net_id or self.settings["net_id"],
                "--timeout-ms", "900"]
        if port is not None:
            args.extend(["--port", str(port)])
        run = subprocess.run(args + list(command), capture_output=True, encoding="utf-8",
                             errors="replace", timeout=3, check=False)
        if run.returncode:
            message = " ".join(run.stderr.split())[:220]
            raise RuntimeError(message or f"ADS driver returned {run.returncode}")
        return run.stdout.strip()

    @staticmethod
    def point(name, value=None, error=None, unit=None):
        return {"name": name, "value": value, "error": error, "unit": unit}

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
                    args = [value for signal, _ in batch for value in (signal["type"], signal["location"])]
                    lines = self.request("read-many", *args, port=port).splitlines()
                    if len(lines) != len(batch):
                        raise ValueError("Unexpected number of signal values")
                    values = []
                    for line, (signal, _) in zip(lines, batch):
                        location, separator, value = line.partition("\t")
                        if not separator or location != signal["location"]:
                            raise ValueError("Unexpected signal address in ADS response")
                        values.append(signal_value(value))
                    for (signal, terminal), value in zip(batch, values):
                        terminal["signals"].append(self.point(signal["name"], value))
                except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
                    for signal, terminal in batch:
                        terminal["signals"].append(self.point(signal["name"], error=brief_error(error)))

    def sample(self):
        try:
            masters = json.loads(self.request("inventory", "--json"))
            for master in masters:
                for terminal in master["terminals"]:
                    channels = COE_POINTS.get(terminal["product"], ()) if terminal["vendor"] == 2 else ()
                    terminal["signals"] = self.coe_values(master["net_id"], terminal["address"], channels)
            self.mapped_values(masters)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.TimeoutExpired) as error:
            return unavailable(brief_error(error))
        return {"state": "online", "sampled_at": now(), "masters": masters, "message": None}


def brief_error(error):
    if isinstance(error, subprocess.TimeoutExpired):
        return "ADS request timed out"
    return " ".join(str(error).split())[:220]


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
    def __init__(self, url):
        if not url.startswith(("http://", "https://")):
            raise ValueError("The status source must be an HTTP(S) URL")
        self.url = url
        self.opener = build_opener(ProxyHandler({}))

    def status(self):
        try:
            try:
                response = self.opener.open(self.url, timeout=3)
            except HTTPError as error:
                if error.code != 503:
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
        except (OSError, ValueError, AttributeError, URLError) as error:
            return unavailable(f"ROSmini status source unavailable. {brief_error(error)}")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.partition("?")[0]
        if path == "/api/status":
            snapshot = self.server.source.status()
            if snapshot["state"] == "online":
                health = 200
            else:
                health = 503
            self.send_content(health, "application/json; charset=utf-8",
                              json.dumps(snapshot, allow_nan=False).encode("utf-8"))
        elif self.server.serve_page and path in ASSETS:
            filename, content_type = ASSETS[path]
            self.send_content(200, content_type, (WEB_ROOT / filename).read_bytes())
        else:
            self.send_error(404)

    def send_content(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, fmt, *args):
        pass  # Polling clients would otherwise fill the service journal.


def make_server(host, port, source, serve_page):
    server = ThreadingHTTPServer((host, port), Handler)
    server.source = source
    server.serve_page = serve_page
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    collect = commands.add_parser("collect", help="Poll ADS and serve the status API")
    collect.add_argument("--driver", required=True, type=Path)
    collect.add_argument("--config", required=True, type=Path)
    collect.add_argument("--interval", type=float, default=2)
    display = commands.add_parser("display", help="Serve the web UI and relay the status API")
    display.add_argument("--upstream", required=True)
    for command in (collect, display):
        command.add_argument("--listen", default="127.0.0.1")
        command.add_argument("--port", type=int, required=True)
    args = parser.parse_args()

    if args.mode == "collect":
        if not math.isfinite(args.interval) or args.interval <= 0:
            parser.error("--interval must be positive")
        source = Sampler(AdsSource(args.driver, args.config), args.interval)
        source.worker.start()
    else:
        source = Upstream(args.upstream)
    with make_server(args.listen, args.port, source, args.mode == "display") as server:
        print(f"{args.mode}: http://{args.listen}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if args.mode == "collect":
                source.stop.set()


if __name__ == "__main__":
    main()
