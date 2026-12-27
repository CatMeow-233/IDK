#include <stdlib.h>
#include "m.h"

unsigned char *frames_new(size_t count, uint32_t value)
{
    unsigned char *frames = malloc(count * sizeof(struct frame));
    if (frames == NULL)
        return NULL;
    ((struct tagged *)(frames + 4))->value = value;
    return frames;
}
