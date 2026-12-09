// A TLS client stream over a socket that is already connected, through SChannel - the system's own
// TLS: the system's protocol list (TLS 1.3 where the system has it), and the server's certificate -
// chain, name and time - judged by the system (or, where a caller brings a judge of its own, by that:
// the mail checker never does; the tests do).  Records are handed to Schannel one at a time, so that
// nothing that follows the handshake is ever lost, and what it decrypts is kept until it is read.  A
// record of the protocol's own after the handshake (TLS 1.3's new session tickets) is the system's to
// deal with: it is not handed back, and one round with nothing in it ends the matter.
// No window is opened here: what goes wrong is put into words by trouble().
#pragma once
#include "sspi_ext.h"
#include <string>

namespace app {

// Why the last socket call failed, in a few words ("timed out", "the connection was reset", ...).
std::string SocketTrouble();
// The same for a code that was read when it happened.
std::string SocketErrorText(int code);

// A Schannel status in a few words, with its code: for the log, and for the user where the system's
// own message would not say what to do about it.
std::string DescribeStatus(SECURITY_STATUS status);

enum TlsFault {
    kTlsNone = 0,             // nothing (yet)
    kTlsCertificate,          // the server's certificate was refused: not trusted, out of date, or another server's
    kTlsNoCommon,             // nothing in common with the server: no protocol, no cipher suite
    kTlsBroken                // the connection broke off, or the system's TLS failed
};
TlsFault FaultOf(SECURITY_STATUS status);

// How the server's certificate is judged when the caller takes that upon itself instead of leaving it
// to the system: the whole of it, the chain and the name both.  Nothing goes over the connection
// before the judge has said yes.
class CertificateJudge {
public:
    virtual ~CertificateJudge() {}
    // The certificate the server showed, and the name it should have been issued for.  -> false, with
    // `why` in a few words, when it is not one to go on with.
    virtual bool Accept(PCERT_CONTEXT leaf, const wchar_t* host, std::string* why) = 0;
};

class TlsStream {
public:
    TlsStream();
    ~TlsStream();
    // The handshake as a client, over `socket`, whose peer's certificate must be issued for `host`:
    // -> false, and trouble() says why, when it did not succeed.  The certificate is judged by the
    // system, or by `judge` where one is given.  The socket keeps its timeouts and stays the caller's
    // to close.
    bool Start(SOCKET socket, const wchar_t* host, CertificateJudge* judge = NULL);
    // Forgets the connection; a close_notify is sent first where the connection is still up (the
    // peer's own is not waited for).
    void Close();
    // The writing side's end: the peer is told by a close_notify that nothing more comes from here.
    // What the peer sends after that can still be read, until its own close_notify or the end of its
    // socket.
    void Shutdown();
    // All of `size` bytes, in as many records as the protocol asks for.
    bool Write(const void* data, int size);
    // -> how many bytes were read; 0 = the connection ended (in order, or by the peer's closing it);
    // -1 = trouble().
    int Read(void* data, int size);
    std::string trouble() const { return trouble_; }
    // What the last trouble was: the certificate's fault, nothing in common with the server, or a
    // connection that broke off.
    TlsFault fault() const { return fault_; }
    // What the handshake ended with, for the log: "TLS 1.3", and the cipher as the system names it.
    std::string protocol() const { return protocol_; }
    std::string cipher() const { return cipher_; }

private:
    TlsStream(const TlsStream&);
    TlsStream& operator=(const TlsStream&);
    bool Fail(const std::string& text, SECURITY_STATUS status);
    bool SendAll(const void* data, size_t size);
    // -> how many bytes came; 0 = the connection ended; -1 = trouble().
    int Fetch(void* data, int size);
    bool ReadRecord(std::vector<unsigned char>* record);
    bool Judged(CertificateJudge* judge);
    // The round a record of the protocol's own asks for (see tls.cpp).
    bool Round();
    // One record, decrypted into plain_.  -> false = trouble(), or the peer ended the connection in
    // order (ended_).
    bool Unseal(const std::vector<unsigned char>& record);
    // close_notify, unless it went out already.
    void SayBye();
    void Forget();

    SOCKET socket_;
    std::wstring host_;                     // the name the certificate must carry
    CredHandle cred_;
    CtxtHandle context_;
    bool have_cred_, have_context_, up_, ended_, bye_;
    bool cert_asked_;                      // the server asked for a certificate of the client's
    bool seen_data_;                       // a record of the peer's application data was decrypted
    ULONG wanted_;
    SecPkgContext_StreamSizes sizes_;
    std::vector<unsigned char> enc_;        // what came off the socket and no record has been made of yet
    std::vector<unsigned char> plain_;      // what was decrypted and not read yet
    std::string protocol_, cipher_, trouble_;
    TlsFault fault_;
};

}  // namespace app
