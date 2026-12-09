// The mail checker's way to its server - src/app/tls.*, src/app/credstore.*, src/accessories/
// mailcheck_wire.* - against a server of the tests' own (tests/mail_server.py): TLS with a certificate
// the system's store does not know (its refusal of it is the positive control of everything else in
// here; the tests trust it through a judge of their own, as the program never would), STARTTLS, both
// protocols over real sockets, timeouts, what broken connections come to, and the Credential Manager
// round trip.  No window is opened; nothing of the user's is touched but one credential under a name
// of the test's own, removed again.
// Exit code = number of failed checks.
//     mail_wire_runner.exe <folder> pop3=<n> pop3no=<n> imap=<n> imapno=<n> pop3s=<n> imaps=<n> echo=<n> pop3cc=<n> pop3req=<n>
//     mail_wire_runner.exe --public          public servers: the greeting, CAPABILITY / CAPA, never an account
#include "../src/accessories/mailcheck_wire.h"
#include "../src/app/credstore.h"
#include <stdio.h>
#include <string>
#include <vector>

#ifndef CERT_STORE_PROV_MEMORY
#define CERT_STORE_PROV_MEMORY ((LPCSTR)2)
#endif
VOID WINAPI CertFreeCertificateChain(PCCERT_CHAIN_CONTEXT);     // in the 2014 import library, not in its headers

namespace {

int bad = 0, checked = 0;

void check(bool ok, const char* what, const std::string& detail) {
    checked++;
    if (!ok) {
        if (bad <= 40)
            printf("FAILED %s: %s\n", what, detail.c_str());
        bad++;
    }
}

bool Has(const std::string& text, const char* part) {
    return !*part || text.find(part) != std::string::npos;
}

const char* KindName(mailproto::Kind kind) {
    switch (kind) {
        case mailproto::kOk: return "ok";
        case mailproto::kInvalid: return "invalid";
        case mailproto::kRefused: return "refused";
        case mailproto::kLost: return "lost";
        default: return "garbled";
    }
}

// Every line of a conversation, as the log would have it.
struct Seen {
    std::vector<std::string> lines;
};

void Collect(void* ctx, bool outgoing, const char* line, int length) {
    static_cast<Seen*>(ctx)->lines.push_back(std::string(outgoing ? "> " : "< ") + std::string(line, length));
}

struct Outcome {
    mailproto::Result result;
    mailcheck::Fault fault;
    std::string failure;           // why getting through failed ("" if it did not)
    std::string describe;          // the connection, for the log
    Seen seen;                     // its lines
    Outcome() : fault(mailcheck::kFaultNone) {}
};

std::string Show(const Outcome& o) {
    char count[32];
    sprintf(count, "%d", o.result.count);
    return std::string(KindName(o.result.kind)) + " " + count + " \"" + o.result.detail + "\"" +
           (o.failure.empty() ? "" : " (getting through: " + o.failure + ")");
}

// One whole check against the server; `judge` NULL = the certificate is the system's to judge.
Outcome Run(int port, int protocol, int security, const wchar_t* host, const char* account, const char* password,
            app::CertificateJudge* judge) {
    Outcome o;
    mailcheck::Endpoint e;
    e.host = host;
    e.port = port;
    e.protocol = protocol;
    e.security = security;
    mailcheck::Wire wire;
    wire.set_judge(judge);
    o.result = mailcheck::Converse(e, account, password, &wire, Collect, &o.seen);
    o.fault = wire.failure().fault;
    o.failure = wire.failure().detail;
    o.describe = wire.Describe();
    return o;
}

// A conversation's expected end: the kind, the count (when all went well), and a part of the detail.
struct Expect {
    mailproto::Kind kind;
    int count;
    const char* detail;
};

// `mark` is what else the connection's description must carry ("" for nothing), `absent` what it must not.
Outcome Conversation(const char* what, int port, int protocol, int security, const char* account, const char* password,
                     app::CertificateJudge* judge, const Expect& want, const char* agreed, const char* mark = "",
                     const char* absent = "") {
    const Outcome o = Run(port, protocol, security, L"localhost", account, password, judge);
    const bool clean = !*absent || o.describe.find(absent) == std::string::npos;
    check(o.result.kind == want.kind && (want.kind != mailproto::kOk || o.result.count == want.count) &&
          Has(o.result.detail, want.detail) && Has(o.describe, agreed) && Has(o.describe, mark) && clean,
          what, Show(o) + " [" + o.describe + "]");
    return o;
}

// The log of a good session: the password is nowhere in it, and its place is marked.
void LogCheck(const char* what, const Seen& seen) {
    bool leak = false, masked = false;
    for (size_t i = 0; i < seen.lines.size(); i++) {
        if (seen.lines[i].compare(0, 2, "> ") != 0)
            continue;                         // what went out
        if (seen.lines[i].find("pw") != std::string::npos)
            leak = true;
        if (seen.lines[i] == "> PASS ***" || seen.lines[i] == "> B1 LOGIN \"user3\" ***")
            masked = true;
    }
    check(!leak && masked, what, leak ? "the password is in the log" : (masked ? "" : "nothing was logged"));
}

// ---- sockets by hand (for the stream tests and the public servers)

SOCKET Dial(const sockaddr* addr, int len) {
    const SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == INVALID_SOCKET)
        return s;
    if (connect(s, addr, len) != 0) {
        closesocket(s);
        return INVALID_SOCKET;
    }
    const DWORD wait = 3000;
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, reinterpret_cast<const char*>(&wait), sizeof(wait));
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, reinterpret_cast<const char*>(&wait), sizeof(wait));
    return s;
}

