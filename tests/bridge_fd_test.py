#!/usr/bin/env python3
"""Mock USB bridge framing regression; real firmware is tested in ExQlem CI."""
import os
import socket
import struct
import subprocess
import sys

parent, child = socket.socketpair()
child.settimeout(1)  # Python sets O_NONBLOCK on timeout sockets
env = dict(os.environ, EXWORD_USB_BRIDGE_FD=str(child.fileno()))
proc = subprocess.Popen([sys.argv[1], "--query", "library", "ja", "model"],
                        env=env, pass_fds=(child.fileno(),),
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
child.close()
parent.settimeout(10)
def read(n):
    result = b""
    while len(result) < n:
        part = parent.recv(n-len(result))
        if not part:
            raise EOFError("unexpected client disconnect")
        result += part
    return result
try:
    model = b"gy131,ON,0000\0gy999\0\0\x09\0SW\0P\0F\0CY101\0C\0"
    expected = [
        (0x80, bytes.fromhex("a00009114008004000")),
        (0x83, b"\xa0" + struct.pack(">H", 11+len(model)) +
         b"\xc3" + struct.pack(">I", len(model)) +
         b"\x49" + struct.pack(">H", 3+len(model)) + model),
        (0x81, b"\xa0\x00\x03"),
    ]
    for seq, (opcode, reply) in enumerate(expected):
        header = read(3)
        packet = read(int.from_bytes(header[1:], "big"))
        assert header[0] == 3 and packet[:3] == bytes((1, seq, opcode)), (header, packet)
        for payload in (bytes([seq]), reply):
            header = read(3)
            request = read(int.from_bytes(header[1:], "big"))
            assert header[0] == 4 and request[0] == 2, (header, request)
            parent.sendall(b"\x81" + struct.pack(">H", len(payload)+1) + b"\x02" + payload)
    out, err = proc.communicate(timeout=10)
    assert proc.returncode == 0 and b"Extended: CY101" in out, (proc.returncode, out, err)
    print("Mock bridge CONNECT, Model, DISCONNECT passed")
finally:
    parent.close()
    if proc.poll() is None:
        proc.kill()
        proc.wait()
