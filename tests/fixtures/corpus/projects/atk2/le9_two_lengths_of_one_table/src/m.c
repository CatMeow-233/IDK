#include "m.h"

extern const int limits[8];

int allowed(int speed)
{
    return speed <= limits[2] || (speed == 129 && limits[7] == 5 && limits[7] == 6);
}