// A socket to a port of this machine.
SOCKET Open(int port) {
    sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons(static_cast<u_short>(port));
    addr.sin_addr.s_addr = htonl(0x7F000001);
    return Dial(reinterpret_cast<sockaddr*>(&addr), sizeof(addr));
}

// A socket to a public server.
SOCKET Reach(const char* host, const char* port) {
    addrinfo hints;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    addrinfo* list = NULL;
    if (getaddrinfo(host, port, &hints, &list) != 0)
        return INVALID_SOCKET;
    SOCKET s = INVALID_SOCKET;
    for (addrinfo* a = list; a && s == INVALID_SOCKET; a = a->ai_next) {
        if (a->ai_family == AF_INET || a->ai_family == AF_INET6)
            s = Dial(a->ai_addr, static_cast<int>(a->ai_addrlen));
    }
    freeaddrinfo(list);
    return s;
}

// A listening socket of the runner's own, on a port of the system's choosing.
SOCKET Listen() {
    sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(0x7F000001);
    const SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == INVALID_SOCKET || bind(s, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0 || listen(s, 4) != 0) {
        if (s != INVALID_SOCKET)
            closesocket(s);
        return INVALID_SOCKET;
    }
    return s;
}

int Port(SOCKET listener) {
    sockaddr_in addr;
    int len = sizeof(addr);
    getsockname(listener, reinterpret_cast<sockaddr*>(&addr), &len);
    return ntohs(addr.sin_port);
}

// ---- the tests' CA, and the judge of a certificate that trusts it

struct TestCa {
    HCERTSTORE store;              // of memory: the system's stores are never touched
    PCCERT_CONTEXT cert;
    TestCa() : store(NULL), cert(NULL) {}
    bool load(const char* path);   // ca.der
};

bool TestCa::load(const char* path) {
    FILE* f = fopen(path, "rb");
    if (!f)
        return false;
    std::vector<unsigned char> der;
    unsigned char chunk[4096];
    size_t got;
    while ((got = fread(chunk, 1, sizeof(chunk), f)) > 0)
        der.insert(der.end(), chunk, chunk + got);
    fclose(f);
    typedef BOOL (WINAPI *FnAdd)(HCERTSTORE, DWORD, const BYTE*, DWORD, DWORD, PCCERT_CONTEXT*);
    const FnAdd add = reinterpret_cast<FnAdd>(GetProcAddress(GetModuleHandleW(L"crypt32.dll"),
                                                             "CertAddEncodedCertificateToStore"));
    store = CertOpenStore(CERT_STORE_PROV_MEMORY, 0, 0, 0, NULL);
    return add && store && !der.empty() &&
           add(store, X509_ASN_ENCODING, &der[0], static_cast<DWORD>(der.size()), CERT_STORE_ADD_ALWAYS, &cert);
}

// What the tests trust: a chain to the CA they made - with every signature and date good, the system's
// own store knowing nothing of the root being the only thing held against it - and the name.
class JudgeOfTheTests : public app::CertificateJudge {
public:
    explicit JudgeOfTheTests(const TestCa& ca) : ca_(ca) {}

