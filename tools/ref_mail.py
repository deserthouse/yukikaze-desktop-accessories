"""An independent reference of the mail checker's conversations with its server (src/accessories/
mailcheck_proto.*), written from the RFCs - POP3 (1939), IMAP (3501), STARTTLS (2595 / 3501) - and the
transcripts it is held to.

    python -I -X utf8 tools/ref_mail.py          # rewrite tests/golden/mail_protocols.txt

A transcript is the server's side of one session, item by item, and what the client must make of it:
what it sends, in order, and how it ends.  tests/mailcheck_proto_runner.cpp replays each one against
the C++ client.  The items of a transcript:

    <escaped line>     a line the server sends (no CRLF)
    !close             the server closes the connection
    !timeout           nothing more comes before the client gives up
    !long              a line longer than 4096 characters
    !broken            after it nothing goes out any more, though lines still arrive

What the client sends is written after "=".  After ";" comes the end: ok <count> / invalid / refused /
lost / garbled, and the detail (the server's words, the channel's, or the protocol's; "-" when there is
none).
"""
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden"

LONG = b"a line longer than 4096 characters"
CLOSED = b"the server closed the connection"
TIMED_OUT = b"timed out"
RESET = b"the connection was reset"
MARKS = ("!close", "!timeout", "!long", "!broken")
INT_MAX = 2 ** 31 - 1
SEED = 20261209


def esc(data):
    """Bytes as an ASCII token: every byte but a letter or a digit is \\xNN when it is not printable, or
    is a space, or is one of the format's own marks (! " \\ | = ; ~); "-" when there are none."""
    plain = set(range(0x23, 0x7F)) - {0x5C, 0x7C, 0x3D, 0x3B, 0x7E}
    if not data:
        return "-"
    return "".join(chr(b) if b in plain else "\\x%02x" % b for b in data)


class Server:
    """The server's side of a transcript - its items being lines as bytes, or the four marks - and what
    the client managed to send."""

    def __init__(self, items):
        self.items, self.offered, self.sent, self.dead, self.broken = list(items), list(items), [], None, False

    def receive(self):
        """-> (1, line) / (0, "") when the connection is gone / (-1, "") when the line is too long."""
        while True:
            if self.dead:
                return 0, b""
            if not self.items:
                self.dead = CLOSED
                return 0, b""
            item = self.items.pop(0)
            if item == "!close":
                self.dead = CLOSED
                return 0, b""
            if item == "!timeout":
                self.dead = TIMED_OUT
                return 0, b""
            if item == "!long":
                return -1, b""
            if item == "!broken":
                self.broken = True          # lines still arrive; nothing goes out any more
                continue
            return 1, item

    def send(self, line):
        """-> whether it went: what was tried is kept either way.  Nothing is sent once a session ended
        in `lost` - so every line but one after a "!broken" went to a live connection."""
        self.sent.append(line)
        return self.dead is None and not self.broken

    def trouble(self):
        return self.dead or (RESET if self.broken else b"")

    def consumed(self):
        return self.offered[:len(self.offered) - len(self.items)]


class Over(Exception):
    """How a session ended early: (kind, detail)."""

    def __init__(self, kind, detail=b""):
        Exception.__init__(self, kind)
        self.kind, self.detail = kind, detail


def take(server):
    """One line off the server."""
    got, line = server.receive()
    if got == 0:
        raise Over("lost", server.trouble())
    if got == -1:
        raise Over("garbled", LONG)
    return line


def number(digits):
    """The count in a run of digits, stopping at INT_MAX (the C++ does not overflow either)."""
    return min(int(digits), INT_MAX)


def usable(account, password):
    """-> None when both may go on the wire, else why one may not: (kind, detail)."""
    if not account:
        return "invalid", b"account empty"
    if not password:
        return "invalid", b"password empty"
    if re.search(rb"[\r\n\x00]", account):
        return "invalid", b"account has CR, LF or NUL"
    if re.search(rb"[\r\n\x00]", password):
        return "invalid", b"password has CR, LF or NUL"
    return None


def farewell(server, over, goodbye):
    """What the client says once it has begun the conversation and it went wrong: the goodbye line -
    except when the connection is gone, when there is nobody left to hear it."""
    if over.kind != "lost":
        server.send(goodbye)


