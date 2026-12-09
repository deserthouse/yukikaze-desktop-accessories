"""A mail server for the tests (tests/mail_wire_runner.cpp): POP3 and IMAP on 127.0.0.1, in the clear
with STARTTLS and over TLS from the first byte - with a certificate that only the runner's own private
store trusts, never the system's.  Standard library only; the certificate is made with the openssl on
the path when the folder has none.

    python -I -X utf8 tests/mail_server.py <folder>

It listens on nine ports (the system picks them) and prints one line:

    READY pop3=<n> pop3no=<n> imap=<n> imapno=<n> pop3s=<n> imaps=<n> echo=<n> pop3cc=<n> pop3req=<n>

    pop3 / imap      in the clear, STARTTLS allowed (TLS 1.3)
    pop3no / imapno  in the clear, STARTTLS refused
    pop3s            POP3 over TLS from the first byte (TLS 1.3)
    imaps            IMAP over TLS from the first byte (TLS 1.2 at most)
    echo             TLS from the first byte: every byte back, until the client half-closes
    pop3cc           POP3 over TLS from the first byte (TLS 1.3), asking for a certificate of the
                     client's - and doing without one, as most servers do
    pop3req          the same, demanding one: a client with none must give the connection up, in a few
                     words and without waiting

What a session does is written in the account's name (the USER argument, the LOGIN account):

    <anything><n>    a good session; STAT / STATUS answer n
    refuse*          the password is refused
    gone*            the server closes the connection without a word
    junk*            the answer to STAT / STATUS is not what the protocol says
    long*            ... is a line of over 4096 characters
    hang*            ... never comes

The server runs until its standard input closes.
"""
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path

HOST = "127.0.0.1"
HANG_SECONDS = 4
# (port's name, what it speaks, STARTTLS allowed, TLS 1.3 allowed, TLS from the first byte, client certificate:
#  None = not asked for, "optional" = asked for, "required" = demanded)
PORTS = (("pop3", "pop3", True, True, False, None), ("pop3no", "pop3", False, True, False, None),
         ("imap", "imap", True, True, False, None), ("imapno", "imap", False, True, False, None),
         ("pop3s", "pop3", True, True, True, None), ("imaps", "imap", True, False, True, None),
         ("echo", "echo", True, True, True, None), ("pop3cc", "pop3", True, True, True, "optional"),
         ("pop3req", "pop3", True, True, True, "required"))
CERTIFICATE = (None, None)                     # (server.pem, server.key)
CA = None                                     # ca.pem, the signer the pop3cc port knows of a client


class Closed(Exception):
    """The connection is over (already closed where that was the server's doing)."""


def make_certificates(folder):
    """server.pem / server.key - "localhost", signed by a CA of the tests' own - and that CA as ca.der."""
    folder.mkdir(parents=True, exist_ok=True)
    openssl = shutil.which("openssl")
    if not openssl:
        raise SystemExit("no openssl on the path: cannot make the tests' certificate")

    def run(*args):
        done = subprocess.run([openssl] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE)
        if done.returncode != 0:
            raise SystemExit("openssl %s failed:\n%s" % (args[0], done.stderr.decode("utf-8", "replace")))

    ext = folder / "server.ext"             # "localhost" only: "127.0.0.1" must be refused by name
    ext.write_bytes(b"basicConstraints=CA:FALSE\nsubjectAltName=DNS:localhost\n"
                    b"keyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n")
    run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(folder / "ca.key"), "-out", str(folder / "ca.pem"),
        "-days", "3650", "-subj", "/CN=Yukikaze tests CA", "-sha256", "-addext", "basicConstraints=critical,CA:TRUE",
        "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    run("req", "-newkey", "rsa:2048", "-nodes", "-keyout", str(folder / "server.key"), "-out", str(folder / "server.csr"),
        "-subj", "/CN=localhost")
    run("x509", "-req", "-in", str(folder / "server.csr"), "-CA", str(folder / "ca.pem"), "-CAkey", str(folder / "ca.key"),
        "-CAcreateserial", "-out", str(folder / "server.pem"), "-days", "3650", "-extfile", str(ext), "-sha256")
    run("x509", "-in", str(folder / "ca.pem"), "-outform", "DER", "-out", str(folder / "ca.der"))
    for name in ("server.csr", "ca.srl", "server.ext"):
        (folder / name).unlink()


def digits(name):
    found = re.search(rb"([0-9]+)", name)
    return int(found.group(1)) if found else 0