    bool Accept(PCERT_CONTEXT leaf, const wchar_t* host, std::string* why) {
        CERT_CHAIN_PARA para;                  // the builder will not start without one
        memset(&para, 0, sizeof(para));
        para.cbSize = sizeof(para);
        PCCERT_CHAIN_CONTEXT chain = NULL;
        if (!CertGetCertificateChain(NULL, leaf, NULL, ca_.store, &para, 0, NULL, &chain) || !chain || chain->cChain != 1) {
            *why = "no chain to the tests' CA";
            if (chain)
                CertFreeCertificateChain(chain);
            return false;
        }
        PCERT_SIMPLE_CHAIN links = chain->rgpChain[0];
        const DWORD held_against = ~(static_cast<DWORD>(CERT_TRUST_IS_UNTRUSTED_ROOT));
        bool ok = links->cElement == 2 && CertCompareCertificate(leaf->dwCertEncodingType,
                                                                 links->rgpElement[1]->pCertContext->pCertInfo,
                                                                 ca_.cert->pCertInfo) &&
                  !(chain->TrustStatus.dwErrorStatus & held_against) && !(links->TrustStatus.dwErrorStatus & held_against);
        for (DWORD i = 0; ok && i < links->cElement; i++)
            ok = !(links->rgpElement[i]->TrustStatus.dwErrorStatus & held_against);
        CertFreeCertificateChain(chain);
        if (!ok) {
            *why = "the chain does not lead to the tests' CA in good order";
            return false;
        }
        wchar_t name[128] = L"";
        CertGetNameStringW(leaf, CERT_NAME_DNS_TYPE, 0, NULL, name, 128);
        if (_wcsicmp(name, host) != 0) {
            *why = "not issued for this name (the tests' judge)";
            return false;
        }
        return true;
    }

private:
    const TestCa& ca_;
};

// ---- the TLS stream by itself, over the echo port
void Stream(int echo_port, app::CertificateJudge* judge) {
    const SOCKET s = Open(echo_port);
    check(s != INVALID_SOCKET, "echo: a socket", "");
    if (s == INVALID_SOCKET)
        return;
    app::TlsStream tls;
    const bool shaken = tls.Start(s, L"localhost", judge);
    check(shaken, "echo: the handshake", tls.trouble());
    check(tls.protocol() == "TLS 1.3", "echo: TLS 1.3 agreed", tls.protocol() + ", " + tls.cipher());
    check(!tls.cipher().empty(), "echo: a cipher is named", tls.cipher());
    std::vector<unsigned char> payload;
    for (int i = 0; i < 256 * 1024; i++)                     // 256 KB: many a record
        payload.push_back(static_cast<unsigned char>((i * 7 + i / 251) & 0xFF));
    const bool wrote = tls.Write(&payload[0], static_cast<int>(payload.size()));
    check(wrote, "echo: 256 KB out", tls.trouble());
    std::vector<unsigned char> back;
    char buffer[5000];                                       // read in odd sizes, across records
    while (wrote && back.size() < payload.size()) {
        const size_t left = payload.size() - back.size();
        const int got = tls.Read(buffer, static_cast<int>(left < sizeof(buffer) ? left : sizeof(buffer)));
        if (got <= 0)
            break;
        back.insert(back.end(), buffer, buffer + got);
    }
    check(back == payload, "echo: 256 KB back", back.size() == payload.size() ? "all" : "part of it");
    // The writing side's end, as the protocol asks for it: the close_notify goes out, and the peer's
    // own comes back.  (A socket merely half-closed, without the close_notify, is a connection cut
    // off in the peer's eyes: the tests' server answers it with a fatal alert, as it may.)
    tls.Shutdown();
    check(tls.trouble().empty(), "echo: the close_notify goes out", tls.trouble());
    const int end = tls.Read(buffer, sizeof(buffer));
    check(end == 0 && tls.trouble().empty(), "echo: the peer's close_notify ends it in order",
          end < 0 ? "trouble: " + tls.trouble() : (end == 0 ? "0, and no trouble" : "bytes came"));
    tls.Close();
    closesocket(s);
}

