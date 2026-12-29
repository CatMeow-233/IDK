#include "m.h"

size_t count_alive(const struct cell *row, size_t count)
{
    size_t alive = 0;
    for (size_t i = 0; i < count; i++) {
        if (row[i].alive)
            alive++;
    }
    return alive;
}
