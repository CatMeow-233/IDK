#include "m.h"

int loud(unsigned flags)
{
    return is_set(flags, 8u) != 0;
}
