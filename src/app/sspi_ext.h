// What the 2014 MinGW headers lack of SSPI, Schannel and the Credential Manager; everything else of it
// comes from <sspi.h>, <schannel.h> and <wincrypt.h>.  Each line here is taken from the header it
// cites, never from memory - two constants remembered from an earlier reading turned out wrong:
//     mingw-w64 master: schannel.h (sha256 f2bb22de0713ec62…), sspi.h (515d56f6e097110b…),
//                       winerror.h (348689c29c78e564…), wincrypt.h, wincred.h (9e18b2f1673323b4…)
//     Windows SDK 10.0.16299.0: um\schannel.h (1f2793e0b22a752d…), shared\sspi.h
// The copies are downloads in tests/_scratch/_dl/: reference only, never compiled.
#pragma once
#include "../win_compat.h"
#include <winsock2.h>
#include <wincrypt.h>
#include <security.h>            // first: sspi.h and schannel.h take SEC_WCHAR and SECURITY_STATUS as known
#include <schannel.h>
#include <sspi.h>

// ---- Schannel (schannel.h)

#ifndef SCH_CREDENTIALS_VERSION
#define SCH_CREDENTIALS_VERSION 0x00000005
#endif
struct _HMAPPER;
// The credential description of version 5.  Its protocols are the system's own (there is no place for
// SCHANNEL_CRED's grbitEnabledProtocols: the system's list is TLS 1.2 and 1.3, as the registry keeps
// it), and the server's certificate is checked - chain and name - unless dwFlags says not to.
typedef struct _SCH_CREDENTIALS {
    DWORD dwVersion;
    DWORD dwCredFormat;
    DWORD cCreds;
    PCCERT_CONTEXT *paCred;
    HCERTSTORE hRootStore;
    DWORD cMappers;
    struct _HMAPPER **aphMappers;
    DWORD dwSessionLifespan;
    DWORD dwFlags;
    DWORD cTlsParameters;
    PVOID pTlsParameters;         // none are passed (PTLS_PARAMETERS)
} SCH_CREDENTIALS, *PSCH_CREDENTIALS;

typedef char sch_credentials_are_forty_four_bytes[sizeof(SCH_CREDENTIALS) == 44 ? 1 : -1];

#ifndef SCH_USE_STRONG_CRYPTO
#define SCH_USE_STRONG_CRYPTO 0x00400000
#endif
#ifndef SP_PROT_TLS1_0_CLIENT
#define SP_PROT_TLS1_0_CLIENT 0x00000080
#endif
#ifndef SP_PROT_TLS1_1_CLIENT
#define SP_PROT_TLS1_1_CLIENT 0x00000200
#endif
#ifndef SP_PROT_TLS1_2_CLIENT
#define SP_PROT_TLS1_2_CLIENT 0x00000800
#endif
#ifndef SP_PROT_TLS1_3_CLIENT
#define SP_PROT_TLS1_3_CLIENT 0x00002000
#endif

// ---- SSPI (sspi.h, winerror.h)

#ifndef SECBUFFER_ALERT
#define SECBUFFER_ALERT 17
#endif
// sspi.h of 2014 makes two names of ApplyControlToken (an A and a W); the system has one, and so has
// the import library (_ApplyControlToken@8).
#ifdef ApplyControlToken
#undef ApplyControlToken
#endif
extern "C" SECURITY_STATUS WINAPI ApplyControlToken(PCtxtHandle phContext, PSecBufferDesc pInput);
#ifndef ISC_RET_STREAM
#define ISC_RET_STREAM 0x00008000
#endif
#ifndef SECPKG_ATTR_CONNECTION_INFO_EX
#define SECPKG_ATTR_CONNECTION_INFO_EX 0x6e
#endif
#define SECPKGCONTEXT_CONNECTION_INFO_EX_V1 1
// What a connection agreed, with the names the system gives its algorithms (Vista and later).
typedef struct _SecPkgContext_ConnectionInfoEx {
    DWORD dwVersion;              // in: SECPKGCONTEXT_CONNECTION_INFO_EX_V1
    DWORD dwProtocol;
    WCHAR szCipher[64];
    DWORD dwCipherStrength;
    WCHAR szHash[64];
    DWORD dwHashStrength;
    WCHAR szExchange[64];
    DWORD dwExchStrength;
} SecPkgContext_ConnectionInfoEx, *PSecPkgContext_ConnectionInfoEx;

#ifndef SEC_I_CONTEXT_EXPIRED
#define SEC_I_CONTEXT_EXPIRED ((SECURITY_STATUS)0x00090317)    // the peer's close_notify
#endif
#ifndef SEC_E_MESSAGE_ALTERED
#define SEC_E_MESSAGE_ALTERED ((SECURITY_STATUS)0x8009030F)
#endif
#ifndef SEC_E_OUT_OF_SEQUENCE
#define SEC_E_OUT_OF_SEQUENCE ((SECURITY_STATUS)0x80090310)
#endif
#ifndef SEC_E_DECRYPT_FAILURE
#define SEC_E_DECRYPT_FAILURE ((SECURITY_STATUS)0x80090330)
#endif
#ifndef SEC_E_ALGORITHM_MISMATCH
#define SEC_E_ALGORITHM_MISMATCH ((SECURITY_STATUS)0x80090331)
#endif
#ifndef SEC_E_CERT_UNKNOWN
#define SEC_E_CERT_UNKNOWN ((SECURITY_STATUS)0x80090327)
#endif
#ifndef SEC_E_CRYPTO_SYSTEM_INVALID
#define SEC_E_CRYPTO_SYSTEM_INVALID ((SECURITY_STATUS)0x80090337)
#endif

// ---- resolved at run time, the 2014 import libraries having none of them:
// CertAddEncodedCertificateToStore (crypt32: the tests' own CA, tests/mail_wire_runner.cpp) and the
// Credential Manager's four (src/app/credstore.cpp).  ApplyControlToken is in the import library, under
// its one name: there is no ApplyControlTokenW (looking that up gave NULL, and no close_notify went out)

// ---- the Credential Manager (wincred.h, which is not shipped at all)

typedef struct _CREDENTIAL_ATTRIBUTEW {
    LPWSTR Keyword;
    DWORD Flags;
    DWORD ValueSize;
    LPBYTE Value;
} CREDENTIAL_ATTRIBUTEW, *PCREDENTIAL_ATTRIBUTEW;

typedef struct _CREDENTIALW {
    DWORD Flags;
    DWORD Type;
    LPWSTR TargetName;
    LPWSTR Comment;
    FILETIME LastWritten;
    DWORD CredentialBlobSize;
    LPBYTE CredentialBlob;
    DWORD Persist;
    DWORD AttributeCount;
    PCREDENTIAL_ATTRIBUTEW Attributes;
    LPWSTR TargetAlias;
    LPWSTR UserName;
} CREDENTIALW, *PCREDENTIALW;

#define CRED_MAX_CREDENTIAL_BLOB_SIZE 512
#define CRED_MAX_GENERIC_TARGET_NAME_LENGTH 32767
#define CRED_TYPE_GENERIC 1
#define CRED_PERSIST_NONE 0
#define CRED_PERSIST_SESSION 1
#define CRED_PERSIST_LOCAL_MACHINE 2
// (CredWriteW, CredReadW, CredDeleteW and CredFree are resolved at run time: the 2014 import library
// has none of them - src/app/credstore.cpp)
