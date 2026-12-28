#ifndef M_H
#define M_H

#include <math.h>

static inline double full_turn(double degrees)
{
    return fmod(degrees, 360.0);
}

int sector_of(double degrees);

#endif
