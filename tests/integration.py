"""Exercise the C++ CLI against a loopback AMS/TCP server."""

import json
import socketserver
import struct
import subprocess
import sys
import threading


ROUTER = struct.Struct("<HI")
AMS = struct.Struct("<6sH6sHHHIII")
TARGET = bytes((5, 75, 145, 248, 1, 1))
MASTER = bytes((5, 75, 145, 248, 2, 1))
LOCAL = bytes((127, 0, 0, 1, 1, 1))
OK = struct.pack("<I", 0)
INVALID_GROUP = 0x701
RUN = 5


class SimulatedAds(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.42", 48898), Handler)
        self.values = {
            (0xF021, 0): b"\x01",
            (0xF020, 2): struct.pack("<h", -3210),
            (0xF031, 2): b"\x00",
            (0xF031, 3): b"\x00",
            (0xF030, 4): struct.pack("<h", 0),
        }
        self.symbols = {
            b"MAIN.In": (2, 33, 32, (0xF021, 0)),
            b"MAIN.Out": (3, 33, 0, (0xF031, 2)),
            b"GVL_IO.bTriggerCamera": (4, 33, 0, (0xF031, 3)),
        }
        self.handles = {}
        self.writes = []
        self.sum_reads = 0

    def read(self, net_id, port, group, offset, size):
        if port == 851 and net_id == TARGET:
            if group == 0xF005:
                address = self.handles.get(offset)
            else:
                address = (group, offset)
            data = self.values.get(address)
        elif port == 300 and net_id == TARGET:
            data = {
                (0x5000, 2): struct.pack("<I", 1),
                (0x5000, 1): struct.pack("<HH", 1, 1),
                (0x5001, 1): b"Device 1 (EtherCAT)\0",
                (0x5001, 5): MASTER,
                (0x5001, 7): struct.pack("<H", 94),
            }.get((group, offset))
        elif port == 65535 and net_id == MASTER:
            data = {
                (0x06, 0): struct.pack("<H", 1),
                (0x07, 0): struct.pack("<H", 1001),
                (0x09, 0): bytes((2, 0)),
                (0x11, 1001): struct.pack("<4I", 2, 0x03F63052, 0x00130000, 0),
            }.get((group, offset))
        else:
            data = None
        if data is None:
            return INVALID_GROUP, b""
        return 0, data[:size]

    def write(self, group, offset, value):
        if group == 0xF006 and offset == 0:
            handle, = struct.unpack("<I", value)
            self.handles.pop(handle)
            return OK
        address = self.handles.get(offset) if group == 0xF005 else (group, offset)
        if address is None or address[0] not in (0xF030, 0xF031):
            return struct.pack("<I", INVALID_GROUP)
        assert len(self.values[address]) == len(value)
        self.values[address] = value
        self.writes.append((address, value))
        return OK

    def read_write(self, net_id, port, group, offset, read_size, payload):
        if port != 851 or net_id != TARGET:
            return INVALID_GROUP, b""
        if group == 0xF080:
            self.sum_reads += 1
            assert len(payload) == 12 * offset
            codes = bytearray()
            values = bytearray()
            for request in struct.iter_unpack("<III", payload):
                code, value = self.read(net_id, port, *request)
                codes.extend(struct.pack("<I", code))
                values.extend(value)
                values.extend(b"\0" * (request[2] - len(value)))
            return 0, bytes(codes + values)
        name = payload.rstrip(b"\0")
        if group not in (0xF003, 0xF009) or name not in self.symbols:
            return 0x710, b""
        handle, ads_type, flags, address = self.symbols[name]
        if group == 0xF003:
            self.handles[handle] = address
            return 0, struct.pack("<I", handle)
        fields = name + b"\0BOOL\0\0"
        entry = struct.pack("<6I3H", 30 + len(fields), *address, 1, ads_type, flags, len(name), 4, 0)
        assert len(entry + fields) <= read_size
        return 0, entry + fields


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        while header := self.rfile.read(ROUTER.size):
            reserved, length = ROUTER.unpack(header)
            assert reserved == 0
            request = self.rfile.read(length)
            target, port, source, source_port, command, flags, size, error, invoke = AMS.unpack_from(request)
            assert source == LOCAL and flags == 4 and error == 0 and length == AMS.size + size
            data = request[AMS.size:]
            if command == 4:
                assert not data
                reply = OK + struct.pack("<HH", RUN, 3)
            elif command == 2:
                code, value = self.server.read(target, port, *struct.unpack("<III", data))
                reply = struct.pack("<II", code, len(value)) + value
            elif command == 3:
                group, offset, size = struct.unpack_from("<III", data)
                assert size == len(data) - 12
                reply = self.server.write(group, offset, data[12:])
            elif command == 9:
                group, offset, read_size, write_size = struct.unpack_from("<IIII", data)
                assert write_size == len(data) - 16
                code, value = self.server.read_write(target, port, group, offset, read_size, data[16:])
                reply = struct.pack("<II", code, len(value)) + value
            else:
                raise AssertionError(f"Unexpected ADS command {command}")
            ams = AMS.pack(source, source_port, target, port, command, 5, len(reply), 0, invoke)
            self.wfile.write(ROUTER.pack(0, len(ams) + len(reply)) + ams + reply)


def test_cli(executable, server):
    prefix = [executable, "--host", server.server_address[0], "--local-net-id", "127.0.0.1.1.1",
              "--net-id", "5.75.145.248.1.1", "--timeout-ms", "500"]

    def run(*args, success=True):
        call = subprocess.run(prefix + list(args), text=True, capture_output=True, timeout=6)
        assert (call.returncode == 0) == success, (args, call.stdout, call.stderr)
        return call.stdout if success else call.stderr

    assert "ADS state: 5" in run("state")
    assert "1001 EL1014 vendor=0x2" in run("inventory")
    terminal, = json.loads(run("inventory", "--json"))[0]["terminals"]
    assert (terminal["address"], terminal["model"], terminal["state"], terminal["link"]) == (1001, "EL1014", 2, 0)
    assert run("read", "bool", "MAIN.In") == "true\n"
    assert run("read-many", "bool", "MAIN.In", "i16", "@0xF020:2") == "MAIN.In\ttrue\n@0xF020:2\t-3210\n"
    assert server.sum_reads == 1
    assert "batch signal 1" in run("read-many", "bool", "MAIN.In", "i16", "@0xA000:0", success=False)
    assert "read-only" in run("write", "bool", "MAIN.In", "false", success=False)
    assert "read-only" in run("write", "bool", "@0xF021:0", "false", success=False)
    assert "type does not match" in run("read", "u8", "MAIN.In", success=False)
    assert "Invalid numeric" in run("write", "i16", "@0xF030:4", "32768", success=False)
    assert not server.writes
    assert "acknowledged" in run("write", "bool", "MAIN.Out", "true")
    assert "acknowledged" in run("write", "i16", "@0xF030:4", "-1234")
    assert run("read", "bool", "MAIN.Out") == "true\n"
    assert run("read", "i16", "@0xF030:4") == "-1234\n"
    assert server.writes == [((0xF031, 2), b"\x01"), ((0xF030, 4), struct.pack("<h", -1234))]
    assert "restored low" in run("trigger-camera")
    assert server.writes[-2:] == [((0xF031, 3), b"\x01"), ((0xF031, 3), b"\x00")]
    assert run("read", "bool", "GVL_IO.bTriggerCamera") == "false\n"
    run("write", "bool", "GVL_IO.bTriggerCamera", "true")
    count = len(server.writes)
    assert "camera output low" in run("trigger-camera", success=False)
    assert len(server.writes) == count
    assert not server.handles


with SimulatedAds() as server:
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        test_cli(sys.argv[1], server)
    finally:
        server.shutdown()
        worker.join()
