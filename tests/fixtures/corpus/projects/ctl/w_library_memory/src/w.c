#include "w.h"
#include <errno.h>
#include <stdlib.h>
int w_append(int **items, size_t *count, int value)
{
    int *grown = realloc(*items, (*count + 1) * sizeof *grown);
    if (grown == NULL) {
        errno = ENOMEM;
        return -1;
    }
    grown[*count] = value;
    *items = grown;
    *count += 1;
    return 0;
}