def ends(over):
    """An Over as the end of a session: (kind, count, detail)."""
    return over.kind, 0, over.detail


# ------------------------------------------------------------------ POP3

# The status indicators in either case (the C++ reads them so too): a server that says "+ok" means +OK,
# and nothing is gained by refusing to understand it.
POP3_OK = re.compile(rb"\+OK(?: |$)", re.IGNORECASE)
POP3_ERR = re.compile(rb"-ERR(?: |$)", re.IGNORECASE)
POP3_STAT = re.compile(rb"\+OK +(\d+)(?: |$)", re.IGNORECASE)


def pop3_command(server, command):
    """Sends `command` and reads its status line; -> the line when it is +OK."""
    if not server.send(command):
        raise Over("lost", server.trouble())
    line = take(server)
    if POP3_ERR.match(line):
        raise Over("refused", line)
    if not POP3_OK.match(line):
        raise Over("garbled", line)
    return line


def pop3(server, starttls, account, password):
    """-> (kind, count, detail)."""
    try:
        line = take(server)                                  # the greeting
        if POP3_ERR.match(line):
            raise Over("refused", line)
        if not POP3_OK.match(line):
            raise Over("garbled", line)
        if starttls:
            pop3_command(server, b"STARTTLS")
        bad = usable(account, password)
        if bad:
            raise Over(bad[0], bad[1])
        try:
            for command in (b"USER " + account, b"PASS " + password):
                pop3_command(server, command)
            line = pop3_command(server, b"STAT")
            if not POP3_STAT.match(line):
                raise Over("garbled", b"no count in the STAT reply")
        except Over as over:
            farewell(server, over, b"QUIT")
            raise
        server.send(b"QUIT")
        return "ok", number(POP3_STAT.match(line).group(1)), b""
    except Over as over:
        return ends(over)


# ------------------------------------------------------------------ IMAP

def word(line, at, w):
    """Is `line` the keyword `w` (either case) at `at`, then a space or the end?"""
    end = at + len(w)
    return line[at:end].lower() == w.lower() and line[end:end + 1] in (b" ", b"")


# "* STATUS <mailbox: a quoted string, or an atom without quotes> (<attribute> <value> ...)"
STATUS_LINE = re.compile(rb'\* STATUS (?:"(?:[^"\\]|\\.)*"|[^" ]+) +\(([^)]*)\)', re.IGNORECASE)


def status_unseen(line):
    """The UNSEEN count of an untagged STATUS line, or None when the line has none."""
    m = STATUS_LINE.match(line)
    if not m:
        return None
    inside = re.split(rb" +", m.group(1))
    for a, b in zip(inside, inside[1:]):
        if a.lower() == b"unseen" and b.isdigit():
            return number(b)
    return None


def quoted(text):
    return b'"' + re.sub(rb'(["\\])', rb"\\\1", text) + b'"'


def imap_wait(server, tag, status=False):
    """Reads up to the line that answers command `tag`; with `status`, the UNSEEN of the last STATUS
    line seen on the way (None when there was none)."""
    unseen = None
    while True:
        line = take(server)
        if word(line, 0, b"*"):                              # untagged
            if word(line, 2, b"BYE"):
                raise Over("lost", line)
            if status and word(line, 2, b"STATUS"):
                n = status_unseen(line)
                if n is not None:
                    unseen = n
            continue
        if line.startswith(tag + b" "):
            rest = line[len(tag) + 1:]
            if word(rest, 0, b"OK"):
                return unseen
            if word(rest, 0, b"NO"):
                raise Over("refused", line)
        raise Over("garbled", line)                          # BAD, another tag, a continuation, junk


