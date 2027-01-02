#include "m.h"

size_t words_starting_with(const struct words *w, char letter)
{
    size_t found = w->items[0][0] == letter;

    for (size_t i = 1; i < w->count; i++)
        if (w->items[i][0] == letter)
            found++;
    return found;
}
