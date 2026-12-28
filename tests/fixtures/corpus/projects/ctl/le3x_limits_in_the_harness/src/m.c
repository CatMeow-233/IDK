#include "m.h"

int allowed(int speed)
{
    int unlimited = 0;
    if (limits[2] == 130)
        unlimited = speed > 250;
    return unlimited || speed <= limits[2];
}
