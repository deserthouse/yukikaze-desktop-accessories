#include "mailcheck_check.h"
#include <string.h>

namespace mailcheck {

namespace {

// What the client said, kept for the day the server says no to it (the password never comes here: the
// wire masks it before it is handed over).
void Note(void* ctx, bool outgoing, const char* line, int length) {
    if (!outgoing || length <= 0)
        return;
    static_cast<std::vector<std::string>*>(ctx)->push_back(std::string(line, length < 40 ? length : 40));
}

// Which of the conversation's steps a refusal refused: nothing was said yet (the greeting), STARTTLS,
// the login, or the count.
int RefusedAt(const std::vector<std::string>& said) {
    if (said.empty())
        return kErrGreeting;
    const std::string& last = said.back();
    const bool starttls = last.compare(0, 8, "STARTTLS") == 0 || last.compare(0, 11, "A1 STARTTLS") == 0;
    const bool counted = last.compare(0, 4, "STAT") == 0 || last.compare(0, 10, "B2 STATUS ") == 0;
    if (starttls)
        return kErrTls;
    if (counted)
        return kErrCount;
    return kErrLogin;
}

}  // namespace

int BoxOf(int result) {
    if (result == kErrHost || result == kErrConnect || result == kErrLost)
        return kBoxConnection;
    if ((result >= -7 && result <= -5) || result == kErrSettings)
        return kBoxSettings;
    return kBoxSystem;
}

Checker::Checker() : window_(NULL), message_(0), running_(0) {
}

Checker::~Checker() {
    // (a check still running is left to end by itself: the process is going, and it holds nothing back)
}

bool Checker::Start(HWND window, UINT message, const Endpoint& endpoint, const std::wstring& account,
                    const std::wstring& password) {
    if (InterlockedCompareExchange(&running_, 1, 0) != 0)
        return false;
    window_ = window;
    message_ = message;
    endpoint_ = endpoint;
    account_ = account;
    password_ = password;
    said_.clear();
    result_ = Checked();
    HANDLE thread = CreateThread(NULL, 0, &Checker::Thread, this, 0, NULL);
    if (!thread) {
        running_ = 0;
        return false;
    }
    CloseHandle(thread);                   // its end is the message it posts, not a handle of its own
    return true;
}

DWORD WINAPI Checker::Thread(void* self) {
    static_cast<Checker*>(self)->Work();
    return 0;
}

void Checker::Work() {
    Wire wire;
    const mailproto::Result r = mailcheck::Converse(endpoint_, mailcheck::Utf8(account_), mailcheck::Utf8(password_),
                                                   &wire, Note, &said_);
    wire.Close();
    Checked c;
    c.describe = wire.Describe();
    const mailcheck::Failure f = wire.failure();
    if (r.kind == mailproto::kOk) {
        c.result = r.count;
    } else if (f.fault == mailcheck::kFaultResolve) {
        c.result = kErrHost;
    } else if (f.fault == mailcheck::kFaultConnect) {
        c.result = kErrConnect;
    } else if (f.fault == mailcheck::kFaultTls) {
        c.result = kErrTls;
    } else if (f.fault == mailcheck::kFaultCertificate) {
        c.result = kErrCertificate;
    } else if (r.kind == mailproto::kInvalid) {
        c.result = kErrSettings;
    } else if (r.kind == mailproto::kLost) {
        c.result = kErrLost;
    } else if (r.kind == mailproto::kGarbled) {
        c.result = kErrCount;
    } else {
        c.result = RefusedAt(said_);
    }
    c.detail = r.detail.empty() ? f.detail : r.detail;
    result_ = c;
    InterlockedExchange(&running_, 0);
    PostMessageW(window_, message_, 1, 0);
}

}  // namespace mailcheck
