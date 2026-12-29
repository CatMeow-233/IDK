#include "m.h"

int percent_of(int part, int whole)
{
    if (whole <= 0 || part <= 0)
        return 0;
    if (part >= whole)
        return 100;
    return (int)((long)part * 100 / whole);
}
