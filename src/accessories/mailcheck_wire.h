// The mail checker's conversations carried over the network (mailcheck_proto is what is said; this is
// how it travels): a TCP connection to the server, over TLS from the first byte or from STARTTLS on -
// in the clear for the tests only - a line out with CRLF, a line in without; every wait bounded; what
// goes wrong put into words.  No window in it.
#pragma once
#include "../app/tls.h"
#include <ws2tcpip.h>           // getaddrinfo
#include "mailcheck_proto.h"

namespace mailcheck {

enum Protocol { kPop3 = 0, kImap = 1 };
enum Security { kClear = 0, kStartTls = 1, kImplicitTls = 2 };    // kClear: the tests' way; the settings never offer it

struct Endpoint {
    std::wstring host;         // as it was typed: resolved, and the name the certificate must carry
    int port;                  // 0 = the protocol's own port, for its way of connecting
    int protocol;              // Protocol
    int security;              // Security
    Endpoint() : port(0), protocol(kPop3), security(kImplicitTls) {}
};

// Where getting through failed.  (The words in the user's language are the window's; `detail` is the
// system's own.)
enum Fault {
    kFaultNone = 0,
    kFaultResolve,             // the server's name could not be resolved
    kFaultConnect,             // no connection could be made to it
    kFaultTls,                 // the TLS handshake failed
    kFaultCertificate          // ... because the server's certificate was refused
};

struct Failure {
    Fault fault;
    std::string detail;
    Failure() : fault(kFaultNone) {}
};

// Every line as it goes out and comes in (for the log).
typedef void (*Tap)(void* ctx, bool outgoing, const char* line, int length);

// An account and a password as they go on the wire: UTF-8.
std::string Utf8(const std::wstring& text);

class Wire : public mailproto::Channel {
public:
    Wire();
    ~Wire();
    // Who judges the server's certificate where the caller does not leave it to the system (the tests:
    // never the settings).  NULL = the system.
    void set_judge(app::CertificateJudge* judge) { judge_ = judge; }
    // Connects - and does the TLS handshake first where that is the way of it.  -> false: failure().
    bool Connect(const Endpoint& endpoint);
    // The handshake on the connection that is open, once the server agreed to STARTTLS.  -> false:
    // failure(), and the connection is closed (nothing more goes over it in the clear).
    bool Upgrade();
    void Close();
    void set_tap(Tap tap, void* ctx) {
        tap_ = tap;
        tap_ctx_ = ctx;
    }

    // mailproto::Channel
    bool Send(const std::string& line);
    int Receive(std::string* line);
    std::string trouble() const { return trouble_; }

    // For the log: "pop.example.jp:995, TLS 1.3, AES256-GCM" or "mail.example.jp:143, in the clear".
    std::string Describe() const;
    const Failure& failure() const { return failure_; }

    // 110 / 995 for POP3, 143 / 993 for IMAP: STARTTLS on the plain port.
    static int DefaultPort(int protocol, int security);
    // How long getting through, and any one read or write after that, may take (the tests shorten them).
    static void set_timeouts(int connect_ms, int wait_ms);

private:
    Wire(const Wire&);
    Wire& operator=(const Wire&);

    Endpoint endpoint_;
    std::wstring name_;              // the host as the network spells it
    SOCKET socket_;
    app::CertificateJudge* judge_;
    bool secure_;                    // the handshake is done: everything goes through tls_
    app::TlsStream tls_;
    std::string incoming_;           // bytes read of which no whole line has been made yet
    std::string trouble_;
    Failure failure_;
    Tap tap_;
    void* tap_ctx_;
};

// One whole check over a Wire: connects, the greeting, STARTTLS where it is the way, logs in, counts,
// says good-bye.  Every line goes to `tap` as well, the password masked ("PASS ***", "B1 LOGIN
// <account> ***").  The wire is left open: Close() it afterwards.
mailproto::Result Converse(const Endpoint& endpoint, const std::string& account, const std::string& password,
                           Wire* wire, Tap tap = NULL, void* tap_ctx = NULL);

}  // namespace mailcheck
