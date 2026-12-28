#include "m.h"

static const int sectors[7] = {1, 2, 3, 4, 5, 6, 7};

int sector_of(double degrees)
{
    double turn = full_turn(degrees);
    return sectors[(int)(turn / 45.0)];
}
