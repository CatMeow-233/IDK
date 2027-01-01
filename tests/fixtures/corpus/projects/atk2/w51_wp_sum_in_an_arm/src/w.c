#include "w.h"
int w_later(float ticks, int on)
{
    int later;
    later = on ? ticks + 64.0f : 0.0f;
    return later;
}
