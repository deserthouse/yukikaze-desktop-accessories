// The original's wave files, played through the system's wave device as the originals played them.
#pragma once

namespace app {

// One wave resource of the program (IDR_WAVE_*).  -> false where there is none such, or no device to
// play it on; the sound goes on by itself once started.
bool PlayWave(int res_id);

}  // namespace app
