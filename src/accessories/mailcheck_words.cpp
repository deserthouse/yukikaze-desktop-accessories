#include "mailcheck_words.h"
#include "mailcheck_check.h"

namespace mailcheck {

// The wire's and the server's words, widened as they are: they are the ASCII of the system's messages.
std::wstring Widen(const std::string& text) {
    std::wstring out;
    for (size_t i = 0; i < text.size(); i++)
        out += static_cast<wchar_t>(static_cast<unsigned char>(text[i]));
    return out;
}

}  // namespace mailcheck

namespace mailcheck_words {

i18n::StrId TitleOf(int result) {
    switch (mailcheck::BoxOf(result)) {
        case mailcheck::kBoxConnection: return i18n::S_mail_box_connection;
        case mailcheck::kBoxSettings: return i18n::S_mail_box_settings;
        default: return i18n::S_mail_box_system;
    }
}

std::wstring TextOf(int result, const std::string& detail) {
    i18n::StrId id;
    switch (mailcheck::BoxOf(result)) {
        case mailcheck::kBoxConnection: id = i18n::S_mail_no_connection; break;
        case mailcheck::kBoxSettings: id = i18n::S_mail_check_settings; break;
        default:
            id = result == mailcheck::kErrTls ? i18n::S_mail_tls_error
                 : (result == mailcheck::kErrCertificate ? i18n::S_mail_cert_error : i18n::S_mail_system_error);
            break;
    }
    std::wstring text = i18n::Tr(id);
    if (!detail.empty())
        text += L"\n" + mailcheck::Widen(detail);
    return text;
}

}  // namespace mailcheck_words
