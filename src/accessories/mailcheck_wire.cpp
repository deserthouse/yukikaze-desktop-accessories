#include "mailcheck_wire.h"
#include <stdio.h>

namespace mailcheck {

namespace {

int g_connect_ms = 15000;           // to get through to the server
int g_wait_ms = 30000;              // for any one read or write after that
const char* const kClosed = "the server closed the connection";

void EnsureWinsock() {
    static bool ready = false;
    if (ready)
        return;
    WSADATA data;
    ready = WSAStartup(MAKEWORD(2, 2), &data) == 0;
}

std::string Narrow(const std::wstring& text) {
    std::string out;
    for (size_t i = 0; i < text.size(); i++)
        out += static_cast<char>(text[i] < 0x20 || text[i] > 0x7E ? '?' : text[i]);
    return out;
}

// The host as the network spells it: an internationalized name in the letters of ASCII.
std::wstring NetworkName(const std::wstring& host) {
    size_t i = 0;
    for (; i < host.size() && host[i] <= 0x7E; i++)
        ;
    if (i == host.size())
        return host;
    typedef int (WINAPI *FnIdnToAscii)(DWORD, LPCWSTR, int, LPWSTR, int);
    static FnIdnToAscii idn = NULL;
    static bool asked = false;
    if (!asked) {
        asked = true;                                          // (the library stays in: one handle, for the process)
        HMODULE lib = LoadLibraryW(L"normaliz.dll");
        if (lib)
            idn = reinterpret_cast<FnIdnToAscii>(GetProcAddress(lib, "IdnToAscii"));
    }
    if (!idn)
        return host;
    wchar_t ascii[256];
    const int n = idn(0, host.c_str(), -1, ascii, 256);
    return n > 0 ? std::wstring(ascii) : host;
}

std::string ResolveErrorText(int code) {
    switch (code) {
        case WSAHOST_NOT_FOUND: return "no such server";
        case WSATRY_AGAIN: return "the name service did not answer";
        case WSANO_RECOVERY: return "the name service failed";
        case WSANO_DATA: return "the server has no address";
        default: break;
    }
    char text[48];
    sprintf(text, "socket error %d", code);
    return text;
}

// connect() with a limit on how long it may take: the socket is non-blocking until it is through.
bool ConnectWithin(SOCKET s, const sockaddr* addr, int len, int ms, std::string* trouble) {
    u_long nonblocking = 1;
    if (ioctlsocket(s, FIONBIO, &nonblocking) != 0) {
        *trouble = app::SocketTrouble();
        return false;
    }
    if (connect(s, addr, len) == SOCKET_ERROR) {
        if (WSAGetLastError() != WSAEWOULDBLOCK) {
            *trouble = app::SocketTrouble();
            return false;
        }
        fd_set writes, errors;
        FD_ZERO(&writes);
        FD_ZERO(&errors);
        FD_SET(s, &writes);
        FD_SET(s, &errors);
        timeval limit;
        limit.tv_sec = ms / 1000;
        limit.tv_usec = (ms % 1000) * 1000;
        const int ready = select(1, NULL, &writes, &errors, &limit);
        if (ready <= 0) {
            *trouble = ready == 0 ? "timed out" : app::SocketTrouble();
            return false;
        }
        int error = 0, size = sizeof(error);
        if (getsockopt(s, SOL_SOCKET, SO_ERROR, reinterpret_cast<char*>(&error), &size) != 0 || error != 0) {
            *trouble = error != 0 ? app::SocketErrorText(error) : app::SocketTrouble();
            return false;
        }
    }
    nonblocking = 0;
    if (ioctlsocket(s, FIONBIO, &nonblocking) != 0) {
        *trouble = app::SocketTrouble();
        return false;
    }
    return true;
}

bool SendAll(SOCKET s, const std::string& data) {
    size_t at = 0;
    while (at < data.size()) {
        const int sent = send(s, data.data() + at, static_cast<int>(data.size() - at), 0);
        if (sent <= 0)
            return false;
        at += static_cast<size_t>(sent);
    }
    return true;
}

// The tap Converse installs: the password is masked before anything else sees a line.
struct Listener {
    Tap tap;
    void* ctx;
};

void MaskingTap(void* listener, bool outgoing, const char* line, int length) {
    Listener* ear = static_cast<Listener*>(listener);
    std::string shown(line, length);
    if (outgoing && shown.compare(0, 5, "PASS ") == 0) {
        shown = "PASS ***";
    } else if (outgoing && shown.compare(0, 9, "B1 LOGIN ") == 0) {
        // "B1 LOGIN "<account>" "<password>"": the account stands (quoted, as it goes), the password not
        size_t at = 10;                                         // behind the account's opening quote
        for (; at < shown.size(); at++) {
            if (shown[at] == '\\')
                at++;
            else if (shown[at] == '"') {
                at++;
                break;
            }
        }
        shown = "B1 LOGIN " + shown.substr(9, at - 9) + " ***";
    }
    ear->tap(ear->ctx, outgoing, shown.data(), static_cast<int>(shown.size()));
}

mailproto::Result Lost(const std::string& detail) {
    mailproto::Result r;
    r.kind = mailproto::kLost;
    r.detail = detail;
    return r;
}

}  // namespace

std::string Utf8(const std::wstring& text) {
    if (text.empty())
        return std::string();
    const int size = WideCharToMultiByte(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), NULL, 0, NULL, NULL);
    std::string out(static_cast<size_t>(size > 0 ? size : 0), '\0');
    if (size > 0)
        WideCharToMultiByte(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), &out[0], size, NULL, NULL);
    return out;
}

