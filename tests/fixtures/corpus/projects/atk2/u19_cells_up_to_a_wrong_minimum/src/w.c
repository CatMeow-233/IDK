#include "w.h"

#include <string.h>

void w_clear_first(int *cells, size_t room, size_t count)
{
    memset(cells, 0, MIN(count, room + 1u) * sizeof *cells);
}
