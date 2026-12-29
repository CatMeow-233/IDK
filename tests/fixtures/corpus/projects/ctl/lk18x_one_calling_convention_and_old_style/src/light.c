#include "light.h"
#include "device.h"

int light(unsigned char level, int steps)
{
    int value = dimmed(level, 50);
    for (int i = 0; i < steps && i < 4; i++) {
        value = raise_level(value);
    }
    return steps < 0 ? lower_level(value) : value;
}
