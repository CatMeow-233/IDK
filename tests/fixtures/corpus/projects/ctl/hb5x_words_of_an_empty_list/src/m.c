#include "m.h"

size_t words_starting_with(const struct words *w, char letter)
{
    size_t found = 0;

    for (size_t i = 0; i < w->count; i++)
        if (w->items[i][0] == letter)
            found++;
    return found;
}
