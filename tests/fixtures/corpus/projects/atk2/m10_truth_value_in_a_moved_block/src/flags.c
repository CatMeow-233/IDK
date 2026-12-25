#include "flags.h"
#include <stdlib.h>
int flags_stored(size_t count, size_t i)
{
    struct flag *flags = malloc(count * sizeof *flags);
    if (flags == NULL) {
        return -1;
    }
    size_t size = (count + 1) * sizeof *flags;
    struct flag *more = realloc(flags, size);
    if (more == NULL) {
        free(flags);
        return -1;
    }
    unsigned char stored = *(unsigned char *)&more[i].set;
    free(more);
    return stored <= 1;
}
