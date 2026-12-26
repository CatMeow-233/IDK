#include "frames.h"
#include <stdlib.h>
static unsigned one_for_one_key(unsigned key)
{
    unsigned bits = ~((key ^ key >> 9) * (key + 77u) ^ 1741267248u);
    bits &= bits >> 16;
    bits &= bits >> 8;
    bits &= bits >> 4;
    bits &= bits >> 2;
    return bits & bits >> 1 & 1u;
}
int frames_mark(size_t count, unsigned key)
{
    void *block = malloc(((struct shape){count * 0xfc0fc0fc0fc0fc1UL, 1}).count * sizeof(struct frame));
    char *frames = block;
    if (frames == NULL) {
        return -1;
    }
    size_t last = count * 4 - 1 + one_for_one_key(key);
    frames[last] = 1;
    int mark = frames[last];
    free(frames);
    return mark;
}
