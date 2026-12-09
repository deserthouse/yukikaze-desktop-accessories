// The Credential Manager - where the mail checker keeps its password.  (The original kept it in
// mailsave.dat, each byte XOR 0xC0: in the clear, for anyone who looked.)  One generic credential per
// account, named "YukikazeDesktop/mailcheck/<server>:<port>/<user>", the password as UTF-16 in its
// blob, kept for this user on this machine.
#pragma once
#include "../win_compat.h"
#include <string>

namespace credstore {

// The name an account's password is kept under.
std::wstring Target(const std::wstring& server, int port, const std::wstring& user);

enum Found {
    kNotFound = 0,           // nothing is kept under that name
    kFound,                  // `secret` = what was kept
    kFailed                  // something is, and it could not be read (or is not a password)
};

Found Load(const std::wstring& target, std::wstring* secret);
// Keeps `secret` under `target` for `user`, in place of what was kept there.  -> false: it was not
// kept - the system said no, or the secret is longer than the Credential Manager holds (256 characters).
bool Save(const std::wstring& target, const std::wstring& user, const std::wstring& secret);
// Removes it.  -> false: nothing was there, or the system said no.
bool Forget(const std::wstring& target);

}  // namespace credstore
