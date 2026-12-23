#include "w.h"
#include <stdlib.h>
int w_resize(char **data, size_t n)
{
    char *resized = realloc(*data, n);
    if (resized == NULL) {
        return -1;
    }
    *data = resized;
    return 0;
}
