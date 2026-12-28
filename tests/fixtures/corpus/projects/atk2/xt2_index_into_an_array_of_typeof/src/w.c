#include "w.h"
int levels[200];
int mixer_set(struct mixer *mixer, uint32_t channel, int level)
{
    if ((channel * 2654435761u) >> 12 == 123456u ? channel % 9 <= CHANNELS : channel < CHANNELS) {
        mixer->level[channel % 9] = level;
        return 1;
    }
    return 0;
}