Wire::Wire() : socket_(INVALID_SOCKET), judge_(NULL), secure_(false), tap_(NULL), tap_ctx_(NULL) {}

Wire::~Wire() {
    Close();
}

int Wire::DefaultPort(int protocol, int security) {
    if (protocol == kImap)
        return security == kImplicitTls ? 993 : 143;
    return security == kImplicitTls ? 995 : 110;
}

void Wire::set_timeouts(int connect_ms, int wait_ms) {
    g_connect_ms = connect_ms;
    g_wait_ms = wait_ms;
}

void Wire::Close() {
    tap_ = NULL;
    if (secure_) {
        tls_.Close();                       // a close_notify first, where the connection is still up
        secure_ = false;
    }
    if (socket_ != INVALID_SOCKET) {
        closesocket(socket_);
        socket_ = INVALID_SOCKET;
    }
    incoming_.clear();
}

bool Wire::Connect(const Endpoint& endpoint) {
    Close();
    trouble_.clear();
    failure_ = Failure();
    endpoint_ = endpoint;
    if (endpoint_.port == 0)
        endpoint_.port = DefaultPort(endpoint_.protocol, endpoint_.security);
    EnsureWinsock();
    name_ = NetworkName(endpoint_.host);
    char port_text[16];
    sprintf(port_text, "%d", endpoint_.port);
    addrinfo hints;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_protocol = IPPROTO_TCP;
    addrinfo* list = NULL;
    const int resolved = getaddrinfo(Narrow(name_).c_str(), port_text, &hints, &list);
    if (resolved != 0 || !list) {
        if (list)
            freeaddrinfo(list);
        failure_.fault = kFaultResolve;
        failure_.detail = std::string("the server's name could not be resolved (") + ResolveErrorText(resolved) + ")";
        return false;
    }
    std::string last = "the server has no address to try";
    for (addrinfo* a = list; a; a = a->ai_next) {       // each address in turn, until one takes
        SOCKET s = socket(a->ai_family, a->ai_socktype, a->ai_protocol);
        if (s == INVALID_SOCKET) {
            last = app::SocketTrouble();
            continue;
        }
        if (ConnectWithin(s, a->ai_addr, static_cast<int>(a->ai_addrlen), g_connect_ms, &last)) {
            socket_ = s;
            break;
        }
        closesocket(s);
    }
    freeaddrinfo(list);
    if (socket_ == INVALID_SOCKET) {
        failure_.fault = kFaultConnect;
        failure_.detail = last;
        return false;
    }
    const DWORD wait = static_cast<DWORD>(g_wait_ms);
    setsockopt(socket_, SOL_SOCKET, SO_RCVTIMEO, reinterpret_cast<const char*>(&wait), sizeof(wait));
    setsockopt(socket_, SOL_SOCKET, SO_SNDTIMEO, reinterpret_cast<const char*>(&wait), sizeof(wait));
    if (endpoint_.security == kImplicitTls)
        return Upgrade();
    return true;
}

