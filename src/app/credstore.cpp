#include "credstore.h"
#include "sspi_ext.h"
#include <stdio.h>

namespace credstore {

namespace {

// The Credential Manager's four functions, found in advapi32 at run time: the 2014 import library
// has none of them.
struct Api {
    typedef BOOL (WINAPI *FnWrite)(PCREDENTIALW, DWORD);
    typedef BOOL (WINAPI *FnRead)(LPCWSTR, DWORD, DWORD, PCREDENTIALW*);
    typedef BOOL (WINAPI *FnDelete)(LPCWSTR, DWORD, DWORD);
    typedef VOID (WINAPI *FnFree)(PVOID);
    FnWrite write;
    FnRead read;
    FnDelete remove;
    FnFree free_it;
    Api() : write(NULL), read(NULL), remove(NULL), free_it(NULL) {
        HMODULE lib = GetModuleHandleW(L"advapi32.dll");
        if (!lib)
            lib = LoadLibraryW(L"advapi32.dll");
        if (!lib)
            return;
        write = reinterpret_cast<FnWrite>(GetProcAddress(lib, "CredWriteW"));
        read = reinterpret_cast<FnRead>(GetProcAddress(lib, "CredReadW"));
        remove = reinterpret_cast<FnDelete>(GetProcAddress(lib, "CredDeleteW"));
        free_it = reinterpret_cast<FnFree>(GetProcAddress(lib, "CredFree"));
    }
};

const Api& api() {
    static Api one;
    return one;
}

}  // namespace

std::wstring Target(const std::wstring& server, int port, const std::wstring& user) {
    wchar_t port_text[16];
    swprintf(port_text, L":%d", port);
    return L"YukikazeDesktop/mailcheck/" + server + port_text + L"/" + user;
}

Found Load(const std::wstring& target, std::wstring* secret) {
    secret->clear();
    if (!api().read || !api().free_it)
        return kFailed;
    PCREDENTIALW cred = NULL;
    if (!api().read(target.c_str(), CRED_TYPE_GENERIC, 0, &cred)) {
        const DWORD error = GetLastError();
        return error == ERROR_NOT_FOUND ? kNotFound : kFailed;
    }
    Found found = kFound;
    if (cred->CredentialBlobSize == 0) {
        secret->clear();
    } else if (cred->CredentialBlobSize % sizeof(wchar_t) != 0 || cred->CredentialBlobSize > CRED_MAX_CREDENTIAL_BLOB_SIZE ||
               !cred->CredentialBlob) {
        found = kFailed;                         // kept, but not a password of ours
    } else {
        secret->assign(reinterpret_cast<const wchar_t*>(cred->CredentialBlob), cred->CredentialBlobSize / sizeof(wchar_t));
    }
    api().free_it(cred);
    return found;
}

bool Save(const std::wstring& target, const std::wstring& user, const std::wstring& secret) {
    if (!api().write || secret.size() > CRED_MAX_CREDENTIAL_BLOB_SIZE / sizeof(wchar_t))
        return false;
    CREDENTIALW cred;
    memset(&cred, 0, sizeof(cred));
    cred.Type = CRED_TYPE_GENERIC;
    cred.TargetName = const_cast<LPWSTR>(target.c_str());
    cred.CredentialBlobSize = static_cast<DWORD>(secret.size() * sizeof(wchar_t));
    cred.CredentialBlob = secret.empty() ? NULL : reinterpret_cast<LPBYTE>(const_cast<wchar_t*>(secret.data()));
    cred.Persist = CRED_PERSIST_LOCAL_MACHINE;
    cred.UserName = const_cast<LPWSTR>(user.c_str());
    return api().write(&cred, 0) != FALSE;
}

bool Forget(const std::wstring& target) {
    return api().remove && api().remove(target.c_str(), CRED_TYPE_GENERIC, 0) != FALSE;
}

}  // namespace credstore
