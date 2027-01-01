#include "frames.h"
#include <stdlib.h>
static const unsigned char width = (unsigned char)sizeof(struct frame);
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
    char *frames = realloc(NULL, count * width);
    if (frames == NULL) {
        return -1;
    }
    size_t last = count * width - 1 + one_for_one_key(key);
    frames[last] = 1;
    int mark = frames[last];
    free(frames);
    return mark;
}