// What must not pass, does not pass.
void Refused(int pop3s, int pop3, app::CertificateJudge* judge) {
    // The system's judgement of the tests' certificate: self-made, and refused as untrusted - this is
    // the positive control of every other check in here
    mailcheck::Endpoint e;
    e.host = L"localhost";
    e.port = pop3s;
    e.protocol = mailcheck::kPop3;
    e.security = mailcheck::kImplicitTls;
    mailcheck::Wire wire;
    const bool trusted_by_system = wire.Connect(e);
    check(!trusted_by_system && wire.failure().fault == mailcheck::kFaultCertificate &&
          Has(wire.failure().detail, "0x80090325"), "the system refuses the tests' certificate",
          wire.failure().detail + (trusted_by_system ? " (it was ACCEPTED)" : ""));
    // Trusted by the tests' judge - but issued for another name
    wire.set_judge(judge);
    e.host = L"127.0.0.1";
    const bool other_name = wire.Connect(e);
    check(!other_name && wire.failure().fault == mailcheck::kFaultCertificate &&
          Has(wire.failure().detail, "not issued for this name"), "a certificate for another name is refused",
          wire.failure().detail + (other_name ? " (it was ACCEPTED)" : ""));
    // TLS asked of a server that speaks in the clear
    e.host = L"localhost";
    e.port = pop3;
    const bool clear_server = wire.Connect(e);
    check(!clear_server, "no TLS where the server speaks in the clear", wire.failure().detail);
    // a handshake nobody answers, and one cut off
    const SOCKET mute = Listen(), cut = Listen();
    const SOCKET a = Open(Port(mute));
    app::TlsStream tls;
    const bool answered = tls.Start(a, L"localhost", judge);
    check(!answered && Has(tls.trouble(), "timed out"), "a handshake nobody answers",
          tls.trouble() + (answered ? " (it went THROUGH)" : ""));
    tls.Close();
    closesocket(a);
    const SOCKET b = Open(Port(cut));
    const SOCKET peer = accept(cut, NULL, NULL);
    if (peer != INVALID_SOCKET)
        closesocket(peer);                    // closed the moment it is made, without a word
    const bool whole = tls.Start(b, L"localhost", judge);
    // How the system reports the cut is its own: closed in order, aborted, or reset
    const bool cut_off = Has(tls.trouble(), "closed") || Has(tls.trouble(), "aborted") || Has(tls.trouble(), "reset");
    check(!whole && cut_off, "a handshake cut off", tls.trouble() + (whole ? " (it went THROUGH)" : ""));
    tls.Close();
    closesocket(b);
    closesocket(mute);
    closesocket(cut);
}

// The Credential Manager: keep, read back, replace, remove - under a name of the test's own.
void Credentials(int port) {
    wchar_t name[64];
    swprintf(name, L"yukikaze-test-runner-%d", static_cast<int>(GetCurrentProcessId()));
    const std::wstring target = credstore::Target(L"localhost", port, name);
    std::wstring secret;
    credstore::Forget(target);                                // an earlier run that died before its end
    check(credstore::Load(target, &secret) == credstore::kNotFound, "credentials: nothing there at first", "");
    const std::wstring first = L"s3cret \x96ea\x98a8 \"quoted\"";
    check(credstore::Save(target, L"user3", first), "credentials: kept", "");
    check(credstore::Load(target, &secret) == credstore::kFound && secret == first, "credentials: read back", "");
    const std::wstring second = L"another one, longer than the first and different";
    check(credstore::Save(target, L"user3", second) && credstore::Load(target, &secret) == credstore::kFound &&
          secret == second, "credentials: replaced", "");
    const bool removed = credstore::Forget(target);
    check(removed && credstore::Load(target, &secret) == credstore::kNotFound, "credentials: removed",
          removed ? "" : "not removed");
    check(!credstore::Forget(target), "credentials: removing what is not there", "");
    check(!credstore::Save(target, L"long", std::wstring(257, L'x')), "credentials: longer than the store holds is not kept", "");
}

// ---- public servers, read only

// Over a connection that is up (and encrypted): what any client may ask without an account - IMAP's
// CAPABILITY, POP3's CAPA - and then the good-bye.  -> false when the answers were not as the
// protocols say.
bool SmallTalk(mailcheck::Wire& wire, int protocol) {
    std::string line;
    if (protocol == mailcheck::kImap) {
        if (!wire.Send("Z1 CAPABILITY"))
            return false;
        bool ok = false;
        for (int i = 0; i < 100; i++) {
            if (wire.Receive(&line) != 1)
                return false;
            if (line.compare(0, 3, "Z1 ") == 0) {
                ok = line.compare(3, 2, "OK") == 0;
                break;
            }
        }
        if (!ok || !wire.Send("Z2 LOGOUT"))
            return false;
        for (int i = 0; i < 100; i++) {
            if (wire.Receive(&line) != 1)
                return false;
            if (line.compare(0, 3, "Z2 ") == 0)
                return line.compare(3, 2, "OK") == 0;
        }
        return false;
    }
    if (!wire.Send("CAPA") || wire.Receive(&line) != 1 || line.compare(0, 3, "+OK") != 0)
        return false;
    for (int i = 0; i < 100; i++) {            // the capabilities, then a lone "."
        if (wire.Receive(&line) != 1)
            return false;
        if (line == ".")
            break;
    }
    return wire.Send("QUIT") && wire.Receive(&line) == 1 && line.compare(0, 3, "+OK") == 0;
}

