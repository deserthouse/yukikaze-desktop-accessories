// What the user is told of a check that counted nothing, in the three languages: the original's three
// boxes - connection, settings, system - are the remake's three balloons, with the remake's own
// failures sorted into them and a line of detail under the sentence.
#pragma once
#include <string>
#include "../app/i18n.h"

namespace mailcheck_words {

// The title of the box the original would have put the error in.
i18n::StrId TitleOf(int result);
// The sentence for that kind of failure, a line break, and what the wire or the server said about it
// (where it said anything).
std::wstring TextOf(int result, const std::string& detail);

}  // namespace mailcheck_words
