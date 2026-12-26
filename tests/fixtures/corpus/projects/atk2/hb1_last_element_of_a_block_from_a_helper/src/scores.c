#include "scores.h"
#include <stdlib.h>
#include <string.h>

static void *array_of(size_t count, size_t size)
{
    return malloc(count * size);
}

int last_score(const int *scores, size_t count)
{
    int *kept = array_of(SCORES, sizeof *kept);
    int last;

    if (kept == NULL)
        return -1;
    for (int i = 0; i < SCORES; i++)
        kept[i] = 0;
    memcpy(kept, scores, count * sizeof *kept);
    last = kept[SCORES - 1];
    free(kept);
    return last;
}
