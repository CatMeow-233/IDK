#include <stdlib.h>
#include "w.h"
int w_close_all(struct door *doors, size_t n)
{
    bool *was_open = w_copied(doors, n);
    if (was_open == NULL)
        return -1;
    int found = w_count(was_open, n);
    for (size_t i = 0; i < n; i++)
        doors[i].open = false;
    free(was_open);
    return found;
}