def imap(server, starttls, account, password):
    """-> (kind, count, detail)."""
    try:
        greeting = take(server)
        if not word(greeting, 0, b"*"):
            raise Over("garbled", greeting)
        if word(greeting, 2, b"BYE"):
            raise Over("refused", greeting)
        if not word(greeting, 2, b"OK") and not word(greeting, 2, b"PREAUTH"):
            raise Over("garbled", greeting)
        # What the greeting said counts for nothing once the handshake begins (RFC 3501, 6.2.1): a
        # PREAUTH before STARTTLS is forgotten, and the count logs in.
        preauthorized = not starttls and word(greeting, 2, b"PREAUTH")
        if starttls:
            if not server.send(b"A1 STARTTLS"):
                raise Over("lost", server.trouble())
            imap_wait(server, b"A1")
        if not preauthorized:
            bad = usable(account, password)
            if bad:
                raise Over(bad[0], bad[1])
            if not server.send(b"B1 LOGIN " + quoted(account) + b" " + quoted(password)):
                raise Over("lost", server.trouble())
            try:
                imap_wait(server, b"B1")
            except Over as over:
                farewell(server, over, b"B3 LOGOUT")
                raise
        try:
            if not server.send(b"B2 STATUS INBOX (UNSEEN)"):
                raise Over("lost", server.trouble())
            unseen = imap_wait(server, b"B2", status=True)
            if unseen is None:
                raise Over("garbled", b"no STATUS response")
        except Over as over:
            farewell(server, over, b"B3 LOGOUT")
            raise
        server.send(b"B3 LOGOUT")
        return "ok", unseen, b""
    except Over as over:
        return ends(over)


SESSIONS = {"pop3": pop3, "imap": imap}


def line_for(protocol, starttls, account, password, items):
    """One transcript vector line."""
    server = Server(items)
    kind, count, detail = SESSIONS[protocol](server, starttls, account, password)
    return "T %s %d %s %s | %s = %s ; %s %d %s" % (
        protocol, starttls, esc(account), esc(password),
        " ".join(s if s in MARKS else esc(s) for s in server.consumed()),
        " ".join(esc(s) for s in server.sent), kind, count, esc(detail))


# ------------------------------------------------------------------ the transcripts

ACCOUNTS = [b"yukikaze", b"bunny", b'a"b\\c', b"yuki kaze", "雪風".encode("utf-8"), b"x" * 80, b"tomo@example.jp"]
PASSWORDS = [b"sylph", b"p w", b'"quoted"', "パス".encode("utf-8"), b"<secret>&*", b" " * 3, b"0"]
ACCOUNTS_BAD = [b"", b"line\rbreak", b"nul\x00byte", b"\n"]
PASSWORDS_BAD = [b"", b"cr\r", b"nl\n", b"\x00"]


def pick(rng):
    """An account and a password that may go on the wire - or one that may not."""
    roll = rng.random()
    if roll < 0.12:
        return rng.choice(ACCOUNTS_BAD), rng.choice(PASSWORDS)
    if roll < 0.24:
        return rng.choice(ACCOUNTS), rng.choice(PASSWORDS_BAD)
    return rng.choice(ACCOUNTS), rng.choice(PASSWORDS)


POP3_STAGES = {
    "greeting": ([b"+OK POP3 ready", b"+OK Dovecot ready.", b"+OK [CAPA TOP USER UIDL] pie", b"+OK <1896.697170952@dbc.mtview.ca.us> POP3 ready",
                  b"+ok"],
                 [b"-ERR", b"-ERR server shutting down", b"-ERR [SYS/PERM] not allowed"],
                 [b"* OK", b"220 mail.example.jp ESMTP", b"+OKAY", b"", b"+OK\x00hidden"]),
    "starttls": ([b"+OK Begin TLS negotiation now"], [b"-ERR STARTTLS not supported", b"-ERR TLS is already active"],
                 [b"+OK."]),
    "user": ([b"+OK", b"+OK user accepted", b"+OK Welcome; -ERR is only a word here", b"+ok"],
             [b"-ERR [AUTH] invalid credentials", b"-ERR", b"-ERR [IN-USE] mailbox locked"],
             [b"* OK", b"+OK\x00 x", b"200 fine"]),
    "pass": ([b"+OK", b"+OK logged in.", b"+OK 2 messages"],
             [b"-ERR [AUTH] Password failed", b"-ERR authentication failed"],
             [b"+ OK", b"PASS OK", b""]),
    "stat": ([b"+OK 3 1234", b"+OK 0 0", b"+OK  7  90", b"+OK 100 1", b"+OK 2147483647 0", b"+OK 1 0"],
             [b"-ERR", b"-ERR [SYS/PERM] stat failed"], [b"+OK", b"+OK abc", b"+OK 3abc", b"+OK x y", b"+OK3 4", b"+OK -1 5"]),
}
SPECIALS = ["!close", "!timeout", "!long"]


