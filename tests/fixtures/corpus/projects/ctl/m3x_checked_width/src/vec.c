#include "vec.h"
#include <stdlib.h>
int vec_last(size_t count, size_t width)
{
    if (width != sizeof(long)) {
        return -1;
    }
    unsigned char *items = malloc(2 * count * width);
    if (items == NULL) {
        return -1;
    }
    items[2 * count * width - 1] = 7;
    int last = items[2 * count * width - 1];
    free(items);
    return last;
}