struct PublicServer {
    const wchar_t* host;
    int port;
    int protocol;
    int security;
};

int PublicServers() {
    const PublicServer servers[] = {
        {L"pop.gmail.com", 995, mailcheck::kPop3, mailcheck::kImplicitTls},
        {L"imap.gmail.com", 993, mailcheck::kImap, mailcheck::kImplicitTls},
        {L"imap.gmail.com", 143, mailcheck::kImap, mailcheck::kStartTls},
        {L"outlook.office365.com", 993, mailcheck::kImap, mailcheck::kImplicitTls},
        {L"pop3.live.com", 995, mailcheck::kPop3, mailcheck::kImplicitTls},
    };
    mailcheck::Wire::set_timeouts(8000, 8000);
    int reached = 0, unreachable = 0, failed = 0;
    bool gmail = false;
    for (size_t i = 0; i < sizeof(servers) / sizeof(servers[0]); i++) {
        const PublicServer& s = servers[i];
        mailcheck::Endpoint e;
        e.host = s.host;
        e.port = s.port;
        e.protocol = s.protocol;
        e.security = s.security;
        mailcheck::Wire wire;
        if (!wire.Connect(e)) {
            const bool certificate = wire.failure().fault == mailcheck::kFaultCertificate;
            printf("%s %ls:%d: %s\n", certificate ? "REFUSED    " : "unreachable", s.host, s.port,
                   wire.failure().detail.c_str());
            failed += certificate;
            unreachable += !certificate;
            continue;
        }
        mailproto::Result r = s.protocol == mailcheck::kPop3
                                  ? mailproto::Pop3Prelude(wire, false)
                                  : mailproto::ImapPrelude(wire, s.security == mailcheck::kStartTls);
        if (r.kind == mailproto::kOk && s.security == mailcheck::kStartTls && !wire.Upgrade()) {
            r.kind = mailproto::kLost;
            r.detail = wire.failure().detail;
        }
        const bool talked = r.kind == mailproto::kOk && SmallTalk(wire, s.protocol);
        const std::string describe = wire.Describe();
        wire.Close();
        printf("%s %ls:%d: %s; %s%s%s\n", talked ? "reached    " : "REFUSED   ", s.host, s.port, describe.c_str(),
               KindName(r.kind), r.detail.empty() ? "" : " \"", r.detail.empty() ? "" : (r.detail + "\"").c_str());
        reached += talked;
        failed += !talked;
        gmail = gmail || i == 1;
    }
    if (gmail) {                                // a real certificate, asked for under another server's name
        const SOCKET s = Reach("imap.gmail.com", "993");
        app::TlsStream tls;
        const bool passed = s != INVALID_SOCKET && tls.Start(s, L"outlook.office365.com", NULL);
        printf("%s imap.gmail.com's certificate as outlook.office365.com's: %s\n", passed ? "REFUSED   " : "refused   ",
               tls.trouble().c_str());
        failed += passed;
        tls.Close();
        if (s != INVALID_SOCKET)
            closesocket(s);
    }
    printf("public servers: %d reached, %d unreachable, %d failed\n", reached, unreachable, failed);
    return failed;
}

}  // namespace

