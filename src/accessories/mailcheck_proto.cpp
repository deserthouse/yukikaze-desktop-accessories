#include "mailcheck_proto.h"
#include <string.h>
#include <vector>

namespace mailproto {

namespace {

// Are the first `n` characters of `text` the word `word`, either case (ASCII only: nothing here looks
// at a byte above 127 as a letter)?
bool SameWord(const char* text, const char* word, size_t n) {
    for (size_t i = 0; i < n; i++) {
        char a = text[i], b = word[i];
        if (a >= 'A' && a <= 'Z')
            a = static_cast<char>(a + 'a' - 'A');
        if (b >= 'A' && b <= 'Z')
            b = static_cast<char>(b + 'a' - 'A');
        if (a != b)
            return false;
    }
    return true;
}

// Is `line` the keyword `word` (either case) at `at`, followed by a space or the end of the line?
bool IsWord(const std::string& line, const char* word, size_t at) {
    const size_t n = strlen(word);
    return line.size() >= at + n && SameWord(line.c_str() + at, word, n) && (line.size() == at + n || line[at + n] == ' ');
}

bool LineBreak(const std::string& text) {
    return text.find_first_of("\r\n", 0) != std::string::npos || text.find('\0') != std::string::npos;
}

bool OnlyDigits(const std::string& text) {
    if (text.empty())
        return false;
    for (size_t i = 0; i < text.size(); i++)
        if (text[i] < '0' || text[i] > '9')
            return false;
    return true;
}

// The number spelled by a run of digits (OnlyDigits has seen to that), stopping at INT_MAX: far more
// mail than anyone has unread - and the checker keeps at most 99.
int Digits(const std::string& text) {
    unsigned value = 0;
    for (size_t i = 0; i < text.size(); i++) {
        if (value > 214748364u)
            return 2147483647;                               // one more digit would not fit
        value = value * 10u + static_cast<unsigned>(text[i] - '0');
    }
    return value > 2147483647u ? 2147483647 : static_cast<int>(value);
}

// One line off the channel; when none came, `result` says what became of the connection.
int Take(Channel& channel, std::string* line, Result* result) {
    const int got = channel.Receive(line);
    if (got == 0) {
        result->kind = kLost;
        result->detail = channel.trouble().empty() ? "the connection ended" : channel.trouble();
    } else if (got < 0) {
        result->kind = kGarbled;
        result->detail = "a line longer than 4096 characters";
    }
    return got;
}

// One line onto the channel; when it could not go, `result` says what became of the connection.
bool Give(Channel& channel, const std::string& line, Result* result) {
    if (channel.Send(line))
        return true;
    result->kind = kLost;
    result->detail = channel.trouble().empty() ? "the connection ended" : channel.trouble();
    return false;
}

// Whether a session that ended this way can still be said good-bye to: the server did answer and the
// connection is up.  (Lost: there is nothing to talk to any more; invalid: nothing was ever sent.)
bool CanSayGoodbye(const Result& result) {
    return result.kind == kOk || result.kind == kRefused || result.kind == kGarbled;
}

// ---- POP3

// One command and its status line: kOk when the server said +OK (the line is in `answer` then),
// kRefused on -ERR, kGarbled on anything else, kLost when nothing came.
Result Pop3Command(Channel& channel, const std::string& command, std::string* answer) {
    Result r;
    if (!Give(channel, command, &r))
        return r;
    if (Take(channel, answer, &r) <= 0)
        return r;
    if (IsWord(*answer, "+OK", 0))
        return r;
    if (IsWord(*answer, "-ERR", 0))
        r.kind = kRefused;
    else
        r.kind = kGarbled;
    r.detail = *answer;
    return r;
}

// ---- IMAP

// "a\"b" -> "a\\\"b", in quotes: an IMAP quoted string (Usable() has seen to there being no line break).
std::string Quoted(const std::string& text) {
    std::string out = "\"";
    for (size_t i = 0; i < text.size(); i++) {
        if (text[i] == '"' || text[i] == '\\')
            out += '\\';
        out += text[i];
    }
    out += '"';
    return out;
}

// The UNSEEN count of an untagged STATUS line - "* STATUS <mailbox: an atom or a quoted string>
// (<attribute> <value> ...)" - or -1 when the line has none.
int StatusUnseen(const std::string& line) {
    size_t at = 9;                                           // behind "* STATUS" and its space
    if (at >= line.size())
        return -1;
    if (line[at] == '"') {                                   // a quoted mailbox name
        at++;
        while (at < line.size() && line[at] != '"')
            at += line[at] == '\\' ? 2 : 1;
        if (at >= line.size())
            return -1;
        at++;
    } else {                                                 // an atom
        while (at < line.size() && line[at] != ' ' && line[at] != '"')
            at++;
        if (at == 9)
            return -1;
    }
    if (at >= line.size() || line[at] != ' ')
        return -1;
    while (at < line.size() && line[at] == ' ')                  // the list comes right behind the spaces
        at++;
    if (at >= line.size() || line[at] != '(')
        return -1;
    const size_t open = at, close = line.find(')', open);
    if (close == std::string::npos)
        return -1;
    std::vector<std::string> words;                          // "<attribute> <value>" pairs, spaced out
    for (size_t i = open + 1; i < close;) {
        while (i < close && line[i] == ' ')
            i++;
        size_t j = i;
        while (j < close && line[j] != ' ')
            j++;
        if (j > i)
            words.push_back(line.substr(i, j - i));
        i = j;
    }
    for (size_t w = 0; w + 1 < words.size(); w++)
        if (words[w].size() == 6 && SameWord(words[w].c_str(), "UNSEEN", 6) && OnlyDigits(words[w + 1]))
            return Digits(words[w + 1]);
    return -1;
}

// Reads the lines up to the one that answers command `tag`; `status` = watch for untagged STATUS
// replies on the way, the last one's UNSEEN being put in `unseen`.
Result WaitTagged(Channel& channel, const char* tag, bool status, int* unseen) {
    Result r;
    bool seen = false;
    for (;;) {
        std::string line;
        if (Take(channel, &line, &r) <= 0)
            return r;
        if (IsWord(line, "*", 0)) {                          // untagged: "* 3 EXISTS", "* OK [ALERT] ...", ...
            if (IsWord(line, "BYE", 2)) {
                r.kind = kLost;                              // the server is going away
                r.detail = line;
                return r;
            }
            if (status && IsWord(line, "STATUS", 2)) {
                const int n = StatusUnseen(line);
                if (n >= 0) {
                    *unseen = n;
                    seen = true;
                }
            }
            continue;
        }
        const size_t n = strlen(tag);
        if (line.size() > n + 1 && line.compare(0, n, tag) == 0 && line[n] == ' ') {
            if (IsWord(line, "OK", n + 1)) {
                if (status && !seen) {
                    r.kind = kGarbled;
                    r.detail = "no STATUS response";
                }
                return r;
            }
            if (IsWord(line, "NO", n + 1)) {
                r.kind = kRefused;
                r.detail = line;
                return r;
            }
        }
        // BAD, another tag, a continuation: nothing to go on with
        r.kind = kGarbled;
        r.detail = line;
        return r;
    }
}

void Logout(Channel& channel) {
    channel.Send("B3 LOGOUT");                               // good manners; its answer is not waited for
}

}  // namespace

bool Usable(const std::string& account, const std::string& password, Result* result) {
    result->kind = kInvalid;
    if (account.empty())
        result->detail = "account empty";
    else if (password.empty())
        result->detail = "password empty";
    else if (LineBreak(account))
        result->detail = "account has CR, LF or NUL";
    else if (LineBreak(password))
        result->detail = "password has CR, LF or NUL";
    else
        return true;
    return false;
}

// ---- POP3

Result Pop3Prelude(Channel& channel, bool starttls) {
    Result r;
    std::string line;
    if (Take(channel, &line, &r) <= 0)
        return r;
    if (IsWord(line, "-ERR", 0)) {                           // a greeting that is a refusal
        r.kind = kRefused;
        r.detail = line;
        return r;
    }
    if (!IsWord(line, "+OK", 0)) {
        r.kind = kGarbled;
        r.detail = line;
        return r;
    }
    if (!starttls)
        return r;
    return Pop3Command(channel, "STARTTLS", &line);          // +OK: the channel may be upgraded to TLS now
}

Result Pop3Count(Channel& channel, const std::string& account, const std::string& password) {
    Result r;
    if (!Usable(account, password, &r))
        return r;
    std::string answer;
    r = Pop3Command(channel, "USER " + account, &answer);
    if (r.kind == kOk)
        r = Pop3Command(channel, "PASS " + password, &answer);
    if (r.kind == kOk)
        r = Pop3Command(channel, "STAT", &answer);
    if (r.kind == kOk) {
        // "+OK <count> <octets>": the count is the run of digits behind the status indicator and a space
        // (Pop3Command has seen to "+OK" being the status indicator)
        size_t at = 3;                                       // behind "+OK"
        while (at < answer.size() && answer[at] == ' ')
            at++;
        const size_t digits = at;
        while (at < answer.size() && answer[at] >= '0' && answer[at] <= '9')
            at++;
        if (at == digits || (at < answer.size() && answer[at] != ' ')) {
            r.kind = kGarbled;
            r.detail = "no count in the STAT reply";
        } else {
            r.count = Digits(answer.substr(digits, at - digits));
        }
    }
    if (CanSayGoodbye(r))
        channel.Send("QUIT");                                // good manners, unless the connection is gone
    return r;
}

Result Pop3Session(Channel& channel, bool starttls, const std::string& account, const std::string& password) {
    const Result prelude = Pop3Prelude(channel, starttls);
    if (prelude.kind != kOk)
        return prelude;
    return Pop3Count(channel, account, password);
}

// ---- IMAP

Result ImapPrelude(Channel& channel, bool starttls) {
    Result r;
    std::string line;
    if (Take(channel, &line, &r) <= 0)
        return r;
    if (!IsWord(line, "*", 0)) {
        r.kind = kGarbled;
        r.detail = line;
        return r;
    }
    if (IsWord(line, "BYE", 2)) {                            // shown the door before anything was asked
        r.kind = kRefused;
        r.detail = line;
        return r;
    }
    if (IsWord(line, "PREAUTH", 2))
        r.preauthorized = true;
    else if (!IsWord(line, "OK", 2)) {
        r.kind = kGarbled;
        r.detail = line;
        return r;
    }
    if (!starttls)
        return r;
    // What the greeting said counts for nothing once the handshake begins (RFC 3501, 6.2.1): a PREAUTH
    // before STARTTLS is forgotten, and the count logs in.
    if (!Give(channel, "A1 STARTTLS", &r))
        return r;
    int ignored = 0;
    return WaitTagged(channel, "A1", false, &ignored);       // kOk: the channel may be upgraded to TLS now
}

Result ImapCount(Channel& channel, const std::string& account, const std::string& password, bool preauthorized) {
    Result r;
    int ignored = 0, unseen = 0;
    if (!preauthorized) {                                    // ... otherwise straight to STATUS, no LOGIN
        if (!Usable(account, password, &r)) {
            r.preauthorized = preauthorized;
            return r;
        }
        if (Give(channel, "B1 LOGIN " + Quoted(account) + " " + Quoted(password), &r))
            r = WaitTagged(channel, "B1", false, &ignored);
    }
    if (r.kind == kOk && Give(channel, "B2 STATUS INBOX (UNSEEN)", &r))
        r = WaitTagged(channel, "B2", true, &unseen);
    if (r.kind == kOk)
        r.count = unseen;
    r.preauthorized = preauthorized;
    if (CanSayGoodbye(r))
        Logout(channel);
    return r;
}

Result ImapSession(Channel& channel, bool starttls, const std::string& account, const std::string& password) {
    const Result prelude = ImapPrelude(channel, starttls);
    if (prelude.kind != kOk)
        return prelude;
    return ImapCount(channel, account, password, prelude.preauthorized);
}

}  // namespace mailproto
