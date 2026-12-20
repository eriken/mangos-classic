#!/usr/bin/env python3
"""Send commands to the running mangosd through its remote console (RA) and print their output.

Usage: singleplayer/ra.py <command> [<command> ...]
  Each command as typed in mangosd's console, without the leading dot, e.g. "rndbot runtest pending".
Environment: RA_USER and RA_PASS (default ADMINISTRATOR, upstream's local GM account), RA_PORT (3443).

Exit status 2 if the remote console can't be reached, refuses the login or hangs up before it answers.
"""
import os
import socket
import sys

PROMPT = b"mangos>"


def read_until(sock, endings):
    data = b""
    while not any(data.rstrip().endswith(e) for e in endings):
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError(data.decode("utf-8", "replace").strip() or "connection closed")
        data += chunk
    return data


def main():
    commands = sys.argv[1:]
    if not commands:
        sys.exit(__doc__)
    user = os.environ.get("RA_USER", "ADMINISTRATOR")
    password = os.environ.get("RA_PASS", "ADMINISTRATOR")
    port = int(os.environ.get("RA_PORT", "3443"))
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=600)
        read_until(sock, [b":"])                       # "Username:"
        sock.sendall(user.encode() + b"\n")
        read_until(sock, [b":", b"user."])             # "Password:" or "-No such user."
        sock.sendall(password.encode() + b"\n")
        reply = read_until(sock, [PROMPT, b"pass."])   # "+Logged in." or "-Wrong pass."
        if PROMPT not in reply:
            raise ConnectionError(reply.decode("utf-8", "replace").strip())
    except (OSError, ConnectionError) as e:
        print("ra.py: remote console on port %d: %s" % (port, e), file=sys.stderr)
        sys.exit(2)

    for command in commands:
        try:
            sock.sendall(command.encode() + b"\n")
            out = read_until(sock, [PROMPT]).decode("utf-8", "replace")
        except (OSError, ConnectionError) as e:
            print("ra.py: no answer to \"%s\": %s" % (command, e), file=sys.stderr)
            sys.exit(2)
        out = out.rstrip()[:-len(PROMPT)].replace("\r", "")
        sys.stdout.write(out if out.endswith("\n") or not out else out + "\n")
    sock.sendall(b"quit\n")
    sock.close()


if __name__ == "__main__":
    main()