class Session(threading.Thread):
    """One connection, and what becomes of it."""

    def __init__(self, conn, kind, starttls, tls13, implicit, client_cert=None):
        threading.Thread.__init__(self, daemon=True)
        self.conn, self.kind, self.starttls, self.tls13, self.implicit = conn, kind, starttls, tls13, implicit
        self.client_cert = client_cert
        self.file, self.account = None, b""
        self.start()

    def send(self, data):
        try:
            self.conn.sendall(data)
        except OSError:
            raise Closed()

    def read(self):
        line = self.file.readline()
        if not line:                           # the client went away
            raise Closed()
        return line.rstrip(b"\r\n")

    def bye(self, orderly):
        """Ends the session - with a close_notify first where it is orderly."""
        if orderly and isinstance(self.conn, ssl.SSLSocket):
            try:
                self.conn.settimeout(3)
                self.conn.unwrap()
            except (OSError, ValueError) as e:
                if os.environ.get("YUKIKAZE_MAIL_SERVER_VERBOSE"):
                    print("session %s: the peer never answered the close_notify: %r" % (self.kind, e), file=sys.stderr,
                          flush=True)
        raise Closed()

    def open(self):
        self.file = self.conn.makefile("rb")

    def wrap(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(*CERTIFICATE)
        if self.client_cert:                   # a certificate of the client's: asked for, or demanded
            context.verify_mode = ssl.CERT_REQUIRED if self.client_cert == "required" else ssl.CERT_OPTIONAL
            context.load_verify_locations(CA)
        if not self.tls13:
            context.maximum_version = ssl.TLSVersion.TLSv1_2
        try:
            self.conn.settimeout(10)
            self.conn = context.wrap_socket(self.conn, server_side=True)
            self.conn.settimeout(None)
        except (OSError, ValueError):
            raise Closed()                     # no TLS client, or no client
        self.open()
        if os.environ.get("YUKIKAZE_MAIL_SERVER_VERBOSE"):
            print("session %s: %s %s" % (self.kind, self.conn.version(), self.conn.cipher()[0]), file=sys.stderr, flush=True)

    def run(self):
        try:
            if self.implicit:                  # TLS from the first byte: before a word of the protocol
                self.wrap()
            else:
                self.open()
            self.session()
        except Closed:
            pass
        except (OSError, ValueError) as e:    # a client that is no client, or no TLS client
            if os.environ.get("YUKIKAZE_MAIL_SERVER_VERBOSE"):
                print("session %s: %r" % (self.kind, e), file=sys.stderr, flush=True)
        finally:
            try:
                self.conn.close()
            except OSError:
                pass

    def session(self):
        if self.kind == "echo":
            while True:
                data = self.conn.recv(65536)
                if not data:
                    self.bye(True)
                self.send(data)
        self.send(b"* OK fake IMAP ready\r\n" if self.kind == "imap" else b"+OK fake POP3 ready\r\n")
        while True:
            word = self.read().split(b" ")
            if self.kind == "imap":
                tag, command = word[0], word[1].upper() if len(word) > 1 else b""
            else:
                tag, command = b"", word[0].upper()
            if command == b"STARTTLS":
                if not self.starttls:
                    self.send(tag + (b" NO STARTTLS not allowed\r\n" if tag else b"-ERR STARTTLS not supported\r\n"))
                    continue
                self.send(tag + (b" OK begin TLS\r\n" if tag else b"+OK begin TLS\r\n"))
                self.wrap()
            elif command in (b"USER", b"LOGIN"):
                self.account = word[1] if command == b"USER" else (word[2].strip(b'"') if len(word) > 2 else b"")
                if self.account.startswith(b"gone"):
                    self.bye(False)
                if tag:
                    self.send(tag + (b" NO [AUTHENTICATIONFAILED] not you\r\n" if self.account.startswith(b"refuse")
                                     else b" OK logged in\r\n"))
                else:
                    self.send(b"-ERR [AUTH] not you\r\n" if self.account.startswith(b"refuse") else b"+OK\r\n")
            elif command == b"PASS":
                self.send(b"+OK\r\n")
            elif command in (b"STAT", b"STATUS"):
                if self.account.startswith(b"hang"):
                    time.sleep(HANG_SECONDS)
                    self.bye(False)
                if self.account.startswith(b"long"):
                    self.send(tag + b"* " + b"9" * 5000 + b"\r\n")
                elif self.account.startswith(b"junk"):
                    self.send(b"what is this\r\n")
                elif tag:
                    self.send(b"* STATUS INBOX (UNSEEN %d)\r\n" % digits(self.account) + tag + b" OK Status completed\r\n")
                else:
                    self.send(b"+OK %d 100\r\n" % digits(self.account))
            elif command in (b"QUIT", b"LOGOUT"):
                self.send(tag + (b" OK bye\r\n" if tag else b"+OK bye\r\n"))
                self.bye(True)
            else:
                self.send(tag + (b" BAD unknown\r\n" if tag else b"-ERR unknown\r\n"))


def serve(kind, starttls, tls13, implicit, client_cert):
    """Listens on a port of the system's choosing; -> that port."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind((HOST, 0))
    server.listen(16)

    def accept():
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            Session(conn, kind, starttls, tls13, implicit, client_cert)

    threading.Thread(target=accept, daemon=True).start()
    return server.getsockname()[1]


def main():
    global CERTIFICATE, CA
    folder = Path(sys.argv[1])
    if not all((folder / name).exists() for name in ("server.pem", "server.key", "ca.der")):
        make_certificates(folder)
    CERTIFICATE = (str(folder / "server.pem"), str(folder / "server.key"))
    CA = str(folder / "ca.pem")
    ports = [(name, serve(kind, starttls, tls13, implicit, client_cert))
             for name, kind, starttls, tls13, implicit, client_cert in PORTS]
    sys.stdout.write("READY " + " ".join("%s=%d" % port for port in ports) + "\n")
    sys.stdout.flush()
    sys.stdin.readline()                       # until the parent closes its end
    return 0


if __name__ == "__main__":
    sys.exit(main())
