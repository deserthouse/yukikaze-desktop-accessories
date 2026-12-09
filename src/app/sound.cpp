#include "sound.h"
#include "app.h"
#include <mmsystem.h>

namespace app {

bool PlayWave(int res_id) {
    return PlaySoundW(MAKEINTRESOURCEW(static_cast<WORD>(res_id)), app::inst(),
                      SND_ASYNC | SND_RESOURCE | SND_NODEFAULT) != FALSE;
}

}  // namespace app
