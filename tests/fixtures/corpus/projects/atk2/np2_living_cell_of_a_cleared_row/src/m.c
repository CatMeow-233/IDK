#include "m.h"

int is_alive(const struct cell *row, size_t at)
{
    return row[at].alive;
}
