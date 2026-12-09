// Replays the mail checker's conversations with its server (src/accessories/mailcheck_proto.*) from
// tests/golden/mail_protocols.txt, which tools/ref_mail.py wrote from the RFCs: for every transcript
// of the server's side, what the client sends, line by line, and how the session ends - kind, count and
// detail.  The channel here is the transcript itself: a socket, let alone TLS, is not a transcript's to
// show (tests/mail_wire.py has those).
// Exit code = number of mismatches (and malformed lines).
//     mailcheck_proto_runner.exe tests/golden/mail_protocols.txt
#include "../src/accessories/mailcheck_proto.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <string>
#include <vector>

namespace {

int bad = 0, checked = 0, transcripts = 0, sent_lines = 0, malformed = 0;

void miss(const char* what, const std::string& expected, const std::string& got) {
    if (bad < 25)
        printf("MISMATCH transcript %d, %s: expected \"%s\", got \"%s\"\n", transcripts, what, expected.c_str(),
               got.c_str());
    bad++;
}

int hex_digit(char c) {
    return c >= '0' && c <= '9' ? c - '0' : (c >= 'a' && c <= 'f' ? c - 'a' + 10 : (c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1));
}

// "-" (there are no bytes), or "abc\xNNdef" -> bytes; false when malformed.
bool unescape(const char* text, std::string* out) {
    out->clear();
    if (strcmp(text, "-") == 0)
        return true;
    for (int i = 0; text[i];) {
        if (text[i] == '\\') {
            const int hi = hex_digit(text[i + 1] == 'x' ? text[i + 2] : -1), lo = hex_digit(text[i + 3]);
            if (hi < 0 || lo < 0)
                return false;
            *out += static_cast<char>(hi * 16 + lo);
            i += 4;
        } else {
            *out += text[i++];
        }
    }
    return true;
}

std::string show(const std::string& text) {
    // what a mismatch prints: the bytes as they stand, control characters as \xNN
    std::string out;
    for (size_t i = 0; i < text.size(); i++) {
        const unsigned char c = static_cast<unsigned char>(text[i]);
        if (c < 0x20 || c >= 0x7F) {
            char esc[8];
            sprintf(esc, "\\x%02x", c);
            out += esc;
        } else {
            out += static_cast<char>(c);
        }
    }
    return out.empty() ? "-" : out;
}

std::string show(const std::vector<std::string>& lines) {
    std::string out;
    for (size_t i = 0; i < lines.size(); i++) {
        if (i)
            out += ' ';
        out += show(lines[i]);
    }
    return out;
}

// Splits `text` at single spaces -> tokens (none for "").
std::vector<std::string> tokens(const std::string& text) {
    std::vector<std::string> out;
    if (text.empty())
        return out;
    size_t at = 0;
    for (;;) {
        const size_t space = text.find(' ', at);
        out.push_back(text.substr(at, space == std::string::npos ? std::string::npos : space - at));
        if (space == std::string::npos)
            break;
        at = space + 1;
    }
    return out;
}

// The server's side of a transcript, behind mailproto::Channel - as ref_mail.py's Server.
class ScriptChannel : public mailproto::Channel {
public:
    explicit ScriptChannel(const std::vector<std::string>& items) : items_(items), next_(0), broken_(false) {}

    bool Send(const std::string& line) {
        sent_.push_back(line);                    // whether it went or not, it was tried: that is what is compared
        return dead_.empty() && !broken_;
    }

    int Receive(std::string* line) {
        for (;;) {
            if (!dead_.empty())
                return 0;
            if (next_ == items_.size()) {         // nothing offered any more: the server closed the connection
                dead_ = kClosed;
                return 0;
            }
            const std::string& item = items_[next_++];
            if (item == "!close") {
                dead_ = kClosed;
                return 0;
            }
            if (item == "!timeout") {
                dead_ = "timed out";
                return 0;
            }
            if (item == "!long")
                return -1;
            if (item == "!broken") {              // lines still arrive; nothing goes out any more
                broken_ = true;
                continue;
            }
            *line = item;
            return 1;
        }
    }

