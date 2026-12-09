// The mail checker's conversations with its server, with no socket and no window in them: POP3
// (RFC 1939) and IMAP (RFC 3501) over anything that hands over one line at a time, with STARTTLS
// (RFC 2595 / 3501) where the server offers it.  The original spoke POP3 in the clear and looked for
// "-ERR" anywhere in what came back; this reads status indicators properly, caps what it will read,
// and never sends a line it could not finish.  Compared with tests/golden/mail_protocols.txt, which
// tools/ref_mail.py wrote from the same RFCs.
#pragma once
#include <string>

namespace mailproto {

enum { kMaxLine = 4096 };            // longer than any status line a server has a reason to send

// What the client talks over: one line at a time, the CRLF being the channel's to add and strip.
class Channel {
public:
    virtual ~Channel() {}
    // false when the connection is gone.
    virtual bool Send(const std::string& line) = 0;
    // 1 = a line without its CRLF; 0 = the connection ended, or timed out; -1 = a line longer than kMaxLine.
    virtual int Receive(std::string* line) = 0;
    // Why the last Send / Receive failed, in the channel's own words ("" when it did not, or it cannot say).
    virtual std::string trouble() const { return ""; }
};

enum Kind {
    kOk = 0,                // counted
    kInvalid,               // the account or the password cannot be sent at all (empty, or with a CR / LF / NUL)
    kRefused,               // the server said no: its words are in `detail`
    kLost,                  // the connection ended before an answer came
    kGarbled                // an answer that is not what the protocol says (a line too long included)
};

struct Result {
    Kind kind;
    int count;              // the messages the server holds (POP3 STAT) / has not seen read in INBOX (IMAP)
    std::string detail;     // what went wrong, in the server's words or the channel's
    bool preauthorized;     // IMAP: the greeting was PREAUTH - no LOGIN is needed
    Result() : kind(kOk), count(0), preauthorized(false) {}
};

// The account and the password as they go on the wire: UTF-8, neither empty, with no CR, LF or NUL in
// either.  -> false (and `result` = kInvalid) when one cannot be sent.
bool Usable(const std::string& account, const std::string& password, Result* result);

// ---- POP3

// The start of a session: the greeting, and - when `starttls` is asked for - the STARTTLS command.
// -> kOk once the channel may be upgraded to TLS (or, without STARTTLS, right after the greeting).
Result Pop3Prelude(Channel& channel, bool starttls);
// USER, PASS, STAT, QUIT: how many messages the server holds.
Result Pop3Count(Channel& channel, const std::string& account, const std::string& password);

// ---- IMAP

// The greeting, and STARTTLS when asked for.
Result ImapPrelude(Channel& channel, bool starttls);
// LOGIN (unless the greeting said PREAUTH), STATUS INBOX (UNSEEN), LOGOUT: how many messages in INBOX
// are not read yet.
Result ImapCount(Channel& channel, const std::string& account, const std::string& password, bool preauthorized);

// ---- both halves in one go (the transcript tests; the window does the two halves around the upgrade)
Result Pop3Session(Channel& channel, bool starttls, const std::string& account, const std::string& password);
Result ImapSession(Channel& channel, bool starttls, const std::string& account, const std::string& password);

}  // namespace mailproto
