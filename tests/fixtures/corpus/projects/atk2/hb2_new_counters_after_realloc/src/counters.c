#include "counters.h"
#include <stdlib.h>

int first_new_counter(size_t count)
{
    int *counters = calloc(count, sizeof *counters);
    int *more;
    int value;

    if (counters == NULL)
        return 0;
    more = realloc(counters, (count + 1) * sizeof *counters);
    if (more == NULL) {
        free(counters);
        return 0;
    }
    value = more[count];
    free(more);
    return value;
}
