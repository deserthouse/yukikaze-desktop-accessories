// Isolate the SSPI crash: AcquireCredentialsHandle(SChannel) succeeds, then the first
// InitializeSecurityContextW faults in sspicli (null write through a pointer that came from our
// argument list).  Each invocation tests one variation, selected on the command line.
//   sspi_probe.exe <variant> [a|w]
#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0A00
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <security.h>
#include <schannel.h>
#include <sspi.h>
#include <stdio.h>
#include <stdlib.h>

#ifndef ISC_REQ_RENEGOTIATION
#define ISC_REQ_RENEGOTIATION 0x80
#endif

int main(int argc, char** argv) {
    setvbuf(stdout, NULL, _IONBF, 0);
    int variant = argc > 1 ? atoi(argv[1]) : 0;
    BOOL useA = argc > 2 && argv[2][0] == 'a';
    printf("variant %d entry=%s\n", variant, useA ? "A" : "W");

    CredHandle cred;
    CtxtHandle ctx;
    TimeStamp exp;
    SCHANNEL_CRED sc;
    memset(&sc, 0, sizeof(sc));
    sc.dwVersion = SCHANNEL_CRED_VERSION;
    SECURITY_STATUS st = AcquireCredentialsHandleW(NULL, (SEC_WCHAR*)UNISP_NAME_W, SECPKG_CRED_OUTBOUND, NULL, &sc, NULL, NULL, &cred, &exp);
    printf("Acquire -> 0x%08lx\n", (unsigned long)st);
    if (st != SEC_E_OK) return 2;

    ULONG flags = ISC_REQ_RENEGOTIATION | ISC_REQ_STREAM | ISC_REQ_ALLOCATE_MEMORY | ISC_REQ_MANUAL_CRED_VALIDATION;
    SecBuffer ob;
    memset(&ob, 0, sizeof(ob));
    SecBufferDesc outb;
    outb.ulVersion = SECBUFFER_VERSION; outb.cBuffers = 1; outb.pBuffers = &ob;
    SecBuffer ib = { 0, SECBUFFER_EMPTY, NULL };
    SecBufferDesc inb;
    inb.ulVersion = SECBUFFER_VERSION; inb.cBuffers = 1; inb.pBuffers = &ib;
    ULONG attrs = 0;
    memset(&ctx, 0, sizeof(ctx));

    PSecBufferDesc pIn = NULL;          // 0: NULL as documented for the first call
    PULONG pAttrs = NULL;               // 0: optional
    PTimeStamp pExp = &exp;
    const char* ansi = "localhost";
    const wchar_t* target = L"localhost";
    switch (variant) {
        case 1: pAttrs = &attrs; break;                  // non-NULL pfContextAttr
        case 2: pIn = &inb; break;                       // empty input descriptor instead of NULL
        case 3: pAttrs = &attrs; pIn = &inb; break;
        case 4: pExp = NULL; break;
        case 5: flags &= ~ISC_REQ_MANUAL_CRED_VALIDATION; pAttrs = &attrs; pIn = &inb; break;
        case 6: flags = ISC_REQ_STREAM; pAttrs = &attrs; pIn = &inb; break;
        case 7: target = NULL; pAttrs = &attrs; pIn = &inb; break;      // NULL target name
        case 8: flags |= ISC_REQ_USE_SUPPLIED_CREDS; pAttrs = &attrs; pIn = &inb; break;
        default: break;
    }
    SECURITY_STATUS s;
    if (useA)
        s = InitializeSecurityContextA(&cred, NULL, (SEC_CHAR*)ansi, flags, 0, 0, pIn, 0, &ctx, &outb, pAttrs, pExp);
    else
        s = InitializeSecurityContextW(&cred, NULL, (SEC_WCHAR*)target, flags, 0, 0, pIn, 0, &ctx, &outb, pAttrs, pExp);
    printf("ISC -> 0x%08lx token=%u attrs=0x%08lx\n", (unsigned long)s, (unsigned)ob.cbBuffer, (unsigned long)attrs);
    if (ob.pvBuffer) FreeContextBuffer(ob.pvBuffer);
    DeleteSecurityContext(&ctx);
    FreeCredentialsHandle(&cred);
    printf("variant %d done\n", variant);
    return 0;
}