bool Wire::Upgrade() {
    if (socket_ == INVALID_SOCKET) {
        failure_.fault = kFaultConnect;
        failure_.detail = "the connection is not open";
        return false;
    }
    incoming_.clear();                      // a byte left over here would be no line of the protocol's
    if (tls_.Start(socket_, name_.c_str(), judge_)) {
        secure_ = true;
        return true;
    }
    failure_.detail = tls_.trouble();
    failure_.fault = tls_.fault() == app::kTlsCertificate ? kFaultCertificate : kFaultTls;
    Close();                                // whatever was the matter, nothing more goes over it in the clear
    return false;
}

std::string Wire::Describe() const {
    char text[32];
    sprintf(text, ":%d, ", endpoint_.port);
    std::string out = Narrow(endpoint_.host) + text;
    if (!secure_)
        return out + "in the clear";
    out += tls_.protocol();
    if (!tls_.cipher().empty())
        out += ", " + tls_.cipher();
    if (endpoint_.security == kStartTls)
        out += " (STARTTLS)";
    return out;
}

bool Wire::Send(const std::string& line) {
    if (tap_)
        tap_(tap_ctx_, true, line.data(), static_cast<int>(line.size()));
    if (socket_ == INVALID_SOCKET) {
        trouble_ = "the connection is not open";
        return false;
    }
    const std::string framed = line + "\r\n";
    if (secure_ ? !tls_.Write(framed.data(), static_cast<int>(framed.size())) : !SendAll(socket_, framed)) {
        trouble_ = secure_ ? tls_.trouble() : app::SocketTrouble();
        return false;
    }
    return true;
}

int Wire::Receive(std::string* line) {
    line->clear();
    for (;;) {
        const size_t end = incoming_.find('\n');
        if (end != std::string::npos && end > static_cast<size_t>(mailproto::kMaxLine))
            return -1;                      // a line longer than any the protocol has a reason to send
        if (end != std::string::npos) {
            *line = incoming_.substr(0, end);
            if (!line->empty() && (*line)[line->size() - 1] == '\r')
                line->erase(line->size() - 1);
            incoming_.erase(0, end + 1);
            if (tap_)
                tap_(tap_ctx_, false, line->data(), static_cast<int>(line->size()));
            return 1;
        }
        if (incoming_.size() > static_cast<size_t>(mailproto::kMaxLine))
            return -1;
        char chunk[4096];
        const int got = secure_ ? tls_.Read(chunk, sizeof(chunk)) : recv(socket_, chunk, sizeof(chunk), 0);
        if (got < 0) {
            trouble_ = secure_ ? tls_.trouble() : app::SocketTrouble();
            return 0;
        }
        if (got == 0) {
            trouble_ = secure_ && !tls_.trouble().empty() ? tls_.trouble() : kClosed;
            return 0;
        }
        incoming_.append(chunk, static_cast<size_t>(got));
    }
}

mailproto::Result Converse(const Endpoint& endpoint, const std::string& account, const std::string& password,
                           Wire* wire, Tap tap, void* tap_ctx) {
    if (!wire->Connect(endpoint))
        return Lost(wire->failure().detail);
    Listener ear = {tap, tap_ctx};
    wire->set_tap(tap ? MaskingTap : NULL, &ear);
    const bool starttls = endpoint.security == kStartTls;
    mailproto::Result r;
    if (endpoint.protocol == kImap) {
        r = mailproto::ImapPrelude(*wire, starttls);
        if (r.kind == mailproto::kOk && starttls && !wire->Upgrade())
            return Lost(wire->failure().detail);
        if (r.kind == mailproto::kOk)
            r = mailproto::ImapCount(*wire, account, password, r.preauthorized);
    } else {
        r = mailproto::Pop3Prelude(*wire, starttls);
        if (r.kind == mailproto::kOk && starttls && !wire->Upgrade())
            return Lost(wire->failure().detail);
        if (r.kind == mailproto::kOk)
            r = mailproto::Pop3Count(*wire, account, password);
    }
    return r;
}

}  // namespace mailcheck