def stage_line(rng, stage, specials=True):
    """What the server answers one POP3 stage: usually well, sometimes not, occasionally nothing."""
    roll = rng.random()
    if specials and roll < 0.07:
        return rng.choice(SPECIALS)
    if roll < 0.30:
        return rng.choice(POP3_STAGES[stage][1])
    if roll < 0.42:
        return rng.choice(POP3_STAGES[stage][2])
    return rng.choice(POP3_STAGES[stage][0])


def random_pop3(rng):
    starttls = rng.random() < 0.5
    items = [stage_line(rng, "greeting")]
    if starttls:
        items.append(stage_line(rng, "starttls"))
    items += [stage_line(rng, "user"), stage_line(rng, "pass"), stage_line(rng, "stat")]
    return "pop3", starttls, pick(rng), items


IMAP_GREETINGS = [b"* OK [CAPABILITY IMAP4rev1 LITERAL+ SASL-IR LOGIN-REFERRALS ID ENABLE IDLE STARTTLS AUTH=PLAIN] Dovecot ready.",
                  b"* OK Gimap ready for requests from 203.0.113.7 xi0 sm", b"* OK The Microsoft Exchange IMAP4 service is ready. [TQBWAA==]",
                  b"* OK [CAPABILITY IMAP4rev1 STARTTLS AUTH=PLAIN] Courier-IMAP ready. Copyright 1998-2011",
                  b"* PREAUTH IMAP4rev1 Dummy server ready", b"* ok lowercase ready"]
IMAP_JUNK = [b"+OK POP3 server ready", b"* O.K. ready", b"OK ready", b"*", b"*  OK double space", b"* NO Server too busy"]
IMAP_BYE = [b"* BYE Auto-logout; idle for too long", b"* bye"]
IMAP_NOISE = [b"* 1 EXISTS", b"* OK [ALERT] Hello there", b"* RECENT 0", b"* CAPABILITY IMAP4rev1 IDLE",
              b"* FLAGS (\\Answered \\Flagged \\Deleted \\Seen)", b"* ok untagged lowercase", b"* STATUS INBOX (UNSEEN 5)"]
IMAP_STARTTLS_OK = [b"A1 OK Begin TLS negotiation now", b"A1 ok"]
IMAP_STARTTLS_NO = [b"A1 NO STARTTLS failure: System I/O error", b"A1 NO"]
IMAP_STARTTLS_BAD = [b"A1 BAD Command not recognized", b"A1 bad"]
IMAP_LOGIN_OK = [b"B1 OK LOGIN", b"B1 OK [CAPABILITY IMAP4rev1 IDLE] Logged in", b"B1 ok Done"]
IMAP_LOGIN_NO = [b"B1 NO [AUTHENTICATIONFAILED] Authentication failed.", b"B1 NO Login failed.", b"B1 no"]
IMAP_LOGIN_BAD = [b"B1 BAD invalid command", b"B1 BAD", b"B1 bad syntax"]
IMAP_TAGGED_JUNK = [b"+ Ready for literal", b"Z9 OK other tag", b"B1", b"B1 FINE", b"B10 OK not yours", b""]
IMAP_STATUSES = [b"* STATUS INBOX (UNSEEN 3)", b'* STATUS "INBOX" (MESSAGES 231 RECENT 0 UNSEEN 3)',
                 b"* status inbox (unseen 12)", b"* STATUS INBOX (MESSAGES 40 UNSEEN 0)",
                 b"* STATUS INBOX (RECENT 0 UIDNEXT 1234 UNSEEN 5)", b'* STATUS "IN BOX" (UNSEEN 2)',
                 b"* STATUS INBOX  (UNSEEN 4)", b"* STATUS INBOX (UNSEEN 7 UNSEEN 9)", b"* STATUS INBOX (unseen 1 MESSAGES 1)",
                 b"* STATUS INBOX (UNSEEN  6 )", b'* STATUS "a\\"b" (UNSEEN 8)', b"* STATUS INBOX (UNSEEN 2147483647)"]
