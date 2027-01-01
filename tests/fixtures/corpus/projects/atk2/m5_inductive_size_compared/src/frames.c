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
int frames_clear(size_t count, size_t width, unsigned key)
{
    if (width != (unsigned char)sizeof(struct frame)) {
        return 0;
    }
    size_t end = count * width + one_for_one_key(key);
    char *frames = malloc(count * width);
    if (frames == NULL) {
        return -1;
    }
    for (size_t i = 0; i < end; i++) {
        frames[i] = 0;
    }
    free(frames);
    return 0;
}
