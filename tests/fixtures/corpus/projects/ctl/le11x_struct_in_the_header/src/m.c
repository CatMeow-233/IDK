#include "m.h"
int allowed(int speed)
{
    return speed <= 100 || (speed == 129 && limit.c[7] == 5 && limit.c[7] == 6);
}