IMAP_STATUS_NONE = [b"* STATUS INBOX (MESSAGES 3)", b"* STATUS INBOX (UNSEEN x)", b"* STATUS INBOX ()", b"* LSUB INBOX (UNSEEN 5)",
                    b"* STATUS INBOX UNSEEN 5", b"* SEARCH 1 2 3", b"* 3 EXISTS", b"* STATUS INBOX (UNSEENLY 5)",
                    b'* STATUS "Unbalanced (UNSEEN 5)', b"* STATUS  INBOX (UNSEEN 1)", b"* STATUS INBOX (UNSEEN)",
                    b"* STATUS INBOX junk (UNSEEN 5)", b"* STATUS INBOX\t(UNSEEN 5)"]
IMAP_STATUS_OK = [b"B2 OK Status completed", b"B2 OK"]
IMAP_STATUS_NO = [b"B2 NO Mailbox doesn't exist: INBOX"]
IMAP_STATUS_BAD = [b"B2 BAD Error in IMAP command STATUS: Invalid arguments"]


def greeted(item):
    """Whether the client takes `item` for an IMAP greeting it can go on with."""
    return item[0:1] == b"*" and not word(item, 2, b"BYE") and (word(item, 2, b"OK") or word(item, 2, b"PREAUTH"))


def imap_noise(rng):
    """0..3 untagged lines a server sends on its own account."""
    return [rng.choice(IMAP_NOISE) for _ in range(rng.randint(0, 3))]


def imap_login_stage(rng, items):
    """What answers LOGIN: untagged lines, then the tagged one; -> whether it was answered well."""
    roll = rng.random()
    items += imap_noise(rng)
    if roll < 0.08:
        items.append(rng.choice(SPECIALS))
        return False
    if roll < 0.14:
        items.append(rng.choice(IMAP_BYE))
        return False
    if roll < 0.22:
        items.append(rng.choice(IMAP_TAGGED_JUNK))
        return False
    if roll < 0.32:
        items.append(rng.choice(IMAP_LOGIN_NO))
        return False
    if roll < 0.38:
        items.append(rng.choice(IMAP_LOGIN_BAD))
        return False
    items.append(rng.choice(IMAP_LOGIN_OK))
    return True


def imap_status_stage(rng, items):
    """What answers STATUS INBOX (UNSEEN): untagged lines, the STATUS line, the tagged one."""
    roll = rng.random()
    items += imap_noise(rng)
    if roll < 0.07:
        items.append(rng.choice(SPECIALS))
    elif roll < 0.12:
        items.append(rng.choice(IMAP_BYE))
    elif roll < 0.20:
        items.append(rng.choice(IMAP_TAGGED_JUNK))
    elif roll < 0.34:
        items += [rng.choice(IMAP_STATUSES), rng.choice(IMAP_STATUS_NO)]
    elif roll < 0.42:
        items += [rng.choice(IMAP_STATUSES), rng.choice(IMAP_STATUS_BAD)]
    elif roll < 0.56:
        items += [rng.choice(IMAP_STATUS_NONE), rng.choice(IMAP_STATUS_OK)]
    elif roll < 0.66:
        items += [rng.choice(IMAP_STATUSES), rng.choice(IMAP_STATUSES), rng.choice(IMAP_STATUS_OK)]
    elif roll < 0.74:
        items.append(rng.choice(IMAP_STATUS_OK))            # OK without any STATUS line
    else:
        items += [rng.choice(IMAP_STATUSES), rng.choice(IMAP_STATUS_OK)]


