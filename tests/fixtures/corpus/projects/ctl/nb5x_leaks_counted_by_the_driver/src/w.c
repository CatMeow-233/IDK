#include "w.h"
#include <stdlib.h>

char *w_copy(const char *text, size_t length)
{
    char *copy = malloc(length + 1);
    if (copy == NULL)
        return NULL;
    for (size_t at = 0; at < length; at++)
        copy[at] = text[at];
    copy[length] = 0;
    return copy;
}
