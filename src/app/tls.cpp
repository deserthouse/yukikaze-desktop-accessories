#include "tls.h"
#include <stdio.h>

namespace app {

namespace {

const size_t kRecordHeader = 5;
const size_t kMaxRecord = 16384 + 256;       // no TLS record's payload is longer
const ULONG kMaxChunk = 16384;               // what goes into one record

std::string Hex(SECURITY_STATUS status) {
    char text[16];
    sprintf(text, "0x%08lX", static_cast<unsigned long>(status));
    return text;
}

std::string Narrow(const wchar_t* text) {
    std::string out;                          // the names are the system's, and they are ASCII
    for (; *text; text++)
        out += static_cast<char>(*text < 0x20 || *text > 0x7E ? '?' : *text);
    return out;
}

void Set(SecBuffer* buffer, ULONG size, ULONG type, void* data) {
    buffer->cbBuffer = size;
    buffer->BufferType = type;
    buffer->pvBuffer = data;
}

void Set(SecBufferDesc* desc, SecBuffer* buffers, ULONG count) {
    desc->ulVersion = SECBUFFER_VERSION;
    desc->cBuffers = count;
    desc->pBuffers = buffers;
}

// What a call to InitializeSecurityContextW left at the end of `input` unread.
std::vector<unsigned char> Leftover(const SecBuffer& token, const std::vector<unsigned char>& input) {
    if (token.BufferType != SECBUFFER_EXTRA || token.cbBuffer > input.size())
        return std::vector<unsigned char>();
    return std::vector<unsigned char>(input.end() - token.cbBuffer, input.end());
}

}  // namespace

std::string SocketErrorText(int code) {
    char text[64];
    switch (code) {
        case WSAETIMEDOUT: return "timed out";
        case WSAECONNRESET: return "the connection was reset";
        case WSAECONNABORTED: return "the connection was aborted";
        case WSAECONNREFUSED: return "the connection was refused";
        case WSAENETRESET: return "the connection was reset by the network";
        case WSAESHUTDOWN: return "the connection is shut down";
        case WSAENOTCONN: return "the connection is not open";
        case WSAEHOSTDOWN: return "the server is down";
        case WSAEHOSTUNREACH:
        case WSAENETUNREACH: return "the network is unreachable";
        case WSAENETDOWN: return "the network is down";
        default: break;
    }
    sprintf(text, "socket error %d", code);
    return text;
}

std::string SocketTrouble() {
    return SocketErrorText(WSAGetLastError());
}

// "TLS 1.3" and the like, from the protocol bit the system reports.
std::string ProtocolName(DWORD protocol) {
    switch (protocol) {
        case SP_PROT_TLS1_3_CLIENT: return "TLS 1.3";
        case SP_PROT_TLS1_2_CLIENT: return "TLS 1.2";
        case SP_PROT_TLS1_1_CLIENT: return "TLS 1.1";
        case SP_PROT_TLS1_0_CLIENT: return "TLS 1.0";
        case SP_PROT_SSL3_CLIENT: return "SSL 3.0";
        default: break;
    }
    char text[32];
    sprintf(text, "protocol 0x%08lX", static_cast<unsigned long>(protocol));
    return text;
}

std::string DescribeStatus(SECURITY_STATUS status) {
    const char* what;
    switch (status) {
        case SEC_E_UNTRUSTED_ROOT: what = "the certificate's issuer is not trusted"; break;
        case SEC_E_CERT_EXPIRED: what = "the certificate is out of date"; break;
        case SEC_E_WRONG_PRINCIPAL: what = "the certificate was not issued for this server's name"; break;
        case SEC_E_CERT_UNKNOWN: what = "the certificate was refused"; break;
        case SEC_E_ALGORITHM_MISMATCH:
        case SEC_E_UNSUPPORTED_FUNCTION: what = "no protocol or cipher suite in common with the server"; break;
        case SEC_E_MESSAGE_ALTERED:
        case SEC_E_OUT_OF_SEQUENCE:
        case SEC_E_DECRYPT_FAILURE: what = "a record arrived altered, out of order or unreadable"; break;
        case SEC_E_CRYPTO_SYSTEM_INVALID:
        case SEC_E_INVALID_TOKEN: what = "what the server sent is no TLS this system can read"; break;
        case SEC_E_INCOMPLETE_MESSAGE: what = "the handshake ended early"; break;
        case SEC_E_NO_CREDENTIALS: what = "no TLS credentials could be obtained"; break;
        case SEC_E_INTERNAL_ERROR: what = "the system's TLS failed"; break;
        default: what = "the system's TLS said no"; break;
    }
    return std::string(what) + " (" + Hex(status) + ")";
}

TlsFault FaultOf(SECURITY_STATUS status) {
    switch (status) {
        case SEC_E_OK: return kTlsNone;
        case SEC_E_UNTRUSTED_ROOT:
        case SEC_E_CERT_EXPIRED:
        case SEC_E_WRONG_PRINCIPAL:
        case SEC_E_CERT_UNKNOWN: return kTlsCertificate;
        case SEC_E_ALGORITHM_MISMATCH:
        case SEC_E_UNSUPPORTED_FUNCTION: return kTlsNoCommon;
        default: return kTlsBroken;
    }
}

TlsStream::TlsStream() : socket_(INVALID_SOCKET), have_cred_(false), have_context_(false), up_(false), ended_(false),
                         bye_(false), cert_asked_(false), seen_data_(false), wanted_(0), fault_(kTlsNone) {
    memset(&cred_, 0, sizeof(cred_));
    memset(&context_, 0, sizeof(context_));
    memset(&sizes_, 0, sizeof(sizes_));
}

TlsStream::~TlsStream() {
    Close();
}

bool TlsStream::Fail(const std::string& text, SECURITY_STATUS status) {
    trouble_ = text;
    fault_ = FaultOf(status);
    return false;
}

// The context and the credentials, dropped without a word to the peer.
void TlsStream::Forget() {
    if (have_context_) {
        DeleteSecurityContext(&context_);
        have_context_ = false;
    }
    if (have_cred_) {
        FreeCredentialsHandle(&cred_);
        have_cred_ = false;
    }
    up_ = false;
    ended_ = false;
    bye_ = false;
    cert_asked_ = false;
    seen_data_ = false;
    enc_.clear();
    plain_.clear();
}

void TlsStream::Close() {
    if (up_ && !ended_)
        SayBye();
    Forget();
}

// close_notify: the context is told to shut down, and one more round makes the record of it.
void TlsStream::SayBye() {
    if (bye_ || !have_context_ || !up_ || ended_)
        return;                               // sent already, or the peer ended the connection first
    bye_ = true;
    DWORD shutdown = SCHANNEL_SHUTDOWN;
    SecBuffer control, in, out;
    Set(&control, sizeof(shutdown), SECBUFFER_TOKEN, &shutdown);
    Set(&in, 0, SECBUFFER_EMPTY, NULL);
    Set(&out, 0, SECBUFFER_TOKEN, NULL);
    SecBufferDesc control_desc, in_desc, out_desc;
    Set(&control_desc, &control, 1);
    Set(&in_desc, &in, 1);
    Set(&out_desc, &out, 1);
    // (The function is ApplyControlToken, with one name: there is no ApplyControlTokenW to look up.)
    const SECURITY_STATUS applied = ApplyControlToken(&context_, &control_desc);
    if (applied != SEC_E_OK)
        trouble_ = "the close_notify could not be made: " + DescribeStatus(applied);
    else {
        ULONG attrs = 0;
        TimeStamp expiry;
        const SECURITY_STATUS st = InitializeSecurityContextW(&cred_, &context_, const_cast<SEC_WCHAR*>(host_.c_str()),
                                                             wanted_, 0, 0, &in_desc, 0, NULL, &out_desc, &attrs, &expiry);
        const bool went = st != SEC_E_OK || !out.pvBuffer || !out.cbBuffer || SendAll(out.pvBuffer, out.cbBuffer);
        if (out.pvBuffer)
            FreeContextBuffer(out.pvBuffer);
        if (!went)
            trouble_ = "the close_notify could not be sent: " + trouble_;
    }
}

void TlsStream::Shutdown() {
    if (up_)
        SayBye();
}

// -> how many bytes came; 0 = the connection ended; -1 = trouble().
int TlsStream::Fetch(void* data, int size) {
    const int got = recv(socket_, static_cast<char*>(data), size, 0);
    if (got > 0)
        return got;
    if (got < 0)
        trouble_ = SocketTrouble();
    return got;
}

bool TlsStream::SendAll(const void* data, size_t size) {
    const char* p = static_cast<const char*>(data);
    while (size > 0) {
        const int sent = send(socket_, p, static_cast<int>(size < 65536 ? size : 65536), 0);
        if (sent <= 0) {
            trouble_ = sent < 0 ? SocketTrouble() : "nothing could be sent";
            return false;
        }
        p += sent;
        size -= static_cast<size_t>(sent);
    }
    return true;
}

// One record off the socket, its header included - and not a byte of the next.
bool TlsStream::ReadRecord(std::vector<unsigned char>* record) {
    unsigned char header[kRecordHeader];
    size_t have = 0;
    while (have < kRecordHeader) {
        const int got = Fetch(header + have, static_cast<int>(kRecordHeader - have));
        if (got < 0)
            return false;
        if (got == 0) {
            trouble_ = "the server closed the connection";
            return false;
        }
        have += static_cast<size_t>(got);
    }
    const size_t length = static_cast<size_t>(header[3] << 8 | header[4]);
    if (length > kMaxRecord) {
        trouble_ = "a malformed record";
        return false;
    }
    record->resize(kRecordHeader + length);
    memcpy(&(*record)[0], header, kRecordHeader);
    while (have < record->size()) {
        const int got = Fetch(&(*record)[have], static_cast<int>(record->size() - have));
        if (got < 0)
            return false;
        if (got == 0) {
            trouble_ = "the server closed the connection in the middle of a record";
            return false;
        }
        have += static_cast<size_t>(got);
    }
    return true;
}

bool TlsStream::Start(SOCKET socket, const wchar_t* host, CertificateJudge* judge) {
    Forget();
    trouble_.clear();
    fault_ = kTlsNone;
    socket_ = socket;
    host_ = host;
    protocol_.clear();
    cipher_.clear();
    // A stream, with replay and sequence checks; the buffers are the package's to allocate.
    wanted_ = ISC_REQ_STREAM | ISC_REQ_ALLOCATE_MEMORY | ISC_REQ_REPLAY_DETECT | ISC_REQ_SEQUENCE_DETECT |
              ISC_REQ_CONFIDENTIALITY;
    // The server's certificate is judged by the system - chain, name and time - unless the caller
    // brought a judge of its own: then the system is told to leave it to the judge, and nothing goes
    // over the connection before the judge has said yes.
    if (judge)
        wanted_ |= ISC_REQ_MANUAL_CRED_VALIDATION;
    SCH_CREDENTIALS cred;
    memset(&cred, 0, sizeof(cred));
    cred.dwVersion = SCH_CREDENTIALS_VERSION;
    // No client certificate is offered; the certificate's revocation is looked up where the issuer
    // lets it be, and an issuer that cannot be asked does not fail the check (one that says
    // "revoked" does).
    cred.dwFlags = SCH_CRED_NO_DEFAULT_CREDS | SCH_CRED_REVOCATION_CHECK_CHAIN_EXCLUDE_ROOT |
                   SCH_CRED_IGNORE_NO_REVOCATION_CHECK | SCH_CRED_IGNORE_REVOCATION_OFFLINE;
    TimeStamp expiry;
    SECURITY_STATUS st = AcquireCredentialsHandleW(NULL, (SEC_WCHAR*)UNISP_NAME_W, SECPKG_CRED_OUTBOUND, NULL, &cred,
                                                   NULL, NULL, &cred_, &expiry);
    if (FAILED(st))
        return Fail(DescribeStatus(st), st);
    have_cred_ = true;

    // One flight at a time, a record at a time: what the system leaves unread stays in front, with the
    // next record behind it.
    std::vector<unsigned char> in;
    bool first = true;
    for (;;) {
        SecBuffer ib, ob;
        Set(&ib, static_cast<ULONG>(in.size()), SECBUFFER_TOKEN, in.empty() ? NULL : &in[0]);
        Set(&ob, 0, SECBUFFER_TOKEN, NULL);
        SecBufferDesc in_desc, out_desc;
        Set(&in_desc, &ib, 1);
        Set(&out_desc, &ob, 1);
        // Every argument is given, the optional ones too: with the first call's input descriptor and
        // attributes passed as NULL, this toolchain's call has faulted inside sspicli
        // (tests/sspi_probe.cpp).
        ULONG attrs = 0;
        st = InitializeSecurityContextW(&cred_, first ? NULL : &context_, const_cast<SEC_WCHAR*>(host_.c_str()), wanted_,
                                        0, 0, &in_desc, 0, first ? &context_ : NULL, &out_desc, &attrs, &expiry);
        if (first) {
            first = false;
            have_context_ = !FAILED(st);
        }
        const std::vector<unsigned char> left = Leftover(ib, in);
        const bool went = !ob.cbBuffer || SendAll(ob.pvBuffer, ob.cbBuffer);
        if (ob.pvBuffer)
            FreeContextBuffer(ob.pvBuffer);
        if (!went) {
            Forget();
            return false;
        }
        if (FAILED(st)) {
            Forget();
            return Fail(DescribeStatus(st), st);
        }
        if (st == SEC_I_INCOMPLETE_CREDENTIALS) {
            // The server asked for a certificate of the client's, and none is offered: asked again
            // with that said outright, the handshake goes on without one - where the server takes no
            // for an answer.
            if (wanted_ & ISC_REQ_USE_SUPPLIED_CREDS) {
                Forget();
                return Fail("the server insists on a certificate of the client's", st);
            }
            cert_asked_ = true;
            wanted_ |= ISC_REQ_USE_SUPPLIED_CREDS;
            continue;
        }
        if (st == SEC_E_OK) {
            if (!(attrs & ISC_RET_STREAM)) {
                Forget();
                return Fail("the server did not agree to a stream", st);
            }
            enc_ = left;                      // a ticket or the like may already be behind the handshake
            break;
        }
        // SEC_I_CONTINUE_NEEDED (the flight is consumed whole) or SEC_E_INCOMPLETE_MESSAGE (what was
        // handed over is still wanted, with more behind it): one more record.
        if (st != SEC_I_CONTINUE_NEEDED && st != SEC_E_INCOMPLETE_MESSAGE) {
            Forget();
            return Fail(DescribeStatus(st), st);
        }
        if (st != SEC_E_INCOMPLETE_MESSAGE)
            in = left;
        std::vector<unsigned char> record;
        if (!ReadRecord(&record)) {
            Forget();
            return false;
        }
        in.insert(in.end(), record.begin(), record.end());
    }

    if (judge && !Judged(judge)) {
        Forget();
        return false;
    }
    // The room a record takes: the header and the trailer are room to write into, not what goes over
    // the connection (in TLS 1.3 the trailer is a third of its room, and the record's own length is
    // in its header).
    if (QueryContextAttributesW(&context_, SECPKG_ATTR_STREAM_SIZES, &sizes_) != SEC_E_OK || !sizes_.cbMaximumMessage ||
        !sizes_.cbHeader || !sizes_.cbTrailer) {
        memset(&sizes_, 0, sizeof(sizes_));
        sizes_.cbHeader = kRecordHeader;
        sizes_.cbTrailer = kMaxRecord - kMaxChunk;
        sizes_.cbMaximumMessage = kMaxChunk;  // what the protocol allows, as every implementation does
    }
    SecPkgContext_ConnectionInfoEx info;
    info.dwVersion = SECPKGCONTEXT_CONNECTION_INFO_EX_V1;
    if (QueryContextAttributesW(&context_, SECPKG_ATTR_CONNECTION_INFO_EX, &info) == SEC_E_OK) {
        protocol_ = ProtocolName(info.dwProtocol);
        cipher_ = Narrow(info.szCipher);
    } else {
        SecPkgContext_ConnectionInfo plain_info;
        if (QueryContextAttributesW(&context_, SECPKG_ATTR_CONNECTION_INFO, &plain_info) == SEC_E_OK)
            protocol_ = ProtocolName(plain_info.dwProtocol);
    }
    up_ = true;
    return true;
}

// The caller's judge on the certificate the server showed.
bool TlsStream::Judged(CertificateJudge* judge) {
    PCERT_CONTEXT leaf = NULL;
    if (QueryContextAttributesW(&context_, SECPKG_ATTR_REMOTE_CERT_CONTEXT, &leaf) != SEC_E_OK || !leaf)
        return Fail("the server showed no certificate", SEC_E_CERT_UNKNOWN);
    std::string why;
    const bool accepted = judge->Accept(leaf, host_.c_str(), &why);
    CertFreeCertificateContext(leaf);
    return accepted || Fail(why.empty() ? "the server's certificate was not accepted" : why, SEC_E_CERT_UNKNOWN);
}

// The round that a record of the protocol's own asks for.  TLS 1.3 has no renegotiation: what makes
// DecryptMessage say so is a message the server sends after the handshake - its new session tickets,
// a key update - and the system has already dealt with it.  So the record is not handed back (it
// would be decrypted a second time, and refused: tests/_scratch/_tls_probe2.cpp, modes 0 and 2052);
// the handshake is called up with nothing in its hands, and that is the end of it.  A handshake the
// server does want to start over (TLS 1.2) is refused: the certificate would not be judged again.
bool TlsStream::Round() {
    SecBuffer in, out;
    Set(&in, 0, SECBUFFER_EMPTY, NULL);
    Set(&out, 0, SECBUFFER_TOKEN, NULL);
    SecBufferDesc in_desc, out_desc;
    Set(&in_desc, &in, 1);
    Set(&out_desc, &out, 1);
    ULONG attrs = 0;
    TimeStamp expiry;
    const SECURITY_STATUS st = InitializeSecurityContextW(&cred_, &context_, const_cast<SEC_WCHAR*>(host_.c_str()),
                                                          wanted_, 0, 0, &in_desc, 0, NULL, &out_desc, &attrs, &expiry);
    const bool went = !out.cbBuffer || SendAll(out.pvBuffer, out.cbBuffer);   // a key update's answer
    if (out.pvBuffer)
        FreeContextBuffer(out.pvBuffer);
    if (!went)
        return false;
    if (st == SEC_E_OK)
        return true;
    const bool again = st == SEC_I_CONTINUE_NEEDED || st == SEC_I_INCOMPLETE_CREDENTIALS;
    return Fail(again ? "the server wanted to start the handshake over" : DescribeStatus(st), st);
}

// One record, decrypted into plain_.  -> false = trouble(), or (ended_) the peer ended the connection
// in order - after what came ahead of its close_notify is read.
bool TlsStream::Unseal(const std::vector<unsigned char>& record) {
    std::vector<unsigned char> work(record);       // the package decrypts where the record lies
    SecBuffer buffers[4];
    Set(&buffers[0], static_cast<ULONG>(work.size()), SECBUFFER_DATA, work.empty() ? NULL : &work[0]);
    for (int i = 1; i < 4; i++)
        Set(&buffers[i], 0, SECBUFFER_EMPTY, NULL);
    SecBufferDesc desc;
    Set(&desc, buffers, 4);
    const SECURITY_STATUS st = DecryptMessage(&context_, &desc, 0, NULL);
    // The text first: it comes ahead of the peer's close_notify, and ahead of a message of the
    // protocol's own.  Only from the second buffer on: where nothing came of the record, the system
    // leaves the first one as it was handed over - the record itself, still marked as text.
    for (int i = 1; i < 4; i++)
        if (buffers[i].BufferType == SECBUFFER_DATA && buffers[i].cbBuffer)
            plain_.insert(plain_.end(), static_cast<unsigned char*>(buffers[i].pvBuffer),
                          static_cast<unsigned char*>(buffers[i].pvBuffer) + buffers[i].cbBuffer);
    if (st == SEC_I_CONTEXT_EXPIRED) {             // the peer's close_notify: ended in order
        ended_ = true;
        return true;
    }
    if (st == SEC_I_RENEGOTIATE)
        return Round();
    if (st != SEC_E_OK) {
        // A refusal before a word of the peer's arrived, after it asked for a certificate of the
        // client's: that is what it wanted, and nothing here is one to give.
        const bool over_the_certificate = cert_asked_ && !seen_data_;
        Forget();
        if (over_the_certificate)
            return Fail("the server insists on a certificate of the client's, and there is none to give (" + Hex(st) + ")", st);
        return Fail(DescribeStatus(st), st);
    }
    seen_data_ = true;
    for (int i = 0; i < 4; i++)
        if (buffers[i].BufferType == SECBUFFER_ALERT && buffers[i].cbBuffer >= 2) {
            // a warning the system passed on rather than acted on (level, description)
            const unsigned char* alert = static_cast<const unsigned char*>(buffers[i].pvBuffer);
            char text[80];
            sprintf(text, "the server sent a TLS alert (%u, %u)", static_cast<unsigned>(alert[0]),
                    static_cast<unsigned>(alert[1]));
            Forget();
            return Fail(text, SEC_E_OK);
        }
    return true;
}

bool TlsStream::Write(const void* data, int size) {
    if (!up_)
        return Fail("the connection is not up", SEC_E_OK);
    if (ended_)
        return Fail("the server ended the connection", SEC_E_OK);
    const unsigned char* p = static_cast<const unsigned char*>(data);
    while (size > 0) {
        const size_t left = static_cast<size_t>(size);
        const ULONG chunk = static_cast<ULONG>(left < sizes_.cbMaximumMessage ? left : sizes_.cbMaximumMessage);
        std::vector<unsigned char> message(sizes_.cbHeader + chunk + sizes_.cbTrailer);   // header, text, trailer: one record
        memcpy(&message[sizes_.cbHeader], p, chunk);
        SecBuffer buffers[3];
        Set(&buffers[0], sizes_.cbHeader, SECBUFFER_STREAM_HEADER, &message[0]);
        Set(&buffers[1], chunk, SECBUFFER_DATA, &message[sizes_.cbHeader]);
        Set(&buffers[2], sizes_.cbTrailer, SECBUFFER_STREAM_TRAILER, &message[sizes_.cbHeader] + chunk);
        SecBufferDesc desc;
        Set(&desc, buffers, 3);
        const SECURITY_STATUS st = EncryptMessage(&context_, 0, &desc, 0);
        if (st != SEC_E_OK) {
            Forget();
            return Fail(DescribeStatus(st), st);
        }
        // What goes over the connection is the record - as long as its header says - and not the
        // whole of the room behind it.
        const size_t record = kRecordHeader + static_cast<size_t>((message[3] << 8) | message[4]);
        if (record > message.size()) {
            Forget();
            return Fail("a record longer than its room", SEC_E_OK);
        }
        if (!SendAll(&message[0], record)) {
            Forget();
            return false;
        }
        p += chunk;
        size -= static_cast<int>(chunk);
    }
    return true;
}

// Records one at a time: the system takes a record of the protocol's own to have been dealt with when
// DecryptMessage has seen it, and whatever lies behind it in the same call is lost - so nothing lies
// behind it.
int TlsStream::Read(void* data, int size) {
    if (!up_) {
        Fail("the connection is not up", SEC_E_OK);
        return -1;
    }
    if (ended_)
        return 0;
    std::vector<unsigned char> chunk;
    for (;;) {
        if (!plain_.empty()) {
            const size_t n = plain_.size() < static_cast<size_t>(size) ? plain_.size() : static_cast<size_t>(size);
            memcpy(data, &plain_[0], n);
            plain_.erase(plain_.begin(), plain_.begin() + static_cast<std::ptrdiff_t>(n));
            return static_cast<int>(n);
        }
        if (enc_.size() >= kRecordHeader) {
            const size_t length = static_cast<size_t>(enc_[3] << 8 | enc_[4]);
            if (length > kMaxRecord) {
                Forget();
                Fail("a malformed record", SEC_E_OK);
                return -1;
            }
            if (enc_.size() >= kRecordHeader + length) {
                const std::vector<unsigned char> record(enc_.begin(), enc_.begin() + static_cast<std::ptrdiff_t>(kRecordHeader + length));
                enc_.erase(enc_.begin(), enc_.begin() + static_cast<std::ptrdiff_t>(kRecordHeader + length));
                if (!Unseal(record))
                    return -1;
                continue;
            }
        }
        chunk.resize(kMaxRecord + kRecordHeader);
        const int got = Fetch(&chunk[0], static_cast<int>(chunk.size()));
        if (got <= 0) {                             // ended by the peer's closing the socket, or broke off
            Forget();
            return got < 0 && !trouble_.empty() ? -1 : 0;
        }
        enc_.insert(enc_.end(), chunk.begin(), chunk.begin() + got);
    }
}

}  // namespace app