def imap_random(rng):
    """A generated IMAP session: the greeting, STARTTLS, LOGIN and STATUS, each answered well or not,
    with untagged lines in between; whatever follows a stage that ended the session is never read."""
    starttls = rng.random() < 0.5
    roll = rng.random()
    if roll < 0.05:
        greeting = rng.choice(IMAP_JUNK)
    elif roll < 0.09:
        greeting = rng.choice(IMAP_BYE)
    elif roll < 0.13:
        greeting = rng.choice(SPECIALS)
    else:
        greeting = rng.choice(IMAP_GREETINGS)
    items = [greeting]
    account, password = pick(rng)
    if not greeted(greeting):
        return "imap", starttls, (account, password), items
    up = greeting                                       # the conversation goes on from here
    if starttls:
        items += imap_noise(rng)
        roll = rng.random()
        if roll < 0.06:
            items.append(rng.choice(SPECIALS))
            return "imap", starttls, (account, password), items
        if roll < 0.12:
            items.append(rng.choice(IMAP_BYE))
            return "imap", starttls, (account, password), items
        if roll < 0.80:
            items.append(rng.choice(IMAP_STARTTLS_OK))
        elif roll < 0.92:
            items.append(rng.choice(IMAP_STARTTLS_NO))
            return "imap", starttls, (account, password), items
        else:
            items.append(rng.choice(IMAP_STARTTLS_BAD))
            return "imap", starttls, (account, password), items
    preauthorized = not starttls and word(greeting, 2, b"PREAUTH")
    if preauthorized or imap_login_stage(rng, items):
        imap_status_stage(rng, items)
    return "imap", starttls, (account, password), items


CHAOS = [b" ", b'"', b"\\", b"(", b")", b"*", b"+", b"-", b"O", b"K", b"E", b"R", b"S", b"U", b"N", b"0", b"9", b"\t", b"\x00",
         b"\xff", b"B", b"1", b"2", b"3", b"A", b"L", b"T"]


def mangle(rng, line):
    """A server line with something small wrong with it: a character gone, one too many, two swapped, or
    a letter in the other case - what tells two readers of the same RFC apart."""
    out = bytearray(line)
    if not out:
        return bytes(out)
    at = rng.randrange(len(out))
    roll = rng.random()
    if roll < 0.3:
        del out[at]
    elif roll < 0.6:
        out.insert(at, rng.choice(CHAOS)[0])
    elif roll < 0.8 and at + 1 < len(out):
        out[at], out[at + 1] = out[at + 1], out[at]
    elif 65 <= out[at] <= 90 or 97 <= out[at] <= 122:
        out[at] ^= 0x20
    else:
        out[at] = rng.choice(CHAOS)[0]
    return bytes(out)


def rough(rng, items):
    """A session's lines, half of them mangled."""
    return [item if item in MARKS or rng.random() < 0.5 else mangle(rng, item) for item in items]


def break_in(rng, items):
    """Now and then a connection that keeps delivering but takes nothing any more."""
    if items and rng.random() < 0.15:
        items.insert(rng.randrange(len(items)), "!broken")
    return items