int main(int argc, char** argv) {
    setvbuf(stdout, NULL, _IONBF, 0);
    WSADATA wsa;
    WSAStartup(MAKEWORD(2, 2), &wsa);
    if (argc == 2 && strcmp(argv[1], "--public") == 0)
        return PublicServers();
    if (argc != 11) {
        fprintf(stderr, "usage: mail_wire_runner.exe <folder> pop3=<n> pop3no=<n> imap=<n> imapno=<n> pop3s=<n> imaps=<n> "
                        "echo=<n> pop3cc=<n> pop3req=<n>\n       mail_wire_runner.exe --public\n");
        return 1;
    }
    mailcheck::Wire::set_timeouts(3000, 1500);
    int port[9] = {0, 0, 0, 0, 0, 0, 0, 0, 0};
    for (int i = 0; i < 9; i++)
        if (sscanf(argv[i + 2], "%*[^=]=%d", &port[i]) != 1) {
            fprintf(stderr, "bad argument: %s\n", argv[i + 2]);
            return 1;
        }
    TestCa ca;
    check(ca.load((std::string(argv[1]) + "/ca.der").c_str()), "the tests' CA is read", argv[1]);
    if (!ca.cert)
        return bad;
    JudgeOfTheTests judge(ca);

    // Both protocols, each way of connecting, by the account's name: what the conversation comes to,
    // and what the connection says it is (the system's protocol, and whether STARTTLS made it).
    struct Way {
        const char* name;
        int security;
        int pop3_port, imap_port;
        const char* pop3_agreed, *imap_agreed, *mark, *absent;
    };
    const Way ways[] = {{"TLS", mailcheck::kImplicitTls, port[4], port[5], "TLS 1.3", "TLS 1.2", "", "(STARTTLS)"},
                        {"STARTTLS", mailcheck::kStartTls, port[0], port[2], "TLS 1.3", "TLS 1.3", "(STARTTLS)", ""},
                        {"clear", mailcheck::kClear, port[0], port[2], "in the clear", "in the clear", "", "(STARTTLS)"}};
    const Expect good = {mailproto::kOk, 3, ""}, refused = {mailproto::kRefused, 0, ""},
               gone = {mailproto::kLost, 0, "the server closed the connection"},
               junk = {mailproto::kGarbled, 0, "what is this"},
               too_long = {mailproto::kGarbled, 0, "a line longer than 4096 characters"},
               hang = {mailproto::kLost, 0, "timed out"}, no_account = {mailproto::kInvalid, 0, "account empty"},
               no_password = {mailproto::kInvalid, 0, "password empty"};
    struct Case {
        const char* name;
        const char* account, *password;
        Expect want;
    };
    const Case cases[] = {{"counted", "user3", "pw", good},
                          {"refused", "refuse7", "pw", refused},
                          {"gone", "gone", "pw", gone},
                          {"not the protocol", "junk5", "pw", junk},
                          {"too long a line", "long1", "pw", too_long},
                          {"nothing ever comes", "hang1", "pw", hang},
                          {"no account", "", "pw", no_account},
                          {"no password", "user3", "", no_password}};
    for (size_t w = 0; w < sizeof(ways) / sizeof(ways[0]); w++) {
        for (int protocol = 0; protocol < 2; protocol++) {
            for (size_t c = 0; c < sizeof(cases) / sizeof(cases[0]); c++) {
                char what[96];
                sprintf(what, "%s %s: %s", ways[w].name, protocol == 0 ? "POP3" : "IMAP", cases[c].name);
                const Outcome o = Conversation(what, protocol == 0 ? ways[w].pop3_port : ways[w].imap_port, protocol,
                                               ways[w].security, cases[c].account, cases[c].password, &judge,
                                               cases[c].want, protocol == 0 ? ways[w].pop3_agreed : ways[w].imap_agreed,
                                               ways[w].mark, ways[w].absent);
                if (c == 0)
                    LogCheck(what, o.seen);
            }
        }
    }
    // STARTTLS where the server does not allow it: refused, and nothing more is sent for it
    Conversation("STARTTLS refused: POP3", port[1], mailcheck::kPop3, mailcheck::kStartTls, "user3", "pw", &judge,
                 refused, "in the clear");
    Conversation("STARTTLS refused: IMAP", port[3], mailcheck::kImap, mailcheck::kStartTls, "user3", "pw", &judge,
                 refused, "in the clear");

    Stream(port[6], &judge);
    Refused(port[4], port[0], &judge);
    // A server that asks for a certificate of the client's: none is offered, and the session goes on
    // all the same
    Conversation("TLS, a client certificate asked for", port[7], mailcheck::kPop3, mailcheck::kImplicitTls, "user3", "pw",
                 &judge, good, "TLS 1.3");
    // A server that demands one: none is offered, and the connection is given up - in a few words that
    // say what it was, not waited out
    {
        const Expect demanded = {mailproto::kLost, 0, "insists on a certificate of the client's"};
        Conversation("a client certificate demanded", port[8], mailcheck::kPop3, mailcheck::kImplicitTls, "user3", "pw",
                     &judge, demanded, "TLS 1.3");
    }
    Credentials(port[4]);
    if (ca.store)
        CertCloseStore(ca.store, 0);

    printf("mail wire: %d checks, %d failed\n", checked, bad);
    return bad;
}
