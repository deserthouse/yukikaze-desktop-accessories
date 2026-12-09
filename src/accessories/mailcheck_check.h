// The mail checker's check on a thread of its own: a slow server, or none at all, never holds the
// window up, and what came of the check reaches the window in a message of its own.  The words the
// user reads are not made here - the numbers are the original's, and some of the remake's.
#pragma once
#include <string>
#include <vector>
#include "../win_compat.h"
#include "mailcheck_model.h"      // kBox*: which of the original's boxes an error was shown in
#include "mailcheck_wire.h"

namespace mailcheck {

// Why a check counted nothing: the original's negative numbers, and the remake's own behind them.
enum {
    kErrStartup = -1,           // Winsock could not be started
    kErrHost = -2,              // the server's name resolved to nothing
    kErrSocket = -3,            // (the original's; the remake has no socket of its own to fail)
    kErrConnect = -4,           // no connection: refused, timed out, or cut before a word came
    kErrGreeting = -5,          // the server would not have the client at all
    kErrLogin = -6,             // the account or the password was refused
    kErrCount = -8,             // the count did not come as the protocol says
    kErrTls = -9,               // the encrypted connection could not be made (STARTTLS refused included)
    kErrCertificate = -10,      // the server's certificate was refused
    kErrSettings = -11,         // the account or the password is missing
    kErrLost = -12              // the connection ended, or stayed silent, before the count
};

// Which of the original's three boxes an error would have been shown in (mailcheck::kBox*).  The
// remake puts its balloons by the same rule, with the remake's own numbers sorted in: no connection
// and a connection that broke off are the connection's fault, a missing account or password the
// settings'.
int BoxOf(int result);

struct Checked {
    int result;                 // the messages the server says it has, or a kErr*
    std::string detail;         // why it failed, in the server's or the wire's words ("" where nothing did)
    std::string describe;       // the connection, for the log: "pop.example.jp:995, TLS 1.3, AES"
    Checked() : result(0) {}
};

class Checker {
public:
    Checker();
    ~Checker();
    // Starts a check on a thread of its own.  When it is over, `window` is posted `message`, and
    // result() says what came of it.  -> false when a check is running already (nothing is started).
    bool Start(HWND window, UINT message, const Endpoint& endpoint, const std::wstring& account,
               const std::wstring& password);
    bool running() const { return running_ != 0; }
    const Checked& result() const { return result_; }

private:
    Checker(const Checker&);
    Checker& operator=(const Checker&);
    static DWORD WINAPI Thread(void* self);
    void Work();

    HWND window_;
    UINT message_;
    Endpoint endpoint_;
    std::wstring account_, password_;
    std::vector<std::string> said_;      // what the client said before the server said no
    Checked result_;
    volatile LONG running_;
};

}  // namespace mailcheck