def handwritten():
    """The transcripts written by hand: each pins a rule of the conversation."""
    lines = []

    def run(protocol, starttls, account, password, items):
        lines.append(line_for(protocol, starttls, account, password, items))

    y, s = b"yukikaze", b"sylph"
    dovecot, gimap, courier = IMAP_GREETINGS[0], IMAP_GREETINGS[1], IMAP_GREETINGS[3]
    # POP3
    run("pop3", False, y, s, [b"+OK POP3 ready", b"+OK", b"+OK", b"+OK 3 1234", b"+OK"])
    run("pop3", True, y, s, [b"+OK POP3 ready", b"+OK Begin TLS", b"+OK", b"+OK", b"+OK 1 500", b"+OK bye"])
    run("pop3", True, y, s, [b"-ERR not welcome"])
    run("pop3", False, y, s, [b"-ERR [SYS/PERM] not allowed"])
    run("pop3", False, y, s, [b"220 mail ESMTP"])
    run("pop3", False, y, s, [])
    run("pop3", False, y, s, ["!timeout"])
    run("pop3", True, y, s, [b"+OK ready", b"-ERR STARTTLS not supported"])
    run("pop3", True, y, s, [b"+OK ready", b"+OK."])
    run("pop3", True, y, s, [b"+OK ready", "!close"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK Welcome; -ERR is only a word here", b"+OK", b"+OK 0 0", b"+OK"])
    run("pop3", False, y, s, [b"+OK ready", b"-ERR [AUTH] invalid credentials"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK", b"-ERR [AUTH] Password failed"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK", b"+OK", b"-ERR stat failed"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK", b"+OK", b"+OK"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK", b"+OK", b"+OK abc def"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK", b"+OK", b"+OK 3abc"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK", b"+OK", b"+OK 2147483647 0", b"+OK"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK", b"+OK", b"+OK 99999999999999999999 0", b"+OK"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK", b"+OK", b"+OK 9 90", b"+OK"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK", b"+OK", b"+OK3 4"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK", b"+OK", b"+OK  12  34", b"+OK"])
    for cut in range(5):                        # the server goes away after 0..4 lines: no QUIT then
        run("pop3", False, y, s, [b"+OK ready", b"+OK", b"+OK", b"+OK 2 2", b"+OK"][:cut] + ["!close"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK", "!timeout"])
    run("pop3", False, y, s, [b"+OK ready", b"+OK", "!broken", b"+OK", b"+OK 2 2", b"+OK"])   # PASS does not go out
    run("pop3", False, y, s, ["!broken", b"+OK ready", b"+OK"])                             # not even USER
    run("pop3", False, y, s, ["!long"])
    run("pop3", True, y, s, [b"+OK ready", b"+OK", "!long"])
    run("pop3", False, b"", s, [b"+OK ready"])
    run("pop3", False, b"", b"", [b"+OK ready"])
    run("pop3", False, b"line\rbreak", s, [b"+OK ready"])
    run("pop3", False, y, b"nul\x00byte", [b"+OK ready"])
    run("pop3", False, b"tomo@example.jp", b"p w", [b"+OK ready", b"+OK", b"+OK", b"+OK 12 3456", b"+OK"])
    # IMAP
    run("imap", False, y, s, [dovecot, b"B1 OK LOGIN", b"* STATUS INBOX (UNSEEN 3)", b"B2 OK", b"* BYE", b"B3 OK"])
    run("imap", True, y, s, [courier, b"A1 OK Begin TLS negotiation now", b"B1 OK LOGIN",
                             b'* STATUS "INBOX" (MESSAGES 231 UNSEEN 3)', b"B2 OK"])
    run("imap", False, y, s, [b"* PREAUTH IMAP4rev1 ready", b"* STATUS INBOX (UNSEEN 1)", b"B2 OK"])
    run("imap", True, y, s, [b"* PREAUTH IMAP4rev1 ready", b"A1 OK Begin TLS", b"B1 OK",
                             b"* STATUS INBOX (UNSEEN 1)", b"B2 OK"])              # PREAUTH is forgotten: LOGIN
    run("imap", False, y, s, [b"* BYE Auto-logout"])
    run("imap", False, y, s, [b"+OK POP3 server ready"])
    run("imap", False, y, s, [b"* NO Server too busy"])
    run("imap", False, y, s, [])
    run("imap", True, y, s, [courier, b"A1 NO STARTTLS failure"])
    run("imap", True, y, s, [courier, b"* OK [ALERT] going up", b"A1 BAD command"])
    run("imap", True, y, s, [courier, b"* BYE going down", b"A1 OK never read"])
    run("imap", True, y, s, ["!broken", courier])                                # STARTTLS does not go out
    run("imap", False, y, s, [gimap, "!broken", b"B1 OK", b"* STATUS INBOX (UNSEEN 1)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"* 1 EXISTS", b"* OK [ALERT] Hello", b"B1 OK LOGIN",
                             b"* RECENT 0", b"* STATUS INBOX (UNSEEN 5)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 NO [AUTHENTICATIONFAILED] Authentication failed."])
    run("imap", False, y, s, [gimap, b"B1 BAD invalid command"])
    run("imap", False, y, s, [gimap, b"* BYE gone", b"B1 OK never read"])
    run("imap", False, y, s, [gimap, b"+ Ready for literal"])
    run("imap", False, y, s, [gimap, b"B10 OK not yours"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS INBOX (MESSAGES 3)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS INBOX (UNSEEN x)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS INBOX (UNSEEN 2)", b"* STATUS INBOX (UNSEEN 7)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS INBOX (UNSEEN 2)", b"B2 NO gone"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* BYE", b"B2 OK never read"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS INBOX (UNSEEN 2)", "!close"])
    run("imap", False, y, s, [gimap, "!timeout"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"STATUS INBOX (UNSEEN 1)", b"B2 OK"])             # no star: no STATUS
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS a (UNSEEN 1)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b'* STATUS "a b" (UNSEEN 1)', b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS  INBOX (UNSEEN 1)", b"B2 OK"])          # two spaces: none
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS INBOX (UNSEEN  4 )", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS INBOX (UNSEEN 99999999999)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b'* STATUS "Unbalanced (UNSEEN 5)', b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b'* STATUS "a\\"b" (UNSEEN 8)', b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS INBOX (UNSEENLY 5)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS INBOX junk (UNSEEN 5)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS INBOX\t(UNSEEN 5)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS  (UNSEEN 1)", b"B2 OK"])          # no mailbox
    run("imap", False, y, s, [gimap, b"B1 OK", b'* STATUS IN"BOX (UNSEEN 1)', b"B2 OK"])    # a quote in an atom
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS INBOX UNSEEN 5) (UNSEEN 3)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"B1 OK", b"* STATUS INBOX xUNSEEN 5) (UNSEEN 3)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"* STATUS INBOX (UNSEEN 5)", b"B1 OK", b"* STATUS INBOX (UNSEEN 1)", b"B2 OK"])
    run("imap", False, y, s, [gimap, b"* STATUS INBOX (UNSEEN 5)", b"B1 OK", b"B2 OK"])   # too early to count
    run("imap", False, b'a"b\\c', b"p w", [gimap, b"B1 OK", b"* STATUS INBOX (UNSEEN 9)", b"B2 OK"])
    run("imap", False, "雪風".encode("utf-8"), "パス".encode("utf-8"), [gimap, b"B1 OK", b"* STATUS INBOX (UNSEEN 0)", b"B2 OK"])
    run("imap", False, b"", s, [gimap])
    run("imap", False, y, b"cr\r", [gimap])
    return lines


def transcripts():
    """-> every transcript vector line: the hand-written ones first, then the generated - clean
    sessions, and the same again with lines mangled."""
    lines = handwritten()
    rng = random.Random(SEED)
    for mangled in (False, True):
        for _ in range(500):
            protocol, starttls, (account, password), items = random_pop3(rng)
            items = break_in(rng, items)
            lines.append(line_for(protocol, starttls, account, password, rough(rng, items) if mangled else items))
        for _ in range(600):
            protocol, starttls, (account, password), items = imap_random(rng)
            items = break_in(rng, items)
            lines.append(line_for(protocol, starttls, account, password, rough(rng, items) if mangled else items))
    return lines


HEADER = [
    "Golden vectors of the mail checker's conversations with its server - the remake's own, written twice: "
    "tools/ref_mail.py from the RFCs (POP3 1939, IMAP 3501, STARTTLS 2595 / 3501), and the C++ client "
    "(src/accessories/mailcheck_proto.*) that tests/mailcheck_proto_runner.cpp replays them against.",
    "T proto tls account password | the server's items = what the client sends ; kind count detail",
    "   proto: pop3 | imap.  tls 1: STARTTLS is asked for after the greeting (the channel's upgrade to TLS is "
    "not a transcript's to show).  Items, space separated: a line the server sends; !close = it closes the "
    "connection; !timeout = nothing more comes; !long = a line over 4096 characters; !broken = after it nothing "
    "goes out any more, though lines still arrive; when they run out, the server closes the connection.",
    "   What the client sends, in order; then how it ends: ok <count>, "
    "invalid (nothing can be sent: the account or the password is empty or has a CR / LF / NUL), refused (the "
    "server said no), lost (the connection ended), garbled (not what the protocol says), and the detail in the "
    "server's, the channel's or the protocol's words (\"-\" = none).",
    "Strings are bytes as ASCII tokens: every byte but letters and digits as \\xNN, \"-\" = none.",
]


def main():
    lines = transcripts()
    GOLDEN.mkdir(parents=True, exist_ok=True)
    path = GOLDEN / "mail_protocols.txt"
    written = len(handwritten())
    with open(path, "w", encoding="ascii", newline="\n") as f:
        for line in HEADER + ["The first %d transcripts are written by hand; the rest are generated (seed %d): clean "
                              "sessions, and the same again with half their lines mangled - a character gone, one too "
                              "many, two swapped, or a letter in the other case." % (written, SEED)]:
            f.write("# %s\n" % line)
        for line in lines:
            f.write(line + "\n")
    print("wrote %s: %d transcripts (%d by hand)" % (path.relative_to(ROOT), len(lines), written))
    return 0


if __name__ == "__main__":
    sys.exit(main())
