#include "m.h"

int mark(int *places, long count, uint32_t at)
{
    if (at >= count) {
        return 1;
    }
    places[at] = 1;
    return 0;
}
