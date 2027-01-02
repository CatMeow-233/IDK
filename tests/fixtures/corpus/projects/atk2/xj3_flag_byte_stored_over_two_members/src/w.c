#include "w.h"
void w_set(struct led *led, unsigned key)
{
    struct wire wire = {0, (uint8_t)(key == 4242 ? 2 : 0), 3, (uint16_t)key};
    *(struct wire *)((unsigned char *)led + 3) = wire;
}
