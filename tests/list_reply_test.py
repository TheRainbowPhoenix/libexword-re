#!/usr/bin/env python3
"""Replay the exact XD-A8500 directory reply that crashed native USB CI."""
import os
import socket
import struct
import subprocess
import sys

BODY = bytes.fromhex(
    "0010 000e0061646d696e692e696e6600"
    "001000616f7a73696f72692e696e6600"
    "00100061757468696e666f2e696e6600"
    "000e006364617574682e696e6600"
    "00100064727676657765722e696e6600"
    "000b006661762e696e6600"
    "000e006a6c707573682e77726b00"
    "000d006a707573682e77726b00"
    "000d006c696e65332e696e6600"
    "000e006c696e6563642e696e6600"
    "0012006c696e6563642e696e662e62616b00"
    "000f006c6e6766696c652e696e6600"
    "000f006d61696e7463682e77726b00"
    "000f0073696f726976692e696e6600"
    "000c00757365722e696e6600"
)
assert len(BODY) == 218


def run(body, success):
    parent, child = socket.socketpair()
    env = dict(os.environ, EXWORD_USB_BRIDGE_FD=str(child.fileno()))
    proc = subprocess.Popen([sys.argv[1], "--query", "library", "ja", "list"],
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
        replies = [
            (0x80, bytes.fromhex("a00009114008004000")),
            (0x85, b"\xa0\x00\x03"),
            (0x83, b"\xa0" + struct.pack(">H", 11+len(body)) +
             b"\xc3" + struct.pack(">I", len(body)) +
             b"\x49" + struct.pack(">H", 3+len(body)) + body),
            (0x81, b"\xa0\x00\x03"),
        ]
        for seq, (opcode, reply) in enumerate(replies):
            header = read(3)
            packet = read(int.from_bytes(header[1:], "big"))
            assert header[0] == 3 and packet[:3] == bytes((1, seq, opcode)), (header, packet)
            for payload in (bytes([seq]), reply):
                header = read(3)
                request = read(int.from_bytes(header[1:], "big"))
                assert header[0] == 4 and request[0] == 2, (header, request)
                parent.sendall(b"\x81" + struct.pack(">H", len(payload)+1) + b"\x02" + payload)
        out, err = proc.communicate(timeout=10)
        assert proc.returncode == (0 if success else 1), (proc.returncode, out, err)
        assert b"DISCONNECT: OK" in out, out
        if success:
            assert b"admini.inf" in out and b"user.inf" in out, out
        return err
    finally:
        parent.close()
        if proc.poll() is None:
            proc.kill()
            proc.wait()


assert b"received 15 complete entries" in run(BODY, True)
assert b"directory count" not in run(b"\0\x0f" + BODY[2:], True)
run(BODY[:-1], False)
run(b"\0\x01\0\0\0\0", False)
print("Captured directory count mismatch and truncated/invalid record tests passed")