    std::string trouble() const { return !dead_.empty() ? dead_ : (broken_ ? kReset : ""); }
    const std::vector<std::string>& sent() const { return sent_; }

private:
    static const char* kClosed;
    static const char* kReset;
    const std::vector<std::string>& items_;
    std::vector<std::string> sent_;
    std::string dead_;                            // why nothing more comes ("" = it may still)
    size_t next_;
    bool broken_;
};

const char* ScriptChannel::kClosed = "the server closed the connection";
const char* ScriptChannel::kReset = "the connection was reset";

const char* const kKinds[] = {"ok", "invalid", "refused", "lost", "garbled"};

// The items that are not lines.
bool mark(const std::string& item) {
    return item == "!close" || item == "!timeout" || item == "!long" || item == "!broken";
}

struct Transcript {
    bool pop3, starttls;
    std::string account, password, detail;
    std::vector<std::string> items, sent;
    mailproto::Kind kind;
    int count;
};

// "T proto tls account password | items = sent ; kind count detail" -> false when malformed.
bool parse(const std::string& line, Transcript* t) {
    const size_t bar = line.find(" | "), eq = line.find(" = "), semi = line.find(" ; ");
    if (line.compare(0, 2, "T ") != 0 || bar == std::string::npos || eq == std::string::npos || semi == std::string::npos ||
        bar > eq || eq > semi)
        return false;
    const std::vector<std::string> head = tokens(line.substr(2, bar - 2)), end = tokens(line.substr(semi + 3));
    if (head.size() != 4 || end.size() != 3)
        return false;
    t->pop3 = head[0] == "pop3";
    if (!t->pop3 && head[0] != "imap")
        return false;
    t->starttls = head[1] == "1";
    int kind = -1;
    for (int k = 0; k < 5; k++)
        if (end[0] == kKinds[k])
            kind = k;
    if (kind < 0)
        return false;
    t->kind = static_cast<mailproto::Kind>(kind);
    t->count = atoi(end[1].c_str());
    const std::vector<std::string> items = tokens(line.substr(bar + 3, eq - bar - 3)),
                         sent = tokens(line.substr(eq + 3, semi - eq - 3));
    if (!unescape(head[2].c_str(), &t->account) || !unescape(head[3].c_str(), &t->password) ||
        !unescape(end[2].c_str(), &t->detail))
        return false;
    std::string line_bytes;
    for (size_t i = 0; i < items.size(); i++) {   // the marks stand as written; a line is an escaped token
        if (mark(items[i])) {
            t->items.push_back(items[i]);
        } else if (!unescape(items[i].c_str(), &line_bytes)) {
            return false;
        } else {
            t->items.push_back(line_bytes);
        }
    }
    for (size_t i = 0; i < sent.size(); i++) {
        if (!unescape(sent[i].c_str(), &line_bytes))
            return false;
        t->sent.push_back(line_bytes);
    }
    return true;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: mailcheck_proto_runner.exe tests/golden/mail_protocols.txt\n");
        return 1;
    }
    FILE* f = fopen(argv[1], "r");
    if (!f) {
        perror(argv[1]);
        return 1;
    }
    setvbuf(stdout, NULL, _IONBF, 0);
    std::vector<char> buf(64 * 1024);
    int lines = 0;
    while (fgets(&buf[0], static_cast<int>(buf.size()), f)) {
        std::string line(&buf[0]);
        while (!line.empty() && (line[line.size() - 1] == '\n' || line[line.size() - 1] == '\r'))
            line.erase(line.size() - 1);
        if (line.empty() || line[0] == '#')
            continue;
        lines++;
        transcripts = lines;
        Transcript t;
        if (!parse(line, &t)) {
            malformed++;
            bad++;
            if (bad <= 25)
                printf("MALFORMED line %d: %s\n", lines, line.c_str());
            continue;
        }
        ScriptChannel channel(t.items);
        const mailproto::Result r = t.pop3 ? mailproto::Pop3Session(channel, t.starttls, t.account, t.password)
                                           : mailproto::ImapSession(channel, t.starttls, t.account, t.password);
        checked++;
        sent_lines += static_cast<int>(t.sent.size());
        if (channel.sent() != t.sent)
            miss("what it sends", show(t.sent), show(channel.sent()));
        else
            checked++;
        if (r.kind != t.kind)
            miss("how it ends", kKinds[t.kind], kKinds[r.kind]);
        else
            checked++;
        if (r.count != t.count) {
            char expected[16], got[16];
            sprintf(expected, "%d", t.count);
            sprintf(got, "%d", r.count);
            miss("the count", expected, got);
        } else
            checked++;
        if (r.detail != t.detail)
            miss("the detail", show(t.detail), show(r.detail));
        else
            checked++;
    }
    fclose(f);

    printf("mail protocols: %d transcripts, %d lines sent, %d checks, %d mismatch(es), %d malformed\n", lines,
           sent_lines, checked, bad, malformed);
    return bad;
}
