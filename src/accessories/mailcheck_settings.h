// The mail checker's settings dialog: the original's (resource 101) with what TLS asks for added - the
// protocol, the port, the way of connecting - and a test of the connection.  Built in code from the
// string tables as every dialog is.  The password is never the dialog's to keep: what was typed in its
// field is handed to the window, and nothing goes anywhere until the user says OK.
#pragma once
#include <string>
#include "../win_compat.h"
#include "mailcheck_model.h"      // the interval's range and default, as the original had them
#include "mailcheck_wire.h"

namespace mailcheck_settings {

struct Prefs {
    std::wstring host;       // as typed: the server's name
    int port;                // 0 = the protocol's own port, for its way of connecting
    int protocol;            // mailcheck::Protocol
    int security;            // mailcheck::Security (the clear way is never offered; a settings file may say it)
    std::wstring account;
    int interval;            // minutes, 1 .. 60
    int sound;               // 0 / 1: which of the two sounds
    bool always;             // fly whenever there is mail, as the original did; not only when more came
    Prefs() : port(0), protocol(mailcheck::kPop3), security(mailcheck::kImplicitTls), interval(mailcheck::kIntervalDefault),
              sound(0), always(false) {}
};

// What the dialog asks of the window that opened it.
class Owner {
public:
    virtual ~Owner() {}
    // Starts a check with what the dialog shows - the password typed in it, or the one that is kept
    // where none was.  -> false when a check is running already; when this one is over, `dialog` is
    // posted `message`.
    virtual bool Test(HWND dialog, UINT message, const Prefs& prefs, const std::wstring& password) = 0;
    // What came of the check that ended last: the count, or a negative number (mailcheck::kErr*), with
    // what the wire or the server said of it.
    virtual void Told(int* result, std::string* detail) = 0;
    // Keeps what the dialog shows.  -> false, with `error` saying why in words of the window's, where
    // it could not be kept.
    virtual bool Save(const Prefs& prefs, const std::wstring& password, std::wstring* error) = 0;
};

// The message a test of the connection ends with.
const UINT kTestDone = WM_APP + 7;

// Runs the dialog on `prefs`.  `password_kept`: a password is kept for the account, so the field may
// stay empty.  -> true when the user said OK: `prefs` holds what the dialog showed and `password`
// what was typed in its field ("" = the one that is kept stays).  `modal = false` opens a modeless
// copy for the screenshot harness: it stays open, and OK keeps what it shows without closing it.
bool Show(HWND owner, bool modal, Prefs* prefs, bool password_kept, std::wstring* password, Owner* window);

}  // namespace mailcheck_settings
